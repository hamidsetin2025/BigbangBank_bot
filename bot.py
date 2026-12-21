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
    raise RuntimeError("BOT_TOKEN is not set!")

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
    "🧪 بانک تست جامع شیمی": "chem_testbank",
    "📝 جمع‌بندی زیست": "bio_summary",
    "⚗️ جمع‌بندی شیمی": "chem_summary",
}
SEC_TITLES = {v: k for k, v in SECTIONS.items()}

GRADES = {"10": "دهم", "11": "یازدهم", "12": "دوازدهم"}

CHEM_GRADES = {
    "10": ("دهم", 3),
    "11": ("یازدهم", 3),
    "12": ("دوازدهم", 4),
}

BIO_SUMMARY_ITEMS = {
    "10_c1": "دهم - فصل ۱",
    "10_c2": "دهم - فصل ۲",
    "10_c3": "دهم - فصل ۳",
    "10_c4": "دهم - فصل ۴",
    "10_c5": "دهم - فصل ۵",
    "10_plant": "دهم - گیاهی",
    "10_animal": "دهم - جانوری",
    "11_c1": "یازدهم - فصل ۱",
    "11_c2": "یازدهم - فصل ۲",
    "11_c3": "یازدهم - فصل ۳",
    "11_c4": "یازدهم - فصل ۴",
    "11_c5": "یازدهم - فصل ۵",
    "11_c6": "یازدهم - فصل ۶",
    "11_c7": "یازدهم - فصل ۷",
    "12_c1": "دوازدهم - فصل ۱",
    "12_c2": "دوازدهم - فصل ۲",
    "12_c3": "دوازدهم - فصل ۳",
    "12_c4": "دوازدهم - فصل ۴",
    "12_c5": "دوازدهم - فصل ۵",
    "12_c6": "دوازدهم - فصل ۶",
    "12_c7_8": "دوازدهم - فصل ۷ و ۸",
}

CHEM_STAGES = {f"stage_{i}": f"مرحله {i}" for i in range(1, 8)}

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


def norm_chapter_entry(entry):
    if isinstance(entry, dict) and ("questions" in entry or "answers" in entry):
        q = entry.get("questions") if isinstance(entry.get("questions"), list) else []
        a = entry.get("answers") if isinstance(entry.get("answers"), list) else []
        return {"questions": q, "answers": a}
    if isinstance(entry, list):
        return {"questions": entry, "answers": []}
    return {"questions": [], "answers": []}


def norm_catalog(data):
    if not isinstance(data, dict):
        data = {}

    bio = data.get("bio_testbank") if isinstance(data.get("bio_testbank"), dict) else {}
    for g in GRADES:
        grade_dict = bio.get(g) if isinstance(bio.get(g), dict) else {}
        for ch, val in list(grade_dict.items()):
            grade_dict[ch] = norm_chapter_entry(val)
        bio[g] = grade_dict
    data["bio_testbank"] = bio

    chem = data.get("chem_testbank") if isinstance(data.get("chem_testbank"), dict) else {}
    for g, (_, ch_count) in CHEM_GRADES.items():
        grade_dict = chem.get(g) if isinstance(chem.get(g), dict) else {}
        for i in range(1, ch_count + 1):
            ch_name = f"فصل {i}"
            grade_dict[ch_name] = norm_chapter_entry(grade_dict.get(ch_name))
        for ch, val in list(grade_dict.items()):
            grade_dict[ch] = norm_chapter_entry(val)
        chem[g] = grade_dict
    data["chem_testbank"] = chem

    bio_sum = data.get("bio_summary") if isinstance(data.get("bio_summary"), dict) else {}
    for code in BIO_SUMMARY_ITEMS:
        bucket = bio_sum.get(code) if isinstance(bio_sum.get(code), dict) else {}
        for ch, val in list(bucket.items()):
            bucket[ch] = norm_chapter_entry(val)
        bio_sum[code] = bucket
    data["bio_summary"] = bio_sum

    chem_sum = data.get("chem_summary") if isinstance(data.get("chem_summary"), dict) else {}
    for code in CHEM_STAGES:
        bucket = chem_sum.get(code) if isinstance(chem_sum.get(code), dict) else {}
        for ch, val in list(bucket.items()):
            bucket[ch] = norm_chapter_entry(val)
        chem_sum[code] = bucket
    data["chem_summary"] = chem_sum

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
        if set(node.keys()).issubset({"questions", "answers"}) and ("questions" in node or "answers" in node):
            return len(node.get("questions") or []) + len(node.get("answers") or [])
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
    kb.row("🧬 بانک تست جامع زیست", "🧪 بانک تست جامع شیمی")
    kb.row("📝 جمع‌بندی زیست", "⚗️ جمع‌بندی شیمی")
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


def get_bucket(cat, sec, code):
    if code == "_":
        return cat.get(sec, {})
    return cat.get(sec, {}).get(code, {})


def build_section_markup(sec, cat):
    mk = types.InlineKeyboardMarkup(row_width=2)
    if sec == "bio_testbank":
        btns = [
            types.InlineKeyboardButton(
                f"پایه {title} ({count_files(cat['bio_testbank'][code])})",
                callback_data=f"b:bio_testbank:{code}",
            )
            for code, title in GRADES.items()
        ]
        mk.add(*btns)
        prompt = "پایه را انتخاب کن:"
    elif sec == "chem_testbank":
        btns = [
            types.InlineKeyboardButton(
                f"پایه {title} ({count_files(cat['chem_testbank'][code])})",
                callback_data=f"b:chem_testbank:{code}",
            )
            for code, (title, _) in CHEM_GRADES.items()
        ]
        mk.add(*btns)
        prompt = "پایه را انتخاب کن:"
    elif sec == "bio_summary":
        btns = [
            types.InlineKeyboardButton(
                f"{title} ({count_files(cat['bio_summary'][code])})",
                callback_data=f"b:bio_summary:{code}",
            )
            for code, title in BIO_SUMMARY_ITEMS.items()
        ]
        mk.add(*btns)
        prompt = "بخش جمع‌بندی زیست را انتخاب کن:"
    else:
        btns = [
            types.InlineKeyboardButton(
                f"{title} ({count_files(cat['chem_summary'][code])})",
                callback_data=f"b:chem_summary:{code}",
            )
            for code, title in CHEM_STAGES.items()
        ]
        mk.add(*btns)
        prompt = "مرحله جمع‌بندی شیمی را انتخاب کن:"
    mk.add(types.InlineKeyboardButton("⬅️ بازگشت", callback_data="back:main"))
    return prompt, mk


def build_bucket_markup(sec, code, cat):
    bucket = get_bucket(cat, sec, code)
    mk = types.InlineKeyboardMarkup(row_width=2)
    if bucket:
        btns = [
            types.InlineKeyboardButton(
                f"{name} ({count_files(items)})",
                callback_data=f"f:{sec}:{code}:{i}",
            )
            for i, (name, items) in enumerate(bucket.items())
        ]
        mk.add(*btns)
    mk.add(types.InlineKeyboardButton("⬅️ بازگشت", callback_data=f"back:sec:{sec}"))
    return mk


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
        "last_
