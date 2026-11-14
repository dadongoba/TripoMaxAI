# 插件内登录系统 · 设计评估（未实施）

> 日期：2026-11-14（北京时间）
> 触发：用户提出「插件能不能封装一个登录系统……登录窗口也接入插件，从插件端登录」，并追加裁定「插件可以碰密码；且应该有多种登录方式；密码登录用插件；验证码登录呢？」
> 本轮交付：**仅此一份设计文档**。用户选择「3 = 只出设计文档，不改代码」，因此没有新增或修改任何产品代码、配置、自检脚本、打包清单，也没有重建发布包。下文所有代码形态均为**设计草案**，未落地、未编译、未验收。
> 现状引用均来自 2026-11-14 03:48 前的只读核查，路径相对项目根 `E:\AIPJ\Tripo3dsMaxAI\TripoMaxAI`。

---

## 0. 先回答「验证码登录呢？」

**能做，而且它比密码登录更适合插件**——反直觉但成立：验证码是**一次性、分钟级有效、用完即弃**的，插件不需要设计「记住密码 / 加密存储 / 什么时候清」这一整套长期凭据生命周期；密码登录既然用户放开了边界，反而要额外承担这些。

它与密码登录的真实差别只有三点：

| 维度 | 邮箱/手机验证码 | 邮箱 + 密码 |
|---|---|---|
| 交互步数 | 两步：发码 → 填码 | 一步：填两个框 → 提交 |
| 插件能否全程代办 | **不能**：用户必须自己去邮箱/短信收码，这一步无法自动化，也不该自动化 | 能，一次提交 |
| 凭据留存 | 零。码提交完即可丢弃，验证码天然不落盘 | 需明确「只在内存 / 是否记住 / 怎么加密」 |
| 失败代价 | 官网限流：重发需等 60 秒、码 10 分钟过期、连续失败锁 15 分钟 | 同样受锁 15 分钟约束 |

所以结论是：**验证码登录走「插件内原生表单 → 官方登录页自己的按钮提交」这条路是可行的**，前提是插件只负责把值填进页面输入框并点官网按钮，发码、验码、签名、CSRF、设备指纹全部留给官网页面自己的 `$request`。插件绝不自己 POST 登录接口。

但有一个**当前无法跳过的前置**：国内站登录页到底提供哪种验证码，官方口径自相矛盾（见 §2.1）。这不是猜得出的事，必须探针。

---

## 1. 结论摘要

1. **用户描述的链路，前两步已经做完了。** 打开插件 → 60630 服务自启（`bootstrap.register()`）→ 后台 Edge 会话（`session.attach` / `open_studio_session`）→ 登录态确认后自动点官网 DCC Bridge 开关并断联退避重连（`AutoConnectPolicy`）——这些都是上一轮已落地的代码。缺的只有「插件内的账号/登录 UI」和「把登录动作接进已有通道」。
2. **推荐路线 = 状态映射（已有） + 原生表单 relay（待做） + 固定脚本白名单（不撕大口子）。** 插件可以碰密码，但不需要、也不应该因此放开「任意 JS 注入」「读 Cookie/Token」「Python 直连 `/v2/studio/*`」这三条边界。
3. **多种登录方式不是并列实现的**：验证码 + 密码走原生表单；6 种第三方 OAuth 只能做「按钮 → 升窗真人点」（RFC 8252 + 官网要求弹窗/第三方 Cookie + `_evaluate` 唯一 host 约束）；Tripo API Key 是独立计费通道，不能替代网页会话。
4. **P0 是只读 DOM 探针，不是写脚本。** 上次 `startup/*.py` 不被 Max 执行那个坑，就是「看着合理但没验真机」的代价。登录页是同域 modal、独立路由、还是跨站弹窗，决定整个脚本能不能写。
5. **人工兜底必须是一等公民**：任何一步失败 → `session.reveal` 升窗 + 「我已在网页里登录好了」跳过按钮。官网改版时用户不能被卡死在倒计时里。

---

## 2. 硬约束与查证依据

### 2.1 官网登录方式（关键：cn / ov 口径不一致）

| 事实 | 出处 | 对本设计的影响 |
|---|---|---|
| 邮箱验证码（注册/登录）、邮箱+密码、6 种第三方 OAuth：Google / X / Discord / Apple / Microsoft / Facebook | [Tripo Help Center · 登录与验证问题](https://www.tripo3d.ai/help/account-settings/how-to-fix-login-and-verification-issues)；[中文页 · 验证码登录](https://www.tripo3d.ai/zh/help/account-settings/can-i-log-into-tripo-with-a-verification-code) | 插件至少要做「验证码」「密码」两套表单；OAuth 只能升窗 |
| 验证码 6 位、有效期 10 分钟、未收到需等 60 秒再重发、连续失败锁 15 分钟且**锁定期不要持续重试** | 同上（Help Center） | UI 必须有 60s 重发倒计时 / 10min 过期提示；**失败一律不自动重试** |
| 密码规则：≥8 字符，至少含一个字母和一个数字 | 同上 | 前端校验只做「格式门槛」，不替代官网校验 |
| 第三方登录需允许**弹窗 + 第三方 Cookie**；Google 与邮箱验证码注册的账号不自动合并 | 同上 | OAuth 不能塞进隐藏窗口代点，必须真人升窗 |
| **国内站帮助页写的是「手机号登录 → 验证码登录，6 位短信，有效期通常 5 分钟」** | [studio.tripo3d.com/help.html](https://studio.tripo3d.com/help.html) | ⚠️ **与上面「邮箱验证码 / 10 分钟」冲突**。Bridge 只在国内站开放（`session.bridge_connect` 明确 `region != 'cn'` 拒绝），所以**必须以 cn 站登录页实测为准**，不能照搬国际站文档 |
| DCC Bridge 属付费套餐权益 | 国内站 help.html 套餐说明 | 登录成功 ≠ 一定能连 Bridge，UI 要能区分「已登录」与「已连接」 |

> 这一条是本设计里最容易被忽略、也最容易让实现白做一轮的事实：**身份字段可能是手机号而不是邮箱，有效期可能是 5 分钟而不是 10 分钟。**

### 2.2 运行时与技术边界

| 约束 | 依据 | 设计后果 |
|---|---|---|
| `_evaluate()` 要求**唯一** `studio.tripo3d.com`（或 `.ai`）调试页面，`len(pages)!=1` 直接报错；WS 仅限本机指定 CDP 端口 | `src/tripo_max_ai/studio_browser_transport.py:209-237` | 登录页必须与工作台同 host 且唯一；跨域 OAuth 弹窗会被过滤掉，脚本根本到不了 |
| 所有页面脚本都是**固定模板 + 参数占位符替换**（`DISPATCH_JS` / `BRIDGE_CONNECT_JS` / `CURRENT_ASSET_JS`），没有调用方提供 JS 的入口 | 同文件 `:14-119, :158-207` | 登录沿用同一模式：新增 3 条固定脚本即可，**不需要**开放任意 JS |
| `dispatch()` 命令字段固定 `{id, action, region, payload}`；`session.*` 动作逐个显式分支；最终落 `transport.call()` | `src/tripo_max_ai/studio_worker.py:79-153` | 新增 `session.login_*` 动作走同一分发链，不改协议 |
| stdin 单行上限 32768 字节；stdout 由 `_emit()` 逐行 JSON 输出 | `studio_worker.py:156-158, :196-200` | 密码会经过 stdin 管道进入外部进程 → 新增泄漏面，见 §7.8 |
| `_request()` **单 pending 串行**（`if self._pending is not None: return`），默认超时 45s | `src/tripo_max_ai/ui/studio_session.py:446-469` | 验证码两步必须是**两次独立短请求**，等待用户查码是 UI 侧计时，不能挂住 worker |
| 后台窗口带反节流 flags；`reveal_session()` / `background_session()` 用 Win32 显隐，不新开标签 | `studio_session_bootstrap.py:58-63, :145-226` | 隐藏窗口里定时器仍可用，倒计时/轮询可行；升窗是既有能力 |
| 专用持久 profile `data_root/studio_browser_profile`，与日常 Edge 完全隔离；`loginPending` 状态字段已有 | `studio_session_bootstrap.py:69-74`；`studio_background.py:81-123, :209-223` | 第一次必须单独登录一次，这是刻意隔离；登录态只留在 profile 里 |
| `AutoConnectPolicy.login_ready()` 是**唯一**武装入口，`login_lost()` 解除，认证错误进 `AUTH_ERRORS` 停止循环 | `src/tripo_max_ai/bridge_autoconnect.py:9-23, :68-87, :109-129` | 登录成功判定必须与它对接，不能另起一套自动连逻辑 |
| Max 2024 自带 `PySide2/QtWebEngineWidgets.pyd`，但 Qt 为 **5.15.1** | 本机 `D:\Max\3ds Max 2024` 只读探测 | 能开窗口 ≠ 能登录现代 SPA；且是独立 profile，登录态与 9223 那个 Edge 不共享 |
| RFC 8252：原生应用 OAuth 禁用 embedded WebView，须走系统浏览器 + PKCE | IETF RFC 8252 / Google OAuth 政策（本轮检索） | 第三方登录不做原生表单 |
| Windows 凭据处理：优先 `CredWrite`/`CredRead`，其次 DPAPI `CryptProtectData`；用完 `SecureZeroMemory`；**避免「记住我」**；绝不写日志/崩溃转储 | [Microsoft Learn · Handling Passwords](https://learn.microsoft.com/en-us/windows/win32/SecBP/handling-passwords) | 「记住密码」默认关；若做，只走系统凭据库，不落明文 |
| `Runtime.callFunctionOn` 支持 `arguments: CallArgument[]`、`executionContextId` 或 `objectId`、`userGesture`、`awaitPromise`、`returnByValue` | [CDP Runtime 官方](https://chromedevtools.github.io/devtools-protocol/1-3/Runtime/) | 密码/验证码走参数传递，不拼进表达式字符串 |

### 2.3 项目自有边界：本轮只放宽一条

既有文档明确排除过的事：

- `docs/STUDIO-BACKGROUND-SESSION.md:34` —— 「登录态、CSRF、请求客户端都在页面 JS 上下文里，插件**刻意不读 Cookie / Token**」
- 同文档 `:40` —— 「Python 直连 `/v2/studio/*` 以消灭浏览器」**排除**
- 同文档 `:153` —— 「`_evaluate()` 唯一 page target 约束、固定 JS / 固定 action 白名单、不读凭证、**不暴露任意 JS 入口**，全部保持不变」
- 同文档 `:261` —— 「不读取 / 复制 Cookie、Token、`storage_state` 来『恢复登录』」
- `studio_browser_transport.py:1-5` —— 「Does not access auth storage, read a token, inject headers, copy cookies, or **accept caller-provided JS/URLs**」

**用户本轮裁定「插件可以碰密码」只放宽了「不接触用户输入的凭据」这一条。** 其余四条全部保留：不读 Cookie/Token、不复制 storage_state、不接受任意 JS、不 Python 直连登录接口。这一区分必须在实现时写进自检断言，否则「碰密码」很容易被顺手实现成「顺手读一下 Cookie」。

---

## 3. 方案对比与推荐

| 路线 | 做法 | 能否满足「插件端登录」 | 判定 |
|---|---|---|---|
| **A · 状态映射** | 插件只显示登录态，「登录」按钮调 `session.reveal` 升同一个后台窗口 | 部分：仍会露一下浏览器 | 上一轮已具备底座，**作为兜底保留** |
| **B · 内嵌 WebView** | Max 自带 QtWebEngine 加载官网登录页 | 名义上能 | **不推荐**：Qt 5.15.1 内核远低于官网要求、独立 profile 不共享登录态、OAuth 被 RFC 8252 挡、还得回头同步 Cookie，等于绕一圈违反边界 |
| **C · 原生表单 relay** | 插件输邮箱/手机号 + 码或密码 → CDP 在官方登录页代填并点官网按钮 → `assets.list` 判成功 | **能，且不露窗口** | **推荐主体**，但必须先做 P0 探针 |
| **D · 官方登录 API / OAuth client_id** | 插件直接调认证接口 | 最理想 | **不存在**：Tripo 未向第三方插件开放登录 API 或 client_id；PKCE / Device Code 也需注册客户端 |
| 补充 · Tripo API Key | 原生填 token | 能填，但 | 独立按量计费、与 Studio 积分不通用，**不能**替代 DCC Bridge 网页会话，只能当并行通道 |

**推荐组合 = A（兜底） + C（主路径）**，B / D 排除。核心原则是：**插件搬运的是「用户输入的值」，不是「会话状态」也不是「认证协议」**；协议仍由官网页面自己执行。

---

## 4. 推荐架构与数据流

```
┌─ Max 进程 · PySide2 ───────────────────────────────────┐
│  ui/panel.py  QTabBar(Studio 模式 / API 模式 / 导入服务) │
│    └─ StudioSessionWidget（新增「账号」子区，不新增 dock）│
│         ├─ 登录方式切换：验证码 / 密码 / 第三方 / API Key│
│         ├─ LoginStateMachine（纯逻辑，可离线单测）        │
│         └─ _request(action, payload)  ← 单 pending 串行  │
└───────────────────┬────────────────────────────────────┘
                    │ stdin 单行 JSON（值只在此出现一次）
┌───────────────────▼────────────────────────────────────┐
│  studio_worker.py  dispatch() 新增 session.login_* 分支  │
│    └─ StudioBrowserTransport 新增固定脚本方法            │
└───────────────────┬────────────────────────────────────┘
                    │ CDP ws://127.0.0.1:9223（唯一 host 页）
┌───────────────────▼────────────────────────────────────┐
│  隔离 Edge（隐藏窗口，专用 profile）                     │
│    └─ 官方登录页自己：发码 / 验码 / 签名 / CSRF / 写 Cookie│
│       插件只读 DOM 结构与结果，绝不读 Cookie/Token       │
└───────────────────┬────────────────────────────────────┘
                    │ 成功后 assets.list 判登录态
┌───────────────────▼────────────────────────────────────┐
│  _on_login_ready() → AutoConnectPolicy.login_ready()    │
│    → session.bridge_connect → 60630 WS → 单一主面板      │
└────────────────────────────────────────────────────────┘
```

**分层约束**（与上一轮单一面板改动一致）：新增 UI 落在既有 `StudioSessionWidget` 内或作为其子组件，**不新增第二个 dock、不新增独立登录窗口**；纯逻辑状态机放在 `src/tripo_max_ai/` 根层（与 `bridge_autoconnect.py` 同级，不依赖 Qt / Max / CDP），便于离线单测。

---

## 5. 多种登录方式的 UI 与能力矩阵

| 方式 | 插件内 UI | 窗口行为 | 状态持久化 | 限制 |
|---|---|---|---|---|
| **验证码**（邮箱或手机号，探针后定） | 身份输入框 + 「发送验证码」+ 6 位码框 + 60s 重发倒计时 + 10min/5min 过期提示 | 全程隐藏 | 无 | 用户须自行收码；重发 60s、连续失败锁 15min；**不自动重试** |
| **邮箱 + 密码** | 邮箱 + 密码框（`QLineEdit.Password`）+ 提交 | 全程隐藏 | 仅内存；「记住我」默认关，可选 DPAPI/Credential Manager | 密码规则 ≥8 含字母数字；失败不重试；错误文案不得包含密码 |
| **第三方 OAuth（6 种）** | 只放方法按钮 + 说明「将显示一次浏览器窗口」 | `session.reveal` 升窗一次，真人点；成功后 `session.background` 收回 | 登录态在 profile | 需弹窗 + 第三方 Cookie；`_evaluate` 只认唯一 host 页面，跨域弹窗不可代填；账号不自动合并 |
| **Tripo API Key** | 可选折叠区，沿用现有账号设置 | 不需要 | 按现有 `ACCOUNT-SETTINGS.md` | 独立计费，与订阅积分不通用，不能替代 Bridge 会话 |
| **人工兜底（所有方式共有）** | 「我已在网页里登录好了」+ 「显示登录窗口」 | 升窗 | — | 官网改版、风控、限流、脚本失效时唯一出路 |

统一状态标签（`_auto.describe()` 同级）：`未登录` / `等待验证码` / `正在提交` / `已登录·正在连接 3ds Max` / `已登录·未连接（套餐或开关）` / `登录失效·请重新登录` / `官网页面已改版·请使用网页登录`。

---

## 6. P0 前置：登录页只读 DOM 探针

**为什么必须先做**：`BRIDGE_CONNECT_JS` 能定位「发送至3D软件」，是因为工作台页已实测；登录页的结构、文案、host、是否 modal / iframe / shadow DOM 全是未知。若登录其实是工作台页上的一个 modal，脚本定位策略与独立 `/login` 路由完全不同。

探针规格（只读，不改产品代码，不触碰现有 9223 会话）：

| 项 | 要求 |
|---|---|
| 隔离 | 独立 `--user-data-dir` + **独立 CDP 端口**（如 9333），不读写 `data_root/studio_browser_profile`，不影响正在运行的 Edge / Max |
| 动作 | 打开 `https://studio.tripo3d.com/workspace/generate`（`STUDIO_LANDING`）观察未登录时的重定向 / modal；只 dump 结构，**不输入任何值、不点发码、不提交** |
| 采集 | ① 登录页 `location.href` / hostname / 是否同域 ② 登录容器是路由页、modal、iframe 还是 shadow DOM ③ 身份字段类型（`type`/`name`/`placeholder`/文案）与「是邮箱还是手机号」 ④ 「发送验证码」「登录」「密码登录」等按钮的文案 / `role` / `aria-*` / 是否 reka-ui ④ 官网 Nuxt 版本与受控输入框架 ⑤ 是否出现跨站 OAuth 弹窗 ⑥ 验证码有效期与重发倒计时的页面文案 |
| 判定门槛 | 至少满足：登录页与 `STUDIO_HOSTS['cn']` 同 host、`studio_pages()` 能筛出唯一页面、身份/码/按钮都能用稳定选择器定位、且输入框能用原生 setter + `input` 事件驱动（见 §7.3） |
| 任一不满足 | **停止 C 路线**，退回 A（升窗人工登录），并把结论写进证据文件，不硬写脚本 |
| 证据 | `verification/login-page-probe-0.6.2.json`（结构快照 + 判定），供离线自检断言引用 |

---

## 7. 核心机制设计

### 7.1 动作白名单与参数校验

在 `studio_worker.dispatch()` 增加三个显式分支（与 `session.bridge_connect` 同层），在 `StudioBrowserTransport` 增加三个固定脚本常量，命名与现有风格一致：

| 动作 | 固定脚本 | 允许参数 | 允许返回值 |
|---|---|---|---|
| `session.login_send_code` | `LOGIN_SEND_CODE_JS` | `identity`：字符串，≤128，邮箱正则或手机号正则（探针后定），禁控制字符 | `code_sent` / `rate_limited` / `dom_changed` / `wrong_region` |
| `session.login_verify_code` | `LOGIN_VERIFY_CODE_JS` | `code`：`^\d{6}$` | `submitted` / `invalid_code` / `expired` / `locked` / `dom_changed` |
| `session.login_password` | `LOGIN_PASSWORD_JS` | `identity` + `password`：长度 8–128、字符白名单、不含换行/控制字符 | `submitted` / `auth_failed` / `locked` / `dom_changed` |

约束：

- **不新增通用 `evaluate` 动作**，不把脚本或 URL 作为 payload 传入；参数校验复用 `_payload()` 的「先白名单再校类型」风格。
- 所有脚本模板仍以 `__HOST__` / `__IDENTITY__` / `__CODE__` 之类占位符 + `json.dumps` 替换；`password` 例外，见 §7.2。
- 脚本只做三件事：**定位输入框 → 用原生 setter 赋值并派发事件 → 点官网自己的按钮**；不调用 `$request`、不构造 URL、不读 `document.cookie`、不触碰 `localStorage`。
- 建议给 `Runtime.callFunctionOn` 传 `userGesture: true`，避免隐藏窗口里某些按钮因缺少用户手势被拦。

### 7.2 凭据不进表达式：CDP 参数传递

现有 `_evaluate()` 用 `Runtime.evaluate` + 表达式字符串。若把密码拼进表达式，它会留在表达式文本、CDP 日志、异常栈和潜在崩溃转储里。设计上改为：

```
Runtime.evaluate({expression: "window", returnByValue: false})   → objectId
Runtime.callFunctionOn({
    objectId,
    functionDeclaration: "function(identity, password) { /* 固定模板，值来自形参 */ }",
    arguments: [{value: identity}, {value: password}],           // CallArgument.value
    userGesture: true, awaitPromise: true, returnByValue: true
})
```

值只出现在 CDP 帧的 `arguments` 里，不进脚本源码；`_evaluate()` 需要拆出一个支持 `callFunctionOn` 的内部方法，但仍保持「固定函数模板 + 白名单参数」的性质。验证码也可以走同一通道（更统一）。

### 7.3 Vue / Nuxt 受控输入：最易翻车的一点

官网是 Nuxt SPA，输入框由框架受控。直接 `el.value = x` **不会**更新 v-model，提交时页面仍拿到空值。固定脚本里必须用原型原生 setter 并派发事件：

```js
const setter = Object.getOwnPropertyDescriptor(
  window.HTMLInputElement.prototype, 'value').set;
setter.call(el, value);
el.dispatchEvent(new Event('input',  {bubbles: true}));
el.dispatchEvent(new Event('change', {bubbles: true}));
```

若探针发现是 reka-ui / 自定义组件，还可能需要 `compositionstart`/`compositionend` 或焦点事件。**这一条必须由 §6 探针实测确认，不能靠推断**，且应作为离线自检的显式断言。

### 7.4 登录状态机（纯逻辑，可离线单测）

```
idle ──选择方式──> email_or_phone
   ├─ 验证码: send_code ─> code_sent ─(60s 倒计时 / 10min 或 5min 过期)─> submitting
   │                          └─ 重发（用户主动点，且倒计时归零）
   └─ 密码:   submit ───────────────────────────────────────────> submitting
submitting ──probe assets.list──> logged_in ──> AutoConnectPolicy.login_ready()
      ├─ invalid_code / expired / auth_failed ─> 回到输入态，**不自动重试**
      ├─ rate_limited / locked ─> 冻结并提示等待（按官网 60s / 15min），**不自动重试**
      ├─ dom_changed ─> 降级到「显示登录窗口」+ 跳过按钮
      └─ auth 失效 / 区域变化 ─> login_lost()
```

要点：

- 状态机是**纯函数式时间表驱动**（monotonic 秒由调用方给），与 `AutoConnectPolicy` 同风格，便于固定数字离线测。
- 「等待用户查码」**不发请求、不占 worker pending**，只是 UI 计时；两次提交是两次 `_request()`，符合 `_request` 单 pending 串行约束（§2.2）。
- 失败不重试是硬规则：官网明确「锁定期请勿持续重试」，硬重试等于给自己招风控。
- `dom_changed` 是官网改版的信号，必须**立即停止脚本路径**并降级，不允许「换个选择器再试一次」。

### 7.5 登录成功判定：不读任何凭证

唯一判据沿用既有约定（`STUDIO-BACKGROUND-SESSION.md:232`）：**`assets.list` 成功**。可辅以页面路由/头像文案作展示信息，但**绝不读 Cookie / Token / `storage_state`**，也不把页面返回的敏感字段回传。

成功后依次：`background.update(..., loginPending=False)` → `session.background`（若曾升窗则收回）→ `_on_login_ready()` → `AutoConnectPolicy.login_ready()` → 走既有 `session.bridge_connect` 与退避重连。注意区分「已登录」与「已连接 60630」：套餐不含 Bridge 或官网开关被拒时，前者为真、后者为假，UI 不能混成一个绿灯。

### 7.6 与既有自动连的接线

不新增第二套看门狗。`AutoConnectPolicy` 的 `armed` 仍只能由 `login_ready()` 置真；新增登录只负责「把用户带到可判定登录态的位置」。`AUTH_ERRORS` 触发 `fatal` 后，账号页显示「登录失效·请重新登录」并重新展示登录表单，用户重新登录成功即自动重新武装，无需手动点「连接 / 刷新」。

### 7.7 凭据生命周期（用户已放开「可碰密码」）

| 阶段 | 规则 |
|---|---|
| 输入 | `QLineEdit.Password` 回显模式；不写 `QSettings` 明文、不写 `installation.json`、不写任何 status / 报告 / 证据 JSON |
| 传输 | 仅经 `studio_worker` stdin 单行 JSON 一次；子进程读后立即解析、用后即弃；**不回显 command、不打印 payload、不写入 crash dump / 日志文件** |
| 页面侧 | 由 CDP `arguments` 传入，赋值后 JS 局部立即出作用域；脚本不把值放进 `window`、不写 `console.log` |
| 内存 | 提交完成或取消时立即清空输入框与本地变量；参考 Microsoft「尽可能晚收集、尽可能早丢弃」 |
| 持久化 | 「记住我」**默认关**；若启用，只走 Windows Credential Manager（`CredWrite`/`CredRead`）或 DPAPI `CryptProtectData`，密文前缀版本化（如 `dpapi:v1:`），**绝不落明文**，且提供「清除已保存密码」入口 |
| 验证码 | 天然零存储：提交后即从状态机移除，不进历史、不进任务日志 |
| 发布包 | 任何测试账号/密码/验证码都不得进入 `releases/*.zip` 或 `verification/*.json`；自检需断言证据文件里无凭据字段 |

### 7.8 人工兜底

任一异常路径都同时提供两个按钮：**「显示登录窗口」**（`session.reveal`，复用既有 Win32 显隐，不新开浏览器实例）与 **「我已在网页里登录好了」**（直接触发 `assets.list` 复核 → 成功则走 §7.5）。官网改版、风控锁定、验证码收不到时，用户不会被倒计时困住。

---

## 8. 分期实施计划与验收门槛

| 期 | 内容 | 完成门槛 | 是否需真机 |
|---|---|---|---|
| **P0** | 登录页只读 DOM 探针（§6） | 证据文件 + 六项采集齐全 + 判定明确；不发码、不登录 | 需要（隔离端口/独立 profile，可不动 Max） |
| **P1** | 账号区 UI + 状态映射 + 人工兜底（路线 A 完整化） | 单一 dock 不变；升窗/收回/登录态标签可用；`login_ready` 对接不回归 | 需要 Max |
| **P2** | 验证码登录（P0 结果驱动） | 60s 重发 / 过期提示 / 失败不重试 / 成功后自动连 Bridge | 需要真账号收码 |
| **P3** | 密码登录 + 凭据生命周期 | `callFunctionOn` 参数传递、内存清零、默认不记住；可选 Credential Manager | 需要真账号 |
| **P4** | 第三方 OAuth 按钮 + API Key 折叠区 | 只升窗真人点，不代填；说明文案清晰 | 需要 |
| **P5** | 可选：插件启动自动起会话开关 | 默认关，明确告知会常驻后台 Edge 进程 | 需要 |

每期结束都要：新增离线自检脚本 + 证据 JSON、更新既有断言、跑全量五套自检与 unittest、重打包、校包、同步现场、复跑只读验收。**任何一期未过门槛，不进入下一期。**

---

## 9. 风险登记

| 风险 | 等级 | 缓解 |
|---|---|---|
| 官网改版导致固定脚本集体失效 | 高 | `dom_changed` 显式降级 + 人工兜底；脚本与选择器集中在单一模块，便于替换；绝不猜测式自动重试 |
| 触发官网风控 / 账号锁定 | 高 | 发码 60s、失败不重试、锁定期冻结 UI；不并发、不轮询式提交 |
| Tripo 服务条款对自动化访问的限制 | 中高 | 上线前需用户确认接受；插件只代填官方页面自己的表单，不逆向接口、不批量、不绕过验证码 |
| 密码经手插件的安全责任 | 高 | §7.7 全链路；默认不持久化；可选加密存储；发布包/证据零凭据 |
| cn / ov 登录方式口径不一致 | 中 | P0 探针以 cn 实测为准；身份字段做成自适应而非硬编码邮箱 |
| 隐藏窗口里受控输入不生效 | 中 | P0 必须验证原生 setter + 事件；`userGesture: true` |
| 跨域 OAuth 弹窗无法被 `_evaluate` 命中 | 中 | 明确只升窗真人点，不做代填 |
| Qt 5.15.1 WebEngine 跑不动现代 SPA | 中 | 内嵌路线已排除，无需承担 |
| 「碰密码」被顺手实现成「读 Cookie」 | 中 | 离线自检显式断言：不得出现 `document.cookie` / `localStorage` / `storage_state` 读取，不得有任意 JS 入口 |

---

## 10. 离线自检应覆盖的断言（实施时新增）

- 三个新动作在 `dispatch()` 显式白名单内，且 `_payload()` 拒绝未知字段、非法邮箱/手机号、非 6 位码、越界密码长度。
- 固定脚本不含 `$request`、`fetch(`、`document.cookie`、`localStorage`、`eval(`、`new Function`，不含调用方提供的 JS / URL。
- 密码与验证码只出现在 CDP `arguments`，不出现在 `Runtime.evaluate.expression` 拼装路径。
- 原生 setter + `input`/`change` 事件在脚本模板中存在（对应 P0 探针结论）。
- 状态机场景：发码成功、倒计时未归零不可重发、过期、错误码、锁定、`dom_changed` 降级、成功 → `login_ready()`、失效 → `login_lost()`；**任何失败路径都不产生自动重试**。
- 单 pending：状态机任一时刻最多一个 `_request()`，等待查码期间无 pending。
- 凭据不出现在 `installation.json` / status / 报告 / 证据 / 发布包；`QLineEdit.Password` 已设置。
- 单一 dock 不变：`ui/panel.py` 仍只有三个模式页，不新增 `addDockWidget`。
- `AutoConnectPolicy.login_ready()` 仍是 `armed=True` 的唯一赋值点。

---

## 11. 明确不做的事

- 不读 / 不复制 Cookie、Token、`storage_state`；不做 Python 直连登录接口；不开放任意 JS 注入。
- 不自动收验证码、不自动重试失败提交、不绕过官网限流。
- 不把第三方 OAuth 做成插件内表单；不新增第二个 dock 或独立登录窗口。
- 不在未取得 P0 DOM 证据前写死任何选择器。
- 不把本轮设计冒充已实现、已验收功能。

## 12. 若采纳，实施时需同步的既有文件

`src/tripo_max_ai/ui/studio_session.py`（账号区与状态机接线）、`src/tripo_max_ai/ui/panel.py`（页签不动，仅确认）、`src/tripo_max_ai/studio_worker.py`（动作分支）、`src/tripo_max_ai/studio_browser_transport.py`（固定脚本与 `callFunctionOn` 内部方法）、新增 `src/tripo_max_ai/login_policy.py` 与 `src/tripo_max_ai/login_scripts.py`、`src/tripo_max_ai/ui/account_page.py`、`scripts/verify_plugin_login.py`、`verification/*.json`、`scripts/build_bundle.py`（打包清单）、`PROJECT.json`、`RUNNING.md`、本文档与 `docs/BRIDGE-MERGE.md` 的交叉引用。

**本轮未修改上述任何文件。**

---

## 13. 相关文档

- [单一面板与自动连接设计](SINGLE-PANEL-AUTOCONNECT.md) —— 登录成功后接入的自动连看门狗
- [后台 Studio 会话](STUDIO-BACKGROUND-SESSION.md) —— 既有安全边界与 profile 隔离
- [单一插件融合](BRIDGE-MERGE.md) —— 菜单 / startup 桥 / 60630 服务
- [Studio 会话适配器](STUDIO-SESSION-ADAPTER.md)、[账号设置](ACCOUNT-SETTINGS.md)
- [设计决策](DECISIONS.md)

> 状态（基线 `main` / `d3483a5`）：设计评估完成，产品代码未动。**附录 A / 附录 B 全部属于实验分支 `feature/plugin-login`**，不属于基线交付。
> 附录 B 记录 P1 代码实现与离线自检；**真机未验收，主线发布包未重建，Max 用户脚本目录未同步。**

---

## 附录 A · P0 探针实测结果（2026-11-14，分支 `feature/plugin-login`）

### A.1 探针方式

`scripts/probe_login_page.py`：独立 CDP 端口 **9333** + 独立临时 profile +
headless Edge 157.0.4341.46，两阶段只读。阶段一 dump 未登录落地页；阶段二**只点击**
「注册/登录」入口按钮以显示登录 UI，再 dump 一次。证据：
`verification/login-page-probe-0.6.2.json`。

安全项实测全为 `False`：`typed / submitted / codeSent / clickedSubmitOrSendCode /
cookieRead / tokenRead / storageStateRead / callerProvidedJs / existing9223Touched`；
唯一为真的是 `clickedLoginEntryOnly`。探针结束后 9333 已释放，9223 仍由原 Edge
（pid 39996）独占，现场会话未被触碰。

### A.2 实测结果（推翻了本文档正文的两处假设）

| 项 | 实测 | 与正文假设的差别 |
|---|---|---|
| 登录入口 | 工作台右上角 `注册/登录` 按钮 | ✅ 落地页**直接渲染完整工作台**（Nuxt + `$request` 可用），不是独立登录路由 |
| 登录 UI 形态 | **同页 modal**：`pathname` 始终 `/workspace/generate`，无新页面 | ✅ `_evaluate()` 的「唯一 host 页面」约束**满足**（`hostPageCount` 前后均为 1） |
| 身份字段 | `<input maxlength="11" inputmode="numeric" placeholder="请输入您的手机号以继续">` | ⚠️ **国内站是手机号**，不是邮箱。§2.1 的 cn/ov 口径冲突已有定论 |
| 验证码字段 | `<input placeholder="验证码">`，**没有 `maxlength="6"`** | ⚠️ 6 位格式必须在插件侧校验，不能依赖页面属性 |
| 按钮 | `发送验证码`、`登录/注册` | ✅ 文案稳定，可作为固定脚本锚点 |
| 密码登录 | **默认视图里没有任何密码输入框或「密码登录」按钮** | ❌ 正文 §5「邮箱 + 密码」在 cn 站默认不成立 |
| 第三方 | `其他登录方式` 下只有 `使用微信登录` | ❌ 国际站的 6 种 OAuth 不适用于国内站 |
| 选择器稳定性 | 两个输入框**都没有 `id` / `name`**，只有 placeholder | ⚠️ 官网改一句文案脚本即失效，`dom_changed` 降级是刚需 |
| DOM 复杂度 | 无 shadow DOM；iframe 1 个（工作台自带，非登录弹窗） | ✅ 不需要穿透 shadow root |
| 判定 | `loginFormDetected=true`、`identityField=phone`、`codeCandidates=["验证码"]`、`recommendation=proceed` | P0 六项采集门槛**已达成** |

### A.3 对设计的修正（实施前必须吸收）

1. **§0 / §5 的「验证码 vs 密码」对比要重读**：cn 站默认只有「手机号 + 短信验证码」，
   验证码不是「可选的多方式之一」，而是**主路径**。它依然比密码干净（零存储），
   但用户要的「密码登录用插件」在国内站**当前无入口**，见 A.4。
2. **§5 登录方式矩阵改写**：主路径＝手机号验证码；第三方＝微信；
   6 种 OAuth / 邮箱验证码 / API Key 属国际站或独立通道，不能并列写进 cn 的 UI。
3. **§7.1 参数校验**：`identity` 改手机号（`^1[3-9]\d{9}$`、长度 11），不是邮箱正则；
   `code` 仍为 `^\d{6}$`（页面无 maxlength，插件必须自己守）。
   固定脚本的定位锚点从「name/id」改为 **placeholder 文案 + 结构相对位置**，
   并在脚本里做「找到且在 modal 内」双条件，避免误填工作台其它输入框。
4. **§2.1 表格加一列「cn 实测」**：验证码有效期、重发倒计时在国内站的页面文案
   本次未采到（未点发送验证码），仍按官网帮助页的 60s / 5min 或 10min 做**保守可配置**，
   不硬编码。
5. **§7.5 成功判据不变**：`assets.list` 仍是唯一判据，不读 Cookie/Token。
   登录 modal 与工作台同页，正好复用 `$request` 客户端。

### A.4 仍未验证（进入 P2 前的硬门槛）

- **密码登录入口是否存在**：已由附录 B.1 的三阶段只读探针定案 —— `其他登录方式`
  是纯 `span` 分隔标题，点击后 DOM 无变化，cn 站**没有密码登录入口**；
  用户「密码登录用插件」当前无法在官方页面实现，只能改走国际站或 API Key（需重新裁定范围）。
- **Vue 受控输入是否吃原生 setter**：只读探针不写值，§7.3 的
  setter + `input`/`change` 事件仍需在隔离环境用一个**假值**（非真实账号）验证，
  且不得提交。
- **发送验证码后的倒计时 / 过期文案**：需真实手机号才会触发，属登录动作，
  本次刻意未做，也不能在未获用户明确同意前自动发码。
- **headless 与有头窗口的 DOM 是否一致**：本次为 headless；
  正式脚本运行在隐藏但有头的 Edge 里，需复验一次。

### A.5 结论

P0 通过，**固定脚本路线（C）在国内站技术可行**，且「同页 modal + 唯一 host 页面」
使现有 `_evaluate()` 约束无需放宽。但产品范围要先和用户对齐：
**国内站默认没有密码登录、第三方只有微信**，「多种登录方式」的实际可选面比
国际站帮助中心描述的窄得多。


---

## 附录 B · P1 实施记录（2026-11-14，分支 `feature/plugin-login`）

### B.1 阶段三探针：密码入口定案

`scripts/probe_login_page.py` 由两阶段扩为三阶段。阶段三**只点击**「其他登录方式」
这个叶子 `span`（脚本显式拒绝点击任何含「微信 / WeChat / Google / Apple / 登录注册 /
发送验证码」的元素），再 dump 一次 DOM。证据仍在
`verification/login-page-probe-0.6.2.json`，`probe=login-ui-readonly-three-stage`。

| 项 | 实测 |
|---|---|
| 点击目标 | `<span class="text-3.5 c-black-40 …">其他登录方式</span>`，`ok=true` |
| 点击后 | `inputCount 4 → 4`、`newButtons=[]`、`textHits` 不变、`hostname/pathname` 不变 |
| 密码 | `passwordInputsAfter=[]`、`passwordLoginAvailable=false` |
| 安全项 | 新增 `clickedOtherMethodsLabelOnly=true`；`typed / submitted / codeSent / clickedWeChatOrOAuth / cookieRead / tokenRead / storageStateRead / callerProvidedJs` 全 `False` |
| 现场 | 9333 事后已释放，9223 仍由原 Edge pid 39996 独占 |

**结论：国内站只有「手机号 + 短信验证码」与「微信登录」，没有密码入口。**
附录 A.4 的第一条未决项就此关闭；正文 §8 的 P3「密码登录」从「待办」改为
「官方页面无入口，搁置，需用户重新裁定范围」。微信等第三方仍只做升窗真人点。

### B.2 用户裁定：两条策略都做，不是二选一

提出的问题是「输入框只有 placeholder、没有 id/name，该写更聪明的选择器，还是检测到
不对就立刻降级到人工窗口」。用户明确回答**两个都做**。理由成立且互补：

- 只靠聪明选择器，官网改版时最危险的不是「找不到」，而是**安静地填错地方**；
- 只靠粗暴锚点 + 降级，则一次文案微调就把用户赶去浏览器，体验退化。

因此本轮实现是「**多锚点评分 → 唯一命中与结构自检 → 任一不满足立刻 fail-closed 降级**」：
脚本在写入**任何字符**、点击**任何按钮**之前完成全部检查；一旦 `dom_changed`，
直接返回并不产生副作用，状态机立刻转「人工窗口」，**失败一律不自动重试**。

### B.3 实现清单

| 文件 | 作用 |
|---|---|
| `src/tripo_max_ai/login_scripts.py` | 三条固定脚本（结构自检 / 发码 / 验码）；多锚点评分 `score()` + 排序 `pick()`；并列最高分判 `ambiguous_field`；`commonLoginContainer()` 容器一致；意外出现 `type=password` 判 `unexpected_password_field`；原生 setter + `input`/`change` + 写入回读；`dom_changed` 返回诊断 |
| `src/tripo_max_ai/login_relay.py` | 纯逻辑状态机（无 Qt / 无 Max / 无文件 IO）；`NO_AUTO_RETRY=True`；失败唯一动作 `reveal`；60s 重发、约 5min 过期；`locate_fields()` 作为 JS 评分规则的可执行镜像 |
| `src/tripo_max_ai/ui/account_page.py` | 单一 dock 内第 4 个页签「账号」；手机号 + 6 位码；倒计时；「我已在网页里登录好了」「在窗口中手动登录」「重新开始」；**无密码输入框**；提交后立刻清空验证码 |
| `studio_browser_transport.py` | 新增 `Runtime.callFunctionOn`：先 `Runtime.evaluate('globalThis')` 取 `objectId`，值以 `arguments=[{value:…}]` 传入，**永不拼进 JS 表达式**；`login_probe()` / `login_action()` |
| `studio_worker.py` | `session.login_probe / login_send_code / login_verify_code` 三个白名单动作，重复 cn 区域门 |
| `ui/studio_session.py` | 账号页接线、worker 回复路由、成功后 `assets.list` → `login_ready()` 自动连 Bridge、后台窗口收回；自动降级只复用已有窗口，用户主动点才开新窗口 |
| `ui/panel.py` | `workspace_mode` 增加「账号」页（索引 3），仍是同一个 `QDockWidget` |
| `scripts/verify_login_relay.py`、`verification/login-relay-static-0.6.2.json`、`tests/test_login_relay.py` | 双策略离线自检、证据、单测 |

值链路：Qt 输入框 → `_pending` 内存 → worker stdin 的 JSON 管道 → CDP `arguments` →
官网页面自己的输入框。发码 / 验码 / 签名 / CSRF 全部由官网 `$request` 完成；
插件不调用任何登录 HTTP 接口。

### B.4 保留的边界（用户「可以碰密码」只放宽了一条）

- 不读 Cookie / Token / `storage_state`，不复制 profile，不 Python 直连登录接口，
  不接受调用方提供的 JS / URL —— `STUDIO-BACKGROUND-SESSION.md` §5 原样保留。
- 凭据不写磁盘、不进 `installation.json` / status / 日志 / 错误文本 / 发布包 / 证据；
  离线自检把「无 `document.cookie` / `localStorage` / `getItem`」「无 `$request` / `fetch`」
  写成硬断言。
- 自动降级**不启动浏览器**：只在已有 worker / 窗口时 `session.reveal`；只有用户点
  「在窗口中手动登录」才走 `session.login` / `session.open`。
- 失败不自动重试（官网连续错误会锁 15 分钟）；`rate_limited`、`invalid_code`、
  未知状态、结构歧义一律转人工。
- 登录成功判据仍是 `assets.list`，不是「按钮点下去了」。

### B.5 本轮校验结果

| 项 | 结果 |
|---|---|
| 登录双策略自检 | **83 项 / 0 错 + 42 个可执行场景** |
| 既有五套 | 融合 149/0、菜单 96/0、单一面板 61/0、后台 72/0、项目静态 **445/0** |
| 单元测试 | **62 OK**（新增 15 个） |
| 编译 | `compileall` 通过 |

自检抓到并修掉一个**实现 bug**：`last_send_at = payload.get("now") or time.monotonic()`
会把 `now=0.0` 当假值丢掉，导致过期计时基准错乱；改为显式 `is None` 判断后，
「0 时间戳 + 301 秒后过期」场景通过。这正是把状态机做成纯逻辑、可单测的价值。

### B.6 仍未验收（进入 P2 真机前的硬门槛）

- **Vue 受控输入是否吃原生 setter**：只读探针从未写值，B.3 的 setter + 事件链路
  尚未在隔离环境用假值验证；一旦不生效就是 `value_not_applied` 降级，不会误提交。
- **发码/验码真实行为**：本轮未向官网发送任何验证码、未提交任何登录；
  按钮点击后的倒计时文案、限流文案、成功态都未采到。
- **headless 与隐藏有头窗口的 DOM 一致性**：探针是 headless，正式脚本跑在隐藏有头 Edge。
- **官网条款 / 风控**：B.3 的代码形态具备代填能力，实际启用前仍需用户明确接受风险。
- **交付边界**：`main` 基线 `d3483a5` 不含本轮代码；主线
  `releases/TripoMaxAI-0.6.2-development.zip` **未重建**，实验包单独产出；
  **Max 用户脚本目录未同步**，因此当前 3ds Max 里看不到「账号」页签。
- 上一轮挂起的「启动 Max 后复跑 runtime 3/3 真机验收」仍然挂着。

### B.7 对正文的修正

- §8 分期：P1（账号区 + 状态映射）与 P2（验证码登录）的**代码**已完成，
  但两者真机门槛均未过；P3 因 cn 站无密码入口而**搁置**。
- §10 断言清单大部分已由 `verify_login_relay.py` 落地；其中
  「`QLineEdit.Password` 已设置」改为「无密码框，故不适用」。
- §12 列出的文件名与实际不符：本轮为 `login_relay.py` / `login_scripts.py` /
  `ui/account_page.py` / `scripts/verify_login_relay.py`，不是 `login_policy.py` /
  `scripts/verify_plugin_login.py`；`ui/panel.py` 确实动了（新增第 4 个模式页，
  但没有新增 dock）。
- §11「明确不做的事」与「不把未验收功能冒充已实现」仍然成立：
  本附录所有代码均标注为**实验分支、离线自检通过、真机未验收**。


---

## 附录 C：双区方案落地（2026-11-14）

**本附录修正附录 A / B 中「密码登录做不了」的结论**：那只适用于国内站。国际站
`studio.tripo3d.ai` 的四阶段只读探针（[证据](../verification/login-page-probe-intl-0.6.2.json)）
实测到 `type=password` 的「输入密码」输入框与「继续」提交按钮，因此**邮箱 + 密码登录已在插件内实现**。

| 项 | 国内 `cn` | 国际 `ov` |
|---|---|---|
| 身份字段 | 手机号 11 位 | 邮箱（`type=email`） |
| 验证码 | 已实测，两步自动 | 第一步已实测；第二步输入框未采样 → fail-closed 多锚点 |
| 密码 | 官网无入口，禁用 | **已实测并实现** |
| 第三方 | 微信 → 人工窗口 | 6 种 OAuth → 人工窗口 |
| Bridge | 登录后自动连 | 保持 cn-only gate |
| 验证码 TTL | 约 5 分钟 | 10 分钟 |

落地模块：`login_regions.py`（能力矩阵单一事实来源）、`login_scripts_intl.py`、
`login_relay_intl.py`、`ui/account_page_intl.py`；账号页容器化为 `QStackedWidget`，仍是单一 dock。

国际站探针的环境约束（**只影响探针，不影响插件运行时**）：本机直连 `*.tripo3d.ai` 全部超时，
需本地代理内核；headless Edge 还需真实 UA 才能通过 Cloudflare 挑战；登录入口是 `button` 但需
完整指针事件序列才打开 modal。订阅地址与代理凭据只在内存，证据中零记录。

完整方案、能力矩阵、未验收清单与「明确不做」见 [双区方案文档](DUAL-REGION-LOGIN.md)，
离线证据见 [双区自检查](../verification/dual-region-login-static-0.6.2.json)。
**真机未验收；实验包未同步 Max 现场；main 基线未改动。**
