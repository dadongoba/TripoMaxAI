"""导出复用的 worker 层单测（零网络、零费用）。

真机背景：同一个匕首项目在生成页导出要 146s，资产页 45s——慢的是 Studio
服务端烘焙 FBX，不是我们的下载通道。既然本地 24h 内已有成功导出的 zip，
再点一次就不该重新烘焙 + 重新拉几十 MB。
"""
from __future__ import annotations

import sys
import tempfile
import time
import unittest
import uuid
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from tripo_max_ai.studio_text_workflow import (  # noqa: E402
    EXPORT_REUSE_MAX_AGE,
    StudioTextWorkflow,
)

PROJECT = "d84e3e79-1234-1234-1234-123456789012"


class NoNetworkTransport:
    """复用命中时一个字节都不该走网络；被调用就炸。"""

    def __init__(self, session_ok=False):
        self.calls = []
        self._session_ok = session_ok

    def call(self, region, action, payload):
        self.calls.append((region, action, payload))
        if action == "session.status":
            return {"ok": self._session_ok, "message": "offline"}
        raise AssertionError("复用命中时不应发起 Studio 请求: " + action)

    def _evaluate(self, *args, **kwargs):
        raise AssertionError("复用命中时不应执行页内 RPC")


def _new_id():
    return uuid.uuid4().hex


class ExportReuseTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.local = self.root / "result.zip"
        self.local.write_bytes(b"PK\x03\x04" + b"0" * 64)
        self.model_id = _new_id()
        self.export_id = _new_id()
        self.transport = NoNetworkTransport()
        self.workflow = StudioTextWorkflow(self.transport, self.root)

    def _write_job(self, **fields):
        job = {
            "id": self.export_id,
            "kind": "export",
            "stage": "success",
            "region": "cn",
            "created_at": time.time() - 60,
            "updated_at": time.time(),
            "project_id": PROJECT,
            "operations": [],
            "local_file": str(self.local),
        }
        job.update(fields)
        (self.workflow.root / (job["id"] + ".json")).write_text(
            __import__("json").dumps(job), encoding="utf-8"
        )
        return job

    def _write_model(self):
        job = {
            "id": self.model_id,
            "kind": "model",
            "stage": "success",
            "region": "cn",
            "created_at": time.time() - 300,
            "updated_at": time.time() - 60,
            "project_id": PROJECT,
            "operations": [],
            "local_file": None,
        }
        (self.workflow.root / (job["id"] + ".json")).write_text(
            __import__("json").dumps(job), encoding="utf-8"
        )

    def test_generate_page_export_reuses_ready_file_without_network(self):
        self._write_model()
        self._write_job()
        reply = self.workflow.export(self.model_id)
        self.assertTrue(reply["ok"])
        self.assertEqual(reply["data"]["job"]["id"], self.export_id)
        self.assertTrue(reply["data"]["job"]["reused"])
        self.assertEqual(self.transport.calls, [])

    def test_asset_page_export_reuses_too(self):
        self._write_job()
        reply = self.workflow.export_asset(PROJECT)
        self.assertEqual(reply["data"]["job"]["id"], self.export_id)
        self.assertTrue(reply["data"]["job"]["reused"])
        self.assertEqual(self.transport.calls, [])

    def test_download_skips_cdn_when_local_file_exists(self):
        self._write_job()
        reply = self.workflow.download(self.export_id)
        self.assertTrue(reply["ok"])
        self.assertTrue(reply["data"]["job"]["reused"])
        self.assertEqual(self.transport.calls, [])

    def test_stale_export_is_not_reused(self):
        self._write_model()
        self._write_job(updated_at=time.time() - EXPORT_REUSE_MAX_AGE - 60)
        reply = self.workflow.export(self.model_id)
        self.assertFalse(reply.get("ok"))
        self.assertFalse(reply.get("data", {}).get("job", {}).get("reused", False))
        # 走到 _new 才会问 session.status；证明没有复用。
        self.assertTrue(any(call[1] == "session.status" for call in self.transport.calls))

    def test_missing_local_file_is_not_reused(self):
        self._write_model()
        self._write_job(local_file=str(self.root / "gone.zip"))
        reply = self.workflow.export(self.model_id)
        self.assertFalse(reply.get("ok"))
        self.assertTrue(any(call[1] == "session.status" for call in self.transport.calls))

    def test_other_project_is_not_reused(self):
        self._write_model()
        self._write_job(project_id="11111111-1234-1234-1234-123456789012")
        reply = self.workflow.export(self.model_id)
        self.assertFalse(reply.get("ok"))
        self.assertTrue(any(call[1] == "session.status" for call in self.transport.calls))


if __name__ == "__main__":
    unittest.main()
