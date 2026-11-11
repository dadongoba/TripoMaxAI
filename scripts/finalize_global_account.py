from pathlib import Path
import json
root = Path(r'E:\AIPJ\TripoMaxAI')
path = root / 'src/tripo_max_ai/ui/processing.py'
text = path.read_text(encoding='utf-8-sig')
text = text.replace('''    def submit(self, kind):
        key = self._api_key()
        if self.busy:''', '''    def submit(self, kind):
        if self.busy:''')
text = text.replace('''        else:
            if not self.active_op:
                self.prepare()
            operation_id = self.active_op
''', '''        else:
            key = self._api_key()
            if not self.active_op:
                self.prepare()
            operation_id = self.active_op
''')
path.write_text(text, encoding='utf-8')
for filename in ('src/tripo_max_ai/__init__.py', 'src/tripo_max_ai/ui/panel.py', 'install.py', 'scripts/build_bundle.py'):
    path = root / filename
    text = path.read_text(encoding='utf-8-sig').replace('0.2.0', '0.2.1')
    path.write_text(text, encoding='utf-8')
path = root / 'PROJECT.json'
data = json.loads(path.read_text(encoding='utf-8-sig'))
data.update(implementationVersion='0.2.1', sourceVersion='0.2.1', latestSourceLoadedInMax=False,
            sourceSyntaxChecked=False, accountSettings={'scope':'windows_user_global', 'regions':['cn','ov'],
            'persistence':'Windows-DPAPI-current-user', 'historicTasks':'region_bound', 'runtimeValidated':False})
path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding='utf-8')
path = root / 'RUNNING.md'
text = path.read_text(encoding='utf-8-sig').replace('0.2.0', '0.2.1')
a = text.index('## 账户与任务')
b = text.index('## AI 创建', a)
text = text[:a] + '''## 全局账号设置与任务

面板顶部点击“账号设置…”，选择 **国内 / 国际**，填写该区域的 API Key，点击“保存设置”。AI 创建、智展、智绘、智动统一使用此设置，各功能不再重复输入。

国内、国际的 Key 分别保存。配置保存在 `%LOCALAPPDATA%/TripoMaxAI/account.json`，Key 使用 Windows DPAPI 按当前 Windows 用户加密；重启 Max 或重新安装插件后可继续使用。账号配置不放进项目或开发版安装包，不保存明文 Key，不自动读取 Studio 登录凭据。

切换区域只影响新建任务。历史任务的查询、下载、转换和后续绑骨/动作步骤均沿用该任务的提交区域及其对应 Key；任务列表标注区域。0.2.0 及以前没有区域字段的任务按当时固定的国际站处理。国内、国际需配置对应账户的 Key，切换不会把同一个 Key 静默发到另一站点。

生成、Smart UV、材质、绑骨、动作与转换均在用户点击对应按钮后提交。查询、停止等待不会重复提交生成。任务 ID、来源快照和结果在本地保存；停止等待只停止轮询。提交结果未知时核对平台记录，用“接回提交结果未知的任务 ID”恢复查询。

''' + text[b:]
text = text.replace('填写 Tripo API Key（仅本次内存），', '先完成全局账号设置，')
path.write_text(text, encoding='utf-8')
path = root / 'README.md'
text = path.read_text(encoding='utf-8-sig').replace('当前源码 **0.2.0 开发版**', '当前源码 **0.2.1 开发版**')
text = text.replace('主入口为 **AI 创建、智展、智绘、智动**。', '主入口为 **AI 创建、智展、智绘、智动**。顶部统一账号设置，支持国内/国际，Key 使用 Windows 加密保存，四个入口共用，历史任务保留原区域。')
path.write_text(text, encoding='utf-8')
path = root / 'docs/ACCOUNT-SETTINGS.md'
path.write_text('''# 全局账号设置 · 0.2.1

面板只有一个账号设置入口：选择国内/国际、填写 API Key、保存。四项 AI 功能共用。

## 区域

| 区域 | v2（当前创建链路） | v3（UV / 贴图 / 动画） |
|---|---|---|
| 国内 | https://api.tripo3d.com/v2/openapi | https://openapi.tripo3d.com/v3 |
| 国际 | https://api.tripo3d.ai/v2/openapi | https://openapi.tripo3d.ai/v3 |

每个区域分别保存对应账户 Key。只向所选区域发送认证信息，不探测另一区域，也不遇错自动切区。

## 保存与任务

配置在当前 Windows 用户的 LOCALAPPDATA/TripoMaxAI/account.json。非敏感区域偏好为 JSON；Key 仅保存 Windows DPAPI 加密内容。没有明文降级保存。重启或重装继续使用，清除按钮只清除当前选择区域的 Key。安装包不包含用户配置。

新任务记录区域；历史查询、下载、转换及绑骨/动作依赖继续使用原任务区域，切换全局设置不改变旧任务。原有未记录区域的任务按国际站处理。执行中的请求持有不可变凭据快照，不因界面切换而改变请求目标。

本次只核对源码语法及打包，没有读取实际 Key，没有执行保存/解密验证，没有操作 Max 或调用真实接口。Windows 保存、重启恢复、两区请求均待用户手动验证。

## 官方地址依据

- 国内：https://developers.tripo3d.com/en/docs/introduction
- 国内 v2→v3：https://developers.tripo3d.com/en/docs/migration-v2-to-v3
- 国际：https://developers.tripo3d.ai/en/docs/introduction
- 国际身份认证：https://developers.tripo3d.ai/en/docs/authentication
''', encoding='utf-8')
path = root / 'scripts/build_bundle.py'
text = path.read_text(encoding='utf-8-sig').replace('root / "docs" / "PROCESSING-WORKFLOWS.md"]', 'root / "docs" / "PROCESSING-WORKFLOWS.md", root / "docs" / "ACCOUNT-SETTINGS.md"]')
path.write_text(text, encoding='utf-8')
