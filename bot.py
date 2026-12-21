import json
import os
import secrets
import tempfile
import threading
import time
from datetime import datetime, timezone
import telebot
from telebot import types

BOT_TOKEN = os.getenv("BOT_TOKEN")
if not BOT_TOKEN:
    raise RuntimeError("BOT_TOKEN is not set!")

ADMIN_ID = int(os.getenv("ADMIN_ID", "6202317657"))
STORAGE_CHANNEL = int(os.getenv("STORAGE_CHANNEL", "-1002894769034"))
DATA_DIR = os.getenv("DATA_DIR", ".")

USERS_DB = os.path.join(DATA_DIR, "users_db.json")
FILES_DB = os.path.join(DATA_DIR, "testbank_chapters_db.json")
LOCKS_DB = os.path.join(DATA_DIR, "locked_channels_db.json")
ADMINS_DB = os.path.join(DATA_DIR, "admins_db.json")
DRAWS_DB = os.path.join(DATA_DIR, "draws_db.json")

RESTORE_MAP = {
    "users_db.json": USERS_DB,
    "testbank_chapters_db.json": FILES_DB,
    "locked_channels_db.json": LOCKS_DB,
    "admins_db.json": ADMINS_DB,
    "draws_db.json": DRAWS_DB,
}

SECTIONS = {
    "🧬 بانک تست جامع زیست": "bio_testbank",
    "🧪 بانک تست جامع شیمی": "chem_testbank",
    "📝 جمع‌بندی زیست": "bio_summary",
    "⚗️ جمع‌بندی شیمی": "chem_summary",
}
SUMMARY_SECTIONS = {"bio_summary", "chem_summary"}

GRADES = {"10": "دهم", "11": "یازدهم", "12": "دوازدهم"}

CHEM_GRADES = {
    "10": ("دهم", 3),
    "11": ("یازدهم", 3),
    "12": ("دوازدهم", 4),
}

BIO_STAGES = {f"stage_{i}": f"مرحله {i}" for i in range(1, 16)}
CHEM_STAGES = {f"stage_{i}": f"مرحله {i}" for i in range(1, 8)}

ADMIN_BTNS = {
    "➕ افزودن فایل", "🗑 حذف فایل", "📢 افزودن چنل", "❌ حذف چنل",
    "↪️ فوروارد عمومی", "📣 پیام همگانی", "🎲 قرعه‌کشی", "💾 بک‌آپ فوری",
    "📊 آمار", "👤 افزودن ادمین", "🛠 پنل ادمین", "⬅️ بازگشت به منو",
}

bot = telebot.TeleBot(BOT_TOKEN, threaded=True, num_threads=8)
DB_LOCK = threading.Lock()
CACHE_LOCK = threading.Lock()
LOTTERY_LOCK = threading.Lock()
STATES = {}

_CAT_CACHE = {"mtime": None, "data": None}
_LOCKS_CACHE = {"mtime": None, "data": None}
_ADMINS_CACHE = {"mtime": None, "expires": 0.0, "ids": {ADMIN_ID}}
_MEMBER_CACHE = {}  # (uid, chat_key) -> (expires_at, is_missing)


def invalidate_cat_cache():
    with CACHE_LOCK:
        _CAT_CACHE["mtime"] = None
        _CAT_CACHE["data"] = None


def invalidate_locks_cache(uid=None):
    with CACHE_LOCK:
        _LOCKS_CACHE["mtime"] = None
        _LOCKS_CACHE["data"] = None
        if uid is None:
            _MEMBER_CACHE.clear()
        else:
            for k in [key for key in _MEMBER_CACHE if key[0] == int(uid)]:
                _MEMBER_CACHE.pop(k, None)


def invalidate_admins_cache():
    with CACHE_LOCK:
        _ADMINS_CACHE["mtime"] = None
        _ADMINS_CACHE["expires"] = 0.0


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
    if path == FILES_DB:
        invalidate_cat_cache()
    elif path == LOCKS_DB:
        invalidate_locks_cache()
    elif path == ADMINS_DB:
        invalidate_admins_cache()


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


def is_qa_entry(node):
    return isinstance(node, dict) and ("questions" in node or "answers" in node) and set(node.keys()).issubset({"questions", "answers"})


def norm_chapter_entry(entry):
    if isinstance(entry, dict) and ("questions" in entry or "answers" in entry):
        q = entry.get("questions") if isinstance(entry.get("questions"), list) else []
        a = entry.get("answers") if isinstance(entry.get("answers"), list) else []
        return {"questions": q, "answers": a}
    if isinstance(entry, list):
        return {"questions": entry, "answers": []}
    return {"questions": [], "answers": []}


def extract_summary_entry(raw_bucket):
    if is_qa_entry(raw_bucket):
        return norm_chapter_entry(raw_bucket)
    entry = {"questions": [], "answers": []}
    if isinstance(raw_bucket, dict):
        for val in raw_bucket.values():
            part = norm_chapter_entry(val)
            entry["questions"].extend(part["questions"])
            entry["answers"].extend(part["answers"])
    return entry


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
    for code in BIO_STAGES:
        bio_sum[code] = extract_summary_entry(bio_sum.get(code))
    data["bio_summary"] = bio_sum

    chem_sum = data.get("chem_summary") if isinstance(data.get("chem_summary"), dict) else {}
    for code in CHEM_STAGES:
        chem_sum[code] = extract_summary_entry(chem_sum.get(code))
    data["chem_summary"] = chem_sum

    return data


def get_catalog():
    mtime = os.path.getmtime(FILES_DB) if os.path.exists(FILES_DB) else None
    with CACHE_LOCK:
        if _CAT_CACHE["data"] is not None and _CAT_CACHE["mtime"] == mtime:
            return _CAT_CACHE["data"]
    cat = norm_catalog(load_json(FILES_DB, {}))
    with CACHE_LOCK:
        _CAT_CACHE["mtime"] = mtime
        _CAT_CACHE["data"] = cat
    return cat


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


def get_locks():
    mtime = os.path.getmtime(LOCKS_DB) if os.path.exists(LOCKS_DB) else None
    with CACHE_LOCK:
        if _LOCKS_CACHE["data"] is not None and _LOCKS_CACHE["mtime"] == mtime:
            return _LOCKS_CACHE["data"]
    locks = norm_locks(load_json(LOCKS_DB, []))
    with CACHE_LOCK:
        _LOCKS_CACHE["mtime"] = mtime
        _LOCKS_CACHE["data"] = locks
    return locks


def count_files(node):
    if isinstance(node, list):
        return len(node)
    if isinstance(node, dict):
        if is_qa_entry(node):
            return len(node.get("questions") or []) + len(node.get("answers") or [])
        return sum(count_files(v) for v in node.values())
    return 0


def admin_ids():
    now = time.time()
    mtime = os.path.getmtime(ADMINS_DB) if os.path.exists(ADMINS_DB) else None
    with CACHE_LOCK:
        if _ADMINS_CACHE["mtime"] == mtime and _ADMINS_CACHE["expires"] > now:
            return _ADMINS_CACHE["ids"]
    extra = load_json(ADMINS_DB, [])
    ids = {ADMIN_ID}
    if isinstance(extra, list):
        for x in extra:
            try:
                ids.add(int(x))
            except Exception:
                pass
    with CACHE_LOCK:
        _ADMINS_CACHE["mtime"] = mtime
        _ADMINS_CACHE["expires"] = now + 30.0
        _ADMINS_CACHE["ids"] = ids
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
    kb.row("🎲 قرعه‌کشی", "💾 بک‌آپ فوری")
    kb.row("📊 آمار", "👤 افزودن ادمین")
    kb.row("⬅️ بازگشت به منو")
    return kb


def missing_locks(uid, ttl=45.0):
    if is_admin(uid):
        return []
    locks = get_locks()
    if not locks:
        return []
    now = time.time()
    res = []
