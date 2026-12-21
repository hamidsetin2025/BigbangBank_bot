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
SUMMARY_SECTIONS = {"bio_summary", "chem_summary"}

GRADES = {"10": "دهم", "11": "یازدهم", "12": "دوازدهم"}

CHEM_GRADES = {
    "10": ("دهم", 3),
    "11": ("یازدهم", 3),
    "12": ("دوازدهم", 4),
}

BIO_STAGES = {f"stage_{i}": f"مرحله {i}" for i in range(1, 15)}
CHEM_STAGES = {f"stage_{i}": f"مرحله {i}" for i in range(1, 8)}

ADMIN_BTNS = {
    "➕ افزودن فایل", "🗑 حذف فایل", "📢 افزودن چنل", "❌ حذف چنل",
    "↪️ فوروارد عمومی", "📣 پیام همگانی", "💾 بک‌آپ فوری", "📊 آمار",
    "👤 افزودن ادمین", "🛠 پنل ادمین", "⬅️ بازگشت به منو",
}

bot = telebot.TeleBot(BOT_TOKEN, threaded=True, num_threads=8)
DB_LOCK = threading.Lock()
CACHE_LOCK = threading.Lock()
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
