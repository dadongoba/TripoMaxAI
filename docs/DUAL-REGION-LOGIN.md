# 国内 / 国际双区登录方案（0.6.2 实验分支）

> 状态：**代码已同步到 3ds Max 2024 现场；15:07 修复用户真机报出的启动崩溃
> （`QtWidgets.QIntValidator`）；宿主侧预检 9 通过 / 0 失败 / 3 跳过；
> 3ds Max 进程内的 GUI 验收由用户本人独立执行并判定，助手不参与、不回读证据、不代写结论。**
> 详见文末「现场同步与验收」与「启动崩溃修复」。
> 分支 `feature/plugin-login`，`main` 基线不含本实验代码，主线 zip / manifest 未改动。
> 证据：[国内三阶段探针](../verification/login-page-probe-0.6.2.json)、
> [国际四阶段探针](../verification/login-page-probe-intl-0.6.2.json)、
> [国际站可达性与静态前端证据](../verification/studio-intl-readonly-0.6.2.json)、
> [双区自检查](../verification/dual-region-login-static-0.6.2.json)、
> [现场同步证据](../verification/max-site-sync-0.6.2.json)、
> [宿主侧预检](../verification/max-site-precheck-0.6.2.json)。

## 一句话结论

两个区域的官网登录 UI **不一样**，所以不是「一套脚本改个 host」：
国内是手机号 + 短信验证码、没有密码；国际是邮箱验证码 + 邮箱密码、有 6 种第三方登录。
插件按区各自实现可自动化的部分，其余一律降级为**同一个官网窗口由本人完成**。

## 能力矩阵

| 能力 | 国内站 `studio.tripo3d.com` | 国际站 `studio.tripo3d.ai` |
|---|---|---|
| 身份字段 | 手机号（11 位，`maxlength=11`，`inputmode=numeric`） | 邮箱（`type=email`，`inputmode=email`，`placeholder=输入电子邮箱`） |
| 短信 / 邮箱验证码 | **已实测，插件原生两步** | 第一步已实测；**验证码框要点「发送验证码」后才出现，只读探针不触发**，改为多锚点定位 + 结构自检，定位不到立刻降级 |
| 密码登录 | **官网没有入口**，插件不造 | **已实测**（`type=password`、`placeholder=输入密码`、「继续」提交），插件原生一次提交 |
| 第三方登录 | 微信 → 人工窗口 | Google / X / Discord / Apple / Microsoft / Facebook → 人工窗口（RFC 8252 + 弹窗 / 第三方 Cookie） |
| 验证码有效期 | 约 5 分钟，重发 60 秒 | 10 分钟，重发 60 秒，失败锁 15 分钟 |
| 登录 UI | 同页 modal，唯一 host 页面 | 同页 modal（两个 `role="dialog"` 并存），唯一 host 页面 |
| DCC Bridge | 开放，登录成功后由既有看门狗自动连 | UI 上有按钮，但官方集成仅国内开放，**代码保持 cn-only gate** |
| 访问前提 | 直连可达 | 本机直连 `*.tripo3d.ai` 全部超时，需本地代理内核；headless 探针还需真实 UA 才能过 Cloudflare 挑战 |

> 「唯一 host 页面」是硬门槛：现有 `_evaluate()` / `callFunctionOn` 都要求调试会话里恰好一个对应区域的官网页面。两区实测都满足，**不需要放宽**。

## 两套方案

### 方案 A · 国内（保持已验收链路，最小改动）

1. `account_page.py` 保持原有手机号 + 6 位短信码表单，`login_scripts.py` 的固定脚本与三阶段探针证据不动。
2. 微信登录不做原生表单：点「在窗口中手动登录」→ `session.reveal` 显示**同一个**后台窗口，本人点微信完成。
3. 密码登录明确禁用并在界面上写明「官网国内站当前未开放密码登录入口」——三阶段探针点开「其他登录方式」后 DOM 无变化，这是官网事实而非插件能力缺失。
4. 登录成功由 `assets.list` 确认 → 既有 `login_ready()` 武装自动连 Bridge 看门狗（2/5/10/20/30 秒退避、断联立即重连）。

### 方案 B · 国际（本轮新增）

新增独立模块，**不改动国内链路**：`login_regions.py`（能力矩阵单一事实来源）、
`login_scripts_intl.py`（固定脚本）、`login_relay_intl.py`（纯逻辑状态机）、
`ui/account_page_intl.py`（邮箱验证码 / 邮箱密码两种模式）。

1. **邮箱 + 密码**：DOM 完全实测。插件填邮箱与密码 → 官网页面自己点「继续」。密码只在内存，
   `Password` 回显模式，离开输入框立即清空，失败（`auth_failed`）不重试、直接降级。
2. **邮箱 + 验证码**：第一步（填邮箱 + 点「发送验证码」）DOM 已实测；第二步的验证码输入框
   因为「不真发验证码」而无法采样，所以 `pickCode()` 用多锚点评分 + 唯一性 + 同 dialog 校验，
   **任一不满足即在写入任何字符之前返回 `dom_changed`**，转人工窗口。这是把「智能」和「fail-closed」
   串成一条流水线，而不是二选一。
3. **第三方登录**：只做「在窗口中手动登录 / 第三方登录」按钮，走 `session.reveal`。不注入 OAuth 流程。
4. **登录成功后**：`assets.list` 确认登录态，读取只读资产；**不会**触发 Bridge（worker / UI 双重 cn gate）。

### 运行前提（仅探针，不是插件用户操作）

`scripts/probe_login_page_intl.py` 用独立 CDP 端口 9334 + 独立 profile + 短命**无认证**本地代理内核，
并给 Edge 真实 UA；订阅地址与代理凭据只在内存、绝不写进证据。插件运行时用的是用户自己的
**有头** 9223 会话，不受 headless Cloudflare 挑战影响。探针不碰现有 9223 会话。

## 凭据与边界（两区共同）

- 值走 CDP `Runtime.callFunctionOn` 的 `arguments`（密码为 `[email, password]` 两个有序参数），
  **永不拼进 JS 表达式**；脚本是模块常量，不接受任意 JS / URL。
- Vue 受控输入用原生 setter + `input`/`change` 事件，并在点击前回读校验。
- 插件不读 Cookie / Token / storageState，不直连登录 HTTP 接口；发码、验码、签名、CSRF 全由官网页面自己的请求客户端完成。
- 密码 / 验证码只在 Qt 控件内存，提交后立即清除；不写 `QSettings`、不落盘、不进日志 / 证据 / 发布包。
- 任何结构歧义、未知结果、官网拒绝 → 唯一自动动作是 `reveal`；`NO_AUTO_RETRY=True`。
- 「我已在网页里登录好了」是一等按钮，官网改版时用户不会被卡死在倒计时里。

## 明确不做，以及原因

| 不做 | 原因 |
|---|---|
| 国内密码登录 | 官网无入口（三阶段探针实锤），造出来就是伪造能力 |
| 国际 OAuth 原生表单 | RFC 8252 禁止嵌入式 WebView 做 OAuth；官网要求弹窗 + 第三方 Cookie |
| 自动读取验证码 / 邮箱 | 需要读用户邮箱或注入额外通道，越界且无必要 |
| 放开国际站 Bridge | 官方 integrations 仅国内开放；页面有按钮不等于协议已验收 |
| 失败自动重发码 / 重提交 | 官网连续失败锁 15 分钟，硬重试等于给自己招封号 |
| 把 headless 探针结果当成真机验收 | 隐藏有头窗口的 DOM、Vue setter 实际接受值、账号风控都还没测 |

## 未验收清单（真机门槛）

1. Vue 受控输入是否真的接受原生 setter 写入（探针只读，没有写过任何值）。
2. 国际站验证码输入框的真实 DOM（需一次**真实发码**，本探针故意不触发）。
3. 密码提交结果、限流文案、账号锁定与错误提示。
4. headless 探针与隐藏有头 9223 会话的 DOM 一致性。
5. 官网条款 / 反自动化策略对两区的适用边界。
6. 真实 3ds Max 进程内的 Qt 事件循环、账号页按区切换、切区时旧表单状态清理。
7. 国际站代理内核对 3ds Max 进程内其他插件的影响（既有静态证据已列为未验证项）。

## 离线证据

[双区自检查](../verification/dual-region-login-static-0.6.2.json)：静态断言 + 状态机场景，
覆盖能力矩阵、region 门、两种身份字段校验、多参数传值、失败降级、零凭据落盘与交付清单。
既有六套自检与单元测试在本次改动后仍全绿（见 [RUNNING.md](../RUNNING.md)）。

实现代码现已**同步到 Max 2024 用户脚本目录**（逐文件哈希校验），但「真机进程内行为」
仍以下面的一键脚本为唯一判定依据；实验包独立产出，不覆盖主线 `0.6.2` zip / manifest。

## 现场同步与验收（2026-11-14）

### 已完成（工具实证，非推断）

| 项 | 结果 |
|---|---|
| 现场备份 | `TripoMaxAI_backups/20261114-143047-750688/`，含整包 `tripo_max_ai`、startup 桥、usermacros、14 个配置 JSON；848 MB 数据目录与 389 MB 旧备份目录未复制（本次不触碰） |
| 实验包校验 | 当时 `manifest-plugin-login.json` 190/190 条目 sha256 全匹配，zip sha `b815e666a…`；启动崩溃修复后重建为 **194/194**（哈希见 `releases/manifest-plugin-login.json`） |
| 同步 | 新增 7 / 覆盖 4 / 未变 126 / 跳过 0；同步后 137 个包文件逐一回算哈希，0 不一致 |
| 现场记录 | marker 与 `installation.json` 追加 `experimentSync`，未删原有字段；`startup` / `.mcr` / 菜单文件未被改动 |
| 宿主侧预检 | 真实 CPython 3.12 加载现场包：12 项 9 pass / 0 fail / 3 skip（skip = 无 pymxs、无 QApplication、无 menuMan）。⚠️ 正是 `qt_account_pages` 的 skip 放过了下节的启动崩溃，已由新的 Qt 自检补上 |
| 边界 | 未登录、未发码、未碰 9223、未启动 60630 / 代理；60630 事后复查为空闲，9223 仍是用户自己的 Edge |

### 启动崩溃修复（2026-11-14 15:07，用户真机报错）

用户自行打开插件时 Max 弹窗：
`AttributeError: module 'PySide2.QtWidgets' has no attribute 'QIntValidator'`。
根因：`QIntValidator` 属于 `QtGui`，两个账号页共 **3 处**写成了 `QtWidgets.QIntValidator`；
且国内页手机号那处 `QIntValidator(0, 19999999999)` 的上限超过 32 位 int
（2147483647），即便归属改对也表达不了 11 位手机号。

| 项 | 结果 |
|---|---|
| 修复 | 3 处统一改 `QtGui.QRegularExpressionValidator` + `QtCore.QRegularExpression`（`^[0-9]{0,11}$` / `^[0-9]{0,6}$`）；PySide2/Qt5 与 PySide6/Qt6 均可用，跨绑定静态扫描 0 处可疑归属 |
| 漏检原因 | 旧的 `qt_account_pages` 因宿主无 QApplication 被判 skip，从未真正构造 widget；纯文本断言看不见模块属性归属错误。是判据漏洞，不是误报 |
| 新增自检 | `scripts/verify_qt_api_usage.py`：AST 扫描全包 Qt 属性归属 + offscreen QApplication 真实构造两页 + 校验器实测（11 位手机号、6 位码、拒绝字母、密码掩码、按区切换） |
| 双绑定证据 | PySide6 与**真机同款 PySide2 / Qt 5.15.1** 各 **12/12 通过**；`verification/qt-api-usage-static-0.6.2.json`（主，PySide2）、`...-pyside2-...json`、`...-pyside6-...json` |
| 回归断言 | 双区自检新增 8 条归属断言（115 项 / 0 错 + 46 场景）；项目静态 499/0、78 单测、compileall 全绿 |
| 交付包 | 实验包重建 194 条目（哈希以 `manifest-plugin-login.json` 为准，因含文档会随提交变化）；主线包 `58be9c6a…` **未变**。打包白名单显式排除未跟踪的 `ui/web/`（并行工作线前端），避免污染实验包与现场 |
| 现场热修 | `tools/hotfix_qt_validators.py`：重解压安装目录（否则重跑 `install.ms` 会把旧代码装回去）+ 备份 2 个 `.py` + 覆盖并逐字节校验；证据 `verification/hotfix-qt-validators-0.6.2.json` |
| 现场实证 | 现场文件与仓库哈希一致；用 Max 自带 Python 3.10.8 / PySide2 **从现场目录直接 import 并构造 `AccountPage` 成功**（正是原本崩溃的那一句） |

⚠️ **运行中的 Max 已把旧模块缓存在内存里，磁盘改动不会立即生效**：需用户本人重启
Max（或重跑 `install.ms` / `hotfix.ms`）。助手未启动、未操作、未重启 Max，
真机验收仍由用户本人独立执行与判定。

### 为什么没有 Max 进程内验收

`3dsmaxbatch.exe` 启动后等待 1 分 54 秒，返回 `License Error: user canceled authorization` /
`ADLSDK_STATUS_LICENSE_NOT_CHECKED_OUT` / `License Startup Error` —— 本会话无法取得
3ds Max 许可，**不是代码问题**。真机判定必须由用户自己已登录的 GUI Max 会话完成。
用户已明确表示真机验收自行完成、无需助手介入：本仓库因此不设置「等待助手回读证据 / 补写文档状态」的后续步骤；`verification/real-max-acceptance-0.6.2.json` 是否生成、结论如何，均由用户本人掌握。

首轮宿主预检曾误把 `launcher.py` 当普通模块 import（它在模块层执行 `main()`），短暂启动了
60630 服务；进程退出后端口已释放，现场配置无变化。验收脚本已改为只读文本、不 import。

### 附：参考操作顺序（用户自行执行，助手不介入）

1. 打开 3ds Max 2024（自己的许可会话）。
2. `Scripting > Run Script` →
   `E:\AIPJ\Tripo3dsMaxAI\TripoMaxAI\releases\TripoMaxAI-0.6.2-experiment-install\TripoMaxAI\install.ms`
   （会再次备份、刷新宏 / 菜单 / 启动桥并注册插件；与本次文件层同步幂等）。
3. `Scripting > Run Script` →
   `E:\AIPJ\Tripo3dsMaxAI\TripoMaxAI\tools\acceptance_real_max.ms`
   → 生成 `verification/real-max-acceptance-0.6.2.json`（12 项检查，不登录 / 不发码 / 不连 CDP）。

之后仍需本人完成的人工门槛：Vue 受控输入是否吃原生 setter、国际站真发码后的验证码框 DOM、
密码提交结果与风控、账号页按区切换在真实 Qt 事件循环中的表现、官网条款与反自动化边界。
