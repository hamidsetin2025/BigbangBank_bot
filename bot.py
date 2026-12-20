import json
import os
import tempfile
import threading
import time
from datetime import datetime
import telebot
from telebot import types

# ================= تنظیمات =================
BOT_TOKEN = os.getenv("BOT_TOKEN", "9258699681:AAEkRkN3kQIWZ1he7XsJKhxIL01PTmd7PJI")
ADMIN_ID = int(os.getenv("ADMIN_ID", "6202317657"))
STORAGE_CHANNEL = int(os.getenv("STORAGE_CHANNEL", "-1002894769034"))

USERS_DB = "users_db.json"
FILES_DB = "testbank_chapters_db.json"
LOCKS_DB = "locked_channels_db.json"
ADMINS_DB = "admins_db.json"

ALLOWED_RESTORE_FILES = {
    "users_db.json": USERS_DB,
    "testbank_chapters_db.json": FILES_DB,
    "locked_channels_db.json": LOCKS_DB,
    "admins_db.json": ADMINS_DB,
}

WELCOME_TEXT = "سلام رفیق به ربات ما خوش اومدی"

MAIN_SECTIONS = {
    "🧬 بانک تست جامع زیست": "bio_testbank",
    "⚛️ بانک تست جامع فیزیک": "phy_testbank",
    "📝 جمع‌بندی زیست": "bio_summary",
    "🧪 جمع‌بندی شیمی": "chem_summary",
}

GRADE_LABELS = {"10": "دهم", "11": "یازدهم", "12": "دوازدهم"}
STAGE_LABELS = {"stage_1": "مرحله ۱", "stage_2": "مرحله ۲", "stage_3": "مرحله ۳"}

bot = telebot.TeleBot(BOT_TOKEN, parse_mode=None)
ADMIN_STATES = {}  # {user_id: {"step": "...", "data": {...}}}
DB_LOCK = threading.Lock()


# ================= ذخیره و بازیابی امن JSON =================
def save_json(path, data):
    with DB_LOCK:
        directory = os.path.dirname(os.path.abspath(path))
        os.makedirs(directory, exist_ok=True)
        fd, tmp_path = tempfile.mkstemp(dir=directory, prefix=".tmp_", suffix=".json")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False, indent=2)
            os.replace(tmp_path, path)
        finally:
            if os.path.exists(tmp_path):
                try:
                    os.remove(tmp_path)
                except OSError:
                    pass


def load_json(path, default):
    with DB_LOCK:
        if not os.path.exists(path):
            directory = os.path.dirname(os.path.abspath(path))
            os.makedirs(directory, exist_ok=True)
            fd, tmp_path = tempfile.mkstemp(dir=directory, prefix=".tmp_", suffix=".json")
            try:
                with os.fdopen(fd, "w", encoding="utf-8") as f:
                    json.dump(default, f, ensure_ascii=False, indent=2)
                os.replace(tmp_path, path)
            finally:
                if os.path.exists(tmp_path):
                    try:
                        os.remove(tmp_path)
                    except OSError:
                        pass
            return default
        try:
            with open(path, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            return default


def normalize_catalog(data):
    if not isinstance(data, dict):
        data = {}

    bio_tb = data.get("bio_testbank")
    if not isinstance(bio_tb, dict):
        bio_tb = {}
    for g in GRADE_LABELS:
        if not isinstance(bio_tb.get(g), dict):
            bio_tb[g] = {}
    data["bio_testbank"] = bio_tb

    if not isinstance(data.get("phy_testbank"), dict):
        data["phy_testbank"] = {}

    for key in ("bio_summary", "chem_summary"):
        sec = data.get(key)
        if not isinstance(sec, dict):
            sec = {}
        for st in STAGE_LABELS:
            if not isinstance(sec.get(st), dict):
                sec[st] = {}
        data[key] = sec

    return data


def normalize_locks(data):
    """
    ساختار یکپارچه کانال‌های قفل:
    [{"chat": "-100123...", "invite_link": "https://t.me/+..."}]
    """
    if not isinstance(data, list):
        return []
    out = []
    for item in data:
        if isinstance(item, dict) and item.get("chat"):
            out.append({
                "chat": str(item["chat"]).strip(),
                "invite_link": str(item.get("invite_link", "")).strip(),
            })
        elif isinstance(item, (str, int)):
            s = str(item).strip()
            if s:
                link = f"https://t.me/{s[1:]}" if s.startswith("@") else ""
                out.append({"chat": s, "invite_link": link})
    return out


def count_catalog_files(node):
    if isinstance(node, list):
        return len(node)
    if isinstance(node, dict):
        return sum(count_catalog_files(v) for v in node.values())
    return 0


# ================= دسترسی‌ها و State =================
def get_admin_ids():
    data = load_json(ADMINS_DB, [])
    admins = {int(ADMIN_ID)}
    if isinstance(data, list):
        for x in data:
            try:
                admins.add(int(x))
            except Exception:
                pass
    return admins


def is_admin(user_id):
    return int(user_id) in get_admin_ids()


def is_super_admin(user_id):
    return int(user_id) == int(ADMIN_ID)


def set_admin_state(user_id, step, data=None):
    ADMIN_STATES[user_id] = {"step": step, "data": data or {}}


def clear_admin_state(user_id):
    ADMIN_STATES.pop(user_id, None)


# ================= کیبوردها =================
def main_menu_keyboard(user_id):
    kb = types.ReplyKeyboardMarkup(resize_keyboard=True)
    kb.row("🧬 بانک تست جامع زیست", "⚛️ بانک تست جامع فیزیک")
    kb.row("📝 جمع‌بندی زیست", "🧪 جمع‌بندی شیمی")
    if is_admin(user_id):
        kb.row("🛠 پنل ادمین")
    return kb


def admin_panel_keyboard():
    kb = types.ReplyKeyboardMarkup(resize_keyboard=True)
    kb.row("➕ افزودن فایل", "🗑 حذف فایل")
    kb.row("📢 افزودن چنل", "❌ حذف چنل")
    kb.row("↪️ فوروارد عمومی", "📣 پیام همگانی")
    kb.row("💾 بک‌آپ فوری", "📊 آمار")
    kb.row("👤 افزودن ادمین", "⬅️ بازگشت به منو")
    return kb


# ================= قفل کانال =================
def check_locked_channels(user_id):
    if is_admin(user_id):
        return []
    locks = normalize_locks(load_json(LOCKS_DB, []))
    if not locks:
        return []

    missing = []
    for entry in locks:
        ch = entry["chat"]
        try:
            chat_ref = int(ch) if ch.lstrip("-").isdigit() else ch
            member = bot.get_chat_member(chat_ref, user_id)
            if member.status in ("left", "kicked"):
                missing.append(entry)
        except Exception:
            missing.append(entry)
    return missing


def send_lock_prompt(chat_id, missing_channels):
    markup = types.InlineKeyboardMarkup()
    for i, entry in enumerate(missing_channels, 1):
        ch = entry["chat"]
        link = entry.get("invite_link", "")
        if not link and ch.startswith("@"):
            link = f"https://t.me/{ch[1:]}"
        if link:
            markup.add(types.InlineKeyboardButton(f"عضویت در کانال {i}", url=link))
    markup.add(types.InlineKeyboardButton("✅ عضو شدم، بررسی کن", callback_data="check_join"))
    bot.send_message(chat_id, "برای دسترسی به فایل‌ها، ابتدا در کانال‌های زیر عضو شو:", reply_markup=markup)


# ================= بکاپ و بازیابی =================
def send_db_backups(target_chat_id):
    sent = []
    stamp = datetime.now().strftime("%Y-%m-%d %H:%M")
    for path in (USERS_DB, FILES_DB, LOCKS_DB, ADMINS_DB):
        if os.path.exists(path):
            with open(path, "rb") as f:
                bot.send_document(
                    target_chat_id,
                    f,
                    caption=f"BACKUP | {os.path.basename(path)} | {stamp}",
                )
            sent.append(os.path.basename(path))
    return sent


@bot.message_handler(commands=["backup"])
def handle_backup(message):
    if not is_super_admin(message.from_user.id):
        return
    bot.reply_to(message, "در حال ارسال بک‌آپ‌ها...")
    try:
        sent = send_db_backups(ADMIN_ID)
        try:
            send_db_backups(STORAGE_CHANNEL)
        except Exception:
            pass
        bot.send_message(
            ADMIN_ID,
            "بک‌آپ انجام شد:\n" + "\n".join(f"- {n}" for n in sent) if sent else "فایلی یافت نشد."
        )
    except Exception as e:
        bot.send_message(ADMIN_ID, f"خطا در بک‌آپ: {e}")


@bot.message_handler(commands=["restore"])
def handle_restore(message):
    if not is_super_admin(message.from_user.id):
        return
    reply = message.reply_to_message
    if not reply or not reply.document:
        bot.reply_to(message, "روی فایل بک‌آپ ریپلای کن و /restore بزن.")
        return

    filename = reply.document.file_name or ""
    target_path = ALLOWED_RESTORE_FILES.get(filename)
    if not target_path:
        bot.reply_to(message, f"فایل مجاز نیست: {filename}")
        return

    try:
        file_info = bot.get_file(reply.document.file_id)
        downloaded = bot.download_file(file_info.file_path)
        parsed = json.loads(downloaded.decode("utf-8"))
        if filename == "testbank_chapters_db.json":
            parsed = normalize_catalog(parsed)
        elif filename == "locked_channels_db.json":
            parsed = normalize_locks(parsed)
        save_json(target_path, parsed)
        bot.reply_to(message, f"بازیابی انجام شد: {filename}")
    except Exception as e:
        bot.reply_to(message, f"خطا در بازیابی: {e}")


# ================= استارت و منوی اصلی =================
@bot.message_handler(commands=["start"])
def handle_start(message):
    clear_admin_state(message.from_user.id)
    user = message.from_user
    uid_str = str(user.id)

    users = load_json(USERS_DB, {})
    if not isinstance(users, dict):
        users = {}
    is_new = uid_str not in users

    users[uid_str] = {
        "id": user.id,
        "first_name": user.first_name or "",
        "username": user.username or "",
        "joined_at": users.get(uid_str, {}).get("joined_at") or datetime.now().isoformat(),
        "last_seen": datetime.now().isoformat(),
    }
    save_json(USERS_DB, users)

    bot.send_message(message.chat.id, WELCOME_TEXT, reply_markup=main_menu_keyboard(user.id))

    if is_new:
        try:
            bot.send_message(
                ADMIN_ID,
                f"کاربر جدید: {user.first_name or '-'} (@{user.username or '-'}) | ID: {user.id}"
            )
        except Exception:
            pass


@bot.callback_query_handler(func=lambda c: c.data == "check_join")
def cb_check_join(call):
    missing = check_locked_channels(call.from_user.id)
    if missing:
        bot.answer_callback_query(call.id, "هنوز در همه کانال‌ها عضو نشدی.", show_alert=True)
        return
    bot.answer_callback_query(call.id, "عضویتت تایید شد!")
    bot.send_message(
        call.message.chat.id,
        "عالیه، الان بخش مورد نظرت رو انتخاب کن:",
        reply_markup=main_menu_keyboard(call.from_user.id)
    )


@bot.message_handler(func=lambda m: m.text in MAIN_SECTIONS)
def handle_main_section(message):
    clear_admin_state(message.from_user.id)
    missing = check_locked_channels(message.from_user.id)
    if missing:
        send_lock_prompt(message.chat.id, missing)
        return

    section_key = MAIN_SECTIONS[message.text]
    catalog = normalize_catalog(load_json(FILES_DB, {}))
    save_json(FILES_DB, catalog)

    markup = types.InlineKeyboardMarkup()

    if section_key == "bio_testbank":
        for code, title in GRADE_LABELS.items():
            count = count_catalog_files(catalog["bio_testbank"][code])
            markup.add(types.InlineKeyboardButton(f"پایه {title} ({count})", callback_data=f"bucket:bio_testbank:{code}"))
        bot.send_message(message.chat.id, "پایه مورد نظر بانک تست زیست را انتخاب کن:", reply_markup=markup)
        return

    if section_key in ("bio_summary", "chem_summary"):
        for code, title in STAGE_LABELS.items():
            count = count_catalog_files(catalog[section_key][code])
            markup.add(types.InlineKeyboardButton(f"{title} ({count})", callback_data=f"bucket:{section_key}:{code}"))
        bot.send_message(message.chat.id, f"مرحله مورد نظر «{message.text}» را انتخاب کن:", reply_markup=markup)
        return

    chapters = catalog["phy_testbank"]
    if not chapters:
        bot.send_message(message.chat.id, f"بخش «{message.text}» فعلاً خالی است.")
        return

    for idx, (ch_name, items) in enumerate(chapters.items()):
        count = len(items) if isinstance(items, list) else 0
        markup.add(types.InlineKeyboardButton(f"{ch_name} ({count})", callback_data=f"ch:phy_testbank:_:{idx}"))
    bot.send_message(message.chat.id, f"فصل‌های «{message.text}»:", reply_markup=markup)


@bot.callback_query_handler(func=lambda c: c.data.startswith("bucket:"))
def cb_bucket(call):
    _, section_key, bucket_code = call.data.split(":", 2)
    catalog = normalize_catalog(load_json(FILES_DB, {}))
    bucket = catalog.get(section_key, {}).get(bucket_code, {})

    if not bucket:
        bot.answer_callback_query(call.id, "هنوز فصلی ثبت نشده.")
        bot.edit_message_text("این بخش فعلاً خالی است.", call.message.chat.id, call.message.message_id)
        return

    markup = types.InlineKeyboardMarkup()
    for idx, (ch_name, items) in enumerate(bucket.items()):
        count = len(items) if isinstance(items, list) else 0
        markup.add(types.InlineKeyboardButton(f"{ch_name} ({count})", callback_data=f"ch:{section_key}:{bucket_code}:{idx}"))

    label = GRADE_LABELS.get(bucket_code) or STAGE_LABELS.get(bucket_code) or bucket_code
    bot.edit_message_text(f"فصل‌ها / فایل‌های {label}:", call.message.chat.id, call.message.message_id, reply_markup=markup)


@bot.callback_query_handler(func=lambda c: c.data.startswith("ch:"))
def cb_chapter_files(call):
    _, section_key, bucket_code, idx_str = call.data.split(":", 3)
    idx = int(idx_str)
    catalog = normalize_catalog(load_json(FILES_DB, {}))
    bucket = catalog.get(section_key, {}) if bucket_code == "_" else catalog.get(section_key, {}).get(bucket_code, {})
    chapters = list(bucket.items())

    if idx < 0 or idx >= len(chapters):
        bot.answer_callback_query(call.id, "فصل پیدا نشد.")
        return

    _, items = chapters[idx]
    if not items:
        bot.answer_callback_query(call.id, "فایلی در این فصل نیست.")
        return

    bot.answer_callback_query(call.id, f"در حال ارسال {len(items)} فایل...")
    for item in items:
        msg_id = item.get("msg_id")
        if msg_id:
            try:
                bot.copy_message(call.message.chat.id, STORAGE_CHANNEL, int(msg_id))
                time.sleep(0.05)
            except Exception:
                pass


# ================= پنل ادمین =================
@bot.message_handler(func=lambda m: is_admin(m.from_user.id) and m.text == "🛠 پنل ادمین")
def open_admin_panel(message):
    clear_admin_state(message.from_user.id)
    bot.send_message(message.chat.id, "پنل ادمین", reply_markup=admin_panel_keyboard())


@bot.message_handler(func=lambda m: is_admin(m.from_user.id) and m.text == "⬅️ بازگشت به منو")
def back_to_menu(message):
    clear_admin_state(message.from_user.id)
    bot.send_message(message.chat.id, "به منوی اصلی برگشتی.", reply_markup=main_menu_keyboard(message.from_user.id))


@bot.message_handler(func=lambda m: is_admin(m.from_user.id) and m.text == "📊 آمار")
def handle_stats(message):
    clear_admin_state(message.from_user.id)
    users = load_json(USERS_DB, {})
    catalog = normalize_catalog(load_json(FILES_DB, {}))
    locks = normalize_locks(load_json(LOCKS_DB, []))

    report = (
        "📊 آمار ربات\n\n"
        f"• کل کاربران: {len(users) if isinstance(users, dict) else 0}\n"
        f"• کل فایل‌ها: {count_catalog_files(catalog)}\n"
        f"  - بانک تست زیست: {count_catalog_files(catalog['bio_testbank'])}\n"
        f"  - بانک تست فیزیک: {count_catalog_files(catalog['phy_testbank'])}\n"
        f"  - جمع‌بندی زیست: {count_catalog_files(catalog['bio_summary'])}\n"
        f"  - جمع‌بندی شیمی: {count_catalog_files(catalog['chem_summary'])}\n"
        f"• کانال‌های قفل: {len(locks)}"
    )
    bot.send_message(message.chat.id, report)


@bot.message_handler(func=lambda m: is_super_admin(m.from_user.id) and m.text == "💾 بک‌آپ فوری")
def btn_backup(message):
    clear_admin_state(message.from_user.id)
    handle_backup(message)


@bot.message_handler(func=lambda m: is_admin(m.from_user.id) and m.text == "➕ افزودن فایل")
def btn_add_file(message):
    set_admin_state(message.from_user.id, "add_file_meta")
    bot.send_message(
        message.chat.id,
        "مسیر را بفرست:\n`bio_testbank|10|فصل ۱`\n`phy_testbank|_|فصل ۱`\n`bio_summary|stage_1|جمع‌بندی ۱`",
        parse_mode="Markdown"
    )


@bot.message_handler(func=lambda m: is_admin(m.from_user.id) and m.text == "🗑 حذف فایل")
def btn_remove_file(message):
    set_admin_state(message.from_user.id, "remove_file_meta")
    bot.send_message(message.chat.id, "مسیرِ فصل را بفرست:\n`bio_testbank|10|فصل ۱`", parse_mode="Markdown")


@bot.message_handler(func=lambda m: is_admin(m.from_user.id) and m.text == "📢 افزودن چنل")
def btn_add_channel(message):
    set_admin_state(message.from_user.id, "add_channel")
    bot.send_message(
        message.chat.id,
        "آیدی کانال را بفرست (اگر خصوصی است لینک دعوت هم بگذار):\n`-1001234567890 | https://t.me/+...`\nیا `@username`"
    )


@bot.message_handler(func=lambda m: is_admin(m.from_user.id) and m.text == "❌ حذف چنل")
def btn_remove_channel(message):
    locks = normalize_locks(load_json(LOCKS_DB, []))
    if not locks:
        bot.send_message(message.chat.id, "کانال قفلی ثبت نشده.")
        return
    lines = "\n".join(f"{i+1}. {x['chat']}" for i, x in enumerate(locks))
    set_admin_state(message.from_user.id, "remove_channel")
    bot.send_message(message.chat.id, f"شماره یا آیدی کانال را بفرست:\n{lines}")


@bot.message_handler(func=lambda m: is_admin(m.from_user.id) and m.text == "↪️ فوروارد عمومی")
def btn_forward_all(message):
    set_admin_state(message.from_user.id, "wait_forward_msg")
    bot.send_message(message.chat.id, "پیام مورد نظر برای فوروارد عمومی را بفرست:")


@bot.message_handler(func=lambda m: is_admin(m.from_user.id) and m.text == "📣 پیام همگانی")
def btn_broadcast_all(message):
    set_admin_state(message.from_user.id, "wait_copy_msg")
    bot.send_message(message.chat.id, "پیام همگانی را بفرست:")


@bot.message_handler(func=lambda m: is_super_admin(m.from_user.id) and m.text == "👤 افزودن ادمین")
def btn_add_admin(message):
    set_admin_state(message.from_user.id, "add_admin")
    bot.send_message(message.chat.id, "آیدی عددی کاربر را بفرست یا روی پیامش ریپلای کن:")


def _broadcast_worker(admin_id, source_chat_id, message_id, mode):
    users = load_json(USERS_DB, {})
    ok, fail = 0, 0
    for uid_str in list(users.keys()):
        try:
            uid = int(uid_str)
            if mode == "forward":
                bot.forward_message(uid, source_chat_id, message_id)
            else:
                bot.copy_message(uid, source_chat_id, message_id)
            ok += 1
            time.sleep(0.05)
        except Exception:
            fail += 1
    try:
        bot.send_message(admin_id, f"ارسال تمام شد.\nموفق: {ok}\nناموفق/بلاک: {fail}")
    except Exception:
        pass


def run_broadcast(admin_id, source_chat_id, message_id, mode="copy"):
    threading.Thread(
        target=_broadcast_worker,
        args=(admin_id, source_chat_id, message_id, mode),
        daemon=True
    ).start()


ADMIN_PANEL_BUTTONS = {
    "➕ افزودن فایل", "🗑 حذف فایل", "📢 افزودن چنل", "❌ حذف چنل",
    "↪️ فوروارد عمومی", "📣 پیام همگانی", "💾 بک‌آپ فوری", "📊 آمار",
    "👤 افزودن ادمین", "🛠 پنل ادمین", "⬅️ بازگشت به منو"
}


@bot.message_handler(
    content_types=["text", "document", "photo", "video", "audio"],
    func=lambda m: is_admin(m.from_user.id) and m.from_user.id in ADMIN_STATES
)
def handle_admin_states(message):
    uid = message.from_user.id

    # لغو وضعیت اگر ادمین دکمه دیگری زد
    if message.text in ADMIN_PANEL_BUTTONS or message.text in MAIN_SECTIONS:
        clear_admin_state(uid)
        if message.text == "⬅️ بازگشت به منو":
            back_to_menu(message)
        elif message.text == "🛠 پنل ادمین":
            open_admin_panel(message)
        elif message.text == "📊 آمار":
            handle_stats(message)
        elif message.text == "💾 بک‌آپ فوری" and is_super_admin(uid):
            btn_backup(message)
        elif message.text in MAIN_SECTIONS:
            handle_main_section(message)
        return

    state = ADMIN_STATES[uid]
    step = state["step"]

    if step == "add_channel":
        raw = (message.text or "").strip()
        parts = [p.strip() for p in raw.split("|", 1)]
        ch = parts[0]
        invite_link = parts[1] if len(parts) == 2 else (f"https://t.me/{ch[1:]}" if ch.startswith("@") else "")
        locks = normalize_locks(load_json(LOCKS_DB, []))
        if not any(x["chat"] == ch for x in locks):
            locks.append({"chat": ch, "invite_link": invite_link})
            save_json(LOCKS_DB, locks)
        clear_admin_state(uid)
        bot.send_message(message.chat.id, f"کانال {ch} اضافه شد.", reply_markup=admin_panel_keyboard())

    elif step == "remove_channel":
        locks = normalize_locks(load_json(LOCKS_DB, []))
        raw = (message.text or "").strip()
        removed = None
        if raw.isdigit() and 1 <= int(raw) <= len(locks):
            removed = locks.pop(int(raw) - 1)["chat"]
        else:
            for i, x in enumerate(locks):
                if x["chat"] == raw:
                    removed = locks.pop(i)["chat"]
                    break
        save_json(LOCKS_DB, locks)
        clear_admin_state(uid)
        bot.send_message(message.chat.id, f"حذف شد: {removed}" if removed else "پیدا نشد.", reply_markup=admin_panel_keyboard())

    elif step == "add_file_meta":
        parts = [p.strip() for p in (message.text or "").split("|")]
        if len(parts) != 3:
            bot.send_message(message.chat.id, "فرمت درست نیست. مثال: bio_testbank|10|فصل ۱")
            return
        state["data"] = {"section": parts[0], "bucket": parts[1], "chapter": parts[2]}
        state["step"] = "add_file_doc"
        bot.send_message(message.chat.id, "حالا فایل را بفرست:")

    elif step == "add_file_doc":
        meta = state["data"]
        copied = bot.copy_message(STORAGE_CHANNEL, message.chat.id, message.message_id)
        catalog = normalize_catalog(load_json(FILES_DB, {}))
        sec = catalog.setdefault(meta["section"], {})
        bucket = sec if meta["bucket"] == "_" else sec.setdefault(meta["bucket"], {})
        items = bucket.setdefault(meta["chapter"], [])
        title = message.caption or (message.document.file_name if message.document else "فایل")
        items.append({"msg_id": copied.message_id, "title": title})
        save_json(FILES_DB, catalog)
        clear_admin_state(uid)
        bot.send_message(message.chat.id, "فایل ثبت شد.", reply_markup=admin_panel_keyboard())

    elif step == "remove_file_meta":
        parts = [p.strip() for p in (message.text or "").split("|")]
        if len(parts) != 3:
            bot.send_message(message.chat.id, "فرمت درست نیست. مثال: bio_testbank|10|فصل ۱")
            return
        section, bucket_key, chapter = parts
        catalog = normalize_catalog(load_json(FILES_DB, {}))
        bucket = catalog.get(section, {}) if bucket_key == "_" else catalog.get(section, {}).get(bucket_key, {})
        items = bucket.get(chapter, [])
        if not items:
            clear_admin_state(uid)
            bot.send_message(message.chat.id, "فایلی پیدا نشد.", reply_markup=admin_panel_keyboard())
            return
        lines = "\n".join(f"{i+1}. {it.get('title', 'فایل')}" for i, it in enumerate(items))
        state["data"] = {"section": section, "bucket": bucket_key, "chapter": chapter}
        state["step"] = "remove_file_pick"
        bot.send_message(message.chat.id, f"شماره فایلی که می‌خواهی حذف شود را بفرست:\n{lines}")

    elif step == "remove_file_pick":
        raw = (message.text or "").strip()
        if not raw.isdigit():
            bot.send_message(message.chat.id, "فقط شماره فایل را بفرست.")
            return
        idx = int(raw) - 1
        meta = state["data"]
        catalog = normalize_catalog(load_json(FILES_DB, {}))
        bucket = catalog.get(meta["section"], {}) if meta["bucket"] == "_" else catalog.get(meta["section"], {}).get(meta["bucket"], {})
        items = bucket.get(meta["chapter"], [])
        if idx < 0 or idx >= len(items):
            bot.send_message(message.chat.id, "شماره خارج از محدوده است.")
            return
        removed = items.pop(idx)
        if not items:
            bucket.pop(meta["chapter"], None)
        save_json(FILES_DB, catalog)
        clear_admin_state(uid)
        bot.send_message(message.chat.id, f"حذف شد: {removed.get('title', '-')}", reply_markup=admin_panel_keyboard())

    elif step == "add_admin":
        target_id = None
        if message.reply_to_message and message.reply_to_message.from_user:
            target_id = message.reply_to_message.from_user.id
        elif (message.text or "").strip().isdigit():
            target_id = int((message.text or "").strip())

        if not target_id:
            bot.send_message(message.chat.id, "آیدی عددی معتبر بفرست یا ریپلای کن.")
            return

        admins = load_json(ADMINS_DB, [])
        if not isinstance(admins, list):
            admins = []
        if target_id != ADMIN_ID and target_id not in admins:
            admins.append(target_id)
            save_json(ADMINS_DB, admins)
        clear_admin_state(uid)
        bot.send_message(message.chat.id, f"ادمین اضافه شد: {target_id}", reply_markup=admin_panel_keyboard())

    elif step == "wait_forward_msg":
        clear_admin_state(uid)
        bot.send_message(message.chat.id, "شروع فوروارد عمومی در پس‌زمینه...", reply_markup=admin_panel_keyboard())
        run_broadcast(uid, message.chat.id, message.message_id, mode="forward")

    elif step == "wait_copy_msg":
        clear_admin_state(uid)
        bot.send_message(message.chat.id, "شروع پیام همگانی در پس‌زمینه...", reply_markup=admin_panel_keyboard())
        run_broadcast(uid, message.chat.id, message.message_id, mode="copy")


if __name__ == "__main__":
    bot.infinity_polling(skip_pending=True, timeout=20, long_polling_timeout=20)
