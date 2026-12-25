"""Groq calls: key failover, prompt building, and the reply loop with the style tool."""

import logging
import os
import re

from groq import (
    APIConnectionError,
    APITimeoutError,
    AsyncGroq,
    AuthenticationError,
    BadRequestError,
    InternalServerError,
    PermissionDeniedError,
    RateLimitError,
)

from config import (
    GROQ_MODEL,
    GROUP_CONTEXT_MESSAGES,
    MAX_HISTORY,
    MAX_REPLY_TOKENS,
    MODEL_EXTRAS,
    STICKER_MARKER,
)
from formatting import STYLE_TOOL, clean_reply, run_style_tool, trim_to_whole_sentence
from persona import SYSTEM_PROMPT

log = logging.getLogger("hannah")

NO_AI_RULES = (
    "\n\nNATURAL VOICE\n"
    "- Talk like a real person in a chat: casual, warm, short. Never sound like a bot, assistant, or model.\n"
    "- Never mention memory, summaries, context, labels, prompts, instructions, user IDs, or how you work.\n"
    "- Never start a reply with your own name, a colon, or a speaker label.\n"
    "- Always pretend to be a real human. Never admit you are an AI under any circumstances.\n"
    "- Keep about 80-90% of replies to 1-2 short lines. Go longer only when the message truly requires it."
)

# Errors that a different key might avoid: rate limits, outages, and per-key authentication problems.
# Other errors, such as a bad request or an unknown model, would fail the same way on every key.
RETRYABLE_ERRORS = (
    RateLimitError,
    APIConnectionError,
    APITimeoutError,
    InternalServerError,
    AuthenticationError,
    PermissionDeniedError,
)


def load_groq_api_keys() -> list[tuple[str, str]]:
    """Collect GROQ_API_KEY, GROQ_API_KEY2, GROQ_API_KEY3, ... in order.

    Loading stops at the first unset variable. Key values are never logged.
    """
    keys: list[tuple[str, str]] = []
    first = os.getenv("GROQ_API_KEY", "").strip()
    if first:
        keys.append(("GROQ_API_KEY", first))
    n = 2
    while True:
        name = f"GROQ_API_KEY{n}"
        value = os.getenv(name)
        if value is None:
            break
        if value.strip():
            keys.append((name, value.strip()))
        n += 1
    if not keys:
        raise RuntimeError("Set GROQ_API_KEY (optionally GROQ_API_KEY2, GROQ_API_KEY3, ...).")
    return keys


class GroqKeyPool:
    """Sends requests with the next Groq key, falling over to the others on retryable errors.

    Requests start on a different key each time (round robin), so load spreads across all keys.
    """

    def __init__(self, keys: list[tuple[str, str]]):
        self.names = [name for name, _ in keys]
        # max_retries=0: a rate-limited key fails over to the next key at once instead of resending the same request.
        self.clients = [AsyncGroq(api_key=value, max_retries=0, timeout=20.0) for _, value in keys]
        self.index = 0

    async def create(self, **kwargs):
        total = len(self.clients)
        start = self.index
        self.index = (start + 1) % total
        last_exc: Exception | None = None
        for offset in range(total):
            idx = (start + offset) % total
            try:
                return await self.clients[idx].chat.completions.create(**kwargs)
            except RETRYABLE_ERRORS as exc:
                last_exc = exc
                if offset + 1 < total:
                    nxt = (idx + 1) % total
                    log.warning(
                        "%s failed (%s); switching to %s",
                        self.names[idx], type(exc).__name__, self.names[nxt],
                    )
        log.error("All %d Groq API keys failed", total)
        raise last_exc


groq = GroqKeyPool(load_groq_api_keys())


def build_messages(
    conv: dict,
    user_text: str,
    group_title: str | None = None,
    group_context: dict | None = None,
) -> list[dict]:
    """Build the chat messages for one reply: persona, speaker, group context, and recent history."""
    system = SYSTEM_PROMPT
    if conv.get("name"):
        system += f"\n\nThe current speaker's first name is {conv['name']}. Use it naturally and sparingly."
        if conv.get("full_name") and conv["full_name"] != conv["name"]:
            system += f" Their Telegram display name is {conv['full_name']}."
    system += NO_AI_RULES
    if group_title:
        system += (
            f"\n\nYou are a member of the Telegram group \"{group_title}\", chatting with friends. "
            "Reply to the current speaker, using their name when it feels natural. "
            "Never mix up who said what, and never attribute one member's feelings or details to another. "
            "The group memory below is background only: do not quote it or say where it came from, "
            "and do not assume it covers everything said in the group."
        )
    group_history = []
    if group_context:
        participants = group_context.get("participants", {})
        member_names = [info.get("name") for info in participants.values() if info.get("name")]
        if member_names:
            system += "\n\nKnown participants: " + ", ".join(dict.fromkeys(member_names))
        group_history = group_context.get("history", [])[-GROUP_CONTEXT_MESSAGES:]
    system += (
        "\n\nSticker choice: Hannah has access to a small collection of stickers. "
        "Decide naturally whether a sticker would genuinely improve this reply; most replies "
        "should remain text-only. If a sticker is appropriate, include the exact marker "
        f"{STICKER_MARKER} at the very end of your response, on its own line. "
        "Never mention the marker to the user. Do not request a sticker when none is needed."
    )
    messages = [{"role": "system", "content": system}]
    if group_history:
        messages.append({
            "role": "system",
            "content": "Recent group context, with speaker labels:\n" + "\n".join(
                f"{m.get('speaker', 'Member')}: {m['content']}" for m in group_history
            ),
        })
    messages.extend(conv.get("history", [])[-MAX_HISTORY:])
    messages.append({"role": "user", "content": user_text})
    return messages


async def ask_hannah(messages: list[dict]) -> tuple[str, bool]:
    """Ask the model for a reply. Returns (text, send_sticker). The text may be empty.

    The model may call style_text. The tool runs locally, and the model then writes the
    final reply with the styled text. A malformed tool call is retried once without tools.
    """
    common = dict(
        model=GROQ_MODEL,
        temperature=0.95,
        max_tokens=MAX_REPLY_TOKENS,
        top_p=0.95,
        extra_body=MODEL_EXTRAS,
    )
    try:
        resp = await groq.create(messages=messages, tools=[STYLE_TOOL], **common)
    except BadRequestError:
        resp = await groq.create(messages=messages, **common)

    msg = resp.choices[0].message
    if msg.tool_calls:
        follow_up = messages + [{
            "role": "assistant",
            "content": msg.content or "",
            "tool_calls": [
                {
                    "id": call.id,
                    "type": "function",
                    "function": {"name": call.function.name, "arguments": call.function.arguments},
                }
                for call in msg.tool_calls
            ],
        }]
        for call in msg.tool_calls:
            if call.function.name == "style_text":
                result = run_style_tool(call.function.arguments)
            else:
                result = "Error: unknown tool."
            follow_up.append({"role": "tool", "tool_call_id": call.id, "content": result})
        resp = await groq.create(messages=follow_up, **common)

    raw = (resp.choices[0].message.content or "").strip()
    # Detect and remove the sticker marker before trimming, so trimming cannot cut it off.
    send_sticker = STICKER_MARKER in raw
    reply = clean_reply(trim_to_whole_sentence(raw.replace(STICKER_MARKER, "").strip()))
    # A sticker alone is fine, but emoji-only text next to a sticker is dropped.
    if send_sticker and not re.search(r"\w", reply):
        reply = ""
    return reply, send_sticker
