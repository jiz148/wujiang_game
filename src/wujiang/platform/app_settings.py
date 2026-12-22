"""Operator defaults and the immutable settings captured for each new room."""
from __future__ import annotations

import json
import os
from dataclasses import dataclass
from pathlib import Path

from wujiang.platform.http.runtime import PROJECT_ROOT

REPLAY_OFF = "off"
REPLAY_ACTIONS = "actions"
REPLAY_FULL = "full"
REPLAY_MODES = (REPLAY_OFF, REPLAY_ACTIONS, REPLAY_FULL)
DEFAULT_REPLAY = REPLAY_FULL


def settings_path() -> Path:
    override = os.environ.get("WUJIANG_SETTINGS_PATH")
    if override:
        return Path(override)
    return PROJECT_ROOT / "var" / "app-settings.json"


_CACHE_PATH = ""
_CACHE: dict | None = None


def _read() -> dict:
    path = settings_path()
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return payload if isinstance(payload, dict) else {}


def _load() -> dict:
    global _CACHE, _CACHE_PATH
    path = str(settings_path())
    if _CACHE is None or _CACHE_PATH != path:
        _CACHE = _read()
        _CACHE_PATH = path
    return _CACHE


def _store(payload: dict) -> None:
    global _CACHE, _CACHE_PATH
    path = settings_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    _CACHE = payload
    _CACHE_PATH = str(path)


def replay_recording(preferences: dict | None = None) -> str:
    override = os.environ.get("WUJIANG_REPLAY_RECORDING", "").strip().lower()
    if override in REPLAY_MODES:
        return override
    preferred = (preferences or {}).get("replay_recording")
    value = str(preferred or _load().get("replay_recording") or DEFAULT_REPLAY).strip().lower()
    return value if value in REPLAY_MODES else DEFAULT_REPLAY


def autochess_replay_enabled(preferences: dict | None = None) -> bool:
    """Autochess fights stay unrecorded unless this is turned on."""
    override = os.environ.get("WUJIANG_AUTOCHESS_REPLAY", "").strip().lower()
    if override in {"1", "true", "yes", "on"}:
        return True
    if override in {"0", "false", "no", "off"}:
        return False
    if preferences and preferences.get("autochess_replay") is not None:
        return _as_bool_or_default(preferences["autochess_replay"], False)
    return _as_bool_or_default(_load().get("autochess_replay", False), False)


def simple_ai_enabled() -> bool:
    """True uses the bounded picker. False uses the detailed scorer in ai.py."""
    override = os.environ.get("WUJIANG_SIMPLE_AI", "").strip().lower()
    if override in {"1", "true", "yes", "on"}:
        return True
    if override in {"0", "false", "no", "off"}:
        return False
    value = _load().get("simple_ai", False)
    if isinstance(value, bool):
        return value
    text = str(value).strip().lower()
    if text in {"1", "true", "yes", "on"}:
        return True
    if text in {"0", "false", "no", "off"}:
        return False
    return False


AI_FULL = "full"
AI_SIMPLE = "simple"
AI_TENDENCY = "tendency"
AI_MODEL = "model"
AI_MODES = (AI_FULL, AI_SIMPLE, AI_TENDENCY, AI_MODEL)


def ai_decision_mode(preferences: dict | None = None) -> str:
    """full keeps the old scorer, simple is the fixed list, tendency picks an intent."""
    override = os.environ.get("WUJIANG_AI_MODE", "").strip().lower()
    if override in AI_MODES:
        return override
    stored = str(_load().get("ai_mode") or "").strip().lower()
    # Keep the existing precedence of a configured mode over the legacy
    # simple-AI switch. A personal preference cannot bypass an active switch.
    if _as_bool_or_default(os.environ.get("WUJIANG_SIMPLE_AI"), None) is None:
        preferred = (preferences or {}).get("ai_mode")
        if preferred in AI_MODES:
            return preferred
    if stored in AI_MODES:
        return stored
    return AI_SIMPLE if simple_ai_enabled() else AI_FULL


@dataclass(frozen=True, slots=True)
class RoomSettings:
    ai_mode: str
    replay_recording: str
    autochess_replay: bool

    @classmethod
    def player_defaults(cls) -> RoomSettings:
        """New player rooms ignore legacy account choices. Explicit server overrides still apply."""
        return cls.resolve({
            "ai_mode": AI_FULL,
            "replay_recording": REPLAY_OFF,
            "autochess_replay": False,
        })

    @classmethod
    def resolve(cls, preferences: dict | None = None) -> RoomSettings:
        return cls(
            ai_mode=ai_decision_mode(preferences),
            replay_recording=replay_recording(preferences),
            autochess_replay=autochess_replay_enabled(preferences),
        )

    def to_public_dict(self) -> dict:
        return {
            "replay_recording": self.replay_recording,
            "autochess_replay": self.autochess_replay,
            "simple_ai": self.ai_mode == AI_SIMPLE,
            "ai_mode": self.ai_mode,
        }


def public_settings() -> dict:
    return RoomSettings.resolve().to_public_dict()


def _as_bool_or_default(value, default: bool | None) -> bool | None:
    if isinstance(value, bool):
        return value
    text = str(value).strip().lower()
    if text in {"1", "true", "yes", "on"}:
        return True
    if text in {"0", "false", "no", "off"}:
        return False
    return default


def _as_bool(value) -> bool:
    if isinstance(value, bool):
        return value
    text = str(value).strip().lower()
    if text in {"1", "true", "yes", "on"}:
        return True
    if text in {"0", "false", "no", "off"}:
        return False
    raise ValueError("简化 AI 只能打开或关闭。")


def validated_settings_patch(patch: dict) -> dict:
    if not isinstance(patch, dict):
        raise ValueError("设置内容无效。")
    payload = {}
    if "replay_recording" in patch:
        value = str(patch.get("replay_recording") or "").strip().lower()
        if value not in REPLAY_MODES:
            raise ValueError("对战记录只能是 off、actions 或 full。")
        payload["replay_recording"] = value
    if "autochess_replay" in patch:
        enabled = _as_bool_or_default(patch.get("autochess_replay"), None)
        if enabled is None:
            raise ValueError("自走棋录像只能打开或关闭。")
        payload["autochess_replay"] = enabled
    if "ai_mode" in patch:
        mode = str(patch.get("ai_mode") or "").strip().lower()
        if mode not in AI_MODES:
            raise ValueError("AI 决策只能是 full、simple、tendency 或 model。")
        payload["ai_mode"] = mode
        payload["simple_ai"] = mode == AI_SIMPLE
    elif "simple_ai" in patch:
        enabled = _as_bool(patch.get("simple_ai"))
        payload["simple_ai"] = enabled
        payload["ai_mode"] = AI_SIMPLE if enabled else AI_FULL
    if not payload:
        raise ValueError("没有可保存的设置。")
    return payload


def update_settings(patch: dict) -> dict:
    """Update operator defaults for local tools. HTTP uses account settings."""
    _store({**_load(), **validated_settings_patch(patch)})
    return public_settings()
