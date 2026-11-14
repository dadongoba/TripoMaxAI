"""Studio command boundary. No guessed endpoints, credentials or network side effects."""
from dataclasses import dataclass
from typing import Any, Mapping, Protocol

ACTIONS = frozenset({
    "session.status", "session.login", "history.list", "task.get", "asset.download",
    "assets.list", "project.history", "asset.export_limits", "prompt.enhance",
    "input.upload", "image.generate", "model.generate", "parts.segment",
    "parts.complete", "mesh.retopology", "mesh.uv", "texture.generate",
    "texture.repaint", "texture.upscale", "texture.pbr", "rig.generate",
    "animation.generate",
})
# Mutations are not retried by this layer. A timeout must be reconciled by task ID.
MUTATIONS = ACTIONS - {"session.status", "history.list", "task.get", "asset.download",
    "assets.list", "project.history", "asset.export_limits", "prompt.enhance"}

class StudioUnavailable(RuntimeError):
    pass

class StudioTransport(Protocol):
    """Implemented by a separate, authenticated Studio session worker.

    Secrets remain inside that worker. Payloads/results contain business data only.
    This is an internal integration contract, NOT a discovered Studio web API.
    """
    def call(self, region: str, action: str, payload: Mapping[str, Any]) -> Mapping[str, Any]: ...

@dataclass(frozen=True)
class StudioCapability:
    action: str
    region: str
    evidence: str  # Reference to a reviewed, redacted protocol record.
    verified: bool = False

class StudioChannel:
    def __init__(self, region="ov", transport=None, capabilities=()):
        if region not in {"cn", "ov"}:
            raise ValueError("Studio region must be cn or ov")
        self.region = region
        self.transport = transport
        self._capabilities = {}
        for item in capabilities:
            if item.action not in ACTIONS or item.region not in {"cn", "ov"}:
                raise ValueError("Unknown Studio capability")
            if item.verified and not item.evidence.strip():
                raise ValueError("Verified capability requires protocol evidence")
            self._capabilities[(item.region, item.action)] = item

    def capabilities(self):
        return {action: bool(self.transport is not None and
                self._capabilities.get((self.region, action)) and
                self._capabilities[(self.region, action)].verified)
                for action in sorted(ACTIONS)}

    def call(self, action, payload=None):
        if action not in ACTIONS:
            raise ValueError("Unknown Studio action")
        if not self.capabilities()[action]:
            raise StudioUnavailable("Studio 操作尚未接入并确认：" + action)
        # Exactly one dispatch. No API fallback, hidden retries or login inference.
        return self.transport.call(self.region, action, dict(payload or {}))
