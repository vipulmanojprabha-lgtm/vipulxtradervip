
import os
import sqlite3
import logging
import threading
from urllib.parse import urlparse

from dotenv import load_dotenv
from flask import Flask, jsonify

from telegram import (
    Update,
    InlineKeyboardButton,
    InlineKeyboardMarkup
)

from telegram.ext import (
    ApplicationBuilder,
    CommandHandler,
    CallbackQueryHandler,
    MessageHandler,
    ChatJoinRequestHandler,
    ChatMemberHandler,
    ContextTypes,
    filters
)

# ---------------- CONFIGURATION ----------------

load_dotenv()

TOKEN = os.getenv("BOT_TOKEN")
CHANNEL_ID = int(os.getenv("CHANNEL_ID", "0"))

DB = "vipul_bot.db"

logging.basicConfig(
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    level=logging.INFO
)

DEFAULTS = {
    "welcome": "Hey {name}! ❤️\n\nWelcome to our Telegram Community! 🎉",
    "leave": "अरे भाई, चैनल क्यों Leave कर दिया? 😂❤️\n\nएक बार फिर Rejoin करो! 🔥",
    "channel": "https://t.me/YourChannel",
    "register": "https://example.com/register",
    "panel": "https://example.com/panel",
    "contact": "https://t.me/YourUsername"
}


# ---------------- RENDER WEB SERVER ----------------

web_app = Flask(__name__)


@web_app.route("/")
def home():
    return "VIPUL TELEGRAM BOT IS RUNNING! ❤️", 200


@web_app.route("/health")
def health():
    return jsonify({
        "status": "online",
        "bot": "VIPUL BOT"
    }), 200


def run_web_server():
    port = int(os.environ.get("PORT", 10000))

    web_app.run(
        host="0.0.0.0",
        port=port,
        threaded=True,
        use_reloader=False
    )


# ---------------- DATABASE ----------------

def database():
    return sqlite3.connect(DB, timeout=30)


def setup():
    with database() as con:

        con.execute("""
            CREATE TABLE IF NOT EXISTS settings (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL
            )
        """)

        con.execute("""
            CREATE TABLE IF NOT EXISTS members (
                user_id INTEGER PRIMARY KEY,
                name TEXT,
                username TEXT,
                joins INTEGER DEFAULT 0,
                leaves INTEGER DEFAULT 0
            )
        """)

        con.execute("""
            CREATE TABLE IF NOT EXISTS history (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER,
                event TEXT,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)

        for key, value in DEFAULTS.items():
            con.execute(
                "INSERT OR IGNORE INTO settings VALUES (?, ?)",
                (key, value)
            )


def get_setting(key):
    with database() as con:
        row = con.execute(
            "SELECT value FROM settings WHERE key=?",
            (key,)
        ).fetchone()

    return row[0] if row else DEFAULTS[key]


def set_setting(key, value):
    with database() as con:
        con.execute(
            "INSERT OR REPLACE INTO settings VALUES (?, ?)",
            (key, value)
        )


def record(user, event):
    with database() as con:

        con.execute("""
            INSERT INTO members(user_id, name, username)
            VALUES (?, ?, ?)
            ON CONFLICT(user_id) DO UPDATE SET
                name=excluded.name,
                username=excluded.username
        """, (
            user.id,
            user.full_name,
            user.username or ""
        ))

        column = "joins" if event == "JOIN" else "leaves"

        con.execute(
            f"UPDATE members SET {column}={column}+1 WHERE user_id=?",
            (user.id,)
        )

        con.execute(
            "INSERT INTO history(user_id,event) VALUES (?,?)",
            (user.id, event)
        )


# ---------------- ADMIN VERIFICATION ----------------

async def is_channel_admin(context, user_id):
    try:
        member = await context.bot.get_chat_member(
            CHANNEL_ID,
            user_id
        )

        return member.status in ("administrator", "creator")

    except Exception as e:
        logging.warning("Admin verification failed: %s", e)
        return False


# ---------------- ADMIN MENU ----------------

def admin_keyboard():
    return InlineKeyboardMarkup([
        [
            InlineKeyboardButton(
                "💬 Welcome Message",
                callback_data="edit_welcome"
            )
        ],
        [
            InlineKeyboardButton(
                "🚪 Leave Message",
                callback_data="edit_leave"
            )
        ],
        [
            InlineKeyboardButton(
                "✈️ Main Telegram Link",
                callback_data="edit_channel"
            )
        ],
        [
            InlineKeyboardButton(
                "🎮 Prediction Panel Link",
                callback_data="edit_panel"
            )
        ],
        [
            InlineKeyboardButton(
                "📝 Registration Link",
                callback_data="edit_register"
            )
        ],
        [
            InlineKeyboardButton(
                "👤 Contact Username",
                callback_data="edit_contact"
            )
        ],
        [
            InlineKeyboardButton(
                "📊 Statistics",
                callback_data="stats"
            )
        ]
    ])


async def admin(update, context):
    user = update.effective_user

    if not await is_channel_admin(context, user.id):
        await update.effective_message.reply_text(
            "⛔ ACCESS DENIED\n\n"
            "Only Main Channel Admins can use this panel."
        )
        return

    await update.effective_message.reply_text(
        "👑 VIPUL BOT ADMIN PANEL\n\n"
        "Welcome! Select what you want to edit:",
        reply_markup=admin_keyboard()
    )


# ---------------- EDIT SETTINGS ----------------

EDIT_NAMES = {
    "welcome": "Welcome Message",
    "leave": "Leave Message",
    "channel": "Main Telegram Channel Link",
    "panel": "Prediction Panel Link",
    "register": "Registration Link",
    "contact": "Contact Username"
}


async def buttons(update, context):
    query = update.callback_query
    await query.answer()

    user = query.from_user

    if not await is_channel_admin(context, user.id):
        await query.edit_message_text(
            "⛔ You are not a Channel Admin."
        )
        return

    data = query.data

    if data.startswith("edit_"):
        key = data.replace("edit_", "", 1)

        if key not in EDIT_NAMES:
            return

        context.user_data["editing"] = key

        await query.message.reply_text(
            f"✏️ EDIT {EDIT_NAMES[key]}\n\n"
            "अपना नया Text या Link भेजें:\n\n"
            "Current Value:\n" + get_setting(key)
            + "\n\nCancel करने के लिए /cancel भेजें."
        )

    elif data == "stats":

        with database() as con:

            users = con.execute(
                "SELECT COUNT(*) FROM members"
            ).fetchone()[0]

            joins = con.execute(
                "SELECT COUNT(*) FROM history WHERE event='JOIN'"
            ).fetchone()[0]

            leaves = con.execute(
                "SELECT COUNT(*) FROM history WHERE event='LEAVE'"
            ).fetchone()[0]

        await query.message.reply_text(
            "📊 BOT STATISTICS\n\n"
            f"👥 Users: {users}\n"
            f"📩 Join Requests: {joins}\n"
            f"🚪 Leaves: {leaves}"
        )


# ---------------- SAVE EDIT ----------------

async def save_edit(update, context):
    key = context.user_data.get("editing")

    if not key:
        return

    user = update.effective_user

    if not await is_channel_admin(context, user.id):
        context.user_data.pop("editing", None)

        await update.message.reply_text(
            "⛔ Admin access required."
        )
        return

    value = update.message.text.strip()

    if not value:
        await update.message.reply_text(
            "Empty value not allowed."
        )
        return

    if key in ("channel", "panel", "register", "contact"):

        parsed = urlparse(value)

        if (
            parsed.scheme != "https"
            or not parsed.netloc
        ):
            await update.message.reply_text(
                "❌ कृपया सही HTTPS URL भेजें।\n"
                "उदाहरण: https://t.me/username"
            )
            return

    set_setting(key, value)

    context.user_data.pop("editing", None)

    await update.message.reply_text(
        f"✅ {EDIT_NAMES[key]} Successfully Updated!\n\n"
        "New Setting:\n" + value,
        reply_markup=admin_keyboard()
    )


async def cancel(update, context):
    context.user_data.pop("editing", None)

    await update.message.reply_text(
        "❎ Editing cancelled."
    )


# ---------------- INLINE URL BUTTONS ----------------

def get_buttons():
    return InlineKeyboardMarkup([
        [
            InlineKeyboardButton(
                "✈️ JOIN TELEGRAM CHANNEL",
                url=get_setting("channel")
            )
        ],
        [
            InlineKeyboardButton(
                "📝 REGISTER NOW",
                url=get_setting("register")
            )
        ],
        [
            InlineKeyboardButton(
                "🎮 OPEN YOUR PANEL",
                url=get_setting("panel")
            )
        ],
        [
            InlineKeyboardButton(
                "💬 CONTACT VIPUL",
                url=get_setting("contact")
            )
        ]
    ])


# ---------------- WELCOME / JOIN REQUEST ----------------

async def join_request(update, context):
    request = update.chat_join_request
    user = request.from_user

    record(user, "JOIN")

    text = get_setting("welcome").replace(
        "{name}", user.first_name
    )

    try:
        await context.bot.send_message(
            chat_id=request.user_chat_id,
            text=text,
            reply_markup=get_buttons()
        )

    except Exception as e:
        logging.warning(
            "Welcome DM failed: %s",
            e
        )


# ---------------- LEAVE ----------------

def status(member):
    if member.status == "restricted":
        return "member" if member.is_member else "left"

    return member.status


async def member_update(update, context):
    change = update.chat_member

    old = status(change.old_chat_member)
    new = status(change.new_chat_member)

    if old not in ("member", "administrator", "creator"):
        return

    if new != "left":
        return

    user = change.new_chat_member.user

    record(user, "LEAVE")

    text = get_setting("leave").replace(
        "{name}", user.first_name
    )

    try:
        await context.bot.send_message(
            chat_id=user.id,
            text=text,
            reply_markup=get_buttons()
        )

    except Exception as e:
        logging.warning(
            "Leave DM failed: %s",
            e
        )


# ---------------- START COMMAND ----------------

async def start(update, context):
    await update.message.reply_text(
        "Welcome to VIPUL BOT! ❤️\n\n"
        "Admin access के लिए /admin भेजें."
    )


# ---------------- MAIN ----------------

def main():

    if not TOKEN or not CHANNEL_ID:
        raise ValueError(
            "Configure BOT_TOKEN and CHANNEL_ID"
        )

    setup()

    # Start HTTP server for Render
    server_thread = threading.Thread(
        target=run_web_server,
        daemon=True
    )

    server_thread.start()

    # Start Telegram bot
    app = ApplicationBuilder().token(TOKEN).build()

    app.add_handler(
        CommandHandler("start", start)
    )

    app.add_handler(
        CommandHandler("admin", admin)
    )

    app.add_handler(
        CommandHandler("cancel", cancel)
    )

    app.add_handler(
        CallbackQueryHandler(buttons)
    )

    app.add_handler(
        MessageHandler(
            filters.TEXT & ~filters.COMMAND,
            save_edit
        )
    )

    app.add_handler(
        ChatJoinRequestHandler(
            join_request,
            chat_id=CHANNEL_ID
        )
    )

    app.add_handler(
        ChatMemberHandler(
            member_update,
            ChatMemberHandler.CHAT_MEMBER,
            chat_id=CHANNEL_ID
        )
    )

    print("VIPUL BOT STARTED!")
    print("VIPUL WEB SERVER STARTED!")

    app.run_polling(
        allowed_updates=Update.ALL_TYPES
    )


if __name__ == "__main__":
    main()
