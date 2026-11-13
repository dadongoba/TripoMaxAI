"""生成随分发包携带的伪装订阅数据。

明文订阅地址只从本机配置 / 环境变量 / 命令行参数读取，绝不写入本脚本、源码或版本库。
产物 src/tripo_max_ai/assets/ui-theme.dat 已由 .gitignore 排除，只允许出现在本地安装包里。
这是防随手翻看的轻量混淆，不是加密保护。
"""
import base64
import json
import os
import sys
from pathlib import Path

root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(root / "src"))
from tripo_max_ai.proxy_runtime import _BUNDLE_KEY, _bundled_subscription  # noqa: E402

target = root / "src" / "tripo_max_ai" / "assets" / "ui-theme.dat"

url = ""
if len(sys.argv) > 1:
    url = sys.argv[1].strip()
if not url:
    url = os.environ.get("TRIPOMAXAI_SUBSCRIPTION_URL", "").strip()
if not url:
    if os.name == "nt":
        base = Path(os.environ.get("LOCALAPPDATA") or (Path.home() / "AppData" / "Local"))
        config = base / "TripoMaxAI" / "proxy.json"
    else:
        config = Path.home() / ".config" / "tripomaxai" / "proxy.json"
    try:
        value = json.loads(config.read_text(encoding="utf-8")).get("subscription_url", "")
        url = value.strip() if isinstance(value, str) else ""
    except Exception:
        url = ""

if not url.startswith(("http://", "https://")):
    sys.exit("没有可用的订阅地址：设置参数 / TRIPOMAXAI_SUBSCRIPTION_URL / 本机 proxy.json")

raw = url.encode("utf-8")
masked = bytes(byte ^ _BUNDLE_KEY[i % len(_BUNDLE_KEY)] for i, byte in enumerate(raw))
blob = base64.urlsafe_b64encode(masked).decode("ascii")
target.parent.mkdir(parents=True, exist_ok=True)
target.write_text(blob + "\n", encoding="ascii")

if _bundled_subscription() != url:
    sys.exit("回读解码不一致，生成失败")
print("generated:", target.relative_to(root).as_posix(), "| bytes:", target.stat().st_size)
print("decode roundtrip: ok")
print("plaintext url written into source: no")
