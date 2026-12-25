"""Cleanup and styling for Hannah's replies: labels, sentence trimming, Telegram HTML, and styled text."""

import html
import json
import re

NAME_PATTERN = re.compile(r"\bh+a+n+a*h+\b", re.IGNORECASE)

# Labels and notes the model sometimes copies from its own input.
_LABEL_PREFIX = re.compile(rf"^\s*(?:{NAME_PATTERN.pattern})\s*[:：\-–]\s*", re.IGNORECASE)
_NOTE_PREFIX = re.compile(
    r"^\s*\[(?:Group chat|Telegram group|The user is replying)[^\]]*\]\s*", re.IGNORECASE
)
_SENTENCE_END = re.compile(r"[.!?…]+[)\]\x22\x27]*(?=\s|$)")

# Style markers the model can write (or the style_text tool produces), converted to Telegram HTML.
_BOLD = re.compile(r"\*{1,2}([^*\n]+?)\*{1,2}")
_ITALIC = re.compile(r"(?<!\w)_([^_\n]+?)_(?!\w)")
_CODE = re.compile(r"`([^`\n]+?)`")

STYLE_MARKERS = {
    "bold": "*{}*",
    "italic": "_{}_",
    "code": "`{}`",
}

STYLE_TOOL = {
    "type": "function",
    "function": {
        "name": "style_text",
        "description": (
            "Style a short word or phrase in your reply. Use bold for emphasis, italic for a soft tone, "
            "code for a monospace look, or fancy for a decorative font. Use it rarely; most replies need no styling."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "text": {"type": "string", "description": "The word or phrase to style"},
                "style": {"type": "string", "enum": ["bold", "italic", "code", "fancy"]},
            },
            "required": ["text", "style"],
        },
    },
}


def clean_reply(text: str) -> str:
    """Remove copied labels and internal notes so only Hannah's words are sent."""
    text = text.strip()
    for _ in range(3):
        before = text
        text = _NOTE_PREFIX.sub("", text)
        text = _LABEL_PREFIX.sub("", text)
        if text == before:
            break
    return text.strip()


def trim_to_whole_sentence(text: str) -> str:
    """Cut a cut-off reply back to its last complete sentence, so it never ends mid-thought."""
    ends = list(_SENTENCE_END.finditer(text))
    if not ends:
        return text
    return text[: ends[-1].end()].rstrip()


def to_telegram_html(text: str) -> str:
    """Escape the reply for Telegram's HTML mode and convert style markers to HTML tags."""
    escaped = html.escape(text, quote=False)
    escaped = _BOLD.sub(r"<b>\1</b>", escaped)
    escaped = _ITALIC.sub(r"<i>\1</i>", escaped)
    return _CODE.sub(r"<code>\1</code>", escaped)


def fancy_text(text: str) -> str:
    """Decorative Unicode bold-sans font for letters and digits; other characters are unchanged."""
    out = []
    for ch in text:
        if "A" <= ch <= "Z":
            out.append(chr(0x1D5D4 + ord(ch) - ord("A")))
        elif "a" <= ch <= "z":
            out.append(chr(0x1D5EE + ord(ch) - ord("a")))
        elif "0" <= ch <= "9":
            out.append(chr(0x1D7EC + ord(ch) - ord("0")))
        else:
            out.append(ch)
    return "".join(out)


def run_style_tool(arguments: str) -> str:
    """Apply the style the model asked for and return text it can place in its reply."""
    try:
        args = json.loads(arguments or "{}")
        text = str(args["text"])[:200]
        style = args["style"]
    except (ValueError, KeyError, TypeError):
        return "Error: style_text needs a text and a style."
    if style == "fancy":
        return fancy_text(text)
    if style in STYLE_MARKERS:
        return STYLE_MARKERS[style].format(text)
    return "Error: unknown style."
