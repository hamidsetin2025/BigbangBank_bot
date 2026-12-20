import json
import os
import tempfile
import threading
import time
from datetime import datetime
import telebot
from telebot import types

BOT_TOKEN = os.getenv("BOT_TOKEN")
if not BOT_TOKEN:
    raise RuntimeError("BOT_TOKEN is not set in environment variables.")
ADMIN_ID = int(os.getenv("ADMIN_ID", "6202317657"))
STORAGE_CHANNEL = int(os.getenv("STORAGE_CHANNEL", "-1002894769034"))

USERS_DB = "users_db.json"
FILES_DB = "testbank_chapters_db.json"
LOCKS_DB = "locked_channels_db.json"
ADMINS_DB = "admins_db.json"

RESTORE_MAP = {
    "users_db.json": USERS_DB,
    "testbank_chapters_db.json": FILES_DB,
    "locked_channels_db.json": LOCKS_DB,
    "admins_db.json": ADMINS_DB,
}

SECTIONS = {
    "🧬 بانک تست جامع زیست": "bio_testbank",
    "⚛️ بانک تست جامع فیزیک": "phy_testbank",
    "📝 جمع‌بندی زیست": "bio_summary",
    "🧪 جمع‌بندی شیمی": "chem_summary",
}
GRADES = {"10": "دهم", "11": "یازدهم", "12": "دوازدهم"}
STAGES = {"stage_1": "مرحله ۱", "stage_2": "مرحله ۲", "stage_3": "مرحله ۳"}

ADMIN_BTNS = {
    "➕ افزودن فایل", "🗑 حذف فایل", "📢 افزودن چنل", "❌ حذف چنل",
    "↪️ فوروارد عمومی", "📣 پیام همگانی", "💾 بک‌آپ فوری", "📊 آمار",
    "👤 افزودن ادمین", "🛠 پنل ادمین", "⬅️ بازگشت به منو",
}

bot = telebot.TeleBot(BOT_TOKEN)
DB_LOCK = threading.Lock()
STATES = {}


def save_json(path, data):
    with DB_LOCK:
        d = os.path.dirname(os.path.abspath(path))
        os.makedirs(d, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=d, prefix=".tmp_", suffix=".json")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False, indent=2)
            os.replace(tmp, path)
        finally:
            if os.path.exists(tmp):
                try:
                    os.remove(tmp)
                except OSError:
                    pass


def load_json(path, default):
    with DB_LOCK:
        if not os.path.exists(path):
            d = os.path.dirname(os.path.abspath(path))
            os.makedirs(d, exist_ok=True)
            fd, tmp = tempfile.mkstemp(dir=d, prefix=".tmp_", suffix=".json")
            try:
                with os.fdopen(fd, "w", encoding="utf-8") as f:
                    json.dump(default, f, ensure_ascii=False, indent=2)
                os.replace(tmp, path)
            finally:
                if os.path.exists(tmp):
                    try:
                        os.remove(tmp)
                    except OSError:
                        pass
            return default
        try:
            with open(path, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            return default


def norm_catalog(data):
    if not isinstance(data, dict):
        data = {}
    bio = data.get("bio_testbank") if isinstance(data.get("bio_testbank"), dict) else {}
    for g in GRADES:
        if not isinstance(bio.get(g), dict):
            bio[g] = {}
    data["bio_testbank"] = bio
    if not isinstance(data.get("phy_testbank"), dict):
        data["phy_testbank"] = {}
    for k in ("bio_summary", "chem_summary"):
        sec = data.get(k) if isinstance(data.get(k), dict) else {}
        for s in STAGES:
            if not isinstance(sec.get(s), dict):
                sec[s] = {}
        data[k] = sec
    return data


def norm_locks(data):
    if not isinstance(data, list):
        return []
    out = []
    for x in data:
        if isinstance(x, dict) and x.get("chat"):
            out.append({"chat": str(x["chat"]).strip(), "link": str(x.get("link", "")).strip()})
        elif isinstance(x, (str, int)):
            s = str(x).strip()
            if s:
                out.append({"chat": s, "link": f"https://t.me/{s[1:]}" if s.startswith("@") else ""})
    return out


def count_files(node):
    if isinstance(node, list):
        return len(node)
    if isinstance(node, dict):
        return sum(count_files(v) for v in node.values())
    return 0


def admin_ids():
    extra = load_json(ADMINS_DB, [])
    ids = {ADMIN_ID}
    if isinstance(extra, list):
        for x in extra:
            try:
                ids.add(int(x))
            except Exception:
                pass
    return ids


def is_admin(uid):
    return int(uid) in admin_ids()


def is_super(uid):
    return int(uid) == ADMIN_ID


def set_state(uid, step, data=None):
    STATES[uid] = {"step": step, "data": data or {}}


def clear_state(uid):
    STATES.pop(uid, None)


def main_kb(uid):
    kb = types.ReplyKeyboardMarkup(resize_keyboard=True)
    kb.row("🧬 بانک تست جامع زیست", "⚛️ بانک تست جامع فیزیک")
    kb.row("📝 جمع‌بندی زیست", "🧪 جمع‌بندی شیمی")
    if is_admin(uid):
        kb.row("🛠 پنل ادمین")
    return kb


def admin_kb():
    kb = types.ReplyKeyboardMarkup(resize_keyboard=True)
    kb.row("➕ افزودن فایل", "🗑 حذف فایل")
    kb.row("📢 افزودن چنل", "❌ حذف چنل")
    kb.row("↪️ فوروارد عمومی", "📣 پیام همگانی")
    kb.row("💾 بک‌آپ فوری", "📊 آمار")
    kb.row("👤 افزودن ادمین", "⬅️ بازگشت به منو")
    return kb


def missing_locks(uid):
    if is_admin(uid):
        return []
    locks = norm_locks(load_json(LOCKS_DB, []))
    res = []
    for item in locks:
        ch = item["chat"]
        try:
            ref = int(ch) if ch.lstrip("-").isdigit() else ch
            m = bot.get_chat_member(ref, uid)
            if m.status in ("left", "kicked"):
                res.append(item)
        except Exception:
            res.append(item)
    return res


def send_locks(chat_id, items):
    mk = types.InlineKeyboardMarkup()
    for i, item in enumerate(items, 1):
        link = item.get("link") or (f"https://t.me/{item['chat'][1:]}" if item["chat"].startswith("@") else "")
        if link:
            mk.add(types.InlineKeyboardButton(f"عضویت در کانال {i}", url=link))
    mk.add(types.InlineKeyboardButton("✅ عضو شدم، بررسی کن", callback_data="check_join"))
    bot.send_message(chat_id, "ابتدا در کانال‌های زیر عضو شو:", reply_markup=mk)


def push_backups(target_id):
    stamp = datetime.now().strftime("%Y-%m-%d %H:%M")
    sent = []
    for p in (USERS_DB, FILES_DB, LOCKS_DB, ADMINS_DB):
        if os.path.exists(p):
            with open(p, "rb") as f:
                bot.send_document(target_id, f, caption=f"BACKUP | {p} | {stamp}")
            sent.append(p)
    return sent


@bot.message_handler(commands=["backup"])
def cmd_backup(m):
    if not is_super(m.from_user.id):
        return
    sent = push_backups(ADMIN_ID)
    try:
        push_backups(STORAGE_CHANNEL)
    except Exception:
        pass
    bot.send_message(ADMIN_ID, "بک‌آپ شد:\n" + "\n".join(sent) if sent else "فایلی نبود.")


@bot.message_handler(commands=["restore"])
def cmd_restore(m):
    if not is_super(m.from_user.id) or not m.reply_to_message or not m.reply_to_message.document:
        return
    doc = m.reply_to_message.document
    target = RESTORE_MAP.get(doc.file_name or "")
    if not target:
        bot.reply_to(m, "فایل نامعتبر است.")
        return
    info = bot.get_file(doc.file_id)
    data = json.loads(bot.download_file(info.file_path).decode("utf-8"))
    if target == FILES_DB:
        data = norm_catalog(data)
    elif target == LOCKS_DB:
        data = norm_locks(data)
    save_json(target, data)
    bot.reply_to(m, f"بازیابی شد: {doc.file_name}")


@bot.message_handler(commands=["start"])
def cmd_start(m):
    clear_state(m.from_user.id)
    u = m.from_user
    k = str(u.id)
    users = load_json(USERS_DB, {})
    is_new = k not in users
    users[k] = {
        "id": u.id,
        "first_name": u.first_name or "",
        "username": u.username or "",
        "joined_at": users.get(k, {}).get("joined_at") or datetime.now().isoformat(),
        "last_seen": datetime.now().isoformat(),
    }
    save_json(USERS_DB, users)
    bot.send_message(m.chat.id, "سلام رفیق به ربات ما خوش اومدی", reply_markup=main_kb(u.id))
    if is_new:
        try:
            bot.send_message(ADMIN_ID, f"کاربر جدید: {u.first_name or '-'} | {u.id}")
        except Exception:
            pass


@bot.callback_query_handler(func=lambda c: c.data == "check_join")
def cb_check_join(c):
    miss = missing_locks(c.from_user.id)
    if miss:
        bot.answer_callback_query(c.id, "هنوز عضو نشدی.", show_alert=True)
        return
    bot.answer_callback_query(c.id, "تایید شد!")
    bot.send_message(c.message.chat.id, "بخش مورد نظرت رو انتخاب کن:", reply_markup=main_kb(c.from_user.id))


@bot.message_handler(func=lambda m: m.text in SECTIONS)
def open_section(m):
    clear_state(m.from_user.id)
    miss = missing_locks(m.from_user.id)
    if miss:
        send_locks(m.chat.id, miss)
        return
    sec = SECTIONS[m.text]
    cat = norm_catalog(load_json(FILES_DB, {}))
    mk = types.InlineKeyboardMarkup()
    if sec == "bio_testbank":
        for code, title in GRADES.items():
            mk.add(types.InlineKeyboardButton(f"پایه {title} ({count_files(cat['bio_testbank'][code])})", callback_data=f"b:bio_testbank:{code}"))
        bot.send_message(m.chat.id, "پایه را انتخاب کن:", reply_markup=mk)
    elif sec in ("bio_summary", "chem_summary"):
        for code, title in STAGES.items():
            mk.add(types.InlineKeyboardButton(f"{title} ({count_files(cat[sec][code])})", callback_data=f"b:{sec}:{code}"))
        bot.send_message(m.chat.id, "مرحله را انتخاب کن:", reply_markup=mk)
    else:
        chs = list(cat["phy_testbank"].items())
        if not chs:
            bot.send_message(m.chat.id, "فعلاً خالی است.")
            return
        for i, (name, items) in enumerate(chs):
            mk.add(types.InlineKeyboardButton(f"{name} ({len(items)})", callback_data=f"f:phy_testbank:_:{i}"))
        bot.send_message(m.chat.id, "فصل را انتخاب کن:", reply_markup=mk)


@bot.callback_query_handler(func=lambda c: c.data.startswith("b:"))
def cb_bucket(c):
    _, sec, code = c.data.split(":", 2)
    cat = norm_catalog(load_json(FILES_DB, {}))
    bucket = cat.get(sec, {}).get(code, {})
    if not bucket:
        bot.answer_callback_query(c.id, "خالی است.")
        return
    mk = types.InlineKeyboardMarkup()
    for i, (name, items) in enumerate(bucket.items()):
        mk.add(types.InlineKeyboardButton(f"{name} ({len(items)})", callback_data=f"f:{sec}:{code}:{i}"))
    bot.edit_message_text("فصل را انتخاب کن:", c.message.chat.id, c.message.message_id, reply_markup=mk)


@bot.callback_query_handler(func=lambda c: c.data.startswith("f:"))
def cb_files(c):
    _, sec, code, idx_s = c.data.split(":", 3)
    idx = int(idx_s)
    cat = norm_catalog(load_json(FILES_DB, {}))
    bucket = cat.get(sec, {}) if code == "_" else cat.get(sec, {}).get(code, {})
    chs = list(bucket.items())
    if idx < 0 or idx >= len(chs):
        return
    _, items = chs[idx]
    bot.answer_callback_query(c.id, "در حال ارسال...")
    for it in items:
        try:
            bot.copy_message(c.message.chat.id, STORAGE_CHANNEL, int(it["msg_id"]))
            time.sleep(0.05)
        except Exception:
            pass


def broadcast_worker(admin_id, chat_id, msg_id, mode):
    users = load_json(USERS_DB, {})
    ok = fail = 0
    for uid_s in list(users.keys()):
        try:
            if mode == "forward":
                bot.forward_message(int(uid_s), chat_id, msg_id)
            else:
                bot.copy_message(int(uid_s), chat_id, msg_id)
            ok += 1
            time.sleep(0.05)
        except Exception:
            fail += 1
    try:
        bot.send_message(admin_id, f"تمام شد. موفق: {ok} | ناموفق: {fail}")
    except Exception:
        pass


@bot.message_handler(
    content_types=["text", "document", "photo", "video", "audio"],
    func=lambda m: is_admin(m.from_user.id) and (m.text in ADMIN_BTNS or m.text in SECTIONS or m.from_user.id in STATES),
)
def admin_router(m):
    uid = m.from_user.id
    t = m.text or ""

    if t in ADMIN_BTNS or t in SECTIONS:
        clear_state(uid)
        if t == "⬅️ بازگشت به منو":
            bot.send_message(m.chat.id, "منوی اصلی:", reply_markup=main_kb(uid))
        elif t == "🛠 پنل ادمین":
            bot.send_message(m.chat.id, "پنل ادمین", reply_markup=admin_kb())
        elif t == "📊 آمار":
            users = load_json(USERS_DB, {})
            cat = norm_catalog(load_json(FILES_DB, {}))
            locks = norm_locks(load_json(LOCKS_DB, []))
            bot.send_message(
                m.chat.id,
                f"📊 آمار ربات\n\n• کاربران: {len(users)}\n• کل فایل‌ها: {count_files(cat)}\n• کانال‌های قفل: {len(locks)}",
            )
        elif t == "💾 بک‌آپ فوری" and is_super(uid):
            cmd_backup(m)
        elif t == "➕ افزودن فایل":
            set_state(uid, "add_file_meta")
            bot.send_message(m.chat.id, "فرمت: bio_testbank|10|فصل ۱")
        elif t == "🗑 حذف فایل":
            set_state(uid, "del_file_meta")
            bot.send_message(m.chat.id, "فرمت: bio_testbank|10|فصل ۱")
        elif t == "📢 افزودن چنل":
            set_state(uid, "add_lock")
            bot.send_message(m.chat.id, "آیدی کانال (یا -100...|لینک دعوت):")
        elif t == "❌ حذف چنل":
            locks = norm_locks(load_json(LOCKS_DB, []))
            if not locks:
                bot.send_message(m.chat.id, "کانالی ثبت نشده.")
                return
            set_state(uid, "del_lock")
            bot.send_message(m.chat.id, "\n".join(f"{i+1}. {x['chat']}" for i, x in enumerate(locks)))
        elif t == "↪️ فوروارد عمومی":
            set_state(uid, "bcast_fwd")
            bot.send_message(m.chat.id, "پیام را بفرست:")
        elif t == "📣 پیام همگانی":
            set_state(uid, "bcast_copy")
            bot.send_message(m.chat.id, "پیام را بفرست:")
        elif t == "👤 افزودن ادمین" and is_super(uid):
            set_state(uid, "add_admin")
            bot.send_message(m.chat.id, "آیدی عددی را بفرست یا ریپلای کن:")
        elif t in SECTIONS:
            open_section(m)
        return

    st = STATES.get(uid)
    if not st:
        return
    step = st["step"]

    if step == "add_lock":
        parts = [p.strip() for p in t.split("|", 1)]
        ch = parts[0]
        link = parts[1] if len(parts) == 2 else (f"https://t.me/{ch[1:]}" if ch.startswith("@") else "")
        locks = norm_locks(load_json(LOCKS_DB, []))
        if not any(x["chat"] == ch for x in locks):
            locks.append({"chat": ch, "link": link})
            save_json(LOCKS_DB, locks)
        clear_state(uid)
        bot.send_message(m.chat.id, "ثبت شد.", reply_markup=admin_kb())
    elif step == "del_lock":
        locks = norm_locks(load_json(LOCKS_DB, []))
        if t.isdigit() and 1 <= int(t) <= len(locks):
            locks.pop(int(t) - 1)
            save_json(LOCKS_DB, locks)
        clear_state(uid)
        bot.send_message(m.chat.id, "به‌روزرسانی شد.", reply_markup=admin_kb())
    elif step == "add_file_meta":
        parts = [p.strip() for p in t.split("|")]
        if len(parts) != 3:
            bot.send_message(m.chat.id, "فرمت اشتباه است.")
            return
        st["data"] = {"sec": parts[0], "bucket": parts[1], "ch": parts[2]}
        st["step"] = "add_file_doc"
        bot.send_message(m.chat.id, "فایل را بفرست:")
    elif step == "add_file_doc":
        meta = st["data"]
        copied = bot.copy_message(STORAGE_CHANNEL, m.chat.id, m.message_id)
        cat = norm_catalog(load_json(FILES_DB, {}))
        sec = cat.setdefault(meta["sec"], {})
        bucket = sec if meta["bucket"] == "_" else sec.setdefault(meta["bucket"], {})
        title = m.caption or (m.document.file_name if m.document else "فایل")
        bucket.setdefault(meta["ch"], []).append({"msg_id": copied.message_id, "title": title})
        save_json(FILES_DB, cat)
        clear_state(uid)
        bot.send_message(m.chat.id, "فایل ذخیره شد.", reply_markup=admin_kb())
    elif step == "del_file_meta":
        parts = [p.strip() for p in t.split("|")]
        if len(parts) != 3:
            bot.send_message(m.chat.id, "فرمت اشتباه است.")
            return
        sec, bkt, ch = parts
        cat = norm_catalog(load_json(FILES_DB, {}))
        bucket = cat.get(sec, {}) if bkt == "_" else cat.get(sec, {}).get(bkt, {})
        items = bucket.get(ch, [])
        if not items:
            clear_state(uid)
            bot.send_message(m.chat.id, "فایلی پیدا نشد.", reply_markup=admin_kb())
            return
        st["data"] = {"sec": sec, "bucket": bkt, "ch": ch}
        st["step"] = "del_file_pick"
        bot.send_message(m.chat.id, "\n".join(f"{i+1}. {it.get('title', 'فایل')}" for i, it in enumerate(items)))
    elif step == "del_file_pick":
        if t.isdigit():
            meta = st["data"]
            cat = norm_catalog(load_json(FILES_DB, {}))
            bucket = cat.get(meta["sec"], {}) if meta["bucket"] == "_" else cat.get(meta["sec"], {}).get(meta["bucket"], {})
            items = bucket.get(meta["ch"], [])
            idx = int(t) - 1
            if 0 <= idx < len(items):
                items.pop(idx)
                if not items:
                    bucket.pop(meta["ch"], None)
                save_json(FILES_DB, cat)
        clear_state(uid)
        bot.send_message(m.chat.id, "حذف شد.", reply_markup=admin_kb())
    elif step == "add_admin":
        target = m.reply_to_message.from_user.id if (m.reply_to_message and m.reply_to_message.from_user) else (int(t) if t.isdigit() else None)
        if target and target != ADMIN_ID:
            admins = load_json(ADMINS_DB, [])
            if target not in admins:
                admins.append(target)
                save_json(ADMINS_DB, admins)
        clear_state(uid)
        bot.send_message(m.chat.id, "ادمین ثبت شد.", reply_markup=admin_kb())
    elif step in ("bcast_fwd", "bcast_copy"):
        mode = "forward" if step == "bcast_fwd" else "copy"
        clear_state(uid)
        bot.send_message(m.chat.id, "شروع ارسال در پس‌زمینه...", reply_markup=admin_kb())
        threading.Thread(target=broadcast_worker, args=(uid, m.chat.id, m.message_id, mode), daemon=True).start()


if __name__ == "__main__":
    print(f"Bot starting... ADMIN_ID={ADMIN_ID}, STORAGE_CHANNEL={STORAGE_CHANNEL}", flush=True)
    while True:
        try:
            bot.infinity_polling(skip_pending=False, timeout=20, long_polling_timeout=20)
        except Exception as e:
            print(f"Polling crashed: {repr(e)}", flush=True)
            time.sleep(5)
