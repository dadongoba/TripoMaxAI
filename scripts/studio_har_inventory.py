"""Offline HAR structure inventory. Never emits headers, values or response text.

Usage: python scripts/studio_har_inventory.py capture.har --output inventory.json
Original HAR files may contain credentials. Keep them local; share inventory only.
"""
import argparse
import base64
import json
import re
from pathlib import Path
from urllib.parse import urlsplit, parse_qsl

HOSTS = ("tripo3d.ai", "tripo3d.com")
STATIC = re.compile(r"\.(?:js|css|png|jpg|jpeg|webp|svg|ico|woff2?|ttf|map)(?:$)", re.I)
# Field names can themselves be arbitrary user data; output only identifier-like keys.
KEY = re.compile(r"^[A-Za-z_][A-Za-z0-9_.-]{0,63}$")

def safe_key(value):
    return value if isinstance(value, str) and KEY.fullmatch(value) else "{key}"

def shape(value, depth=0):
    if depth >= 6:
        return "nested"
    if isinstance(value, dict):
        return {safe_key(k): shape(v, depth+1) for k,v in list(value.items())[:80]}
    if isinstance(value, list):
        return {"type": "array", "sampleShape": shape(value[0], depth+1) if value else None}
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "boolean"
    if isinstance(value, (float, int)):
        return "number"
    return "string"

def route_shape(path):
    # ALL segments are replaced. Raw paths may embed prompts, IDs or signed tokens.
    # Preserve only segment count; route numbers correlate requests within this file.
    return "/" + "/".join("{segment}" for x in path.split("/") if x)

def inventory(document):
    output = []
    routes = {}
    for entry in document.get("log", {}).get("entries", []):
        req = entry.get("request", {})
        try:
            url = urlsplit(req.get("url", ""))
            host = (url.hostname or "").lower()
        except ValueError:
            continue
        if not any(host == h or host.endswith("."+h) for h in HOSTS):
            continue
        if STATIC.search(url.path):
            continue
        # Only official domain family is emitted, never arbitrary subdomain labels.
        family = next(h for h in HOSTS if host == h or host.endswith("."+h))
        route_key = (host, url.path)
        route_id = routes.setdefault(route_key, "route-%04d" % (len(routes)+1))
        post = req.get("postData", {})
        body_shape = None
        if "json" in post.get("mimeType", "").lower():
            try:
                body_shape = shape(json.loads(post.get("text", "")))
            except (ValueError, TypeError):
                body_shape = "unparsed"
        elif post.get("params"):
            body_shape = {safe_key(p.get("name")): "field" for p in post["params"]}
        response = entry.get("response", {})
        content = response.get("content", {})
        response_shape = None
        if "json" in content.get("mimeType", "").lower():
            try:
                raw = content.get("text", "")
                if content.get("encoding") == "base64":
                    raw = base64.b64decode(raw).decode("utf-8")
                response_shape = shape(json.loads(raw))
            except (ValueError, TypeError, UnicodeError):
                response_shape = "unparsed"
        method = req.get("method", "")
        status = response.get("status")
        output.append({"route": route_id, "domainFamily": family,
            "pathShape": route_shape(url.path),
            "method": method if method in {"GET","POST","PUT","PATCH","DELETE","HEAD","OPTIONS"} else "OTHER",
            "queryFields": sorted({safe_key(k) for k,v in parse_qsl(url.query)}),
            "requestShape": body_shape,
            "status": status if isinstance(status, int) else None,
            "responseShape": response_shape})
    return {"schemaVersion": 1, "source": "local_har_structure_only",
        "limitations": ["No actual endpoints or values retained; this is not a replayable protocol.",
                         "External upload/CDN domains are omitted.",
                         "Field names may still reveal business schema; review before sharing."],
        "entries": output}

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("har", type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    if args.har.resolve() == args.output.resolve():
        parser.error("Output must not overwrite the HAR source")
    try:
        result = inventory(json.loads(args.har.read_text(encoding="utf-8-sig")))
    except (OSError, ValueError, TypeError):
        parser.exit(2, "Cannot read HAR JSON; original content was not printed.\n")
    args.output.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print("Structure inventory written; no network requests made.")

if __name__ == "__main__":
    main()
