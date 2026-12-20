import json, os, time, telebot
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
    if uid == ADMIN_ID:
        return []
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

def build_full_admin_text():
    users = load_data(USERS_DB, [])
    files = load_data(FILES_DB, {})
    locks = get_locks()
    bio = sum(1 for v in files.values() if v.get("subject") == "bio")
    chem = sum(1 for v in files.values() if v.get("subject") == "chem")

    lock_lines = [f"  {i+1}. {c['title']} ({c['chat_id']})" for i, c in enumerate(locks)] or ["  هیچ کانالی قفل نیست."]
    file_lines = []
    for fid, info in list(files.items())[:10]:
        s_lbl = SUBJECTS.get(info.get("subject", ""), info.get("subject", ""))
        g_lbl = GRADES.get(info.get("grade", ""), info.get("grade", ""))
        file_lines.append(f"  • [{fid}] {info.get('title', 'بدون عنوان')} ({s_lbl} - {g_lbl})")
    if len(files) > 10:
        file_lines.append(f"  ... و {len(files) - 10} فایل دیگر")
    if not file_lines:
        file_lines.append("  هیچ فایلی ثبت نشده است.")

    return (
        "🛠 پنل کامل مدیریت ربات\n\n"
        f"👥 کاربران: {len(users)}\n"
        f"📁 فایل‌ها: {len(files)} (زیست: {bio} | شیمی: {chem})\n"
        f"🔒 کانال‌های قفل ({len(locks)}):\n" + "\n".join(lock_lines) + "\n\n"
        "📄 فایل‌های ثبت‌شده:\n" + "\n".join(file_lines)
    )

def send_admin_menu(chat_id, msg_id=None):
    kb = types.InlineKeyboardMarkup(row_width=2)
    kb.add(
        types.InlineKeyboardButton("➕ اضافه کردن فایل", callback_data="adm:addfile"),
        types.InlineKeyboardButton("🗑 حذف فایل", callback_data="adm:delfile_menu"),
    )
    kb.add(
        types.InlineKeyboardButton("📢 پیام همگانی", callback_data="adm:broadcast"),
        types.InlineKeyboardButton("↗️ فوروارد همگانی", callback_data="adm:forward_all"),
    )
    kb.add(
        types.InlineKeyboardButton("➕ قفل جدید", callback_data="adm:addlock"),
        types.InlineKeyboardButton("🗑 حذف قفل", callback_data="adm:dellock_menu"),
    )
    kb.add(
        types.InlineKeyboardButton("🔄 بروزرسانی پنل", callback_data="adm:panel"),
        types.InlineKeyboardButton("📚 منوی کاربری", callback_data="back_subj"),
    )
    txt = build_full_admin_text()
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

def open_full_admin_view(chat_id, user_id, first_name=None):
    send_subj_menu(chat_id, first_name)
    if user_id == ADMIN_ID:
        send_admin_menu(chat_id)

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

def run_mass_send(admin_chat_id, source_msg, mode):
    users = load_data(USERS_DB, [])
    if not users:
        bot.send_message(admin_chat_id, "⚠️ هیچ کاربری در دیتابیس ثبت نشده است.")
        return
    status = bot.send_message(admin_chat_id, f"⏳ در حال ارسال برای {len(users)} کاربر...")
    ok = 0
    fail = 0
    for uid in users:
        try:
            if mode == "forward":
                bot.forward_message(uid, source_msg.chat.id, source_msg.message_id)
            else:
                bot.copy_message(uid, source_msg.chat.id, source_msg.message_id)
            ok += 1
        except Exception as e:
            fail += 1
            print(f"{mode} err for {uid}:", e)
        time.sleep(0.05)
    label = "فوروارد همگانی" if mode == "forward" else "پیام همگانی"
    try:
        bot.edit_message_text(
            f"✅ {label} تمام شد.\n\n✔ موفق: {ok}\n✖ ناموفق: {fail}",
            admin_chat_id,
            status.message_id,
        )
    except Exception:
        bot.send_message(admin_chat_id, f"✅ {label} تمام شد.\n✔ موفق: {ok}\n✖ ناموفق: {fail}")

@bot.message_handler(commands=["start", "list"])
def on_start(m):
    reg_user(m.from_user.id)
    miss = unjoined(m.from_user.id)
    if miss:
        send_force_join(m.chat.id, miss, check_cb="check_start")
        return
    open_full_admin_view(m.chat.id, m.from_user.id, m.from_user.first_name)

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
    func=lambda m: m.from_user.id in pending_admin and pending_admin[m.from_user.id].get("step") == "waiting_file",
    content_types=["document", "photo", "video", "audio"],
)
def on_file_received(m):
    try:
        fwd = bot.copy_message(STORAGE_CHANNEL, m.chat.id, m.message_id)
        pending_admin[m.from_user.id]["step"] = "waiting_title"
        pending_admin[m.from_user.id]["msg_id"] = fwd.message_id
        bot.reply_to(m, "مرحله ۴/۴ — فایل ذخیره شد! حالا عنوان فصل را بفرست:")
    except Exception as e:
        bot.reply_to(m, f"خطا در انتقال فایل:\n{e}")

@bot.message_handler(
    func=lambda m: m.from_user.id in pending_admin and pending_admin[m.from_user.id].get("step") == "waiting_title",
    content_types=["text"],
)
def on_title_received(m):
    title = m.text.strip()
    if not title:
        bot.reply_to(m, "عنوان نمی‌تواند خالی باشد.")
        return
    st = pending_admin.pop(m.from_user.id)
    files = load_data(FILES_DB, {})
    nums = [int(k) for k in files.keys() if k.isdigit()]
    new_k = str(max(nums) + 1) if nums else "1"
    files[new_k] = {"title": title, "subject": st["subject"], "grade": st["grade"], "message_id": st["msg_id"]}
    save_data(FILES_DB, files)
    bot.reply_to(m, f"✅ ثبت شد: {SUBJECTS[st['subject']]} | {GRADES[st['grade']]} | {title}")

@bot.message_handler(
    func=lambda m: m.from_user.id == ADMIN_ID and m.from_user.id in pending_admin and pending_admin[m.from_user.id].get("step") == "adding_lock",
    content_types=["text"],
)
def on_lock_received(m):
    parts = [p.strip() for p in m.text.strip().split("|")]
    target = parts[0]
    try:
        if target.startswith("@"):
            info = bot.get_chat(target)
            cid = info.id
            title = parts[1] if len(parts) > 1 and parts[1] else (info.title or target)
            url = f"https://t.me/{target.lstrip('@')}"
        else:
            cid = int(target)
            info = bot.get_chat(cid)
            title = parts[2] if len(parts) > 2 and parts[2] else (parts[1] if len(parts) > 1 and not parts[1].startswith("http") else (info.title or str(cid)))
            url = next((p for p in parts[1:] if p.startswith("http")), None) or (f"https://t.me/{info.username}" if getattr(info, "username", None) else None)
        pending_admin.pop(m.from_user.id, None)
        chs = get_locks()
        for c in chs:
            if c["chat_id"] == cid:
                c["title"] = title
                if url:
                    c["url"] = url
                break
        else:
            chs.append({"title": title, "chat_id": cid, "url": url})
        save_data(LOCKS_DB, chs)
        bot.reply_to(m, f"✅ کانال قفل ثبت شد: {title} ({cid})")
        send_locks_menu(m.chat.id)
    except Exception as e:
        bot.reply_to(m, f"❌ خطا:\n{e}\nفرمت نمونه: `@Bigbangzist | بیگ بنگ زیست` یا `-1001234567890 | https://t.me/link | نام`")

@bot.message_handler(
    func=lambda m: m.from_user.id == ADMIN_ID and m.from_user.id in pending_admin and pending_admin[m.from_user.id].get("step") in ("broadcast", "forward_all"),
    content_types=["text", "photo", "video", "document", "audio", "voice", "sticker", "animation"],
)
def on_mass_message_received(m):
    st = pending_admin.pop(m.from_user.id)
    mode = "forward" if st["step"] == "forward_all" else "copy"
    run_mass_send(m.chat.id, m, mode)

@bot.callback_query_handler(func=lambda call: True)
def on_callback(call):
    d = call.data
    try:
        if d == "check_start":
            reg_user(call.from_user.id)
            miss = unjoined(call.from_user.id)
            if miss:
                bot.answer_callback_query(call.id, "هنوز عضو همه کانال‌ها نشدی!", show_alert=True)
                send_force_join(call.message.chat.id, miss, check_cb="check_start", msg_id=call.message.message_id)
                return
            bot.answer_callback_query(call.id, "عضویتت تایید شد ✅")
            open_full_admin_view(call.message.chat.id, call.from_user.id, call.from_user.first_name)
        elif d == "back_subj":
            miss = unjoined(call.from_user.id)
            if miss:
                bot.answer_callback_query(call.id, "ابتدا عضو کانال‌ها شو!", show_alert=True)
                send_force_join(call.message.chat.id, miss, check_cb="check_start")
                return
            bot.answer_callback_query(call.id)
            send_subj_menu(call.message.chat.id)
        elif d.startswith("subj:"):
            miss = unjoined(call.from_user.id)
            if miss:
                bot.answer_callback_query(call.id, "ابتدا عضو کانال‌ها شو!", show_alert=True)
                send_force_join(call.message.chat.id, miss, check_cb="check_start")
                return
            bot.answer_callback_query(call.id)
            send_grade_menu(call.message.chat.id, d.split(":", 1)[1])
        elif d.startswith("grade:"):
            miss = unjoined(call.from_user.id)
            if miss:
                bot.answer_callback_query(call.id, "ابتدا عضو کانال‌ها شو!", show_alert=True)
                send_force_join(call.message.chat.id, miss, check_cb="check_start")
                return
            _, s, g = d.split(":", 2)
            bot.answer_callback_query(call.id)
            send_files_menu(call.message.chat.id, s, g)
        elif d.startswith("adm:"):
            if call.from_user.id != ADMIN_ID:
                bot.answer_callback_query(call.id, "غیرمجاز", show_alert=True)
                return
            act = d.split(":", 1)[1]
            if act == "panel":
                pending_admin.pop(call.from_user.id, None)
                bot.answer_callback_query(call.id)
                send_admin_menu(call.message.chat.id, call.message.message_id)
            elif act == "broadcast":
                pending_admin[call.from_user.id] = {"step": "broadcast"}
                bot.answer_callback_query(call.id)
                bot.send_message(call.message.chat.id, "📢 پیام همگانی را بفرست (متن، عکس، فایل یا ویدئو). برای لغو: /cancel")
            elif act == "forward_all":
                pending_admin[call.from_user.id] = {"step": "forward_all"}
                bot.answer_callback_query(call.id)
                bot.send_message(call.message.chat.id, "↗️ پیامی که می‌خواهی عیناً برای همه فوروارد شود را بفرست یا فوروارد کن. برای لغو: /cancel")
            elif act == "stats":
                bot.answer_callback_query(call.id)
                send_stats_menu(call.message.chat.id, call.message.message_id)
            elif act == "delfile_menu":
                bot.answer_callback_query(call.id)
                send_delfile_menu(call.message.chat.id, call.message.message_id)
            elif act == "locks":
                bot.answer_callback_query(call.id)
                send_locks_menu(call.message.chat.id, call.message.message_id)
            elif act == "addlock":
                pending_admin[call.from_user.id] = {"step": "adding_lock"}
                bot.answer_callback_query(call.id)
                bot.send_message(call.message.chat.id, "کانال را بفرست (مثال: `@Bigbangzist | بیگ بنگ زیست` یا `-1001234567890 | https://t.me/link | نام`):")
            elif act == "dellock_menu":
                chs = get_locks()
                kb = types.InlineKeyboardMarkup(row_width=1)
                for i, c in enumerate(chs):
                    kb.add(types.InlineKeyboardButton(f"❌ {c['title']} ({c['chat_id']})", callback_data=f"dellock:{i}"))
                kb.add(types.InlineKeyboardButton("🔙 بازگشت", callback_data="adm:locks"))
                bot.answer_callback_query(call.id)
                bot.edit_message_text("کدام کانال حذف شود؟", call.message.chat.id, call.message.message_id, reply_markup=kb)
            elif act == "addfile":
                kb = types.InlineKeyboardMarkup(row_width=2)
                kb.add(
                    types.InlineKeyboardButton("🧬 زیست", callback_data="add_subj:bio"),
                    types.InlineKeyboardButton("🧪 شیمی", callback_data="add_subj:chem"),
                )
                pending_admin[call.from_user.id] = {"step": "waiting_subject"}
                bot.answer_callback_query(call.id)
                bot.send_message(call.message.chat.id, "مرحله ۱/۴ — درس را انتخاب کن:", reply_markup=kb)
        elif d.startswith("delfile:"):
            if call.from_user.id != ADMIN_ID:
                return
            fid = d.split(":", 1)[1]
            files = load_data(FILES_DB, {})
            removed = files.pop(fid, None)
            if removed is not None:
                save_data(FILES_DB, files)
                if removed.get("message_id"):
                    try:
                        bot.delete_message(STORAGE_CHANNEL, removed["message_id"])
                    except Exception as e:
                        print("delete_message err:", e)
                bot.answer_callback_query(call.id, "فایل حذف شد ✅")
            else:
                bot.answer_callback_query(call.id, "فایل پیدا نشد.", show_alert=True)
            send_delfile_menu(call.message.chat.id, call.message.message_id)
        elif d.startswith("dellock:"):
            if call.from_user.id != ADMIN_ID:
                return
            idx = int(d.split(":", 1)[1])
            chs = get_locks()
            if 0 <= idx < len(chs):
                chs.pop(idx)
                save_data(LOCKS_DB, chs)
            bot.answer_callback_query(call.id, "حذف شد.")
            send_locks_menu(call.message.chat.id, call.message.message_id)
        elif d.startswith("add_subj:"):
            if call.from_user.id != ADMIN_ID:
                return
            sk = d.split(":", 1)[1]
            pending_admin[call.from_user.id] = {"step": "waiting_grade", "subject": sk}
            kb = types.InlineKeyboardMarkup(row_width=1)
            for gk, gt in GRADES.items():
                kb.add(types.InlineKeyboardButton(gt, callback_data=f"add_grade:{gk}"))
            bot.answer_callback_query(call.id)
            bot.send_message(call.message.chat.id, f"مرحله ۲/۴ — {SUBJECTS[sk]} انتخاب شد. پایه را بزن:", reply_markup=kb)
        elif d.startswith("add_grade:"):
            if call.from_user.id != ADMIN_ID or call.from_user.id not in pending_admin:
                return
            gk = d.split(":", 1)[1]
            pending_admin[call.from_user.id]["grade"] = gk
            pending_admin[call.from_user.id]["step"] = "waiting_file"
            bot.answer_callback_query(call.id)
            bot.send_message(call.message.chat.id, f"مرحله ۳/۴ — {GRADES[gk]} انتخاب شد. فایل را بفرست:")
        elif d.startswith("dl:") or d.startswith("check_dl:"):
            deliver_file(call, d.split(":", 1)[1])
    except Exception as e:
        print("callback err:", e)
        bot.answer_callback_query(call.id, "خطا رخ داد.")

if __name__ == "__main__":
    print("Bot is running...")
    bot.infinity_polling(skip_pending=True, timeout=60, long_polling_timeout=60)
