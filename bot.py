import json, os, telebot
from telebot import types

TOKEN = os.getenv("BOT_TOKEN", "9258699681:AAHdJbs22R1bDAhmxWzr9z-TP_3Ry2mta6A")
ADMIN_ID = 6202317657
STORAGE_CHANNEL = -1002894769034

FILES_DB = "testbank_chapters_db.json"
USERS_DB = "users_db.json"
LOCKS_DB = "locked_channels_db.json"

DEFAULT_LOCKS = [{"title": "بیگ بنگ زیست", "chat_id": -1004467398773, "url": "https://t.me/Bigbangzist"}]
SUBJECTS = {"bio": "🧬 زیست", "chem": "🧪 شیمی"}
GRADES = {"10": "پایه دهم", "11": "پایه یازدهم", "12": "پایه دوازدهم"}

bot = telebot.TeleBot(TOKEN)
pending_admin = {}

def load_data(path, default):
    if not os.path.exists(path):
        return default
    try:
        with open(path, "r", encoding="utf-8") as f:
            d = json.load(f)
            return d if isinstance(d, type(default)) else default
    except Exception:
        return default

def save_data(path, data):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)

def get_locks():
    if not os.path.exists(LOCKS_DB):
        save_data(LOCKS_DB, DEFAULT_LOCKS)
        return list(DEFAULT_LOCKS)
    return load_data(LOCKS_DB, [])

def reg_user(uid):
    users = load_data(USERS_DB, [])
    if uid not in users:
        users.append(uid)
        save_data(USERS_DB, users)

def unjoined(uid):
    res = []
    for ch in get_locks():
        try:
            m = bot.get_chat_member(ch["chat_id"], uid)
            if m.status not in ("creator", "administrator", "member", "restricted"):
                res.append(ch)
        except Exception as e:
            print("get_chat_member err:", e)
            res.append(ch)
    return res

def send_force_join(chat_id, miss, check_cb="check_start", msg_id=None):
    kb = types.InlineKeyboardMarkup(row_width=1)
    for c in miss:
        if c.get("url"):
            kb.add(types.InlineKeyboardButton(f"📢 عضویت در {c['title']}", url=c["url"]))
    kb.add(types.InlineKeyboardButton("✅ عضو شدم، بررسی مجدد", callback_data=check_cb))
    txt = "🔒 برای استفاده از ربات، ابتدا در کانال‌های زیر عضو شو و سپس دکمه تایید را بزن:"
    if msg_id:
        try:
            bot.edit_message_text(txt, chat_id, msg_id, reply_markup=kb)
            return
        except Exception:
            pass
    bot.send_message(chat_id, txt, reply_markup=kb)

def send_admin_menu(chat_id, msg_id=None):
    kb = types.InlineKeyboardMarkup(row_width=2)
    kb.add(
        types.InlineKeyboardButton("➕ اضافه کردن فایل", callback_data="adm:addfile"),
        types.InlineKeyboardButton("🗑 حذف فایل", callback_data="adm:delfile_menu"),
    )
    kb.add(
        types.InlineKeyboardButton("📊 آمار", callback_data="adm:stats"),
        types.InlineKeyboardButton("🔒 قفل اجباری", callback_data="adm:locks"),
    )
    kb.add(types.InlineKeyboardButton("📚 منوی کاربری", callback_data="back_subj"))
    txt = "🛠 پنل مدیریت ربات:\nیکی از گزینه‌ها را انتخاب کن:"
    if msg_id:
        try:
            bot.edit_message_text(txt, chat_id, msg_id, reply_markup=kb)
            return
        except Exception:
            pass
    bot.send_message(chat_id, txt, reply_markup=kb)

def send_delfile_menu(chat_id, msg_id=None):
    files = load_data(FILES_DB, {})
    kb = types.InlineKeyboardMarkup(row_width=1)
    if not files:
        txt = "🗑 هیچ فایلی برای حذف ثبت نشده است."
    else:
        txt = "🗑 کدام فایل حذف شود؟"
        for fid, info in files.items():
            subj_lbl = SUBJECTS.get(info.get("subject", ""), info.get("subject", ""))
            grade_lbl = GRADES.get(info.get("grade", ""), info.get("grade", ""))
            title = info.get("title", f"فایل {fid}")
            kb.add(types.InlineKeyboardButton(f"❌ {title} ({subj_lbl} - {grade_lbl})", callback_data=f"delfile:{fid}"))
    kb.add(types.InlineKeyboardButton("🔙 بازگشت به پنل", callback_data="adm:panel"))
    if msg_id:
        try:
            bot.edit_message_text(txt, chat_id, msg_id, reply_markup=kb)
            return
        except Exception:
            pass
    bot.send_message(chat_id, txt, reply_markup=kb)

def send_locks_menu(chat_id, msg_id=None):
    chs = get_locks()
    kb = types.InlineKeyboardMarkup(row_width=1)
    kb.add(types.InlineKeyboardButton("➕ افزودن کانال قفل", callback_data="adm:addlock"))
    if chs:
        kb.add(types.InlineKeyboardButton("🗑 حذف کانال قفل", callback_data="adm:dellock_menu"))
    kb.add(types.InlineKeyboardButton("🔙 بازگشت به پنل", callback_data="adm:panel"))
    lines = ["🔒 کانال‌های قفل اجباری:"] + ([f"{i+1}. {c['title']} ({c['chat_id']})" for i, c in enumerate(chs)] if chs else ["هیچ کانالی قفل نیست."])
    txt = "\n".join(lines)
    if msg_id:
        try:
            bot.edit_message_text(txt, chat_id, msg_id, reply_markup=kb)
            return
        except Exception:
            pass
    bot.send_message(chat_id, txt, reply_markup=kb)

def send_stats_menu(chat_id, msg_id=None):
    users = load_data(USERS_DB, [])
    files = load_data(FILES_DB, {})
    locks = get_locks()
    bio = sum(1 for v in files.values() if v.get("subject") == "bio")
    chem = sum(1 for v in files.values() if v.get("subject") == "chem")
    txt = (
        f"📊 آمار ربات\n\n"
        f"👥 کاربران: {len(users)}\n"
        f"📁 کل فایل‌ها: {len(files)} (زیست: {bio} | شیمی: {chem})\n"
        f"🔒 کانال‌های قفل: {len(locks)}"
    )
    kb = types.InlineKeyboardMarkup(row_width=1)
    kb.add(types.InlineKeyboardButton("🔄 بروزرسانی", callback_data="adm:stats"))
    kb.add(types.InlineKeyboardButton("🔙 بازگشت به پنل", callback_data="adm:panel"))
    if msg_id:
        try:
            bot.edit_message_text(txt, chat_id, msg_id, reply_markup=kb)
            return
        except Exception:
            pass
    bot.send_message(chat_id, txt, reply_markup=kb)

def send_subj_menu(chat_id, first_name=None):
    prefix = f"سلام {first_name}! خوش آمدی.\n" if first_name else ""
    kb = types.InlineKeyboardMarkup(row_width=2)
    kb.add(
        types.InlineKeyboardButton("🧬 زیست", callback_data="subj:bio"),
        types.InlineKeyboardButton("🧪 شیمی", callback_data="subj:chem"),
    )
    bot.send_message(chat_id, f"{prefix}درس را انتخاب کن:", reply_markup=kb)

def send_grade_menu(chat_id, subj):
    kb = types.InlineKeyboardMarkup(row_width=1)
    for gk, gt in GRADES.items():
        kb.add(types.InlineKeyboardButton(f"📘 {SUBJECTS[subj]} - {gt}", callback_data=f"grade:{subj}:{gk}"))
    kb.add(types.InlineKeyboardButton("🔙 بازگشت", callback_data="back_subj"))
    bot.send_message(chat_id, f"{SUBJECTS[subj]} — پایه را انتخاب کن:", reply_markup=kb)

def send_files_menu(chat_id, subj, grade):
    files = load_data(FILES_DB, {})
    matched = [(k, v) for k, v in files.items() if v.get("subject") == subj and v.get("grade") == grade]
    kb = types.InlineKeyboardMarkup(row_width=1)
    if not matched:
        kb.add(types.InlineKeyboardButton("🔙 بازگشت به پایه", callback_data=f"subj:{subj}"))
        bot.send_message(chat_id, "هنوز فایلی برای این بخش ثبت نشده است.", reply_markup=kb)
        return
    for idx, (fid, info) in enumerate(matched, start=1):
        kb.add(types.InlineKeyboardButton(f"{idx}. 📄 {info['title']}", callback_data=f"dl:{fid}"))
    kb.add(types.InlineKeyboardButton("🔙 بازگشت به پایه", callback_data=f"subj:{subj}"))
    bot.send_message(chat_id, f"📚 {SUBJECTS[subj]} — {GRADES[grade]}\nفایل را انتخاب کن:", reply_markup=kb)

def deliver_file(call, fkey):
    files = load_data(FILES_DB, {})
    info = files.get(fkey)
    if not info:
        bot.answer_callback_query(call.id, "فایل پیدا نشد.", show_alert=True)
        return
    miss = unjoined(call.from_user.id)
    if miss:
        bot.answer_callback_query(call.id, "ابتدا عضو کانال شو!", show_alert=True)
        send_force_join(call.message.chat.id, miss, check_cb=f"check_dl:{fkey}")
        return
    bot.answer_callback_query(call.id, "در حال ارسال...")
    bot.copy_message(call.message.chat.id, STORAGE_CHANNEL, info["message_id"])

@bot.message_handler(commands=["start", "list"])
def on_start(m):
    reg_user(m.from_user.id)
    miss = unjoined(m.from_user.id)
    if miss:
        send_force_join(m.chat.id, miss, check_cb="check_start")
        return
    send_subj_menu(m.chat.id, m.from_user.first_name)

@bot.message_handler(commands=["admin", "panel"])
def on_admin(m):
    if m.from_user.id != ADMIN_ID:
        return
    pending_admin.pop(m.from_user.id, None)
    send_admin_menu(m.chat.id)

@bot.message_handler(commands=["cancel"])
def on_cancel(m):
    pending_admin.pop(m.from_user.id, None)
    bot.reply_to(m, "لغو شد.")

@bot.message_handler(commands=["addfile"])
def on_addfile_cmd(m):
    if m.from_user.id != ADMIN_ID:
        return
    kb = types.InlineKeyboardMarkup(row_width=2)
    kb.add(
        types.InlineKeyboardButton("🧬 زیست", callback_data="add_subj:bio"),
        types.InlineKeyboardButton("🧪 شیمی", callback_data="add_subj:chem"),
    )
    pending_admin[m.from_user.id] = {"step": "waiting_subject"}
    bot.reply_to(m, "مرحله ۱/۴ — درس را انتخاب کن:", reply_markup=kb)

@bot.message_handler(
    func=lambda m: m.from_user.id in pending
