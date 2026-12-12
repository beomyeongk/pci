import os
from dotenv import load_dotenv
from datetime import datetime
from zoneinfo import ZoneInfo
from string import Template

# Load .env
load_dotenv()

# Load system prompt template
with open('.system_prompt', 'r', encoding='utf-8') as f:
    _SYSTEM_PROMPT_TEMPLATE = Template(f.read())


def get_system_prompt() -> str:
    current_dttm = datetime.now(ZoneInfo("Asia/Seoul")).strftime("%Y-%m-%dT%H:%M")
    return _SYSTEM_PROMPT_TEMPLATE.safe_substitute(current_dttm=current_dttm)


SYSTEM_PROMPT = get_system_prompt()

MODEL_NAME = os.getenv("MODEL_NAME", "/data/model/gemma-4-31B-it")
MAX_TOKENS = int(os.getenv("MAX_TOKENS", "3600"))
TEMPERATURE = float(os.getenv("TEMPERATURE", "1.1"))
TOP_P = float(os.getenv("TOP_P", "0.95"))
TOP_K = int(os.getenv("TOP_K", "64"))
THINKING_BUDGET = int(os.getenv("THINKING_BUDGET", "200"))
VISION_TOKEN_BUDGET = int(os.getenv("VISION_TOKEN_BUDGET", "1120"))
VIDEO_VISION_TOKEN_BUDGET = int(os.getenv("VIDEO_VISION_TOKEN_BUDGET", "140"))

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
