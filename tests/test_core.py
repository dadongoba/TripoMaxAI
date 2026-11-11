import io
import json
import sqlite3
import tempfile
import unittest
import urllib.error
import zipfile
from pathlib import Path

from tripo_max_ai.artifacts import ArtifactStore
from tripo_max_ai.domain import Feature, Target, WorkflowError, application_gate
from tripo_max_ai.providers import SubmissionUnknown, TripoClient
from tripo_max_ai.service import WorkflowService
from tripo_max_ai.store import Store


class FakeHost:
    info = {"maxBuild": 26000}
    def __init__(self):
        self.epoch = "scene-one"
        self.revision = "geometry-one"
        self.imports = 0
        self.deleted = False

    def capture(self, existing=True):
        return Target(self.epoch, (7,) if existing else (), ("Chair",) if existing else (), self.revision if existing else "", "existing_asset" if existing else "new_asset")

    def current_for(self, target):
        if self.deleted:
            raise WorkflowError("原目标已删除")
        return self.capture(existing=target.kind != "new_asset")

    def export_snapshot(self, target, directory):
        path = Path(directory)
        path.mkdir(parents=True)
        (path / "input.fbx").write_bytes(b"fake snapshot")
        return {"path": str(path / "input.fbx"), "fingerprint": self.revision}

    def import_model(self, path, scene_epoch, animation=False):
        self.imports += 1
        return {"handles": [100 + self.imports], "names": ["Imported"], "animation": animation}


class StoreTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.path = Path(self.temp.name) / "workflow.sqlite"
        self.store = Store(self.path)
        self.op = self.store.create("create", {"prompt": "chair"})

    def tearDown(self):
        self.temp.cleanup()

    def test_persistent_operation_survives_reopen(self):
        self.store.transition(self.op["id"], "preparing")
        self.assertEqual(Store(self.path).get(self.op["id"])["stage"], "preparing")

    def test_illegal_state_does_not_mutate(self):
        with self.assertRaises(WorkflowError):
            self.store.transition(self.op["id"], "queued")
        self.assertEqual(self.store.get(self.op["id"])["revision"], 0)

    def test_optimistic_revision_prevents_lost_update(self):
        self.store.transition(self.op["id"], "preparing", expected_revision=0)
        with self.assertRaises(WorkflowError):
            self.store.transition(self.op["id"], "failed", expected_revision=0)

    def test_credentials_rejected_deep_in_metadata(self):
        with self.assertRaises(WorkflowError):
            self.store.transition(self.op["id"], "preparing", {"nested": [{"Authorization": "secret"}]})

    def test_duplicate_candidates_are_stable(self):
        a = self.store.add_candidate(self.op["id"], "hash", {"file": "a"})
        b = self.store.add_candidate(self.op["id"], "hash", {"file": "b"})
        self.assertEqual(a, b)
        self.assertEqual(len(self.store.candidates(self.op["id"])), 1)

    def test_crash_window_stays_pending_after_restart(self):
        candidate = self.store.add_candidate(self.op["id"], "hash", {})
        application, new = self.store.reserve_application(candidate["id"], "dedupe", {})
        self.assertTrue(new)
        recovered = Store(self.path)
        self.assertEqual(len(recovered.pending_applications()), 1)
        duplicate, new = recovered.reserve_application(candidate["id"], "dedupe", {})
        self.assertFalse(new)
        self.assertEqual(duplicate["id"], application["id"])

    def test_unknown_submission_cannot_be_automatically_resubmitted(self):
        for stage in ["preparing", "input_ready", "submitting", "submission_unknown"]:
            self.store.transition(self.op["id"], stage)
        with self.assertRaises(WorkflowError):
            self.store.transition(self.op["id"], "submitting")


class ArtifactTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.store = ArtifactStore(self.root / "library")

    def tearDown(self):
        self.temp.cleanup()

    def archive(self, entries):
        path = self.root / "package.zip"
        with zipfile.ZipFile(path, "w") as out:
            for name, body in entries.items():
                out.writestr(name, body)
        return path

    def test_texture_bundle_is_persistent_and_content_addressed(self):
        path = self.archive({"asset.fbx": b"fbx", "textures/color.png": b"image"})
        a = self.store.ingest(path)
        b = self.store.ingest(path)
        path.unlink()
        self.assertEqual(a["model_path"], b["model_path"])
        self.store.verify(a["fingerprint"])
        self.assertTrue((Path(a["model_path"]).parent / "textures/color.png").exists())

    def test_tampering_prevents_import(self):
        artifact = self.store.ingest(self.archive({"asset.fbx": b"fbx"}))
        Path(artifact["model_path"]).write_bytes(b"tampered")
        with self.assertRaises(WorkflowError):
            self.store.verify(artifact["fingerprint"])

    def test_traversal_and_ads_rejected(self):
        for name in ["../evil.fbx", "C:/evil.fbx", "folder/model.fbx:stream", "CON.fbx", "folder/model.fbx."]:
            with self.subTest(name=name), self.assertRaises(WorkflowError):
                self.store.ingest(self.archive({name: b"bad"}))
        self.assertFalse((self.root / "evil.fbx").exists())

    def test_script_payload_rejected(self):
        with self.assertRaises(WorkflowError):
            self.store.ingest(self.archive({"a.fbx": b"x", "startup.ms": b"bad"}))

    def test_multiple_models_require_explicit_choice(self):
        path = self.archive({"a.fbx": b"a", "b.fbx": b"b"})
        with self.assertRaises(WorkflowError):
            self.store.ingest(path)
        self.assertTrue(self.store.ingest(path, "b.fbx")["model_path"].endswith("b.fbx"))

    def test_total_budget_is_enforced(self):
        small = ArtifactStore(self.root / "small", max_total=5)
        with self.assertRaises(WorkflowError):
            small.ingest(self.archive({"a.fbx": b"1234", "a.png": b"5678"}))

    def test_case_collisions_rejected_on_all_platforms(self):
        with self.assertRaises(WorkflowError):
            self.store.ingest(self.archive({"a.fbx": b"a", "A.fbx": b"b"}))

    def test_fbx_sidecar_budget_is_checked_before_copy(self):
        model = self.root / "model.fbx"
        model.write_bytes(b"model")
        sidecar = self.root / "model.fbm"
        sidecar.mkdir()
        (sidecar / "texture.png").write_bytes(b"123456")
        bounded = ArtifactStore(self.root / "bounded", max_total=6)
        with self.assertRaises(WorkflowError):
            bounded.ingest(model)
        self.assertEqual(list(bounded.root.iterdir()), [])

    def test_corrupt_zip_does_not_leave_incoming_directory(self):
        path = self.root / "bad.zip"
        path.write_bytes(b"notzip")
        with self.assertRaises(zipfile.BadZipFile):
            self.store.ingest(path)
        self.assertEqual(list(self.store.root.iterdir()), [])


class WorkflowTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.host = FakeHost()
        self.service = WorkflowService(self.root / "runtime", self.host)
        self.source = self.root / "asset.fbx"
        self.source.write_bytes(b"model")

    def tearDown(self):
        self.temp.cleanup()

    def test_all_four_features_record_independent_targets(self):
        for feature in Feature:
            op = self.service.new_operation(feature)
            self.assertEqual(op["body"]["target"]["kind"], "new_asset" if feature == Feature.CREATE else "existing_asset")

    def test_create_does_not_require_existing_model(self):
        op = self.service.new_operation("create")
        candidate = self.service.receive(op["id"], self.source)
        self.service.apply(candidate["id"])
        self.assertEqual(self.host.imports, 1)

    def test_completed_callback_does_not_import_twice(self):
        op = self.service.new_operation("create")
        candidate = self.service.receive(op["id"], self.source)
        first = self.service.apply(candidate["id"])
        second = self.service.apply(candidate["id"])
        self.assertEqual(first, second)
        self.assertEqual(self.host.imports, 1)

    def test_scene_switch_blocks_late_import(self):
        op = self.service.new_operation("create")
        candidate = self.service.receive(op["id"], self.source)
        self.host.epoch = "different-scene"
        with self.assertRaises(WorkflowError):
            self.service.apply(candidate["id"])
        self.assertEqual(self.host.imports, 0)

    def test_manual_edit_blocks_old_uv_candidate(self):
        op = self.service.new_operation("uv")
        self.service.prepare_input(op["id"])
        candidate = self.service.receive(op["id"], self.source)
        self.host.revision = "changed-geometry"
        with self.assertRaises(WorkflowError):
            self.service.apply(candidate["id"])
        self.assertEqual(self.host.imports, 0)

    def test_uv_writeback_requires_host_corner_proof_beyond_generic_gate(self):
        target = self.host.capture()
        self.assertFalse(application_gate("uv", "apply_verified_uv", target, target).allowed)

    def test_motion_import_is_distinct_from_existing_rig_mapping(self):
        target = self.host.capture()
        self.assertTrue(application_gate("motion", "import_rigged_branch", target, target).allowed)
        self.assertFalse(application_gate("motion", "apply_verified_animation", target, target).allowed)

    def test_texture_never_uses_model_reimport_as_material_apply(self):
        op = self.service.new_operation("texture")
        self.service.prepare_input(op["id"])
        candidate = self.service.receive(op["id"], self.source)
        self.assertEqual(candidate["body"]["action"], "add_textured_branch")
        self.assertNotEqual(candidate["body"]["action"], "apply_verified_material_channels")
        self.assertEqual(self.host.imports, 0)


class ProviderTests(unittest.TestCase):
    def test_post_timeout_is_unknown_and_only_attempted_once(self):
        requests = []
        def timeout(request, **kwargs):
            requests.append(request)
            raise TimeoutError()
        with self.assertRaises(SubmissionUnknown):
            TripoClient("fake-key", timeout).create_text("chair")
        self.assertEqual(len(requests), 1)

    def test_query_failure_does_not_submit(self):
        methods = []
        def failure(request, **kwargs):
            methods.append(request.method)
            raise urllib.error.URLError("offline")
        with self.assertRaises(WorkflowError):
            TripoClient("fake-key", failure).task("task-1")
        self.assertEqual(methods, ["GET"])

    def test_malformed_post_ack_is_unknown(self):
        def response(request, **kwargs):
            return io.BytesIO(b'{"code":0,"data":{}}')
        with self.assertRaises(SubmissionUnknown):
            TripoClient("fake-key", response).create_text("chair")

    def test_query_id_cannot_escape_endpoint(self):
        with self.assertRaises(WorkflowError):
            TripoClient("fake-key", lambda *a, **k: self.fail("should not request")).task("../../user/balance")

    def test_server_error_after_post_preserves_submission_uncertainty(self):
        def failure(request, **kwargs):
            raise urllib.error.HTTPError(request.full_url, 503, "unavailable", {}, None)
        with self.assertRaises(SubmissionUnknown):
            TripoClient("fake-key", failure).create_text("chair")

    def test_non_object_post_response_is_unknown(self):
        with self.assertRaises(SubmissionUnknown):
            TripoClient("fake-key", lambda *a, **k: io.BytesIO(b'[]')).create_text("chair")

    def test_provider_error_does_not_leak_key_or_raw_response(self):
        def response(request, **kwargs):
            return io.BytesIO(b'{"code":2001,"message":"sensitive response"}')
        with self.assertRaises(WorkflowError) as exc:
            TripoClient("fake-private-key", response).balance()
        self.assertNotIn("fake-private-key", str(exc.exception))
        self.assertNotIn("sensitive response", str(exc.exception))


if __name__ == "__main__":
    unittest.main()
