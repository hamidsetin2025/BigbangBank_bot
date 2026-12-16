import json
import os
import threading
import time
import telebot
from telebot import types

# --- تنظیمات اصلی ---
BOT_TOKEN = os.environ.get("BOT_TOKEN", "9258699681:AAHdJbs22R1bDAhmxWzr9z-TP_3Ry2mta6A").strip()

ADMIN_ID = 6202317657
STORAGE_CHANNEL_ID = -1002894769034

CHAPTERS_DB_FILE = "testbank_chapters_db.json"
USERS_DB_FILE = "users_db.json"
CHANNELS_DB_FILE = "locked_channels_db.json"

bot = telebot.TeleBot(BOT_TOKEN, parse_mode="HTML")
DB_LOCK = threading.Lock()

# وضعیت چندمرحله‌ای ادمین
UPLOAD_STATES = {}
CHANNEL_STATES = {}


# --- توابع مدیریت فایل‌های JSON ---
def load_json(filepath, default_value):
    with DB_LOCK:
        if not os.path.exists(filepath):
            save_json_unlocked(filepath, default_value)
            return json.loads(json.dumps(default_value))
        try:
            with open(filepath, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception as e:
            print(f"خطا در خواندن {filepath}: {e}")
            return json.loads(json.dumps(default_value))


def save_json_unlocked(filepath, data):
    tmp_path = f"{filepath}.tmp"
    with open(tmp_path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    os.replace(tmp_path, filepath)


def save_json(filepath, data):
    with DB_LOCK:
        save_json_unlocked(filepath, data)


def register_user(user_id):
    users = load_json(USERS_DB_FILE, [])
    uid = int(user_id)
    if uid not in users:
        users.append(uid)
        save_json(USERS_DB_FILE, users)


def get_locked_channels():
    channels = load_json(CHANNELS_DB_FILE, [])
    return channels if isinstance(channels, list) else []


def save_locked_channels(channels):
    save_json(CHANNELS_DB_FILE, channels)


def normalize_channel(raw_text):
    text = raw_text.strip()
    if text.startswith("https://t.me/"):
        text = "@" + text.replace("https://t.me/", "", 1).split("/")[0].lstrip("@")
    elif text.startswith("http://t.me/"):
        text = "@" + text.replace("http://t.me/", "", 1).split("/")[0].lstrip("@")
    elif text.startswith("@"):
        pass
    else:
        try:
            int(text)
        except ValueError:
            text = "@" + text
    return text


def channel_url(channel_item):
    ch = str(channel_item).strip()
    if ch.startswith("@"):
        return f"https://t.me/{ch[1:]}"
    if ch.startswith("-100"):
        return f"https://t.me/c/{ch[4:]}/1"
    return "https://t.me/"


# --- جوین اجباری ---
def check_force_join(user_id):
    if int(user_id) == ADMIN_ID:
        return True, []

    channels = get_locked_channels()
    not_joined = []

    for ch in channels:
        target = int(ch) if str(ch).lstrip("-").isdigit() else ch
        try:
            member = bot.get_chat_member(target, user_id)
            if member.status not in ("member", "administrator", "creator"):
                not_joined.append(ch)
        except Exception as e:
            print(f"خطا در بررسی عضویت کانال {ch}: {e}")
            not_joined.append(ch)

    return len(not_joined) == 0, not_joined


def send_force_join_message(chat_id, not_joined):
    markup = types.InlineKeyboardMarkup(row_width=1)
    for idx, ch in enumerate(not_joined, start=1):
        label = ch if str(ch).startswith("@") else f"کانال {idx}"
        markup.add(types.InlineKeyboardButton(f"📢 عضویت در {label}", url=channel_url(ch)))
    markup.add(types.InlineKeyboardButton("✅ عضو شدم، بررسی مجدد", callback_data="check_joined"))

    bot.send_message(
        chat_id,
        "⚠️ برای استفاده از ربات، ابتدا در کانال‌های زیر عضو شوید و سپس دکمه <b>«عضو شدم، بررسی مجدد»</b> را بزنید:",
        reply_markup=markup,
    )


# --- منوهای کاربری و ادمین ---
def main_menu_markup(user_id):
    markup = types.ReplyKeyboardMarkup(resize_keyboard=True)
    markup.row("📚 بانک سوال", "📊 راهنما")
    if int(user_id) == ADMIN_ID:
        markup.row("🛠 پنل ادمین")
    return markup


def admin_panel_markup():
    markup = types.InlineKeyboardMarkup(row_width=2)
    markup.add(
        types.InlineKeyboardButton("➕ اضافه کردن فایل", callback_data="admin_upload"),
        types.InlineKeyboardButton("🗑 حذف فایل", callback_data="admin_delete_file"),
    )
    markup.add(
        types.InlineKeyboardButton("📢 جوین اجباری", callback_data="admin_channels"),
        types.InlineKeyboardButton("📈 آمار ربات", callback_data="admin_stats"),
    )
    markup.add(types.InlineKeyboardButton("❌ بستن منو", callback_data="admin_close"))
    return markup


# --- دستورات کاربری ---
@bot.message_handler(commands=["start"])
def handle_start(message):
    user_id = message.from_user.id
    print(f"/start from {user_id}")
    register_user(user_id)

    joined, not_joined = check_force_join(user_id)
    if not joined:
        send_force_join_message(message.chat.id, not_joined)
        return

    bot.send_message(
        message.chat.id,
        "سلام! به ربات خوش آمدید. از منوی زیر گزینه مورد نظر را انتخاب کنید:",
        reply_markup=main_menu_markup(user_id),
    )


@bot.callback_query_handler(func=lambda call: call.data == "check_joined")
def callback_check_joined(call):
    user_id = call.from_user.id
    register_user(user_id)
    joined, not_joined = check_force_join(user_id)

    if not joined:
        bot.answer_callback_query(call.id, "❌ هنوز در همه کانال‌ها عضو نشده‌اید.", show_alert=True)
        try:
            bot.delete_message(call.message.chat.id, call.message.message_id)
        except Exception:
            pass
        send_force_join_message(call.message.chat.id, not_joined)
        return

    bot.answer_callback_query(call.id, "✅ عضویت شما تایید شد!")
    try:
        bot.delete_message(call.message.chat.id, call.message.message_id)
    except Exception:
        pass
    bot.send_message(
        call.message.chat.id,
        "✅ عضویت شما تایید شد. منوی اصلی:",
        reply_markup=main_
