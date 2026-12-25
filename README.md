<div align="center">

<img src="https://capsule-render.vercel.app/api?type=waving&color=0:ffb7d5,50:d8c7ff,100:9edcff&height=190&section=header&text=Hannah%20Bot&fontSize=54&fontColor=ffffff&fontAlignY=38&desc=A%20little%20AI%20chaos%20for%20Telegram&descAlignY=60&animation=fadeIn" alt="Hannah Bot banner" width="100%" />

<img src="https://img.shields.io/badge/Python-3.12-9bcfff?style=for-the-badge&logo=python&logoColor=white" alt="Python 3.12" />
<img src="https://img.shields.io/badge/Telegram-Bot-ffb7d5?style=for-the-badge&logo=telegram&logoColor=white" alt="Telegram bot" />
<img src="https://img.shields.io/badge/Docker-Ready-c6a8ff?style=for-the-badge&logo=docker&logoColor=white" alt="Docker ready" />
<img src="https://img.shields.io/badge/Deploy-Render-9edcff?style=for-the-badge&logo=render&logoColor=white" alt="Deploys on Render" />
<img src="https://img.shields.io/badge/Powered%20by-Groq-ffb7d5?style=for-the-badge" alt="Powered by Groq" />

<br />

<img src="https://readme-typing-svg.demolab.com?font=Nunito&weight=700&size=19&duration=2800&pause=900&color=DB8DB7&center=true&vCenter=true&width=600&lines=Short+replies%2C+big+personality+%E2%9C%A8;Hinglish%2C+English%2C+and+your+own+vibe+%F0%9F%8C%B8;Private+memory+%2B+speaker-aware+group+memory+%F0%9F%92%95" alt="Animated Hannah Bot features" />

**A cute, playful Telegram AI character powered by Groq.**

</div>

---

## 🌸 About

Hannah is a fictional, friendly AI chat character with a bubbly, anime-inspired internet aesthetic. She keeps everyday conversations natural and concise, usually replying in one or two sentences. She defaults to casual Hinglish and naturally matches the language and script used by the person chatting with her.

## ✨ Features

| Feature | What it does |
|:--|:--|
| 💬 Natural chat | Short, expressive replies instead of long, robotic messages. |
| 🌐 Language matching | Hinglish by default; adapts to the user's language and script. |
| 🧠 Personal memory | Keeps each person's most recent messages, separate within each chat. |
| 👥 Group awareness | Tracks speakers and maintains separate shared memory for each group. |
| 🔒 Memory boundaries | Never inserts a member's private-chat history into a public group reply. |
| 🎀 Simple commands | `/start` is the only command in the menu; `/ping` still works when typed. Normal chat is free-flowing. |
| ⚡ Groq-powered | Uses the Groq API for replies. |
| ❤️ Big start reaction | Reacts to `/start` with a large ❤️ reaction where Telegram supports it. |
| 🎟️ AI-picked stickers | Groq decides when a sticker would add to the conversation; Hannah can also respond to incoming stickers. |
| 🎨 Styled text | The model can bold, italicise, monospace, or fancy-font a word when it helps. |

## 🚀 Quick start

### 1. Create your environment file

```bash
cp .env.example .env
```

Add your Telegram bot token and Groq API key to `.env`:

```env
TELEGRAM_BOT_TOKEN=your_telegram_bot_token
GROQ_API_KEY=your_groq_api_key
GROQ_MODEL=openai/gpt-oss-120b
MAX_HISTORY=5
STORE_PATH=data/conversations.json
```

Keep `.env` private. Never commit API keys or bot tokens to GitHub.

### 2. Run with Docker

```bash
mkdir -p data && sudo chown -R 1000:1000 data   # the container runs as UID 1000
docker build -t hannah-bot .
docker run --env-file .env -v "$(pwd)/data:/app/data" hannah-bot
```

### 3. Or run locally

```bash
python -m venv .venv
# Linux/macOS
source .venv/bin/activate
# Windows PowerShell
# .venv\Scripts\Activate.ps1
pip install -r requirements.txt
python bot.py
```

## 👥 Group behaviour

Add Hannah to a Telegram group. By default, she responds when a member replies to one of her messages or mentions her `@username`. Calling her by her name **Hannah** (or common spellings such as Hanaah or Haaanah) also works when Telegram allows the bot to receive that message; this may require disabling Group Privacy in BotFather or making her an administrator.

- Group replies are attributed to the current speaker.
- Each group has its own shared memory and participant list.
- Shared group memory is built from direct interactions with Hannah, not by silently archiving every group message.
- A member's private-chat history is not included in group prompts.

## 🎟️ Sticker packs and reactions

Hannah loads stickers from these three public Telegram packs at startup:

- [Hannah Owo Video](https://t.me/addstickers/hannah_owo_video)
- [Hannah Prime Shish](https://t.me/addstickers/HannahPrimeShish_by_fStikBot)
- [Hannah Vids](https://t.me/addstickers/HannahVids)

When someone sends `/start`, Hannah attempts to add Telegram's large animated ❤️ reaction to that command message. Telegram clients may display the animation differently. For sticker conversations, Groq chooses whether a sticker fits; the bot does not send one on every message. If a sticker pack cannot be loaded, Hannah continues chatting normally with the packs that did load.

## 📊 /ping

`/ping` shows uptime, RAM, CPU, disk, Telegram API response time, and storage use, with a green **Refresh** button that updates the numbers in place. The bot name, the stats shown and their order, the labels, and the storage limit can all be changed through the environment variables in the configuration table. Any stat that cannot be read is shown as `N/A`.

## 🧠 Memory and privacy

Conversation text is sent to Groq to generate replies and is stored locally at `STORE_PATH` for continuity. Logs contain event information and error types, not message text. The store is written with owner-only file permissions where the host filesystem supports them.

The bot is not designed for sensitive information. Do not share passwords, payment details, private account information, or precise addresses with it. Back up `data/conversations.json` securely if you need to preserve memory between deployments.

## ⚙️ Configuration

| Variable | Default | Purpose |
|:--|:--|:--|
| `TELEGRAM_BOT_TOKEN` | Required | Token from BotFather. |
| `GROQ_API_KEY` | Required | API key for Groq. |
| `GROQ_API_KEY2`, `GROQ_API_KEY3`, ... | Optional | Backup Groq keys. If a request fails, Hannah tries the next key in order until one works or all keys are used. Add as many as needed with consecutive numbers. |
| `GROQ_MODEL` | `openai/gpt-oss-120b` | Groq model used for replies. |
| `MAX_HISTORY` | `5` | Recent messages kept per person in each chat. Older messages are dropped. |
| `STORE_PATH` | `data/conversations.json` | Persistent conversation store path. |
| `PING_TAG` | `@<bot username>♪` | Bot name shown in the `/ping` header. |
| `PING_STATS` | `uptime, ram, cpu, disk, ping, storage` | Comma-separated stats to show on `/ping`, in order. Add `pytgcalls` to show it; options: `uptime, ram, cpu, disk, pytgcalls, ping, storage`. |
| `PING_LABEL_<KEY>` | built-in labels | Label text for one stat, e.g. `PING_LABEL_UPTIME`. Keys match `PING_STATS` names, plus `HEADER`. |
| `STORAGE_LIMIT_MB` | `512` | Storage limit shown on `/ping`. |
| `DISK_PATH` | `/` | Disk checked for the `/ping` disk percentage. |
| `CPU_SAMPLE_SECONDS` | `0.3` | CPU sampling window for `/ping`. |
| `REFRESH_LABEL` | `Refresh` | Text on the `/ping` refresh button. |

## 📁 Project layout

```text
hannah-bot/
├── bot.py             # Telegram handlers and the entry point
├── llm.py             # Groq calls: key failover, prompts, and the style tool loop
├── memory.py          # Conversation store, saved to STORE_PATH
├── formatting.py      # Reply cleanup, Telegram HTML, and styled text
├── config.py          # Settings read from the environment (.env)
├── persona.py         # Hannah's personality and /start welcome message
├── stats.py           # /ping system stats and their display settings
├── tests/
│   └── test_hannah.py # Offline tests (fake Groq client, no network)
├── assets/
│   └── egirl-pfp.mp4  # Welcome video sent with /start
├── requirements.txt   # Python dependencies
├── Dockerfile         # Container setup
├── render.yaml        # Render web service configuration
├── .env.example       # Environment variable template
├── .dockerignore      # Docker build exclusions
└── .gitignore         # Git exclusions
```

Run the tests from the project root:

```bash
python -m unittest discover -s tests -v
```

## ☁️ Deploying on Render

The included `render.yaml` defines a Docker **web service** and a persistent disk mounted at `/app/data`. Hannah talks to Telegram with polling, and a small HTTP server on Render's `PORT` answers the health check at `/`. Set `TELEGRAM_BOT_TOKEN` and `GROQ_API_KEY` in the Render environment. Review the service plan and disk pricing in your Render dashboard before deploying.

## 🤝 Contributing

Bug reports and thoughtful improvements are welcome. Please never include real API keys, Telegram tokens, or private conversation data in issues or pull requests.

<div align="center">

*Made for friendly chats, silly moments, and good vibes.* 🌷

<img src="https://capsule-render.vercel.app/api?type=waving&color=0:9edcff,50:d8c7ff,100:ffb7d5&height=105&section=footer" alt="Decorative footer" width="100%" />

</div>
