import copy
import json
import os
import warnings
from datetime import datetime
from string import Template
from zoneinfo import ZoneInfo
from dotenv import load_dotenv

BASE_DIR = os.path.dirname(os.path.abspath(__file__))

# Load .env
load_dotenv(os.path.join(BASE_DIR, ".env"))


def _resolve_path(path_str: str) -> str:
    expanded = os.path.expanduser(path_str.strip())
    if os.path.isabs(expanded):
        return expanded
    return os.path.join(BASE_DIR, expanded)


def _deep_merge(base: dict, override: dict) -> dict:
    merged = copy.deepcopy(base)
    for key, value in override.items():
        if key in merged and isinstance(merged[key], dict) and isinstance(value, dict):
            merged[key] = _deep_merge(merged[key], value)
        else:
            merged[key] = copy.deepcopy(value)
    return merged


# Load system prompt template
_raw_system_prompt_path = os.getenv("SYSTEM_PROMPT_PATH", ".system_prompt")
SYSTEM_PROMPT_PATH = _resolve_path(_raw_system_prompt_path)
if not os.path.isfile(SYSTEM_PROMPT_PATH):
    raise FileNotFoundError(
        f"System prompt file not found: {SYSTEM_PROMPT_PATH} (SYSTEM_PROMPT_PATH={_raw_system_prompt_path!r})"
    )
with open(SYSTEM_PROMPT_PATH, "r", encoding="utf-8") as f:
    _SYSTEM_PROMPT_TEMPLATE = Template(f.read())


def get_system_prompt() -> str:
    current_dttm = datetime.now(ZoneInfo("Asia/Seoul")).strftime("%Y-%m-%dT%H:%M")
    return _SYSTEM_PROMPT_TEMPLATE.safe_substitute(current_dttm=current_dttm)


SYSTEM_PROMPT = get_system_prompt()

_VALID_TOP_LEVEL_KEYS = {"payload", "reasoning", "media", "tools", "audio_transcription"}
_VALID_REASONING_KEYS = {"enabled", "disabled"}
_VALID_MEDIA_KEYS = {"image", "video", "default"}


def _validate_vllm_config(cfg: dict, path: str) -> None:
    unknown_top = set(cfg.keys()) - _VALID_TOP_LEVEL_KEYS
    if unknown_top:
        warnings.warn(
            f"Unknown top-level key(s) in {path}: {sorted(unknown_top)} "
            f"(expected subset of {sorted(_VALID_TOP_LEVEL_KEYS)})",
            UserWarning,
            stacklevel=2,
        )

    payload_cfg = cfg.get("payload")
    if payload_cfg is not None and not isinstance(payload_cfg, dict):
        raise ValueError(f"'payload' in vLLM config must be a JSON object: {path}")

    reasoning_cfg = cfg.get("reasoning")
    if reasoning_cfg is not None:
        if not isinstance(reasoning_cfg, dict):
            warnings.warn(f"'reasoning' in {path} must be a JSON object; ignoring.", UserWarning, stacklevel=2)
        else:
            unknown_r = set(reasoning_cfg.keys()) - _VALID_REASONING_KEYS
            if unknown_r:
                warnings.warn(
                    f"Unknown key(s) in 'reasoning' of {path}: {sorted(unknown_r)} "
                    f"(expected subset of {sorted(_VALID_REASONING_KEYS)})",
                    UserWarning,
                    stacklevel=2,
                )

    media_cfg = cfg.get("media")
    if media_cfg is not None:
        if not isinstance(media_cfg, dict):
            warnings.warn(f"'media' in {path} must be a JSON object; ignoring.", UserWarning, stacklevel=2)
        else:
            unknown_m = set(media_cfg.keys()) - _VALID_MEDIA_KEYS
            if unknown_m:
                warnings.warn(
                    f"Unknown key(s) in 'media' of {path}: {sorted(unknown_m)} "
                    f"(expected subset of {sorted(_VALID_MEDIA_KEYS)})",
                    UserWarning,
                    stacklevel=2,
                )

    tools_cfg = cfg.get("tools")
    if tools_cfg is not None:
        if not isinstance(tools_cfg, (bool, dict)):
            warnings.warn(
                f"'tools' in {path} must be a boolean or JSON object; ignoring.",
                UserWarning,
                stacklevel=2,
            )
        elif isinstance(tools_cfg, dict) and "tools" in tools_cfg:
            warnings.warn(
                f"'tools.tools' in {path} is ignored to avoid overwriting runtime tool definitions.",
                UserWarning,
                stacklevel=2,
            )

    audio_cfg = cfg.get("audio_transcription")
    if audio_cfg is not None and not isinstance(audio_cfg, dict):
        warnings.warn(
            f"'audio_transcription' in {path} must be a JSON object; ignoring.",
            UserWarning,
            stacklevel=2,
        )


# Load vLLM request config
_raw_vllm_config_path = os.getenv("VLLM_CONFIG_PATH", "configs/gemma4.json")
VLLM_CONFIG_PATH = _resolve_path(_raw_vllm_config_path)
if not os.path.isfile(VLLM_CONFIG_PATH):
    raise FileNotFoundError(
        f"vLLM config file not found: {VLLM_CONFIG_PATH} (VLLM_CONFIG_PATH={_raw_vllm_config_path!r})"
    )
with open(VLLM_CONFIG_PATH, "r", encoding="utf-8") as f:
    VLLM_CONFIG = json.load(f)
if not isinstance(VLLM_CONFIG, dict):
    raise ValueError(f"vLLM config must be a JSON object: {VLLM_CONFIG_PATH}")

_validate_vllm_config(VLLM_CONFIG, VLLM_CONFIG_PATH)

_env_model_name = os.getenv("MODEL_NAME", "").strip()
_cfg_model_name = str((VLLM_CONFIG.get("payload") or {}).get("model") or "").strip()
MODEL_NAME = _env_model_name or _cfg_model_name
if not MODEL_NAME:
    raise ValueError(
        f"MODEL_NAME is not set in .env and 'payload.model' is missing in {VLLM_CONFIG_PATH}"
    )


def _is_tools_enabled(cfg: dict) -> bool:
    tools_cfg = cfg.get("tools")
    if tools_cfg is False:
        return False
    if isinstance(tools_cfg, dict) and tools_cfg.get("enabled") is False:
        return False
    return True


def build_vllm_payload(
    messages: list,
    *,
    enable_reasoning: bool = True,
    media_type: str | None = None,
    tools: list | None = None,
) -> dict:
    """Build a vLLM chat completions payload from VLLM_CONFIG."""
    base_payload = VLLM_CONFIG.get("payload")
    payload = copy.deepcopy(base_payload) if isinstance(base_payload, dict) else {}

    reasoning_cfg = VLLM_CONFIG.get("reasoning")
    if isinstance(reasoning_cfg, dict):
        branch = reasoning_cfg.get("enabled" if enable_reasoning else "disabled")
        if isinstance(branch, dict):
            payload = _deep_merge(payload, branch)

    media_cfg = VLLM_CONFIG.get("media")
    if isinstance(media_cfg, dict):
        media_key = media_type if media_type in ("image", "video") else "default"
        branch = media_cfg.get(media_key)
        if isinstance(branch, dict):
            payload = _deep_merge(payload, branch)

    if tools and _is_tools_enabled(VLLM_CONFIG):
        payload["tools"] = tools
        payload.setdefault("tool_choice", "auto")
        tools_cfg = VLLM_CONFIG.get("tools")
        if isinstance(tools_cfg, dict):
            extra_tools_cfg = {
                k: v for k, v in tools_cfg.items() if k not in ("enabled", "tools")
            }
            if extra_tools_cfg:
                payload = _deep_merge(payload, extra_tools_cfg)

    payload["model"] = MODEL_NAME
    payload["messages"] = messages
    payload["stream"] = True
    return payload


def build_audio_payload(messages: list) -> dict:
    """Build a non-streaming payload for video audio transcription."""
    payload = {
        "max_tokens": 512,
        "temperature": 0.0,
    }
    audio_cfg = VLLM_CONFIG.get("audio_transcription")
    if isinstance(audio_cfg, dict):
        payload = _deep_merge(payload, audio_cfg)

    if MODEL_NAME:
        payload["model"] = MODEL_NAME
    payload["messages"] = messages
    payload["stream"] = False
    return payload


VALID_MAX_IMAGES = {1, 2, 3, 4}
_raw_max_images = os.getenv("MAX_IMAGES", "4")
try:
    MAX_IMAGES = int(_raw_max_images)
except ValueError as e:
    raise ValueError(f"MAX_IMAGES must be one of 1, 2, 3, 4 (got {_raw_max_images!r})") from e
if MAX_IMAGES not in VALID_MAX_IMAGES:
    raise ValueError(f"MAX_IMAGES must be one of 1, 2, 3, 4 (got {MAX_IMAGES})")

MAX_VIDEOS = int(os.getenv("MAX_VIDEOS", "1"))
if MAX_VIDEOS < 1:
    raise ValueError(f"MAX_VIDEOS must be >= 1 (got {MAX_VIDEOS})")

MAX_VIDEO_MB = int(os.getenv("MAX_VIDEO_MB", "30"))
if MAX_VIDEO_MB < 1:
    raise ValueError(f"MAX_VIDEO_MB must be >= 1 (got {MAX_VIDEO_MB})")

ENABLE_VIDEO_AUDIO = os.getenv("ENABLE_VIDEO_AUDIO", "false").strip().lower() in ("1", "true", "yes", "on")

VLLM_URL = os.getenv("VLLM_URL", "http://localhost:8000/v1/chat/completions")
PORT = int(os.getenv("PORT", "8889"))

# Web Search / Tool Calling settings
SEARCH_MAX_RESULTS = int(os.getenv("SEARCH_MAX_RESULTS", "5"))
SEARCH_REGION = os.getenv("SEARCH_REGION", "kr-ko")
SEARCH_BACKEND = os.getenv("SEARCH_BACKEND", "auto")
SEARCH_TIMEOUT = int(os.getenv("SEARCH_TIMEOUT", "10"))
MAX_TOOL_ROUNDS = int(os.getenv("MAX_TOOL_ROUNDS", "3"))
