# Studio 原始布局恢复 · 0.4.2

用户报告内嵌 Studio 背景图片丢失及网页 UI 混乱。已确认上一版样式脚本强制设置 html/body、父容器、header 和 workspace 的尺寸，并将原有 flex 工作区改为响应式 grid。这是明确的实现缺陷，已撤回。

本版首次默认原始网页（新的 studioFocusDisplayV2 偏好键，不沿用旧版自动精简开关）。新增原网页按钮，关闭精简并恢复 100% 缩放；不用重新登录。精简脚本只对识别区域应用 display:none，不再设置宽高、定位、flex/grid、背景、图片尺寸或自定义堆叠布局。历史区不再强制移到下方，窄窗口需放大或按官网布局滚动。

只读检查确认本机 Max 2024 的 PySide2 为 5.15.1，Qt5WebEngineCore.dll 为 5.15.1.29。Qt 官方版本表将 Qt WebEngine 5.15.0–5.15.1 对应到 Chromium 80.0.3987.136。该浏览器内核是否能完整处理当前 Studio 的样式、图片和脚本尚未得到运行验证。移除自定义重排不能证明已经解决所有资源缺失。

依据：https://wiki.qt.io/QtWebEngine/ChromiumVersions

没有启动或操作 Max，没有执行页面功能测试，也没有提交云端任务。背景图片缺失的具体原因（旧内核支持、资源加载失败或自定义布局副作用）仍未确认。后续若原始网页仍异常，应更换可更新的现代嵌入式浏览器方案，例如 WebView2；不要替换 Max 自带的 Qt DLL 或靠伪造 User-Agent 处理兼容性。
