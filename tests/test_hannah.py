"""Offline tests for Hannah. They use a fake Groq client, so no network or API keys are needed.

Run from the project root:  python -m unittest discover -s tests -v
"""

import json
import os
import sys
import tempfile
import types
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

# Settings must exist before the modules are imported.
_TMP = Path(tempfile.mkdtemp(prefix="hannah-tests-"))
os.environ.setdefault("TELEGRAM_BOT_TOKEN", "123:test")
os.environ.setdefault("GROQ_API_KEY", "gsk_test_1")
os.environ.setdefault("GROQ_API_KEY2", "gsk_test_2")
os.environ["STORE_PATH"] = str(_TMP / "store.json")

import httpx  # noqa: E402
from groq import BadRequestError, RateLimitError  # noqa: E402
from telegram.error import BadRequest  # noqa: E402

import bot  # noqa: E402

# Expected warnings (key failover, corrupt store) would clutter the test output.
import logging  # noqa: E402
logging.getLogger("hannah").setLevel(logging.CRITICAL)
import formatting  # noqa: E402
import llm  # noqa: E402
import memory  # noqa: E402
import stats  # noqa: E402


def _response(content, tool_calls=None):
    message = types.SimpleNamespace(content=content, tool_calls=tool_calls)
    return types.SimpleNamespace(choices=[types.SimpleNamespace(message=message)])


def _tool_call(call_id, arguments):
    return types.SimpleNamespace(
        id=call_id,
        function=types.SimpleNamespace(name="style_text", arguments=arguments),
    )


class FakeGroq:
    """Returns queued responses in order and records every request."""

    def __init__(self, script):
        self.script = list(script)
        self.requests = []

    async def create(self, **kwargs):
        self.requests.append(kwargs)
        outcome = self.script.pop(0)
        if isinstance(outcome, Exception):
            raise outcome
        return outcome


def _api_error(cls, status):
    request = httpx.Request("POST", "https://api.groq.com/openai/v1/chat/completions")
    return cls("error", response=httpx.Response(status, request=request), body=None)


class FormattingTests(unittest.TestCase):
    def test_markers_become_html_tags(self):
        self.assertEqual(
            formatting.to_telegram_html("*hi* _soft_ `x`"),
            "<b>hi</b> <i>soft</i> <code>x</code>",
        )

    def test_double_asterisk_is_bold(self):
        self.assertEqual(formatting.to_telegram_html("**yes**"), "<b>yes</b>")

    def test_user_text_is_escaped(self):
        self.assertEqual(formatting.to_telegram_html("1 < 2 & <b>x</b>"), "1 &lt; 2 &amp; &lt;b&gt;x&lt;/b&gt;")

    def test_lone_markers_and_snake_case_stay_literal(self):
        self.assertEqual(formatting.to_telegram_html("2*3 snake_case_name"), "2*3 snake_case_name")

    def test_trim_keeps_whole_sentences(self):
        self.assertEqual(formatting.trim_to_whole_sentence("one. two. thr"), "one. two.")
        self.assertEqual(formatting.trim_to_whole_sentence("no end here"), "no end here")

    def test_clean_reply_removes_copied_labels(self):
        self.assertEqual(formatting.clean_reply("Hannah: hey there"), "hey there")
        self.assertEqual(formatting.clean_reply("[Group chat. Speaker: Ana.] hi"), "hi")

    def test_fancy_and_markers(self):
        self.assertEqual(formatting.run_style_tool('{"text":"Hi 9","style":"fancy"}'),
                         "\U0001D5DB\U0001D5F6 \U0001D7F5")
        self.assertEqual(formatting.run_style_tool('{"text":"x","style":"bold"}'), "*x*")
        self.assertTrue(formatting.run_style_tool('{"text":"x","style":"nope"}').startswith("Error"))
        self.assertTrue(formatting.run_style_tool("not json").startswith("Error"))


class ReplyLoopTests(unittest.IsolatedAsyncioTestCase):
    async def _ask(self, script):
        fake = FakeGroq(script)
        original = llm.groq
        llm.groq = fake
        try:
            result = await llm.ask_hannah([{"role": "user", "content": "hi"}])
        finally:
            llm.groq = original
        return result, fake

    async def test_plain_reply_is_one_call(self):
        (reply, sticker), fake = await self._ask([_response("hello!")])
        self.assertEqual((reply, sticker), ("hello!", False))
        self.assertEqual(len(fake.requests), 1)

    async def test_sticker_marker_survives_trimming(self):
        (reply, sticker), _ = await self._ask([_response("omg yes. [HANNAH_SEND_STICKER]")])
        self.assertEqual((reply, sticker), ("omg yes.", True))

    async def test_style_tool_runs_and_model_writes_final_reply(self):
        script = [
            _response("", [_tool_call("c1", '{"text":"yes","style":"bold"}')]),
            _response("omg *yes* for real"),
        ]
        (reply, _), fake = await self._ask(script)
        self.assertEqual(reply, "omg *yes* for real")
        self.assertEqual(len(fake.requests), 2)
        self.assertIn("tools", fake.requests[0])
        self.assertNotIn("tools", fake.requests[1])
        tool_message = fake.requests[1]["messages"][-1]
        self.assertEqual(tool_message["role"], "tool")
        self.assertEqual(tool_message["content"], "*yes*")

    async def test_malformed_tool_call_is_retried_without_tools(self):
        script = [_api_error(BadRequestError, 400), _response("hey there")]
        (reply, _), fake = await self._ask(script)
        self.assertEqual(reply, "hey there")
        self.assertNotIn("tools", fake.requests[1])


class KeyPoolTests(unittest.IsolatedAsyncioTestCase):
    def _pool(self, first, second):
        pool = llm.GroqKeyPool([("GROQ_API_KEY", "a"), ("GROQ_API_KEY2", "b")])
        pool.clients = [FakeClient(first), FakeClient(second)]
        return pool

    async def test_rate_limit_fails_over_to_next_key(self):
        pool = self._pool(_api_error(RateLimitError, 429), _response("ok"))
        result = await pool.create(model="m", messages=[])
        self.assertEqual(result.choices[0].message.content, "ok")
        self.assertEqual(pool.clients[1].calls, 1)

    async def test_bad_request_is_raised_without_failover(self):
        pool = self._pool(_api_error(BadRequestError, 400), _response("ok"))
        with self.assertRaises(BadRequestError):
            await pool.create(model="m", messages=[])
        self.assertEqual(pool.clients[1].calls, 0)


class FakeClient:
    """Mimics the groq client shape: client.chat.completions.create(...)."""

    def __init__(self, outcome):
        self.outcome = outcome
        self.calls = 0
        self.chat = types.SimpleNamespace(completions=self)

    async def create(self, **kwargs):
        self.calls += 1
        if isinstance(self.outcome, Exception):
            raise self.outcome
        return self.outcome


class MemoryTests(unittest.TestCase):
    def test_store_round_trips_with_owner_only_permissions(self):
        path = _TMP / "roundtrip.json"
        store = memory.ConversationStore(path)
        store.get("user:1:2")["history"].append({"role": "user", "content": "hi"})
        store.save()
        loaded = json.loads(path.read_text(encoding="utf-8"))
        self.assertEqual(loaded["user:1:2"]["history"][0]["content"], "hi")
        self.assertEqual(path.stat().st_mode & 0o777, 0o600)

    def test_corrupt_store_is_moved_aside(self):
        path = _TMP / "corrupt.json"
        path.write_text("{not json", encoding="utf-8")
        memory.ConversationStore(path)
        self.assertFalse(path.exists())
        self.assertTrue(path.with_suffix(".corrupt").exists())

    def test_keys_are_scoped(self):
        self.assertEqual(memory.make_key(5, 7), "user:5:7")
        self.assertEqual(memory.make_group_key(-100), "group:-100")


class PromptTests(unittest.TestCase):
    def test_group_prompt_never_includes_private_history(self):
        private = {"name": "Ana", "history": [{"role": "user", "content": "SECRET-PRIVATE"}]}
        group = {"participants": {}, "history": []}
        messages = llm.build_messages(private, "hi", "Fun Group", group)
        joined = "\n".join(m["content"] for m in messages if m["role"] == "system")
        self.assertNotIn("SECRET-PRIVATE", joined)

    def test_private_prompt_limits_history(self):
        conv = {"history": [{"role": "user", "content": str(i)} for i in range(20)]}
        messages = llm.build_messages(conv, "now")
        history = [m["content"] for m in messages[1:-1]]
        self.assertEqual(history, [str(i) for i in range(20 - bot.MAX_HISTORY, 20)])


class SendReplyTests(unittest.IsolatedAsyncioTestCase):
    async def test_formatting_rejected_falls_back_to_plain_text(self):
        sent = []

        async def reply_text(text, **kwargs):
            sent.append(("reply", text, kwargs))
            raise BadRequest("can't parse entities")

        async def send_message(text, **kwargs):
            sent.append(("chat", text, kwargs))
            if kwargs.get("parse_mode"):
                raise BadRequest("can't parse entities")

        message = types.SimpleNamespace(
            reply_text=reply_text,
            chat=types.SimpleNamespace(send_message=send_message),
        )
        await bot.send_reply(message, "*hi*")
        self.assertEqual(sent[-1][1], "*hi*")
        self.assertNotIn("parse_mode", sent[-1][2])


class ChatFlowTests(unittest.IsolatedAsyncioTestCase):
    """Runs a private message through the real handler, with a fake Telegram update."""

    async def test_private_message_gets_reply_and_is_saved(self):
        from telegram.constants import ChatType

        sent = []

        async def reply_text(text, **kwargs):
            sent.append(text)

        async def send_chat_action(**kwargs):
            return None

        message = types.SimpleNamespace(
            text="hey hannah", caption=None, sticker=None, reply_to_message=None,
            reply_text=reply_text, chat=types.SimpleNamespace(send_message=reply_text),
        )
        update = types.SimpleNamespace(
            effective_message=message,
            effective_user=types.SimpleNamespace(id=42, first_name="Ana", full_name="Ana B",
                                                 is_bot=False, username=None),
            effective_chat=types.SimpleNamespace(id=999, type=ChatType.PRIVATE, title=None),
        )
        context = types.SimpleNamespace(
            bot=types.SimpleNamespace(id=1, username="hannah_bot", send_chat_action=send_chat_action)
        )
        fake = FakeGroq([_response("hi ana!")])
        original = llm.groq
        llm.groq = fake
        try:
            await bot.chat_message(update, context)
        finally:
            llm.groq = original

        self.assertEqual(sent, ["hi ana!"])
        saved = memory.store.get(memory.make_key(999, 42))
        self.assertEqual([m["role"] for m in saved["history"][-2:]], ["user", "assistant"])
        self.assertEqual(saved["history"][-1]["content"], "hi ana!")
        self.assertTrue(memory.store.path.exists())


    async def test_media_only_message_gets_sticker_without_groq(self):
        from telegram.constants import ChatType

        stickers = []

        async def reply_sticker(file_id, **kwargs):
            stickers.append(file_id)

        # A GIF with no caption: no text, so no model call.
        message = types.SimpleNamespace(
            text=None, caption=None, sticker=None, animation=types.SimpleNamespace(),
            audio=None, voice=None, video=None, video_note=None, photo=(), document=None,
            reply_to_message=None, reply_sticker=reply_sticker,
        )
        update = types.SimpleNamespace(
            effective_message=message,
            effective_user=types.SimpleNamespace(id=43, first_name="Ben", full_name="Ben C",
                                                 is_bot=False, username=None),
            effective_chat=types.SimpleNamespace(id=998, type=ChatType.PRIVATE, title=None),
        )
        context = types.SimpleNamespace(bot=types.SimpleNamespace(id=1, username="hannah_bot"))
        fake = FakeGroq([_response("must not be used")])
        original_groq, original_pool = llm.groq, bot.STICKER_POOL
        llm.groq = fake
        bot.STICKER_POOL = ["file-a"]
        try:
            await bot.chat_message(update, context)
        finally:
            llm.groq = original_groq
            bot.STICKER_POOL = original_pool

        self.assertEqual(stickers, ["file-a"])
        self.assertEqual(fake.requests, [])

    def test_media_with_caption_is_not_media_only(self):
        message = types.SimpleNamespace(
            text=None, caption="look at this", sticker=None, animation=types.SimpleNamespace(),
            audio=None, voice=None, video=None, video_note=None, photo=(), document=None,
        )
        self.assertFalse(bot.is_media_only(message))


class ProfileTextTests(unittest.IsolatedAsyncioTestCase):
    async def test_bio_and_description_are_set_from_config(self):
        calls = {}

        async def set_my_short_description(**kwargs):
            calls["short"] = kwargs

        async def set_my_description(**kwargs):
            calls["long"] = kwargs

        app = types.SimpleNamespace(bot=types.SimpleNamespace(
            set_my_short_description=set_my_short_description,
            set_my_description=set_my_description,
        ))
        await bot.set_profile_texts(app)
        self.assertEqual(calls["short"], {"short_description": bot.BOT_SHORT_DESCRIPTION})
        self.assertEqual(calls["long"], {"description": bot.BOT_DESCRIPTION})
        self.assertLessEqual(len(bot.BOT_SHORT_DESCRIPTION), 120)
        self.assertLessEqual(len(bot.BOT_DESCRIPTION), 512)

    async def test_failure_is_logged_not_raised(self):
        async def broken(**kwargs):
            raise RuntimeError("telegram down")

        app = types.SimpleNamespace(bot=types.SimpleNamespace(
            set_my_short_description=broken, set_my_description=broken,
        ))
        await bot.set_profile_texts(app)  # must not raise


class StatsTests(unittest.TestCase):
    def test_default_stats_exclude_unused_pytgcalls(self):
        self.assertNotIn("pytgcalls", stats.DEFAULT_STATS)
        self.assertEqual(stats._stat_list(None), list(stats.DEFAULT_STATS))


if __name__ == "__main__":
    unittest.main()
