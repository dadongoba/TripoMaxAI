# 全局账号设置 · 0.2.1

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
