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

# اگر می‌خواهی فقط اعضای گروه‌های خاصی واجد شرایط باشند، آیدی عددی -100... بگذار.
# اگر خالی بماند، بین تمام کسانی که ربات را استارت کرده‌اند قرعه‌کشی می‌شود.
REQUIRED_GROUPS: list[int] = []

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

VALID_MEMBER_STATUSES = {"creator", "administrator", "member", "restricted"}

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
    for item in locks:
        ch = item["chat"]
        cache_key = (int(uid), ch)
        with CACHE_LOCK:
            hit = _MEMBER_CACHE.get(cache_key)
            if hit and hit[0] > now:
                if hit[1]:
                    res.append(item)
                continue
        is_missing = True
        try:
            ref = int(ch) if ch.lstrip("-").isdigit() else ch
            m = bot.get_chat_member(ref, uid)
            is_missing = m.status in ("left", "kicked")
        except Exception:
            is_missing = True
        with CACHE_LOCK:
            _MEMBER_CACHE[cache_key] = (now + ttl, is_missing)
        if is_missing:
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
    for p in (USERS_DB, FILES_DB, LOCKS_DB, ADMINS_DB, DRAWS_DB):
        if os.path.exists(p):
            with open(p, "rb") as f:
                bot.send_document(target_id, f, caption=f"BACKUP | {os.path.basename(p)} | {stamp}")
            sent.append(os.path.basename(p))
    return sent


def check_member_safe(chat_id, user_id, retries=2):
    for _ in range(retries + 1):
        try:
            member = bot.get_chat_member(chat_id, user_id)
            status = getattr(member, "status", None)
            if status in VALID_MEMBER_STATUSES:
                if status == "restricted" and getattr(member, "is_member", True) is False:
                    return False
                return True
            return False
        except Exception as e:
            msg = str(e).lower()
            if "retry after" in msg or "too many requests" in msg:
                wait = getattr(e, "result_params", {}).get("retry_after", 3) if hasattr(e, "result_params") else 3
                time.sleep(min(float(wait) + 0.5, 15.0))
                continue
            return False
    return False


def is_member_of_all_groups(user_id, group_ids):
    if not group_ids:
        return True
    for chat_id in group_ids:
        if not check_member_safe(chat_id, user_id):
            return False
        time.sleep(0.05)
    return True


def save_draw_record(record):
    data = load_json(DRAWS_DB, {"draws": []})
    if not isinstance(data, dict) or not isinstance(data.get("draws"), list):
        data = {"draws": []}
    data["draws"].append(record)
    save_json(DRAWS_DB, data)


def lottery_worker(admin_id, chat_id, status_msg_id, winners_count):
    with LOTTERY_LOCK:
        try:
            excluded = set(admin_ids())
            excluded.add(ADMIN_ID)
            users_raw = load_json(USERS_DB, {})
            if not isinstance(users_raw, dict):
                users_raw = {}

            candidates = []
            for uid_s, u in users_raw.items():
                if not isinstance(u, dict):
                    continue
                try:
                    uid_int = int(u.get("id", uid_s))
                except Exception:
                    continue
                if uid_int in excluded:
                    continue
                candidates.append({
                    "id": uid_int,
                    "first_name": u.get("first_name") or "",
                    "username": u.get("username") or "",
                })

            total_started = len(candidates)
            if total_started == 0:
                bot.edit_message_text(
                    "❌ هیچ کاربری در لیست قرعه‌کشی ثبت نشده است.",
                    chat_id,
                    status_msg_id,
                )
                return

            if REQUIRED_GROUPS:
                eligible = []
                excluded_count = 0
                for idx_u, u in enumerate(candidates, 1):
                    if is_member_of_all_groups(u["id"], REQUIRED_GROUPS):
                        eligible.append(u)
                    else:
                        excluded_count += 1

                    if idx_u % 25 == 0 or idx_u == total_started:
                        try:
                            bot.edit_message_text(
                                f"⏳ بررسی عضویت: {idx_u}/{total_started} | واجد شرایط: {len(eligible)}",
                                chat_id,
                                status_msg_id,
                            )
                        except Exception:
                            pass
            else:
                eligible = candidates
                excluded_count = 0

            if not eligible:
                bot.edit_message_text(
                    "❌ هیچ کاربر واجد شرایطی پیدا نشد.",
                    chat_id,
                    status_msg_id,
                )
                return

            actual_count = min(winners_count, len(eligible))
            pool = eligible.copy()
            winners = [pool.pop(secrets.randbelow(len(pool))) for _ in range(actual_count)]

            draw_id = secrets.token_hex(4).upper()
            record = {
                "draw_id": draw_id,
                "timestamp": datetime.now(timezone.utc).isoformat(),
                "drawn_by": admin_id,
                "total_started": total_started,
                "eligible_count": len(eligible),
                "excluded_count": excluded_count,
                "requested_winners": winners_count,
                "actual_winners": actual_count,
                "groups": REQUIRED_GROUPS,
                "winners": [w["id"] for w in winners],
            }
            save_draw_record(record)

            lines = [
                f"🎉 <b>نتیجه قرعه‌کشی</b> (کد: <code>{draw_id}</code>)",
                f"• کل استارت‌خورده‌ها: {total_started}",
                f"• واجد شرایط: {len(eligible)}",
            ]
            if REQUIRED_GROUPS:
                lines.append(f"• ردشده/خارج از گروه‌ها: {excluded_count}")
            lines.append("\n<b>برندگان:</b>")
            for i, w in enumerate(winners, 1):
                uname = f"@{w['username']}" if w.get("username") else "بدون یوزرنیم"
                name = w.get("first_name") or "کاربر"
                lines.append(f"{i}. {name} | {uname} | <code>{w['id']}</code>")

            bot.edit_message_text("\n".join(lines), chat_id, status_msg_id, parse_mode="HTML")
        except Exception as e:
            try:
                bot.edit_message_text(f"❌ خطا در اجرای قرعه‌کشی: {e}", chat_id, status_msg_id)
            except Exception:
                pass


def get_bucket(cat, sec, code):
    if code == "_":
        return cat.get(sec, {})
    return cat.get(sec, {}).get(code, {})


def build_files_markup(sec, code, idx_or_key, entry, back_cb, title):
    entry = norm_chapter_entry(entry)
    q_cnt = len(entry["questions"])
    a_cnt = len(entry["answers"])

    mk = types.InlineKeyboardMarkup()
    mk.row(
        types.InlineKeyboardButton(f"📄 سؤال ({q_cnt})", callback_data=f"send:{sec}:{code}:{idx_or_key}:questions"),
        types.InlineKeyboardButton(f"✅ پاسخنامه ({a_cnt})", callback_data=f"send:{sec}:{code}:{idx_or_key}:answers"),
    )
    mk.add(types.InlineKeyboardButton("⬅️ بازگشت", callback_data=back_cb))
    return f"«{title}» — فایل مورد نظر را انتخاب کن:", mk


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
            for code, title in BIO_STAGES.items()
        ]
        mk.add(*btns)
        prompt = "مرحله جمع‌بندی زیست را انتخاب کن:"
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
    invalidate_locks_cache(c.from_user.id)
    miss = missing_locks(c.from_user.id, ttl=15.0)
    if miss:
        bot.answer_callback_query(c.id, "هنوز عضو نشدی.", show_alert=True)
        return
    bot.answer_callback_query(c.id, "تایید شد!")
    bot.send_message(c.message.chat.id, "بخش مورد نظرت رو انتخاب کن:", reply_markup=main_kb(c.from_user.id))


@bot.callback_query_handler(func=lambda c: c.data.startswith("back:"))
def cb_back(c):
    parts = c.data.split(":")
    target = parts[1]
    bot.answer_callback_query(c.id)
    if target == "main":
        try:
            bot.delete_message(c.message.chat.id, c.message.message_id)
        except Exception:
            pass
        bot.send_message(c.message.chat.id, "منوی اصلی:", reply_markup=main_kb(c.from_user.id))
    elif target == "sec" and len(parts) == 3:
        sec = parts[2]
        cat = get_catalog()
        prompt, mk = build_section_markup(sec, cat)
        bot.edit_message_text(prompt, c.message.chat.id, c.message.message_id, reply_markup=mk)
    elif target == "bucket" and len(parts) == 4:
        _, _, sec, code = parts
        cat = get_catalog()
        mk = build_bucket_markup(sec, code, cat)
        bot.edit_message_text("فصل را انتخاب کن:", c.message.chat.id, c.message.message_id, reply_markup=mk)


@bot.message_handler(func=lambda m: m.text in SECTIONS)
def open_section(m):
    clear_state(m.from_user.id)
    miss = missing_locks(m.from_user.id)
    if miss:
        send_locks(m.chat.id, miss)
        return
    sec = SECTIONS[m.text]
    cat = get_catalog()
    prompt, mk = build_section_markup(sec, cat)
    bot.send_message(m.chat.id, prompt, reply_markup=mk)


@bot.callback_query_handler(func=lambda c: c.data.startswith("b:"))
def cb_bucket(c):
    _, sec, code = c.data.split(":", 2)
    cat = get_catalog()

    if sec in SUMMARY_SECTIONS:
        stage_titles = BIO_STAGES if sec == "bio_summary" else CHEM_STAGES
        stage_title = stage_titles.get(code, code)
        entry = extract_summary_entry(cat.get(sec, {}).get(code))
        text, mk = build_files_markup(sec, code, "stage", entry, f"back:sec:{sec}", stage_title)
        bot.answer_callback_query(c.id)
        bot.edit_message_text(text, c.message.chat.id, c.message.message_id, reply_markup=mk)
        return

    bucket = get_bucket(cat, sec, code)
    if not bucket:
        bot.answer_callback_query(c.id, "خالی است.")
        return
    mk = build_bucket_markup(sec, code, cat)
    bot.answer_callback_query(c.id)
    bot.edit_message_text("فصل را انتخاب کن:", c.message.chat.id, c.message.message_id, reply_markup=mk)


@bot.callback_query_handler(func=lambda c: c.data.startswith("f:"))
def cb_files(c):
    _, sec, code, idx_s = c.data.split(":", 3)
    idx = int(idx_s)
    cat = get_catalog()
    bucket = get_bucket(cat, sec, code)
    chs = list(bucket.items())
    if idx < 0 or idx >= len(chs):
        return
    ch_name, raw_entry = chs[idx]
    text, mk = build_files_markup(sec, code, idx, raw_entry, f"back:bucket:{sec}:{code}", ch_name)
    bot.answer_callback_query(c.id)
    bot.edit_message_text(text, c.message.chat.id, c.message.message_id, reply_markup=mk)


@bot.callback_query_handler(func=lambda c: c.data.startswith("send:"))
def cb_send_kind(c):
    _, sec, code, idx_s, kind = c.data.split(":", 4)
    if kind not in ("questions", "answers"):
        return
    cat = get_catalog()

    if sec in SUMMARY_SECTIONS and idx_s == "stage":
        entry = extract_summary_entry(cat.get(sec, {}).get(code))
        items = entry[kind]
    else:
        idx = int(idx_s)
        bucket = get_bucket(cat, sec, code)
        chs = list(bucket.items())
        if idx < 0 or idx >= len(chs):
            return
        entry = norm_chapter_entry(chs[idx][1])
        items = entry[kind]

    if not items:
        bot.answer_callback_query(c.id, "فایلی ثبت نشده.", show_alert=True)
        return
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
            cat = get_catalog()
            locks = get_locks()
            draws = load_json(DRAWS_DB, {"draws": []})
            draws_cnt = len(draws.get("draws", [])) if isinstance(draws, dict) else 0
            bot.send_message(
                m.chat.id,
                f"📊 آمار ربات\n\n• کاربران: {len(users)}\n• کل فایل‌ها: {count_files(cat)}\n• کانال‌های قفل: {len(locks)}\n• قرعه‌کشی‌های ثبت‌شده: {draws_cnt}",
            )
        elif t == "🎲 قرعه‌کشی":
            users = load_json(USERS_DB, {})
            excluded = set(admin_ids())
            excluded.add(ADMIN_ID)
            eligible_est = sum(1 for k in users if k.lstrip("-").isdigit() and int(k) not in excluded)
            set_state(uid, "lottery_count")
            bot.send_message(
                m.chat.id,
                f"🎲 شرکت‌کنندگان بالقوه (استارت‌خورده‌ها بدون ادمین): {eligible_est}\nچند برنده انتخاب شود؟ (مثلاً 1 یا 3)",
                reply_markup=admin_kb(),
            )
        elif t == "💾 بک‌آپ فوری" and is_super(uid):
            cmd_backup(m)
        elif t == "➕ افزودن فایل":
            set_state(uid, "add_file_meta")
            bot.send_message(
                m.chat.id,
                "فرمت جمع‌بندی: bio_summary|stage_1|q\nفرمت بانک تست: chem_testbank|10|فصل ۱|q",
            )
        elif t == "🗑 حذف فایل":
            set_state(uid, "del_file_meta")
            bot.send_message(
                m.chat.id,
                "فرمت جمع‌بندی: bio_summary|stage_1|q\nفرمت بانک تست: chem_testbank|10|فصل ۱|a",
            )
        elif t == "📢 افزودن چنل":
            set_state(uid, "add_lock")
            bot.send_message(m.chat.id, "آیدی کانال (یا -100...|لینک دعوت):")
        elif t == "❌ حذف چنل":
            locks = get_locks()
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

    if step == "lottery_count":
        raw = t.strip()
        if not raw.isdigit() or int(raw) <= 0:
            bot.send_message(m.chat.id, "❌ فقط یک عدد مثبت بفرست (مثلاً 1 یا 3).", reply_markup=admin_kb())
            return
        winners_count = int(raw)
        clear_state(uid)
        status_msg = bot.send_message(m.chat.id, "⏳ در حال آماده‌سازی قرعه‌کشی...", reply_markup=admin_kb())
        threading.Thread(
            target=lottery_worker,
            args=(uid, m.chat.id, status_msg.message_id, winners_count),
            daemon=True,
        ).start()
    elif step == "add_lock":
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
        if len(parts) == 3 and parts[0] in SUMMARY_SECTIONS and parts[2].lower() in ("q", "a", "questions", "answers"):
            kind = "questions" if parts[2].lower() in ("q", "questions") else "answers"
            st["data"] = {"sec": parts[0], "bucket": parts[1], "ch": None, "kind": kind}
            st["step"] = "add_file_doc"
            bot.send_message(m.chat.id, "فایل را بفرست:")
            return
        if len(parts) != 4 or parts[3].lower() not in ("q", "a", "questions", "answers"):
            bot.send_message(m.chat.id, "فرمت اشتباه است. مثال: bio_summary|stage_1|q یا chem_testbank|10|فصل ۱|q")
            return
        kind = "questions" if parts[3].lower() in ("q", "questions") else "answers"
        st["data"] = {"sec": parts[0], "bucket": parts[1], "ch": parts[2], "kind": kind}
        st["step"] = "add_file_doc"
        bot.send_message(m.chat.id, "فایل را بفرست:")
    elif step == "add_file_doc":
        meta = st["data"]
        copied = bot.copy_message(STORAGE_CHANNEL, m.chat.id, m.message_id)
        cat = norm_catalog(load_json(FILES_DB, {}))
        sec = cat.setdefault(meta["sec"], {})
        title = m.caption or (m.document.file_name if m.document else "فایل")
        item = {"msg_id": copied.message_id, "title": title}

        if meta["sec"] in SUMMARY_SECTIONS and meta["ch"] is None:
            stage_entry = extract_summary_entry(sec.get(meta["bucket"]))
            stage_entry[meta["kind"]].append(item)
            sec[meta["bucket"]] = stage_entry
        else:
            bucket = sec if meta["bucket"] == "_" else sec.setdefault(meta["bucket"], {})
            entry = norm_chapter_entry(bucket.get(meta["ch"]))
            entry[meta["kind"]].append(item)
            bucket[meta["ch"]] = entry

        save_json(FILES_DB, cat)
        clear_state(uid)
        bot.send_message(m.chat.id, "فایل ذخیره شد.", reply_markup=admin_kb())
    elif step == "del_file_meta":
        parts = [p.strip() for p in t.split("|")]
        if len(parts) == 3 and parts[0] in SUMMARY_SECTIONS and parts[2].lower() in ("q", "a", "questions", "answers"):
            sec, bkt, kind_raw = parts
            kind = "questions" if kind_raw.lower() in ("q", "questions") else "answers"
            cat = get_catalog()
            entry = extract_summary_entry(cat.get(sec, {}).get(bkt))
            items = entry[kind]
            if not items:
                clear_state(uid)
                bot.send_message(m.chat.id, "فایلی پیدا نشد.", reply_markup=admin_kb())
                return
            st["data"] = {"sec": sec, "bucket": bkt, "ch": None, "kind": kind}
            st["step"] = "del_file_pick"
            bot.send_message(m.chat.id, "\n".join(f"{i+1}. {it.get('title', 'فایل')}" for i, it in enumerate(items)))
            return
        if len(parts) != 4 or parts[3].lower() not in ("q", "a", "questions", "answers"):
            bot.send_message(m.chat.id, "فرمت اشتباه است. مثال: bio_summary|stage_1|q یا chem_testbank|10|فصل ۱|a")
            return
        sec, bkt, ch, kind_raw = parts
        kind = "questions" if kind_raw.lower() in ("q", "questions") else "answers"
        cat = get_catalog()
        bucket = get_bucket(cat, sec, bkt)
        entry = norm_chapter_entry(bucket.get(ch))
        items = entry[kind]
        if not items:
            clear_state(uid)
            bot.send_message(m.chat.id, "فایلی پیدا نشد.", reply_markup=admin_kb())
            return
        st["data"] = {"sec": sec, "bucket": bkt, "ch": ch, "kind": kind}
        st["step"] = "del_file_pick"
        bot.send_message(m.chat.id, "\n".join(f"{i+1}. {it.get('title', 'فایل')}" for i, it in enumerate(items)))
    elif step == "del_file_pick":
        if t.isdigit():
            meta = st["data"]
            cat = norm_catalog(load_json(FILES_DB, {}))
            idx = int(t) - 1
            if meta["sec"] in SUMMARY_SECTIONS and meta["ch"] is None:
                stage_entry = extract_summary_entry(cat.get(meta["sec"], {}).get(meta["bucket"]))
                items = stage_entry[meta["kind"]]
                if 0 <= idx < len(items):
                    items.pop(idx)
                    cat.setdefault(meta["sec"], {})[meta["bucket"]] = stage_entry
                    save_json(FILES_DB, cat)
            else:
                bucket = get_bucket(cat, meta["sec"], meta["bucket"])
                entry = norm_chapter_entry(bucket.get(meta["ch"]))
                items = entry[meta["kind"]]
                if 0 <= idx < len(items):
                    items.pop(idx)
                    bucket[meta["ch"]] = entry
                    save_json(FILES_DB, cat)
        clear_state(uid)
        bot.send_message(m.chat.id, "حذف شد.", reply_markup=admin_kb())
    elif step == "add_admin":
        target = (
            m.reply_to_message.from_user.id
            if (m.reply_to_message and m.reply_to_message.from_user)
            else (int(t) if t.isdigit() else None)
        )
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
    print(f"Bot starting... ADMIN_ID={ADMIN_ID}, STORAGE_CHANNEL={STORAGE_CHANNEL}, DATA_DIR={DATA_DIR}", flush=True)
    try:
        bot.remove_webhook()
        time.sleep(2)
    except Exception as e:
        print(f"Webhook cleanup warning: {repr(e)}", flush=True)

    while True:
        try:
            bot.infinity_polling(skip_pending=False, timeout=20, long_polling_timeout=20)
        except Exception as e:
            print(f"Polling crashed: {repr(e)}", flush=True)
            time.sleep(5)
