"""Click-only function help using the original Bridge circle-help artwork."""
from pathlib import Path

try:
    from PySide6 import QtCore, QtGui, QtWidgets
    try:
        from PySide6 import QtSvg
    except ImportError:
        QtSvg = None
except ImportError:
    from PySide2 import QtCore, QtGui, QtWidgets
    try:
        from PySide2 import QtSvg
    except ImportError:
        QtSvg = None

from .style import STYLE

TOPICS = {
    "studio_text_native": ("Studio 文生模型", "在本页填写描述，选择 H 高精度或 P 智能拓扑模型，点击生成模型会直接通过已登录国内 Studio 会话提交，不打开网页按钮代替执行，也不使用 OpenAPI Key。按 Studio 账号权限与额度计费。\n\nH3.1 / H3.0、P2 / P1 使用各自的 Studio 版本标识。P 系列先生成网格，贴图开关只对 H 系列提交。模型可见性默认私有，可自行选择公开；私有及高级质量是否可用由账号权限决定，失败时不会自动改为公开。\n\n本轮实现的是文生模型完整代码链，不包含 Studio 图生模型、图片、贴图或动画原生表单。真实提交及 Max 宿主尚未验证，请由用户手动验收。"),
    "studio_text_export": ("FBX 导出与下载", "生成完成后，点击创建 FBX 导出会明确创建新的 Studio 导出操作，可能受导出额度或计费限制。该操作不在生成完成后自动触发。\n\n导出成功后，点击下载结果获取新的授权链接并下载 FBX 或包含资源的 ZIP。下载不会重新生成模型或创建导出。再点击导入 Max，将文件交给 TripoMaxAI 内置导入队列；加入队列不代表已经导入成功。"),
    "studio_text_recover": ("提交结果未知", "提交前先保存本地记录；如果连接中断或超时，无法确认服务端是否已受理时标记结果未知，不自动重发。相同参数的未知提交会阻止再次提交。\n\n请先在 Studio 核对历史，取得对应的 project_id 和 operator_id，再用接回任务 ID 继续查询。没有找到任务时也不要反复点击生成；保留记录以便核对。"),
    "studio_workspace_entries": ("进入 Studio 工作台", "Studio 页现在分为工作台和资产。工作台提供模型创建、拆分、补全、重拓扑、贴图、局部重绘、纹理放大、PBR、绑定与动画入口。模型创建页保留官网的高精度 / 智能网格、文字 / 单图 / 多视图等选项，实际可用性由官网区域和账户决定。\n\n选择本页资产后可带入对应工具，或不指定资产进入工作台。点击将切换并置前已登录的独立 Edge，不会点击生成或提交处理任务。当前入口不是已经完成的原生生成表单，实际制作仍在官网工作台进行。"),
    "studio_workspace_pending": ("尚待确认的工作台", "当前国内 Studio 公开导航中没有确认到独立图片生成页和展UV的工作台路由，不能用国际站的地址冒充已接通。图片参考和多视图入口可从模型创建页操作，独立图片页与展UV保留待确认。\n\nAPI 模式原有图片生成和展UV继续保留。"),
    "studio_background_mode": ("后台运行 Studio 浏览器", "在「会话设置」勾选后，独立 Edge 照常启动并常驻，但它的所有顶层窗口（含官网 Bridge 小窗口）都会被隐藏，桌面和任务栏都不会出现。默认关闭，关闭时与 0.6.2 行为完全一致。\n\n需要真人操作的场景才会升窗：登录 / 验证码、用户主动点开的官网工具与工作台、计费确认、排障。其余动作（资产读取、生成、导出、下载、连接内置导入服务、连接诊断）全部在后台完成。\n\n登录完成后点「连接 / 刷新」读取资产成功，窗口会自动收回后台；也可用「显示窗口」「收回后台」「重新打开登录窗口」「退出后台会话」手动控制。关掉浏览器后看门狗会用同一个持久化 profile 自动重建并复核登录态，通常不需要重新登录，但 Bridge 连接需要重新点「连接 3ds Max」。\n\n插件使用独立的 Edge profile 与进程级代理变量，不改动日常浏览器的设置、登录态或系统代理；窗口隐藏功能依赖 Windows，真机行为尚未运行验收。"),
    "studio_session": ("Studio 原生资产页", "当前页面由插件绘制，分为工作台入口和资产列表，不嵌入官网。入口打开独立 Edge 中的对应工作台；资产页读取名称、模型版本、状态和类型。\n\n独立 Edge 必须保持运行并完成登录，它承载官网请求客户端与认证。插件不读取或复制 Cookie / Token。国际站已接入只读会话与资产列表，但生成、导出与自动发送仍未接入；入口本身不提交生成任务。"),
    "studio_session_settings": ("会话进程设置", "会话请求在 Max 外部 Python 中执行，避免向 Max 混装浏览器和网络依赖。优先自动查找已安装 Python，也可手动选择 python.exe。外部 Python 需要 websocket-client，依赖版本见安装包 requirements-studio-session.txt。\n\n默认 CDP 端口 9223，仅连接本机；此端口不同于内置导入服务的 60630。连接诊断可查看端口、Edge CDP、Studio 页面数量和外部 Python 依赖。设置不含 API Key 或 Studio 凭证。关闭插件仅结束自己的会话进程；普通模式下不关闭 Edge，后台模式下会关闭插件自己启动的那个隐藏 Edge（勾选「退出插件后保留后台浏览器」可保留）。"),
    "studio_session_login": ("Studio 登录窗口", "点击后复用并置前当前所选区域（国内 / 国际）的独立 Studio 调试窗口；没有会话时，以独立临时配置打开 Edge。打开的是官网工作台页 /workspace/generate，不是首页。不会关闭或修改原浏览器配置。\n\n请自行登录、处理验证码或授权，完成后点击连接 / 刷新。成功读取资产后显示会话已连接，才启用生成。保留一个该区域的 Studio 页面即可。插件不代填登录信息，不会自动同步旧内嵌网页的登录状态。"),
    "studio_intl": ("国际 Studio 只读会话", "选择「国际 Studio · 只读会话」后，插件会在独立 Edge 中打开 studio.tripo3d.ai，并复用官网自己的请求客户端读取资产列表、进入对应工作台。\n\n本机直连国际站在实测中全部超时；需启用插件内置代理才能访问。国际站公开前端与国内站使用同一套 /v2/studio/ 接口面，但这只是静态代码证据，登录态、响应字段与额度行为尚未在 Max 中验收。\n\n因此国际区不开放文生模型、导出、下载与发送到 Max，避免产生真实费用。仅国内区提供这些功能。"),
    "studio_session_assets": ("读取 Studio 资产", "使用已登录官网会话读取资产列表，不使用 OpenAPI Key。每页 20 项，支持我的 / 收藏资产及模型类型筛选。筛选和翻页均为读取操作，不会生成模型或创建导出。\n\n登录过期、权限、请求失败与返回格式变化会显示状态；失败不会自动切换 API。历史记录接口与资产列表不同，本页暂不将两者合并。"),
    "studio_session_export": ("模型导出与传入 Max", "选中资产后，下载模型与发送到 Max 都会先创建一次真实 Studio FBX 导出，可能消耗导出额度或计费；读取列表本身不会触发导出，点击前会再次确认。\n\n导出任务每 8 秒查询一次，完成后自动下载 FBX 或资源 ZIP 到插件数据目录并校验文件头。发送到 Max 会把文件交给内置导入队列；加入队列不代表已经导入成功，需要在 Max 中确认几何与材质。\n\n提交超时或结果未知时不会重试，也不允许直接重新导出：请先在 Studio 核对导出记录，再重置本地状态。"),
    "studio_session_export_current": ("导出当前模型到 Max 工程", "读取独立 Edge 官网当前打开的模型工作台页地址，取出项目 ID。这一步不调用业务接口、不读取登录态、不点击网页按钮、不产生费用。\n\n随后走插件自己的链路：二次确认 → 创建一次真实 Studio FBX 导出 → 轮询 → 下载并校验文件头 → 直接交给内置 importer 队列 → 在 3ds Max 主线程导入当前场景。终点与官网「导出」按钮是同一个 ModelImporter，但不经过 ASSETS 小窗口，也不需要 60630 处于已连接状态；关掉小窗口或内置导入服务断开都不影响它。\n\n导出可能消耗额度或计费，点击前会再次确认；加入队列不等于导入成功，请在 Max 中核对几何与材质。仅国内 Studio + 独立 Edge 会话可用，真实导出与 Max 导入尚未运行时验收。"),
    "studio_session_bridge": ("内置导入服务", "TripoMaxAI 内置的本机 60630 导入服务随插件启动一并开启，不再需要独立 Tripo Bridge 插件。点击会在主面板「导入服务」页签显示状态与设置（不再弹出独立窗口）；登录 Studio 后可自动尝试连接 3ds Max，断联会自动重试，模型发送继续在 Studio 中操作。\n\n内置导入服务连接状态与 Studio 资产读取是两条通路。读取资产成功不代表 Max 已导入；收到文件回执也不等于场景验收通过。"),
    "studio_session_bridge_connect": ("连接 3ds Max Bridge 窗口", "点击后插件会在已登录的独立 Edge 官网页里，替你打开「发送至 3D 软件」中的 3ds Max 开关。官网自己会弹出显示 ASSETS / LOG / 已连接的小窗口，并建立到本机 60630 的唯一 WebSocket 连接。\n\n不会下载安装包、不读取 Cookie / Token，也不提交生成或导出任务。窗口已开着时按钮不会重复连接：Bridge 只允许一个客户端，新连接会挤掉旧连接。关掉那个小窗口会断开 Bridge，再点一次本按钮即可重建。\n\n仅国内 Studio 会话 + 独立 Edge（CDP 端口）可用；内嵌网页模式与 Qt 事件循环尚未验收。"),
    "studio_focus": ("Studio 显示恢复", "0.4.2 撤销上一版父容器尺寸、网格布局和页头高度的强制重排，首次默认显示官网原始布局。点击原网页可关闭精简并恢复 100% 缩放。\n\n精简目前仅隐藏画布和已识别的多余导航，不重新排列工作台或历史，也不修改背景和图片样式。窄窗口可能需要放大或横向滚动。\n\n登录、权限、生成与内置导入服务不变。若原网页仍缺图或错位，应排查内嵌浏览器的资源加载与内核兼容性；隐藏规则不能修复旧内核。"),
    "workspace_modes": ("Studio 模式与 API 模式", "Studio 模式使用原生资产界面，通过独立 Edge 会话调用官网请求客户端。首次在会话窗口手动登录，再读取已有资产；不需要填写 API Key。当前仅接入国内资产列表，筛选和翻页尚待用户在 Max 中验证。\n\nAPI 模式保留现有创建、展UV、贴图、动画等工作流，使用全局区域与 Key。两种模式的账户、历史和计费分别管理，不会自动互相替代。"),
    "embedded_studio": ("内嵌 Tripo Studio", "选择国内 / 国际 Studio，直接在内嵌页面登录和操作。浏览器 Cookie 与缓存按站点保存在插件数据目录 studio_browser 中，不随安装包分发；不会把 API Key 发送到网页，也不复用外部浏览器登录状态。\n\n点击放大可将插件浮动为大窗口。登录新窗口在插件内打开；文件上传使用网页原生选择框，下载会询问保存位置。模型直传使用网页 DCC Bridge 的原有连接和发送动作；普通网页下载不自动导入 Max。\n\n若 Max 自带浏览器内核无法加载页面或登录，可明确点击在浏览器打开；外部登录不会自动同步到内嵌页面。证书校验、浏览器沙箱和系统设置保持默认。"),
    "image_count": ("图片数量", "1–4 张分别提交独立图片任务，每张单独计费。所有已返回任务 ID 都会保存；任一请求失败或结果未知时，停止后续提交，请先核对任务列表和平台记录。\n\n不会把数量作为不受支持的 API 参数提交。四视图始终为一个独立任务。"),
    "segment": ("部件拆分", "准备当前 Max 模型，选择几何拆分 v1 或语义拆分 v2 Beta。v2 可选粒度、按连通性拆分或分区参考图；提供参考图时服务忽略粒度与连通性。\n\n结果作为新分支导入，保留原对象。可在 Max 检查真实部件名称，再用同一成功拆分任务进行补全或按部件重绘。实际适用性以服务返回为准。"),
    "complete": ("部件补全", "必须选择本插件中已成功的原始部件拆分任务，不直接把任意网格当作已拆分模型提交。选择 AI 几何补全或快速封口；部件名留空表示全部补全。\n\n本任务使用拆分时的区域、原对象和输入快照；原对象变化后需重新拆分。结果作为独立分支导入。"),
    "retopology": ("重拓扑", "v3.0 / v2.0 智能重拓扑支持自适应，或 500–20,000 三角面、500–10,000 四边面。v3.0 可同步展开 UV，但不提供展开预览图；需要预览图时使用展UV。\n\nv1.0 为基础减面，必须填写目标面数：三角面最高 200 万，四边面最高 15 万，不提交烘焙和部件参数。结果单独导入，不覆盖原修改器。"),
    "repaint": ("局部重绘", "插件内使用公开贴图 API 的 part_names，仅重新生成已拆分模型中指定部件的贴图。选择成功拆分任务，填写实际部件名称与新材质描述。结果作为独立分支导入后检查。\n\n此方式按部件限定范围，不提供像素蒙版或三维画笔。Studio 的画笔重绘使用专属入口，需要在 Studio 中选择 / 上传资产并编辑，完成后通过内置导入服务发送回 Max。"),
    "mesh_parts": ("部件名称", "填写拆分结果中的真实部件名称，使用逗号分隔。补全时留空表示全部部件；部件局部重绘时必须至少填写一个名称。\n\n界面不猜测或虚构返回部件名；可先下载并导入拆分结果，在 Max 中检查。服务器会核对提交的名称。"),
    "studio_texture_tools": ("Studio 专属纹理工具", "本次公开 API 文档中未找到与 Studio 画笔蒙版重绘、纯纹理放大、独立 PBR 转换完全对应的接口。这些入口切到 Studio 资产页；可从该页打开独立 Studio 会话窗口，再在官网处理并通过内置导入服务传回。\n\n当前 Max 模型可先在本页准备并导出 FBX，然后在 Studio 手动上传。完成后使用 Studio 发送到 Max。不会将 8K 重新生成贴图写成原贴图放大，也不会将按部件生成写成画笔重绘。Studio 登录、权限与费用由 Studio 管理。"),
    "pbr_route": ("PBR 生成路径", "AI 贴图页开启 PBR，可在生成 / 重新生成贴图时请求 PBR 材质；表面外观可能改变。\n\n如需使用截图中的 Studio 独立 PBR 工具，请在 Studio 页面处理并通过内置导入服务接回。这两种流程在界面中分别标明。"),
    "generation_types": ("生成类型", "先选择产物类型。高精度模型使用 H 系列；智能拓扑网格使用 P 系列；生成图片提供文生图、图生图和单图生成四视图。\n\n类型决定可选版本、参数与提交接口。图片结果不会当作模型导入，可明确选择填入 H 或 P 的参考区；下一步不会自动提交。"),
    "create_text_image": ("文生图", "填写图片描述，选择图片模型、尺寸及可用质量。只提交文字，不上传参考图。\n\n完成后下载图片，可用作模型参考图。反向要求写在描述末尾 --no 后。图片任务使用全局账号设置并单独计费。"),
    "create_edit_image": ("图生图", "选择 PNG/JPEG 主参考图并填写编辑要求。单图不超过 20 MB、至少 14 像素、最多 3600 万像素，宽高比 1:3 至 3:1。\n\n生成后下载图片再选择用于 H / P 模型。图片编辑与模型生成分别提交和计费。"),
    "image_options": ("图片设置", "图片使用独立模型，不选择 H / P 几何模型。尺寸随所选图片模型更新。GPT Image 2 提供低 / 中 / 高质量；2.5 提供额外超高 / 最高和透明背景，输出 PNG。高级质量会影响费用与等待时间。\n\n四视图为独立接口，不提交图片模型或尺寸参数。现有入口提供单张参考图编辑，未提供多参考图融合。"),
    "studio": ("Tripo Studio 直传", "在 Studio 使用文生模型、图生模型和多视图等功能，生成后发送到 3ds Max。\n\n点击连接按钮会连接内置导入服务并打开 Studio。Studio 账号与 API 账号设置分别管理。"),
    "create": ("AI 创建", "在 Max 中选择文字、单图或多视图输入，提交生成后查询进度、下载结果，再加入场景。\n\n使用顶部全局账号设置的区域和 Key，按 API 账户额度计费。只有点击生成或转换按钮才会提交任务；不会自动复用 Studio 登录和额度。"),
    "create_text": ("文生模型", "填写主体、外观、材质和风格描述，可补充反向描述。描述需为 1–1024 字符。\n\n选择版本与生成参数后点击生成模型。完成后下载结果，检查并加入场景。"),
    "create_image": ("图生模型", "选择一张清晰参考图，根据图中主体生成模型。H3 / P 直接上传使用 PNG / JPEG，每张不超过 20 MB；WEBP 请先另存 PNG。H2 支持 PNG / JPEG / WEBP，每张不超过 10 MB。\n\n生成会上传所选参考图到当前账号区域。完成后下载模型并加入场景。"),
    "create_multiview": ("多视图生成模型", "正面图必选，且至少提供两个视角。图槽依次为正面、左面、背面、右面；没有的视角留空。\n\n使用同一物体、姿态一致的参考图。点击生成后按对应视角提交。"),
    "create_views": ("单图生成四视图", "选择主参考图并点击生成四视图。\n\n完成后下载正面、左面、背面和右面图，自动填入图槽。检查各视图后，可继续使用多视图生成模型；两步分别提交并计费。"),
    "model_version": ("模型版本", "H3.1 / H3.0 用于高精度生成；P2 Preview / P1 用于低面数资产。P2 支持原生四边面，P1 不支持。保留 H2 历史版本。\n\nH3 与 P 使用 v3 API，并显式提交完整模型版本；H2 使用原接口。文生、图生和多视图均按所选版本提交；单图生成四视图是独立图像任务，不选择几何模型。任务保存版本与区域，切换不会改变旧任务。"),
    "create_texture": ("生成贴图与 PBR", "生成贴图会为模型生成表面颜色。PBR 会生成相应的物理材质信息。\n\n启用 PBR 时需要同时生成贴图；关闭贴图会关闭 PBR。所选选项会影响 API 额度消耗。"),
    "face_limit": ("目标面数", "0 为自适应。P1：50–20,000；P2 三角面：48–50,000，四边面：48–25,000。\n\nH3.1 标准最高 150 万、超清最高 200 万；H3.0 标准最高 100 万、超清最高 200 万。H3 四边面最高 15 万。智能低模三角面 500–20,000，四边面 500–10,000。\n\n切换后不兼容的已有面数会重置为自适应；其它超出范围的输入在提交前提示。最终面数以服务输出为准。"),
    "create_topology": ("拓扑", "H3 与 P2 支持四边面输出，P1 不支持。H3 四边面输出 FBX，未指定面数时服务默认 10,000 面。P2 为 Preview，四边面预算 48–25,000。\n\nH 系列低模优化仅限 H3，用于干净的低面数拓扑，与 P 系列原生低面数生成分别管理。高级选项会影响额度消耗。"),
    "create_geometry": ("几何质量", "仅 H3 提供标准 / 超清几何选项。超清提高几何细节和面数上限，并额外消耗额度。P 系列不提交此参数。"),
    "create_parts": ("分部件生成", "仅 H3 支持。启用前请关闭生成贴图、PBR、四边面和智能低模。参数冲突会在提交前提示，不会自动替你关闭其它选项。返回部件布局以服务结果为准。"),
    "create_size_uv": ("真实尺寸与 UV", "真实尺寸请求服务按米输出。生成 UV 控制创建阶段的 UV 展开。后续仍可在展UV页面处理模型。\n\n导入后的场景尺寸需要在 Max 中按当前单位检查；不会自动修改场景全局单位。"),
    "tasks": ("任务与结果", "选择任务查看云端 ID、状态和进度。国内与国际任务分别记录区域。\n\n查询与下载使用任务提交时的区域；切换全局账号区域不会迁移历史任务。云端完成不代表结果已应用到 Max。"),
    "query": ("查询任务", "查询当前任务的状态与进度，并继续定时等待。查询不会重新提交生成任务。\n\n结果成功后再下载或执行后续步骤。"),
    "stop": ("停止等待", "停止后续进度轮询。已发送的请求会完成，云端任务继续运行；此按钮不取消云端任务，也不退回已发生的额度消耗。\n\n稍后选择原任务并点击查询即可继续。"),
    "fetch": ("下载结果", "下载成功任务的模型与可用预览，并保存在插件独立数据目录。\n\n四视图会填回对应图槽；UV 任务可返回展开预览。模型下载后仍需明确导入或应用到场景。"),
    "convert": ("转换 FBX", "当返回模型不是 Max 可直接导入的格式时，提交独立 FBX 转换任务。该步骤单独计费，不会自动发起。\n\n转换成功后，选择转换任务下载并导入。UV、贴图和动画流程采用 Max 兼容预设，并保留动画；不额外减面或打包 UV。"),
    "create_apply": ("加入 Max 场景", "将已下载的模型候选新增到当前 Max 场景，保留已有对象。应用前检查来源场景和产物文件；同一次导入不重复执行。"),
    "uv": ("展UV", "当前 Max 模型 → Smart UV → 展开图与模型 → 导入预览 → 可选应用 UV1。\n\n输入最多 80,000 等效三角面，四边面按两个三角面计算。准备输入后点击生成 UV，处理按 API 账户额度计费。"),
    "texture": ("贴图", "当前 Max 模型 → 文字或参考图引导 → 生成基础贴图 / PBR → 下载与预览 → 应用材质。\n\n结果先作为独立分支导入。只有原对象与结果几何、UV 和材质槽对应时才允许回写。"),
    "motion": ("动画", "准备当前模型 → 检查是否可绑定 → 自动绑骨 → 选择动作 → 下载并导入动画角色。\n\n各步骤关联同一份输入。结果作为独立带骨架角色导入，在 Max 时间轴预览和编辑；尚未实现将动作直接套到任意已有 Max 骨架。"),
    "prepare": ("准备模型输入", "先选择 Max 网格对象，再固定当前几何、UV、外观和对象来源并导出 FBX。切换选择不会改变已经准备的任务输入。\n\n后续 AI 处理会上传此快照到 Tripo。原模型发生变化后应重新准备输入。"),
    "uv_bake": ("烘焙已有贴图", "启用后，服务会将已有贴图重烘焙到新 UV 布局。关闭时只返回几何与 UV。\n\n导入结果分支可同时保留返回的 UV 和重烘焙材质。只回写 UV1 不会自动复制该材质，可能改变原材质的贴图定位。"),
    "texture_guidance": ("材质引导", "文字模式填写材质、颜色和磨损描述，可附风格参考图。参考图模式根据所选图片生成材质，两种引导方式不同时提交。\n\n图片使用 PNG / JPEG，每张不超过 20 MB。所选参考图会上传到当前任务区域。"),
    "texture_options": ("纹理参数", "选择纹理版本和质量。快速质量只支持 v3.5。PBR 开启时生成物理材质信息，关闭时生成基础贴图。\n\n去光照用于移除参考图中的烘焙光照，仅 v3.5 使用此参数。版本与质量会影响生成时间和额度。"),
    "rig_check": ("检查模型", "检查当前输入是否适合 AI 绑骨，并返回建议的骨架类型。\n\n必须选择同一模型输入下成功且可绑定的检查任务，才能继续自动绑骨。检查不通过时先在 Max 调整模型并重新准备输入。"),
    "rig": ("自动绑骨", "选择通过检查的任务，再选择 Rig 版本、骨架类型和骨骼规范。采用检查结果时使用服务建议的骨架类型。\n\nRig v3.0 提供更多人形骨骼规范，v2.5 按当前界面支持的类型使用。提交后生成独立带骨架资产，不覆盖原角色。"),
    "retarget": ("生成动作", "先选择成功的绑骨任务，再选择其骨架支持的动作，点击生成。\n\n请求带几何体和动画的 FBX，下载后导入独立角色。部分骨架类型没有正式文档列出的动作预设，界面不会提供未支持的动作。"),
    "in_place": ("原地动作", "启用后生成原地播放的动作，避免角色根节点随动作产生位移。关闭时保留动作本身的位移行为。"),
    "recover": ("接回已有任务", "上次提交结果未知时，先在对应区域的平台核对任务记录，再填写已存在的任务 ID 接回查询。\n\n此操作只查询，不会重新提交生成。不要通过重复点击生成来处理提交结果未知。"),
    "branch": ("导入结果分支", "将已下载的结果作为独立资产加入 Max，用于检查几何、UV、材质或动画。原对象保留。\n\n当结果不能与原对象严格映射时，可继续编辑和使用此分支。"),
    "apply_uv": ("将 UV1 应用到原对象", "先导入并检查结果分支。仅当单个原网格与单个结果网格的逐顶点位置、逐面角索引相符时，才会通过 UV 粘贴修改器应用 UV1。\n\n保留原对象和已有修改器。只应用 UV 会改变原材质的贴图定位，不自动复制重烘焙材质。检查失败时保留结果分支。"),
    "apply_material": ("应用结果材质", "先导入并检查结果分支。验证逐顶点、面角、UV 和逐面材质槽后，将结果材质的副本赋给原对象。支持 PhysicalMaterial、StandardMaterial 和 MultiMaterial。\n\n目标原材质会被替换，其它对象共享的原材质不被修改。若 UV 不一致，需明确选择同时应用结果 UV1。可使用 Max 撤销。"),
    "transfer_uv": ("同时应用结果 UV1", "复制材质时同时将结果 UV1 通过修改器应用到原对象，会改变原 UV 布局。\n\n仍需逐顶点与面角严格对应。未启用时要求原对象与结果 UV 已一致，否则拒绝回写。"),
    "account": ("全局账号设置", "AI 创建、展UV、贴图、动画共用同一份设置。选择国内或国际，填写该区域 API Key 并保存。\n\n两区分别保存 Key，使用当前 Windows 用户加密，重启或重装后可继续使用。配置不随开发安装包分发。"),
    "region": ("服务区域", "国内与国际分别使用对应账号的 API Key。切换后，新任务使用所选区域；已有任务及其后续转换、绑骨和动作仍沿用原区域。\n\n不会将同一个 Key 自动尝试发送到另一站点。"),
}


class HelpButton(QtWidgets.QToolButton):
    def __init__(self, topic, parent=None):
        super().__init__(parent)
        self.topic = topic
        self.setObjectName("TripoMaxAIHelp")
        self.setFixedSize(28, 28)
        self.setCursor(QtCore.Qt.PointingHandCursor)
        self.setFocusPolicy(QtCore.Qt.StrongFocus)
        self.setToolTip("点击查看功能说明")
        self.setAccessibleName("功能说明")
        path = Path(__file__).resolve().parents[1] / "upstream_bridge/assets/icons/circle-help.svg"
        if QtSvg is not None and path.is_file():
            svg = path.read_text(encoding="utf-8").replace("currentColor", "#9aa0a6")
            renderer = QtSvg.QSvgRenderer(QtCore.QByteArray(svg.encode("utf-8")))
            if renderer.isValid():
                pixmap = QtGui.QPixmap(40, 40)
                pixmap.fill(QtCore.Qt.transparent)
                painter = QtGui.QPainter(pixmap)
                try:
                    renderer.render(painter)
                finally:
                    painter.end()
                self.setIcon(QtGui.QIcon(pixmap))
                self.setIconSize(QtCore.QSize(18, 18))
        if self.icon().isNull():
            self.setText("?")
        self.clicked.connect(self._show)

    def _show(self):
        topic = self.topic() if callable(self.topic) else self.topic
        title, body = TOPICS[topic]
        dialog = QtWidgets.QDialog(self.window())
        dialog.setWindowTitle(title + " · 功能说明")
        dialog.setStyleSheet(STYLE)
        dialog.resize(480, 310)
        layout = QtWidgets.QVBoxLayout(dialog)
        text = QtWidgets.QPlainTextEdit()
        text.setReadOnly(True)
        text.setPlainText(body)
        layout.addWidget(text)
        close = QtWidgets.QPushButton("关闭")
        close.clicked.connect(dialog.accept)
        layout.addWidget(close)
        dialog.exec_() if hasattr(dialog, "exec_") else dialog.exec()
        dialog.deleteLater()


def help_row(widget, topic):
    row = QtWidgets.QWidget()
    layout = QtWidgets.QHBoxLayout(row)
    layout.setContentsMargins(0, 0, 0, 0)
    layout.setSpacing(6)
    layout.addWidget(widget, 1, QtCore.Qt.AlignVCenter)
    layout.addWidget(HelpButton(topic, row), 0, QtCore.Qt.AlignVCenter)
    return row


def help_heading(title, topic):
    label = QtWidgets.QLabel(title)
    return help_row(label, topic)
