from pathlib import Path
import json
root = Path(r'E:\AIPJ\TripoMaxAI')
path = root / 'src/tripo_max_ai/domain.py'
text = path.read_text(encoding='utf-8').replace('"candidate_ready": {"submitting"}', '"candidate_ready": {"submitting", "queued", "processing", "failed"}')
path.write_text(text, encoding='utf-8')
path = root / 'scripts/verify_project.py'
text = path.read_text(encoding='utf-8-sig').replace('{"design", "foundation"}', '{"design", "foundation", "generation_bridge_unverified", "four_workflows_unverified"}')
path.write_text(text, encoding='utf-8')
path = root / 'tests/test_core.py'
text = path.read_text(encoding='utf-8-sig').replace('def test_uv_writeback_is_disabled_even_if_source_unchanged', 'def test_uv_writeback_requires_host_corner_proof_beyond_generic_gate')
text = text.replace('''        with self.assertRaises(WorkflowError):
            self.service.receive(op["id"], self.source)
        self.assertEqual(self.host.imports, 0)
''', '''        candidate = self.service.receive(op["id"], self.source)
        self.assertEqual(candidate["body"]["action"], "add_textured_branch")
        self.assertNotEqual(candidate["body"]["action"], "apply_verified_material_channels")
        self.assertEqual(self.host.imports, 0)
''')
path.write_text(text, encoding='utf-8')
path = root / 'PROJECT.json'
data = json.loads(path.read_text(encoding='utf-8-sig'))
data.update(implementationVersion='0.2.0', sourceVersion='0.2.0', implementationStage='four_workflows_unverified', latestSourceLoadedInMax=False,
            processingApiVersion='v3', sourceSyntaxChecked=False, manualTestingByUser=True, runtimeValidated=False, paidTasksSubmitted=False,
            processingFeatures={'uv': 'smart_uv_task_preview_branch_and_strict_corner_apply',
                                'texture': 'prompt_reference_pbr_branch_and_strict_material_apply',
                                'motion': 'rig_check_rig_retarget_fbx_branch'})
path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding='utf-8')
path = root / 'contracts/features.json'
data = json.loads(path.read_text(encoding='utf-8-sig'))
data['implementationVersion'] = '0.2.0'
data['validationStatus'] = 'source_only_user_manual_runtime_validation_pending'
for feature in data['features']:
    if feature['id'] == 'uv':
        feature['endpoint'] = 'POST /v3/mesh/uv'
        feature['applyStatus'] = {'apply_verified_uv': 'implemented_strict_single_mesh_corner_proof_unverified_in_host', 'add_model_branch': 'implemented_unverified_in_host'}
    elif feature['id'] == 'texture':
        feature['endpoint'] = 'POST /v3/models/texture'
        feature['applyActions'] = ['add_textured_branch', 'apply_verified_material_channels']
        feature['resultTypes'] = ['texture_set', 'textured_model_asset']
        feature['applyStatus'] = {'add_textured_branch': 'implemented_unverified_in_host', 'apply_verified_material_channels': 'implemented_strict_single_mesh_uv_slot_proof_unverified_in_host'}
    elif feature['id'] == 'motion':
        feature['endpoints'] = ['POST /v3/animations/rig-check', 'POST /v3/animations/rig', 'POST /v3/animations/retarget']
        feature['applyStatus'] = {'import_rigged_branch': 'implemented_unverified_in_host', 'apply_verified_animation': 'arbitrary_existing_max_rig_not_implemented'}
path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding='utf-8')
path = root / 'README.md'
text = path.read_text(encoding='utf-8-sig')
first_end = text.index('\n\n主入口为')
text = '''# TripoMaxAI

3ds Max 内的 AI 专项插件。当前源码 **0.2.0 开发版**：包含 AI 创建、Smart UV、材质生成、绑骨检查、自动绑骨和动作生成的界面、任务链与应用代码；原版 Bridge 82 个文件完整保留。**新增流程尚未在 Max 和真实云端验证**，不能将源码完成当作运行验收通过。''' + text[first_end:]
text = text.replace('当前进展与验证边界见 [实施记录](docs/IMPLEMENTATION.md)', '本轮三项功能和验证边界见 [UV、贴图、动画](docs/PROCESSING-WORKFLOWS.md)')
path.write_text(text, encoding='utf-8')
path = root / 'scripts/build_bundle.py'
text = path.read_text(encoding='utf-8-sig').replace('root / "RUNNING.md"]', 'root / "RUNNING.md", root / "docs" / "PROCESSING-WORKFLOWS.md"]')
path.write_text(text, encoding='utf-8')
