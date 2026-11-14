# vendor/ — 随插件分发的纯 Python 依赖

## 为什么这里会有第三方包

3ds Max 内嵌 Python **不能 `pip install`**，而插件运行的外部解释器也**不能假设用户机器
已经装过依赖**。原版 Tripo Bridge 的做法是把纯 Python 依赖整个塞进插件目录
（`Tripo3d_3dsMax_Bridge/lib/websockets/`），这里沿用同一策略。

## websocket/

- 来源：PyPI `websocket-client` **1.9.0**（Apache-2.0，见 `websocket/LICENSE`）
- 用途：外部解释器里 `studio_browser_transport` 连 CDP 用的 `import websocket`
- 加载方式：`studio_link.WorkerBridge` 把 `tripo_max_ai/vendor` 前置进子进程
  `PYTHONPATH`，因此以**顶层包 `websocket`** 的形式被导入，不经过 `tripo_max_ai.vendor`

## 升级方法

```bash
python -m pip download websocket-client==<version> -d /tmp/ws --no-deps
# 解开 wheel，把 websocket/ 整个覆盖到本目录，并同步 LICENSE
```

升级后跑一遍 `scripts/preflight_web_m1.py`（含「vendor 依赖在位」检查）和
`tests/test_web_studio_link.py`。

## 注意

- 只放**纯 Python** 包。带 C 扩展的包不能这样分发（ABI 与 Max 内嵌解释器不匹配）。
- 不要把 `tripo_max_ai/vendor` 变成可导入的 Python 包（不要加 `__init__.py`），
  否则 Python 路径解析会把它当成 `tripo_max_ai.vendor`，与顶层 `websocket` 冲突。
