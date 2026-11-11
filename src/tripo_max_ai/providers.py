"""Explicit Tripo HTTP operations; no automatic POST retries or background billing."""
from __future__ import annotations

import json
import re
import urllib.error
import urllib.parse
import urllib.request

from .domain import WorkflowError
from .account import REGIONS, resolve_credential


class SubmissionUnknown(WorkflowError):
    pass


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


class TripoClient:
    BASE = "https://api.tripo3d.ai/v2/openapi"

    def __init__(self, key, transport=None, region=None):
        self._key, self.region = resolve_credential(key, region)
        self.BASE = REGIONS[self.region]["v2"]
        self._transport = transport or urllib.request.build_opener(NoRedirect()).open

    def request(self, method, path, body=None):
        if not re.fullmatch(r"/(user/balance|task(?:/[A-Za-z0-9_-]+)?)", path):
            raise WorkflowError("不允许的 API 路径")
        request = urllib.request.Request(self.BASE + path, data=json.dumps(body).encode() if body is not None else None, headers={"Authorization": "Bearer " + self._key, "Content-Type": "application/json"}, method=method)
        try:
            with self._transport(request, timeout=30) as response:
                raw = response.read(4 * 1024 * 1024 + 1)
                if len(raw) > 4 * 1024 * 1024:
                    raise WorkflowError("API 响应超过限制")
                result = json.loads(raw)
                if not isinstance(result, dict):
                    raise ValueError("Malformed API response")
                if result.get("code") != 0 or not isinstance(result.get("data"), dict):
                    raise WorkflowError("Tripo 返回失败，错误码: " + str(result.get("code", "unknown")))
                return result["data"]
        except urllib.error.HTTPError as exc:
            if method == "POST" and exc.code >= 500:
                raise SubmissionUnknown("服务器异常，提交结果未知；不能自动重发") from None
            raise WorkflowError("Tripo HTTP " + str(exc.code)) from None
        except (urllib.error.URLError, TimeoutError, OSError, ValueError, KeyError):
            if method == "POST":
                raise SubmissionUnknown("提交结果未知；请核对原任务，不要自动重新提交") from None
            raise WorkflowError("请求失败，可重试查询；未重新提交生成") from None

    def balance(self):
        return self.request("GET", "/user/balance")

    def task(self, task_id):
        if not re.fullmatch(r"[A-Za-z0-9_-]+", task_id):
            raise WorkflowError("无效 task ID")
        return self.request("GET", "/task/" + task_id)

    def create_text(self, prompt, model_version=None):
        prompt = prompt.strip()
        if not prompt or len(prompt) > 1024:
            raise WorkflowError("生成描述需为 1–1024 字符")
        body = {"type": "text_to_model", "prompt": prompt}
        if model_version:
            body["model_version"] = model_version
        result = self.request("POST", "/task", body)
        task_id = result.get("task_id")
        if not task_id:
            raise SubmissionUnknown("服务未返回任务 ID，不能自动重发")
        return task_id
