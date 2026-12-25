"""Hannah: a cute, friendly AI chat character for Telegram, powered by Groq.

Message content is never logged.
Works in private chats and groups. In groups, Hannah replies only when someone replies
to her message, mentions her @username, or says her name.
Each person has a short private history per chat. Each group has its own shared history,
built only from messages addressed to Hannah.
"""

import asyncio
import logging
import os
import random
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

from telegram import (
    BotCommand,
    BotCommandScopeAllChatAdministrators,
    BotCommandScopeAllGroupChats,
    BotCommandScopeAllPrivateChats,
    BotCommandScopeDefault,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    Message,
    ReactionTypeEmoji,
    Update,
)
from telegram.constants import ChatAction, ChatType, ParseMode
from telegram.error import BadRequest
from telegram.ext import (
    Application,
    CallbackQueryHandler,
    CommandHandler,
    ContextTypes,
    MessageHandler,
    filters,
)

from config import (
    BOT_DESCRIPTION,
    BOT_SHORT_DESCRIPTION,
    GROQ_MODEL,
    GROUP_HISTORY_LIMIT,
    MAX_HISTORY,
    STICKER_PACKS,
    STORE_PATH,
    WELCOME_VIDEO_PATH,
)
from formatting import NAME_PATTERN, to_telegram_html
from llm import ask_hannah, build_messages
from memory import make_group_key, make_key, store
from persona import WELCOME_MESSAGE
import stats

# Logs contain only events and IDs, never message text.
logging.basicConfig(
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    level=logging.INFO,
)
log = logging.getLogger("hannah")
logging.getLogger("httpx").setLevel(logging.WARNING)

FALLBACK_REPLY = "Hannah thodi si dizzy ho gayi... 🥺 Ek baar phir se bologe? 💕"
EMPTY_REPLY = "hmm bol na... main sun rahi hu 👀"

STICKER_POOL: list[str] = []

# Messages Hannah answers with a sticker alone, without calling Groq.
MEDIA_FILTER = (
    filters.Sticker.ALL
    | filters.ANIMATION
    | filters.AUDIO
    | filters.VOICE
    | filters.VIDEO
    | filters.VIDEO_NOTE
    | filters.PHOTO
    | filters.Document.ALL
)
MEDIA_ATTRIBUTES = (
    "sticker", "animation", "audio", "voice", "video", "video_note", "photo", "document",
)


def is_media_only(message: Message) -> bool:
    """True when a message carries media (sticker, GIF, music, photo...) and no text or caption."""
    if (message.text or message.caption or "").strip():
        return False
    return any(getattr(message, name, None) for name in MEDIA_ATTRIBUTES)


def remember_name(conv: dict, update: Update) -> None:
    """Refresh the person's Telegram name on every message so replies stay personal."""
    user = update.effective_user
    if user and user.first_name:
        conv["name"] = user.first_name
        conv["full_name"] = user.full_name


def quoted_context(message: Message, bot_id: int) -> str:
    """If the user replied to a specific message, tell Hannah what it said so she knows what they mean."""
    replied = message.reply_to_message
    if replied is None or replied.from_user is None:
        return ""
    quoted = (replied.text or replied.caption or "").strip()
    if not quoted:
        return ""
    if replied.from_user.id == bot_id:
        who = "your own earlier message"
    else:
        who = f"a message from {replied.from_user.first_name}"
    return f'[The user is replying to {who}: "{quoted[:300]}"]\n'


def should_respond(update: Update, context: ContextTypes.DEFAULT_TYPE, text: str) -> bool:
    """Private chats: always respond. Groups: only when replied to, @mentioned, or called by name."""
    chat = update.effective_chat
    if chat.type == ChatType.PRIVATE:
        return True
    message = update.effective_message
    replied_to_bot = (
        message.reply_to_message is not None
        and message.reply_to_message.from_user is not None
        and message.reply_to_message.from_user.id == context.bot.id
    )
    bot_username = context.bot.username
    mentioned = bool(bot_username) and f"@{bot_username}".lower() in text.lower()
    return replied_to_bot or mentioned or bool(NAME_PATTERN.search(text))


async def send_reply(message: Message, text: str, **kwargs) -> None:
    """Reply threaded under the user's message.

    If the original message was deleted, the reply goes to the chat instead.
    If Telegram rejects the formatting, the reply is sent as plain text.
    """
    formatted = to_telegram_html(text)
    for send in (message.reply_text, message.chat.send_message):
        try:
            await send(formatted, parse_mode=ParseMode.HTML, **kwargs)
            return
        except BadRequest:
            continue
    await message.chat.send_message(text, **kwargs)


async def send_media_sticker(message: Message, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Reply to a media-only message with a random sticker from the pool. Nothing is stored."""
    if not STICKER_POOL:
        return
    try:
        await message.reply_sticker(random.choice(STICKER_POOL))
    except Exception as exc:
        log.info("Media sticker reply failed: %s", type(exc).__name__)


# ---------- Handlers ----------


async def start_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    user = update.effective_user
    if user is None or update.message is None:
        return

    key = make_key(update.effective_chat.id, user.id)

    async with store.lock(key):
        conv = store.get(key)
        remember_name(conv, update)
        await asyncio.to_thread(store.save)

    # Random animated reaction
    try:
        await asyncio.sleep(random.uniform(1, 6))

        random_emoji = random.choice([
            "🍑",
            "❤️",
            "🫦",
            "👀",
            "👾",
            "🍌",
            "😽",
            "🌚",
            "🌝",
            "💅",
            "👅",
            "💋",
            "💦",
            "🥰",
        ])

        await context.bot.set_message_reaction(
            chat_id=update.effective_chat.id,
            message_id=update.message.message_id,
            reaction=[
                ReactionTypeEmoji(emoji=random_emoji)
            ],
            is_big=True,
        )

    except Exception as exc:
        log.info(
            "Start reaction unavailable: %s",
            type(exc).__name__
        )

    welcome = WELCOME_MESSAGE.format(mention=user.mention_html())
    try:
        with WELCOME_VIDEO_PATH.open("rb") as video:
            await update.message.reply_animation(
                animation=video,
                caption=welcome,
                parse_mode=ParseMode.HTML,
                connect_timeout=30,
                read_timeout=60,
                write_timeout=120,
                pool_timeout=30,
            )
    except Exception as exc:
        log.warning("Welcome video unavailable, sending text: %s", type(exc).__name__)
        await update.message.reply_text(welcome, parse_mode=ParseMode.HTML)


PING_REFRESH_DATA = "ping:refresh"


def ping_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup([[
        InlineKeyboardButton(
            stats.REFRESH_LABEL,
            callback_data=PING_REFRESH_DATA,
            api_kwargs={"style": "success"},
        )
    ]])


async def ping_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if update.message is None:
        return
    text = await stats.render_stats(context.bot, STORE_PATH)
    await update.message.reply_text(text, reply_markup=ping_keyboard())


async def ping_refresh(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    if query is None:
        return
    await query.answer()
    text = await stats.render_stats(context.bot, STORE_PATH)
    try:
        await query.edit_message_text(text, reply_markup=ping_keyboard())
    except BadRequest:
        pass  # The numbers did not change since the last refresh.


async def chat_message(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    message = update.effective_message
    user = update.effective_user
    if message is None or user is None or user.is_bot:
        return

    user_text = (message.text or message.caption or "").strip()

    # Media with no text (sticker, GIF, music, ...): reply with a sticker, no Groq call.
    if not user_text:
        if is_media_only(message) and should_respond(update, context, ""):
            await send_media_sticker(message, context)
        return

    if not should_respond(update, context, user_text):
        return

    chat = update.effective_chat
    chat_id = chat.id
    key = make_key(chat_id, user.id)
    is_group = chat.type != ChatType.PRIVATE
    group_title = (chat.title or None) if is_group else None
    group_key = make_group_key(chat_id) if is_group else None
    lock_key = group_key or key
    speaker_label = user.first_name or "Group member"

    quoted = quoted_context(message, context.bot.id)
    if is_group:
        handle = f" (@{user.username})" if user.username else ""
        model_text = f"[Group chat. Speaker: {speaker_label}{handle}.]\n" + quoted + user_text
    else:
        model_text = quoted + user_text

    # The lock covers only reading state and building the prompt. The model call runs outside it,
    # so one slow reply does not hold up the other members of the group.
    async with store.lock(lock_key):
        conv = store.get(key)
        remember_name(conv, update)
        group_context = None
        if group_key:
            group_context = store.get(group_key)
            group_context.setdefault("participants", {})[str(user.id)] = {
                "name": user.first_name,
                "full_name": user.full_name,
            }
        messages = build_messages(conv, model_text, group_title, group_context)

    try:
        await context.bot.send_chat_action(chat_id=chat_id, action=ChatAction.TYPING)
    except Exception:
        pass

    try:
        reply, send_sticker = await ask_hannah(messages)
    except Exception as exc:
        # Log the error type only, never the message text.
        log.error("Model call failed for chat %s: %s", chat_id, type(exc).__name__)
        await send_reply(message, FALLBACK_REPLY)
        return

    if not reply and (not send_sticker or not STICKER_POOL):
        reply = EMPTY_REPLY

    # Store what was actually shown, so later prompts match the conversation.
    history_reply = reply or "[Hannah sent a sticker]"
    async with store.lock(lock_key):
        conv["history"].append({"role": "user", "content": model_text})
        conv["history"].append({"role": "assistant", "content": history_reply})
        del conv["history"][:-MAX_HISTORY]
        if group_context is not None:
            group_context["history"].append({
                "role": "user",
                "speaker": speaker_label,
                "content": user_text[:1500],
            })
            group_context["history"].append({
                "role": "assistant",
                "speaker": "Hannah",
                "content": history_reply[:1500],
            })
            del group_context["history"][:-GROUP_HISTORY_LIMIT]
        await asyncio.to_thread(store.save)

    if reply:
        await send_reply(message, reply)
    if send_sticker and STICKER_POOL:
        try:
            await message.reply_sticker(random.choice(STICKER_POOL))
        except Exception as exc:
            log.info("Sticker send failed: %s", type(exc).__name__)


async def load_sticker_packs(app: Application) -> None:
    """Load sticker file IDs from the configured Telegram sticker packs."""
    global STICKER_POOL
    collected: list[str] = []
    for pack_name in STICKER_PACKS:
        try:
            sticker_set = await app.bot.get_sticker_set(pack_name)
            collected.extend(sticker.file_id for sticker in sticker_set.stickers)
            log.info("Loaded sticker pack %s (%s stickers)", pack_name, len(sticker_set.stickers))
        except Exception as exc:
            log.warning("Could not load sticker pack %s: %s", pack_name, type(exc).__name__)
    STICKER_POOL = list(dict.fromkeys(collected))
    log.info("Hannah sticker pool ready: %s stickers", len(STICKER_POOL))


async def on_error(update: object, context: ContextTypes.DEFAULT_TYPE) -> None:
    error = context.error
    log.error("Update error: %s", type(error).__name__ if error else "UnknownError")


class HealthHandler(BaseHTTPRequestHandler):
    """Answers Render's health checks. Only used when Render sets PORT (web service)."""

    def do_GET(self):
        self.send_response(200)
        self.send_header("Content-Type", "text/plain")
        self.end_headers()
        self.wfile.write(b"ok")

    def do_HEAD(self):
        # Uptime monitors often send HEAD; without this handler the server answers 501.
        self.send_response(200)
        self.send_header("Content-Type", "text/plain")
        self.end_headers()

    def log_message(self, *args):
        pass


def start_health_server() -> None:
    port = os.getenv("PORT")
    if not port:
        return
    server = HTTPServer(("0.0.0.0", int(port)), HealthHandler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    log.info("Health server listening on port %s", port)


async def set_command_menu(app: Application) -> None:
    """Rebuild the command menu on every launch so only /start is shown.

    Old menus can live in several scopes (default, private, group, admin), and a
    scoped list overrides the default one, so clear every scope before registering.
    /ping is intentionally left out of the menu; its handler still works when typed.
    """
    scopes = (
        BotCommandScopeDefault(),
        BotCommandScopeAllPrivateChats(),
        BotCommandScopeAllGroupChats(),
        BotCommandScopeAllChatAdministrators(),
    )
    for scope in scopes:
        await app.bot.delete_my_commands(scope=scope)
    await app.bot.set_my_commands([BotCommand("start", "Basic introduction")])
    log.info("Command menu reset to /start only")


async def set_profile_texts(app: Application) -> None:
    """Set the bot's bio (short description) and description from config on every launch.

    Telegram only stores text that changed, so repeating this on startup is harmless.
    An empty setting is skipped. Failures are logged and never stop startup.
    """
    try:
        if BOT_SHORT_DESCRIPTION:
            await app.bot.set_my_short_description(short_description=BOT_SHORT_DESCRIPTION[:120])
        if BOT_DESCRIPTION:
            await app.bot.set_my_description(description=BOT_DESCRIPTION[:512])
        log.info("Bot bio and description set")
    except Exception as exc:
        log.warning("Bot bio/description update failed: %s", type(exc).__name__)


async def post_init(app: Application) -> None:
    # A menu or profile failure must not stop startup or skip loading the sticker packs.
    try:
        await set_command_menu(app)
    except Exception as exc:
        log.warning("Command menu update failed: %s", type(exc).__name__)
    await set_profile_texts(app)
    await load_sticker_packs(app)


# ---------- Entry point ----------

def main() -> None:
    token = os.environ["TELEGRAM_BOT_TOKEN"]
    app = (
        Application.builder()
        .token(token)
        .concurrent_updates(True)
        .post_init(post_init)
        .build()
    )
    app.add_handler(CommandHandler("start", start_command))
    app.add_handler(CommandHandler("ping", ping_command))
    app.add_handler(CallbackQueryHandler(ping_refresh, pattern=f"^{PING_REFRESH_DATA}$"))
    app.add_handler(MessageHandler((filters.TEXT & ~filters.COMMAND) | MEDIA_FILTER, chat_message))
    app.add_error_handler(on_error)
    start_health_server()
    log.info("Hannah is awake with model %s", GROQ_MODEL)
    app.run_polling(allowed_updates=Update.ALL_TYPES, drop_pending_updates=True)


if __name__ == "__main__":
    main()
