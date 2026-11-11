from pathlib import Path
import ast, json, hashlib
root=Path(r'E:\AIPJ\TripoMaxAI'); src=root/'src/tripo_max_ai'
p=src/'ui/creation.py'; text=p.read_text(encoding='utf-8')
text=text.replace('modes.get(record["mode"], record["mode"]) + " · " + STATUS', 'modes.get(record["mode"], record["mode"]) + " · " + MODELS.get(record.get("settings", {}).get("model_version"), {}).get("label", "历史任务") + " · " + STATUS')
p.write_text(text,encoding='utf-8')
p=src/'model_catalog.py'; text=p.read_text(encoding='utf-8').replace('if settings.get("texture_quality") == "fast" and settings.get("texture_version") != "v3.5-20260815":','if settings.get("texture", True) and settings.get("texture_quality") == "fast" and settings.get("texture_version") != "v3.5-20260815":'); p.write_text(text,encoding='utf-8')
p=root/'docs/MODEL-CAPABILITIES.md'
p.write_text('''# 模型能力对照 · 0.2.4

核对日期：2026-10-21。此记录区分源码接入与真实运行，全部新增创建路径仍待用户手动验收。

| 工作流 | 源码提供的版本 | 处理方式 |
|---|---|---|
| AI 创建 | H3.1 v3.1-20260211（默认）、H3.0 v3.0-20250812、P2-20260801 Preview、P1-20260311 | v3 文生 / 图生 / 多视图生成；明确提交 model，按任务版本查询、下载及转换 FBX |
| AI 创建兼容 | H2 v2.5-20250123 / v2.0-20240919 | 保留原 v2 请求；旧任务没有 api_version 时仍按 v2 处理 |
| 贴图 | v3.5-20260815、v3.0-20250812、v2.5-20250123 | 现有文字 / 单图引导，PBR，标准 / 快速 / 精细 / 8K；快速与去光照对应 v3.5 |
| 动画：绑骨 | v3.0-20260909、v2.5-20260210 | 现有检查 → 绑骨 → 动作链；v3.0 人形及扩展骨骼规范，v2.5 生物 |
| 动画：动作 | v3 animations/retarget | 官方算法原地升级，没有新增可选择版本号；按上游骨架匹配当前预设，导出带几何 FBX |

## 本轮创建参数

- H3 / P2 显示四边面；P1 隐藏且不提交 quad。H3 显示标准 / 超清几何、智能低模与分部件；P 不提交这三项。
- 分部件与贴图、PBR、四边面、智能低模冲突时，在提交前提示用户修改。
- 面数按模型、几何质量和拓扑控制；P1 为 50–20,000，P2 三角面 48–50,000，四边面 48–25,000。0 表示省略参数、交由服务自适应。
- H3 / P 可单独选择贴图 v3.0 / v3.5 及质量，v3.5 提供去光照。真实尺寸、生成 UV 均显式传入。
- H3 / P 通过共用文件上传器上传 PNG / JPEG，单张最多 20 MB；WEBP 需先另存 PNG。H2 保留原有 10 MB PNG / JPEG / WEBP 上传。
- 新四视图任务使用 v3 独立图像接口，不带几何模型版本；旧四视图任务保持 v2 输出解析。
- 全局区域设置保持不变；任务及其 FBX 子任务同时绑定提交区域与 API 版本。
- 生成结果若为 GLB，需手动点击转换 FBX；转换不自动提交。四边面输出以服务实际产物为准。

## 能力边界

官方能力页展示了接口的整体能力。插件当前贴图页尚未提供 2–4 视图贴图引导、分部件贴图和随机种子选项；动画页尚未提供旧 Rig v1.0 的 90+ 专用动作或最多 5 动作的批量提交。本轮不将这些记为已实现。现有 Rig v3.0 / v2.5 的动作标识与当前正式文档一致；不伪造“新版动画”版本号。

## 官方依据

- https://developers.tripo3d.com/zh/models
- https://developers.tripo3d.com/zh/models/v3-1
- https://developers.tripo3d.ai/en/models/p2 （国内 P2 详情页本次抓取不可达，核对国际官方同款版本及 API）
- https://developers.tripo3d.com/zh/docs/generation-text-to-model/standard
- https://developers.tripo3d.ai/en/docs/generation-text-to-model/p
- https://developers.tripo3d.ai/en/docs/generation-image-to-model/p
- https://developers.tripo3d.ai/en/docs/generation-multiview-to-model/p
- https://developers.tripo3d.ai/en/docs/generation-image-to-multiview
- https://developers.tripo3d.ai/en/models/texture
- https://developers.tripo3d.com/zh/docs/models-texture
- https://developers.tripo3d.com/zh/docs/animations-rig
- https://developers.tripo3d.com/zh/docs/animations-retarget

本轮只读取源码和官方文档，并进行语法解析与打包；没有启动或操作 Max、运行功能测试、读取账号 Key 或提交付费任务。
''',encoding='utf-8')
p=root/'scripts/build_bundle.py'; text=p.read_text(encoding='utf-8').replace('root / "docs" / "ACCOUNT-SETTINGS.md"]','root / "docs" / "ACCOUNT-SETTINGS.md", root / "docs" / "MODEL-CAPABILITIES.md"]'); p.write_text(text,encoding='utf-8')
p=root/'contracts/features.json'; data=json.loads(p.read_text(encoding='utf-8')); data['implementationVersion']='0.2.4'; data['features'][0]['generationModels']=['v3.1-20260211','P2-20260801','v3.0-20250812','P1-20260311','v2.5-20250123','v2.0-20240919']; data['features'][0]['apiVersions']=['v3','v2']; p.write_text(json.dumps(data,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
# Parse syntax only, never import plugin modules or execute tests.
checked=[]
for path in src.rglob('*.py'):
    if 'upstream_bridge' in path.parts: continue
    ast.parse(path.read_text(encoding='utf-8-sig'),filename=str(path),feature_version=(3,10)); checked.append(str(path.relative_to(root)))
for name in ('install.py','launch.py','scripts/build_bundle.py'):
    ast.parse((root/name).read_text(encoding='utf-8-sig'),feature_version=(3,10)); checked.append(name)
p=root/'PROJECT.json'; data=json.loads(p.read_text(encoding='utf-8')); data['sourceSyntaxChecked']=True; data['modelCapabilitiesReference']='docs/MODEL-CAPABILITIES.md'; p.write_text(json.dumps(data,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
(root/'verification/model-catalog-0.2.4.json').write_text(json.dumps({'version':'0.2.4','method':'AST parsing with Python 3.10 grammar only','files':checked,'maxOperated':False,'functionalTestsRun':False,'cloudTasksSubmitted':False,'runtimeValidated':False},indent=2),encoding='utf-8')
print('Syntax parsed:',len(checked),'files. No functional tests or host/cloud execution.')
