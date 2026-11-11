from pathlib import Path
import json
root = Path(r'E:\AIPJ\TripoMaxAI')
init = root / 'src/tripo_max_ai/__init__.py'
init.write_text(init.read_text(encoding='utf-8-sig').replace('0.1.0', '0.1.1'), encoding='utf-8')
installer = root / 'install.py'
installer.write_text(installer.read_text(encoding='utf-8-sig').replace('"version": "0.1.0"', '"version": "0.1.1"'), encoding='utf-8')
build = root / 'scripts/build_bundle.py'
text = build.read_text(encoding='utf-8-sig').replace('0.1.0', '0.1.1').replace('"stage": "development_foundation"', '"stage": "generation_bridge_unverified"')
build.write_text(text, encoding='utf-8')
panel = root / 'src/tripo_max_ai/ui/panel.py'
text = panel.read_text(encoding='utf-8').replace('Tripo Studio 创建 → 登记本地结果 → 加入 Max 场景', '文生 / 图生 / 多视图 → 云端任务 → 下载候选 → 加入 Max；保留原版 Studio 直传')
panel.write_text(text, encoding='utf-8')
project = root / 'PROJECT.json'
data = json.loads(project.read_text(encoding='utf-8-sig'))
data.update(implementationVersion='0.1.1', implementationStage='generation_bridge_unverified', installationPerformed=True,
            installedVersion='0.1.0', sourceVersion='0.1.1', latestSourceLoadedInMax=False,
            generationCloudValidated=False, manualTestingByUser=True)
project.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding='utf-8')
readme = root / 'README.md'
text = readme.read_text(encoding='utf-8-sig')
text = text.replace('当前交付：整体设计 v0.5 + 0.1.0 开发底座。已实现独立包与 Tripo 风格四入口面板；完整云链路与高级回写尚未开放。', '当前源码：0.1.1 开发版。已恢复原版 Bridge 全套代码并接入原版 Studio 直传；新增 Max 内文生模型、图生模型、多视图模型和单图生成四视图的 API 流程代码。新增流程尚未做云端或 Max 功能测试，高级回写仍未完成。详见 [本次修正](docs/GENERATION-RESTORE.md)。')
readme.write_text(text, encoding='utf-8')
running = root / 'RUNNING.md'
text = running.read_text(encoding='utf-8-sig')
text = text.replace('# TripoMaxAI 0.1.0 开发版', '# TripoMaxAI 0.1.1 开发版')
start = text.index('## 当前可操作范围')
end = text.index('## 数据与素材')
text = text[:start] + '''## AI 创建

- **原版 Studio 流程**：点击“连接 Bridge 并打开 Tripo Studio”，在 Studio 使用文生模型、图生模型、多视图及其全部已有参数；通过 Studio 的发送到 3ds Max 功能直传。使用原版 WebSocket、分块传输、解包、主线程导入和 PBR 处理代码。已有原版安装优先复用，不启动第二个同端口服务。
- **Max 内直接生成**：填写 Tripo API Key（仅本次内存），选择文生模型、图生模型、多视图生成模型或单图生成四视图。文生填写描述，图生选择图片，多视图至少正面加一个其它视角。视角固定为正面、左面、背面、右面。
- 点击“生成模型 / 生成四视图”后上传、提交和显示进度。任务 ID 持久保存；下次可选原任务查询，不重新提交生成。
- 成功后点击“下载生成结果”。四视图填回对应图槽；模型归档为候选，再点击“将选定模型加入 Max 场景”。
- 若服务只返回 GLB，先点击“转换 FBX（单独计费）”，查询转换任务后下载。格式转换不静默发起。
- 原版 Bridge 来件沿用原版直接导入行为；API 路线在下载后由用户明确加入场景，两者均在界面说明。

## 其余三项与验证状态

智展、智绘、智动仍只有此前的输入准备和部分独立资产导入基础，**尚未完成完整云链路与回写**。不能把四入口显示等同于四项能力全部完成。

0.1.1 只做源码修正、语法与移植文件一致性核对；没有自动执行云任务、没有执行 Max 功能测试。新功能由用户手动验证。当前打开的 0.1.0 面板需要再次运行本项目根目录 `install.ms` 才能更新。

''' + text[end:]
running.write_text(text, encoding='utf-8')
