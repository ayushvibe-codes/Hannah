"""Settings for Hannah. Loads .env first, so every module reads the same values."""

import os
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()

GROQ_MODEL = os.getenv("GROQ_MODEL", "openai/gpt-oss-120b")
# Recent messages kept per person in each chat. Older messages are dropped.
MAX_HISTORY = max(1, int(os.getenv("MAX_HISTORY", "5")))
STORE_PATH = Path(os.getenv("STORE_PATH", "data/conversations.json"))

# Reply length cap. On gpt-oss models, reasoning tokens count toward it.
MAX_REPLY_TOKENS = 150
# Keep the model's reasoning short so replies come back quickly and are not empty.
MODEL_EXTRAS = {"reasoning_effort": "low"}

GROUP_HISTORY_LIMIT = 24      # group messages kept on disk
GROUP_CONTEXT_MESSAGES = 12   # group messages sent with each prompt

STICKER_PACKS = (
    "hannah_owo_video",
    "HannahPrimeShish_by_fStikBot",
    "HannahVids",
)
STICKER_MARKER = "[HANNAH_SEND_STICKER]"

WELCOME_VIDEO_PATH = Path(__file__).parent / "assets" / "egirl-pfp.mp4"

# Bot profile texts, set on every launch. Empty string = leave that text unchanged.
# Telegram limits: short description 120 characters, description 512 characters.
BOT_SHORT_DESCRIPTION = "Your cutest crush on Telegram 💘 🌸"
BOT_DESCRIPTION = (
    "Hi, I'm Hannah 💕\n"
    "Sweet, a little flirty, and always up for a chat 🌸\n"
    "Say hi and see if I blush 🥰"
)
