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

WELCOME_TEXT = "سلام رفیق به
