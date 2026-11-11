"""Host-independent workflow records and conservative application rules."""
from __future__ import annotations

import hashlib
import json
import math
from dataclasses import asdict, dataclass, field
from enum import Enum
from typing import Any


class WorkflowError(RuntimeError):
    pass


class StaleTarget(WorkflowError):
    pass


class Feature(str, Enum):
    CREATE = "create"
    UV = "uv"
    TEXTURE = "texture"
    MOTION = "motion"
    PARTS = "parts"
    RETOPO = "retopology"
    REPAINT = "repaint"


LABELS = {Feature.CREATE: "AI 创建", Feature.UV: "展UV", Feature.TEXTURE: "贴图", Feature.MOTION: "动画", Feature.PARTS: "部件拆分 / 补全", Feature.RETOPO: "重拓扑", Feature.REPAINT: "局部重绘"}
STAGES = {"draft", "preparing", "input_ready", "submitting", "queued", "processing", "candidate_ready", "failed", "submission_unknown", "stopped_waiting"}
TRANSITIONS = {
    "draft": {"preparing", "submitting", "candidate_ready", "failed"},
    "preparing": {"input_ready", "failed"},
    "input_ready": {"submitting", "candidate_ready", "failed"},
    "submitting": {"queued", "failed", "submission_unknown"},
    "queued": {"processing", "input_ready", "submitting", "candidate_ready", "failed", "stopped_waiting"},
    "processing": {"queued", "input_ready", "submitting", "candidate_ready", "failed", "stopped_waiting"},
    "stopped_waiting": {"queued", "processing", "input_ready", "submitting", "candidate_ready", "failed"},
    "failed": {"preparing", "submitting", "queued", "candidate_ready"},
    "submission_unknown": {"queued", "failed"},
    "candidate_ready": {"submitting", "queued", "processing", "failed"},
}


def canonical(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)


def digest(value: Any) -> str:
    return hashlib.sha256(canonical(value).encode("utf-8")).hexdigest()


def validate_metadata(value: Any) -> None:
    """Reject credentials, executable payloads and unserializable metadata at the DB boundary."""
    banned = {"api_key", "apikey", "authorization", "password", "secret", "access_token", "refresh_token", "script", "python_code", "maxscript"}
    def walk(item):
        if isinstance(item, dict):
            for key, child in item.items():
                if not isinstance(key, str) or key.lower() in banned:
                    raise WorkflowError("任务记录不允许保存凭据或可执行代码")
                walk(child)
        elif isinstance(item, (list, tuple)):
            for child in item:
                walk(child)
        elif not isinstance(item, (str, int, float, bool, type(None))):
            raise WorkflowError("任务记录必须是纯数据")
        elif isinstance(item, float) and not math.isfinite(item):
            raise WorkflowError("输入包含非有限数值")
    walk(value)
    canonical(value)


@dataclass(frozen=True)
class Target:
    scene_epoch: str
    handles: tuple[int, ...] = ()
    names: tuple[str, ...] = ()
    fingerprint: str = ""
    kind: str = "existing_asset"

    def to_dict(self):
        return asdict(self)

    @classmethod
    def from_dict(cls, value):
        return cls(value["scene_epoch"], tuple(value.get("handles", ())), tuple(value.get("names", ())), value.get("fingerprint", ""), value.get("kind", "existing_asset"))


@dataclass(frozen=True)
class GateReport:
    allowed: bool
    reason: str
    action: str


def application_gate(feature, action, captured: Target, current: Target) -> GateReport:
    feature = Feature(feature)
    allowed = {
        Feature.CREATE: {"add_scene_objects"},
        Feature.UV: {"add_model_branch"},
        Feature.TEXTURE: {"add_textured_branch"},
        Feature.MOTION: {"import_rigged_branch"},
        Feature.PARTS: {"add_model_branch"}, Feature.RETOPO: {"add_model_branch"},
        Feature.REPAINT: {"add_textured_branch"},
    }
    if captured.scene_epoch != current.scene_epoch:
        return GateReport(False, "场景已切换，请回到原场景或新建任务", action)
    if action not in allowed[feature]:
        return GateReport(False, "此应用方式尚未通过宿主映射验证，已禁用", action)
    if feature != Feature.CREATE:
        if captured.handles != current.handles or not current.handles:
            return GateReport(False, "原目标不存在或目标集合已变化", action)
        if captured.fingerprint != current.fingerprint:
            return GateReport(False, "当前模型与提交时不同，请基于当前输入重新准备", action)
    return GateReport(True, "验证通过", action)
