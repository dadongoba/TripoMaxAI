# 0.1.1：恢复生成主流程

## 纠正

0.1.0 擅自将 AI 创建简化为打开网页、记录描述和手动登记产物，没有接入原版 Bridge 的接收与导入链路，属于范围执行错误。

本项目以 Tripo 和 3ds Max 为依据独立设计，不沿用移动端产品的流程作为需求。

## 原样保留

`src/tripo_max_ai/upstream_bridge` 是用户桌面 Bridge 的完整代码副本。WebSocket、分块传输、状态、解包、模型导入、PBR 处理、原界面和依赖均保留；适配代码放在副本之外。原桌面文件和原已安装插件没有被修改。

`bridge.py` 优先复用已安装的原插件，连接、状态与导入队列保持同一实例；没有原安装时使用本地副本。用户可以打开完整原版 Bridge 状态与设置面板。

## 新增而非声称原版已有

桌面 Bridge 源码没有文生、图生、多视图的生成引擎；其原始生成界面在 Studio 网页。Max 内的原生输入和请求是新增实现：

- 文生模型：描述、反向描述、版本、目标面数、贴图与 PBR。
- 图生模型：单图选择与预览、上传和模型生成。
- 多视图模型：正面/左面/背面/右面四槽，正面必选、至少两视角，按 API 固定顺序提交。
- 单图生成四视图：上传、生成、查询、下载并填入四图槽，检查后可以继续生成模型。
- 后台请求、排队与进度、持久任务 ID、继续查询、停止等待、下载归档、显式 FBX 转换、显式加入场景。
- API Key 仅内存保存，不写任务记录，不自动读取 Studio 的登录凭据。

原生面板目前选择 H2 两个已记录版本；其它 Studio 的生成版本和参数继续通过原版 Studio 流程使用，未宣称原生 API 面板已经覆盖其全部参数。

## 官方接口依据

- 文生模型：https://docs.tripo3d.ai/model-generation/text-to-model-v2-0-v2-5.html
- 图生模型：https://docs.tripo3d.ai/model-generation/image-to-model-v2-0-v2-5.html
- 多视图模型：https://docs.tripo3d.ai/model-generation/multiview-to-model-v2-0-v2-5.html
- 图片上传：https://platform.tripo3d.ai/docs/upload
- 四视图：https://docs.tripo3d.ai/image-generation/multiview-image.html
- 任务查询：https://docs.tripo3d.ai/task-query/get-your-task-result.html
- 格式转换：https://docs.tripo3d.ai/export/conversion.html

## 交付与边界

本次未启动或操作 Max，未运行自动化功能测试，未提交任何云端生成。0.1.1 尚未安装到当前 Max 会话。重新运行根目录 `install.ms` 更新后由用户手动验证。旧版源码备份在本项目 backups 下。

展UV、贴图、动画的完整云任务与回写尚未完成，本次不将其包装成已交付能力。
