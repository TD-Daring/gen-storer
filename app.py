# -*- coding: utf-8 -*-
"""
⚡ SPYRO GUEST STORE — Password-Protected ID Manager (store_bot_v6.py) ⚡
Developer : 🜲 𝗦𝗣𝗬𝗥𝗢 !!
Updates   :
  - ADMIN_IDS system completely removed
  - Password protection before delivering/exporting IDs (pass: spyjagriti)
  - Fixed /get 2-step interactive session (safe callback parsing + 120s menu timeout)
  - Fixed bucket transfer (Fresh -> Tested -> Work) using exact dict keys (no KeyError)
  - Fixed duplicate pinned dashboard spam ("message is not modified" handled cleanly)
  - Kept POST /ingest, /health, /check, /export, /backup, /reset, /cleanup intact
"""

import os
import sys
import re
import json
import html
import time
import random
import threading
from datetime import datetime
from typing import Dict, List, Any, Tuple

import telebot
from telebot import types
from flask import Flask, request, jsonify

try:
    import psycopg2
except ImportError:
    psycopg2 = None

# ==================== CONFIG (NO ADMIN_IDS NEEDED) ====================
TELEGRAM_BOT_TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
ACCESS_PASSWORD = os.environ.get("ACCESS_PASSWORD", "spyjagriti").strip()
DATABASE_URL = os.environ.get("DATABASE_URL", "").strip()  # Optional Neon Postgres URL
PORT = int(os.environ.get("PORT", "8080"))
AUTO_DELETE_SEC = 45
GET_MENU_TIMEOUT_SEC = 120
# ======================================================================

if not TELEGRAM_BOT_TOKEN:
    print("❌ ERROR: Set TELEGRAM_BOT_TOKEN in Environment.", flush=True)
    sys.exit(1)

CURRENT_DIR = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.path.join(CURRENT_DIR, "SPYRO-STORE")
MASTER_FILE = os.path.join(DATA_DIR, "master_store.json")
DASHBOARD_META_FILE = os.path.join(DATA_DIR, "dashboard_meta.json")
EXPORT_DIR = os.path.join(DATA_DIR, "exports")

os.makedirs(DATA_DIR, exist_ok=True)
os.makedirs(EXPORT_DIR, exist_ok=True)

_DB_LOCK = threading.Lock()
_DASH_LOCK = threading.Lock()
_PENDING_AUTH: Dict[int, Dict[str, Any]] = {}  # chat_id -> pending action waiting for password
bot = telebot.TeleBot(TELEGRAM_BOT_TOKEN, parse_mode="HTML")


# ==================== DATABASE HELPERS (NEON POSTGRES + FALLBACK) ====================
def _init_pg() -> None:
    if not DATABASE_URL or psycopg2 is None:
        return
    try:
        with psycopg2.connect(DATABASE_URL) as conn:
            with conn.cursor() as cur:
                cur.execute("""
                    CREATE TABLE IF NOT EXISTS store_state (
                        id INT PRIMARY KEY,
                        data JSONB NOT NULL
                    )
                """)
            conn.commit()
        print("✅ Neon Postgres connected for Guest Store!", flush=True)
    except Exception as e:
        print(f"⚠️ Neon DB init error: {e}", flush=True)


_init_pg()


def _load_db() -> Dict[str, Dict[str, Any]]:
    if DATABASE_URL and psycopg2 is not None:
        try:
            with psycopg2.connect(DATABASE_URL) as conn:
                with conn.cursor() as cur:
                    cur.execute("SELECT data FROM store_state WHERE id = 1")
                    row = cur.fetchone()
                    if row and row[0]:
                        data = row[0] if isinstance(row[0], dict) else json.loads(row[0])
                        return data if isinstance(data, dict) else {}
            return {}
        except Exception as e:
            print(f"⚠️ Neon DB load error: {e}", flush=True)

    if not os.path.exists(MASTER_FILE):
        return {}
    try:
        with open(MASTER_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def _save_db(db: Dict[str, Dict[str, Any]]) -> None:
    if DATABASE_URL and psycopg2 is not None:
        try:
            with psycopg2.connect(DATABASE_URL) as conn:
                with conn.cursor() as cur:
                    cur.execute("""
                        INSERT INTO store_state (id, data)
                        VALUES (1, %s::jsonb)
                        ON CONFLICT (id) DO UPDATE SET data = EXCLUDED.data
                    """, (json.dumps(db, ensure_ascii=False),))
                conn.commit()
            return
        except Exception as e:
            print(f"⚠️ Neon DB save error: {e}", flush=True)

    tmp = MASTER_FILE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(db, f, indent=2, ensure_ascii=False)
    os.replace(tmp, MASTER_FILE)


# ==================== PINNED LIVE DASHBOARD HELPERS ====================
def _load_dash_meta() -> Dict[str, Any]:
    if not os.path.exists(DASHBOARD_META_FILE):
        return {}
    try:
        with open(DASHBOARD_META_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def _save_dash_meta(meta: Dict[str, Any]) -> None:
    try:
        with open(DASHBOARD_META_FILE, "w", encoding="utf-8") as f:
            json.dump(meta, f)
    except Exception:
        pass


def _norm_bucket(val: Any) -> str:
    b = str(val or "fresh").strip().lower()
    if b in ("fresh", "tested", "work"):
        return b
    return "fresh"


def _get_counts(db: Dict[str, Dict[str, Any]]) -> Tuple[int, int, int, int]:
    total = len(db)
    fresh = sum(1 for v in db.values() if isinstance(v, dict) and _norm_bucket(v.get("bucket")) == "fresh")
    tested = sum(1 for v in db.values() if isinstance(v, dict) and _norm_bucket(v.get("bucket")) == "tested")
    work = sum(1 for v in db.values() if isinstance(v, dict) and _norm_bucket(v.get("bucket")) == "work")
    return total, fresh, tested, work


def _dashboard_text() -> str:
    with _DB_LOCK:
        db = _load_db()
    total, fresh, tested, work = _get_counts(db)
    db_mode = "Neon Postgres" if (DATABASE_URL and psycopg2 is not None) else "Local JSON"
    now_s = datetime.now().strftime("%d-%m %I:%M:%S %p")
    return (
        "⚡ <b>𝗦𝗣𝗬𝗥𝗢 𝗚𝗨𝗘𝗦𝗧 𝗦𝗧𝗢𝗥𝗘 — 𝗟𝗜𝗩𝗘 𝗗𝗔𝗦𝗛𝗕𝗢𝗔𝗥𝗗</b> ⚡\n"
        "━━━━━━━━━━━━━━━━━━━━━━\n"
        f"🗄 <b>Database    :</b> <code>{db_mode}</code>\n"
        f"📦 <b>Total Saved :</b> <code>{total}</code>\n"
        f"🟢 <b>Fresh IDs   :</b> <code>{fresh}</code>\n"
        f"🟡 <b>Tested IDs  :</b> <code>{tested}</code>\n"
        f"🔵 <b>Work (Used) :</b> <code>{work}</code>\n"
        f"🔒 <b>Protection  :</b> <code>Password Locked</code>\n"
        f"🕒 <b>Last Update :</b> <code>{now_s}</code>\n"
        "━━━━━━━━━━━━━━━━━━━━━━\n"
        "📌 <b>Commands:</b>\n"
        "🔹 <i>Send .txt / .json or uid:pass</i> — Auto merge into Fresh\n"
        "🔹 <code>/get &lt;count&gt;</code> — Interactive 2-step session (Password required)\n"
        "🔹 <code>/stats</code> — Live dashboard refresh\n"
        "🔹 <code>/repin</code> — Force-send &amp; pin fresh dashboard\n"
        "🔹 <code>/check</code> — 3 random Fresh IDs (bina move kiye)\n"
        "🔹 <code>/export</code> — Fresh / Tested / Work / All export\n"
        "🔹 <code>/backup</code> — Full JSON backup\n"
        "🔹 <code>/reset &lt;tested|work|all&gt;</code> — Wapas Fresh karein\n"
        "🔹 <code>/cleanup</code> — Temp export files delete karein\n"
        "━━━━━━━━━━━━━━━━━━━━━━\n"
        "💡 <i>Ye dashboard pinned rahega &amp; auto-update hoga (delete nahi hoga).</i>"
    )


def _update_live_dashboard(chat_id: int = None, force_new: bool = False):
    with _DASH_LOCK:
        meta = _load_dash_meta()
        target_chat = chat_id or meta.get("chat_id")
        msg_id = meta.get("message_id")
        if not target_chat:
            return

        text = _dashboard_text()
        if msg_id and not force_new:
            try:
                bot.edit_message_text(text, target_chat, msg_id, reply_markup=_main_menu_kb())
                return
            except Exception as e:
                err_low = str(e).lower()
                if "message is not modified" in err_low or "too many requests" in err_low:
                    return
                if "message to edit not found" not in err_low and "message_id_invalid" not in err_low:
                    print(f"[DASH EDIT WARN] {e}", flush=True)
                    return

        try:
            sent = bot.send_message(target_chat, text, reply_markup=_main_menu_kb())
            try:
                bot.pin_chat_message(target_chat, sent.message_id, disable_notification=True)
            except Exception:
                pass
            _save_dash_meta({"chat_id": target_chat, "message_id": sent.message_id})
        except Exception as e:
            print(f"[DASH SEND WARN] {e}", flush=True)


# ==================== HELPERS ====================
def _safe_delete(chat_id: int, message_id: int):
    try:
        bot.delete_message(chat_id, message_id)
    except Exception:
        pass


def _schedule_delete(chat_id: int, message_id: int, delay: float = AUTO_DELETE_SEC):
    t = threading.Timer(delay, _safe_delete, args=(chat_id, message_id))
    t.daemon = True
    t.start()


def _send_temp(chat_id: int, text: str, req_msg_id: int = None, reply_markup=None):
    if req_msg_id:
        _schedule_delete(chat_id, req_msg_id, AUTO_DELETE_SEC)
    try:
        sent = bot.send_message(chat_id, text, reply_markup=reply_markup)
        _schedule_delete(chat_id, sent.message_id, AUTO_DELETE_SEC)
        return sent
    except Exception:
        return None


def _request_password(chat_id: int, action: str, payload: Dict[str, Any] = None, req_msg_id: int = None):
    if req_msg_id:
        _safe_delete(chat_id, req_msg_id)
    prompt = bot.send_message(
        chat_id,
        "🔒 <b>Password Required</b>\n"
        "ID access karne ke liye password send karein:"
    )
    _PENDING_AUTH[chat_id] = {
        "action": action,
        "payload": payload or {},
        "prompt_msg_id": prompt.message_id,
        "ts": time.time(),
    }
    _schedule_delete(chat_id, prompt.message_id, GET_MENU_TIMEOUT_SEC)


def _cleanup_exports() -> int:
    removed = 0
    for fname in os.listdir(EXPORT_DIR):
        fpath = os.path.join(EXPORT_DIR, fname)
        try:
            if os.path.isfile(fpath):
                os.remove(fpath)
                removed += 1
        except Exception:
            pass
    return removed


def _parse_uploaded_content(filename: str, raw_bytes: bytes) -> List[Dict[str, Any]]:
    text = raw_bytes.decode("utf-8", errors="ignore").strip()
    if not text:
        return []
    parsed: List[Dict[str, Any]] = []

    if filename.lower().endswith(".json") or text.startswith("[") or text.startswith("{"):
        try:
            obj = json.loads(text)
            if isinstance(obj, list):
                for item in obj:
                    if isinstance(item, dict) and item.get("uid"):
                        parsed.append(item)
            elif isinstance(obj, dict):
                if "uid" in obj:
                    parsed.append(obj)
                else:
                    for _, v in obj.items():
                        if isinstance(v, dict) and v.get("uid"):
                            parsed.append(v)
            if parsed:
                return parsed
        except Exception:
            pass

    for line in text.splitlines():
        line = line.strip()
        if not line:
            continue
        sep = ":" if ":" in line else ("|" if "|" in line else None)
        if sep:
            uid, pw = line.split(sep, 1)
            uid, pw = uid.strip(), pw.strip()
            if uid and pw:
                parsed.append({"uid": uid, "password": pw})
    return parsed


def _write_export_files(records: List[Dict[str, Any]], tag: str) -> Tuple[str, str]:
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    txt_path = os.path.join(EXPORT_DIR, f"SPYRO_{tag}_{ts}.txt")
    json_path = os.path.join(EXPORT_DIR, f"SPYRO_{tag}_{ts}.json")

    with open(txt_path, "w", encoding="utf-8") as f:
        for r in records:
            f.write(f"{r.get('uid', '')}:{r.get('password', '')}\n")

    with open(json_path, "w", encoding="utf-8") as f:
        json.dump(records, f, indent=2, ensure_ascii=False)

    return txt_path, json_path


def _merge_records(records: List[Dict[str, Any]], source_name: str, chat_id: int = None) -> Tuple[int, int, int, int, int, int]:
    added = 0
    skipped = 0
    now_s = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    with _DB_LOCK:
        db = _load_db()
        for rec in records:
            uid = str(rec.get("uid", "")).strip()
            pw = str(rec.get("password", "")).strip()
            if not uid or not pw:
                continue
            if uid in db:
                skipped += 1
                continue
            entry = dict(rec)
            entry["uid"] = uid
            entry["password"] = pw
            entry["bucket"] = "fresh"
            entry["added_at"] = now_s
            entry["source_file"] = source_name
            db[uid] = entry
            added += 1
        if added > 0:
            _save_db(db)
        total, fresh, tested, work = _get_counts(db)

    if added > 0:
        _update_live_dashboard(chat_id=chat_id)
    return added, skipped, total, fresh, tested, work


# ==================== PREMIUM CARD FORMATTER ====================
def format_account_card(idx: int, total: int, acc: Dict[str, Any]) -> str:
    status = str(acc.get("status") or ("ACTIVE" if acc.get("activated", acc.get("activation", True)) else "NON-ACTIVE"))
    badge = "🟢 <b>ACTIVE</b>" if status.upper() == "ACTIVE" else "🟣 <b>NON-ACTIVE</b>"
    name = acc.get("nickname") or acc.get("name") or "-"
    uid = acc.get("uid") or "-"
    pw = acc.get("password") or "-"
    game_id = acc.get("account_id") or "-"
    region = acc.get("region") or "-"
    level = acc.get("level")
    lvl_txt = f"Lvl {level}" if level is not None else "Lvl -"

    eq = acc.get("equip_status") or {}
    if isinstance(eq, dict) and eq:
        eq_ok = sum(1 for v in eq.values() if v)
        eq_txt = f"{eq_ok}/{len(eq)}"
    else:
        eq_txt = "-"

    bio_mark = "✅" if acc.get("bio_status") else "⚠️"
    return (
        f"⚡ <b>𝗦𝗣𝗬𝗥𝗢 𝗚𝗨𝗘𝗦𝗧 #{idx}/{total}</b> ⚡\n"
        f"━━━━━━━━━━━━━━━━━━━━━━\n"
        f"🔥 <b>Status :</b> {badge}\n"
        f"👤 <b>Name :</b> <code>{html.escape(str(name))}</code>\n"
        f"🆔 <b>UID :</b> <code>{html.escape(str(uid))}</code>\n"
        f"🔑 <b>Pass :</b> <code>{html.escape(str(pw))}</code>\n"
        f"🎮 <b>Game ID :</b> <code>{html.escape(str(game_id))}</code>\n"
        f"🌍 <b>Region :</b> <code>{html.escape(str(region))}</code>  |  ⭐ <code>{lvl_txt}</code>\n"
        f"🎭 <b>Equip :</b> <code>{eq_txt}</code>  |  📝 <b>Bio :</b> {bio_mark}\n"
        f"━━━━━━━━━━━━━━━━━━━━━━\n"
        f"👑 <i>Powered by 🜲 𝗦𝗣𝗬𝗥𝗢 !!</i>"
    )


def _send_check_cards(chat_id: int):
    with _DB_LOCK:
        db = _load_db()
    fresh_list = [v for v in db.values() if isinstance(v, dict) and _norm_bucket(v.get("bucket")) == "fresh"]
    if not fresh_list:
        _send_temp(chat_id, "⚠️ <b>Koi Fresh ID nahi hai check karne ke liye!</b>")
        return
    sample = random.sample(fresh_list, min(3, len(fresh_list)))
    for i, acc in enumerate(sample, 1):
        try:
            sent = bot.send_message(chat_id, format_account_card(i, len(sample), acc))
            _schedule_delete(chat_id, sent.message_id, AUTO_DELETE_SEC)
        except Exception:
            pass


def _do_backup(chat_id: int):
    with _DB_LOCK:
        db = _load_db()
    if not db:
        _send_temp(chat_id, "📭 <b>Store abhi khali hai!</b> Pehle koi file upload karein.")
        return
    bpath = os.path.join(EXPORT_DIR, f"SPYRO_STORE_BACKUP_{int(time.time())}.json")
    try:
        with open(bpath, "w", encoding="utf-8") as f:
            json.dump(db, f, indent=2, ensure_ascii=False)
        with open(bpath, "rb") as f:
            bot.send_document(chat_id, f, caption=f"💾 <b>SPYRO GUEST STORE — Master Backup</b> (<code>{len(db)}</code> IDs)")
    finally:
        if os.path.exists(bpath):
            os.remove(bpath)


def _show_export_menu(chat_id: int):
    kb = types.InlineKeyboardMarkup(row_width=2)
    kb.add(
        types.InlineKeyboardButton("🟢 Fresh", callback_data="exp_fresh"),
        types.InlineKeyboardButton("🟡 Tested", callback_data="exp_tested"),
        types.InlineKeyboardButton("🔵 Work", callback_data="exp_work"),
        types.InlineKeyboardButton("📦 All IDs", callback_data="exp_all"),
    )
    _send_temp(chat_id, "📤 <b>Kaunsi bucket ki file export karni hai?</b>", reply_markup=kb)


def _do_reset(chat_id: int, target: str):
    moved = 0
    with _DB_LOCK:
        db = _load_db()
        for k, rec in db.items():
            if not isinstance(rec, dict):
                continue
            cur_b = _norm_bucket(rec.get("bucket"))
            if target == "all" or cur_b == target:
                if cur_b != "fresh":
                    db[k]["bucket"] = "fresh"
                    moved += 1
        if moved > 0:
            _save_db(db)
    if moved > 0:
        _update_live_dashboard(chat_id=chat_id)
    _send_temp(chat_id, f"♻️ <b>Reset Done!</b> <code>{moved}</code> IDs wapas 🟢 <b>Fresh</b> mein move kar di gayi hain.")


def _main_menu_kb() -> types.InlineKeyboardMarkup:
    kb = types.InlineKeyboardMarkup(row_width=2)
    kb.add(
        types.InlineKeyboardButton("📥 Get IDs", callback_data="menu_get"),
        types.InlineKeyboardButton("🔄 Refresh Stats", callback_data="menu_stats"),
        types.InlineKeyboardButton("📤 Export Files", callback_data="menu_export"),
        types.InlineKeyboardButton("🔍 Quick Check", callback_data="menu_check"),
    )
    return kb


# ==================== INTERACTIVE /GET SESSION ====================
def _ask_source(chat_id: int, count: int):
    with _DB_LOCK:
        db = _load_db()
    _, fresh, tested, _ = _get_counts(db)

    kb = types.InlineKeyboardMarkup(row_width=2)
    kb.add(
        types.InlineKeyboardButton(f"🟢 Fresh IDs ({fresh})", callback_data=f"src:fresh:{count}"),
        types.InlineKeyboardButton(f"🟡 Tested IDs ({tested})", callback_data=f"src:tested:{count}"),
    )
    kb.add(types.InlineKeyboardButton("❌ Cancel", callback_data="cancel_get"))

    sent = bot.send_message(
        chat_id,
        f"⚡ <b>𝗦𝗣𝗬𝗥𝗢 𝗦𝗘𝗦𝗦𝗜𝗢𝗡 — 𝗦𝗧𝗘𝗣 𝟭/𝟮</b>\n"
        f"━━━━━━━━━━━━━━━━━━━━━━\n"
        f"🔢 <b>Requested :</b> <code>{count}</code> IDs\n\n"
        f"❓ <b>Kaunsi IDs nikaalni hain?</b>",
        reply_markup=kb
    )
    _schedule_delete(chat_id, sent.message_id, GET_MENU_TIMEOUT_SEC)


# ==================== COMMANDS ====================
@bot.message_handler(commands=["start", "help"])
def handle_start(message):
    _schedule_delete(message.chat.id, message.message_id, AUTO_DELETE_SEC)
    _update_live_dashboard(chat_id=message.chat.id, force_new=False)


@bot.message_handler(commands=["repin"])
def handle_repin(message):
    _schedule_delete(message.chat.id, message.message_id, AUTO_DELETE_SEC)
    _update_live_dashboard(chat_id=message.chat.id, force_new=True)


@bot.message_handler(commands=["stats"])
def handle_stats(message):
    _schedule_delete(message.chat.id, message.message_id, AUTO_DELETE_SEC)
    _update_live_dashboard(chat_id=message.chat.id, force_new=False)


@bot.message_handler(commands=["cleanup"])
def handle_cleanup(message):
    removed = _cleanup_exports()
    _send_temp(message.chat.id, f"🧹 <b>Cleanup Done!</b> <code>{removed}</code> temp export files removed.", message.message_id)


@bot.message_handler(commands=["get"])
def handle_get(message):
    parts = message.text.split()
    if len(parts) < 2:
        _send_temp(message.chat.id, "❌ <b>Use:</b> <code>/get &lt;count&gt;</code>\n<i>Example:</i> <code>/get 5</code>", message.message_id)
        return
    try:
        count = int(parts[1])
        if count <= 0:
            raise ValueError()
    except ValueError:
        _send_temp(message.chat.id, "⚠️ <b>Sahi number daalein!</b> (e.g. <code>/get 5</code>)", message.message_id)
        return
    _request_password(message.chat.id, "get", {"count": count}, req_msg_id=message.message_id)


@bot.message_handler(commands=["check"])
def handle_check(message):
    _request_password(message.chat.id, "check", req_msg_id=message.message_id)


@bot.message_handler(commands=["export"])
def handle_export(message):
    _request_password(message.chat.id, "export", req_msg_id=message.message_id)


@bot.message_handler(commands=["backup"])
def handle_backup(message):
    _request_password(message.chat.id, "backup", req_msg_id=message.message_id)


@bot.message_handler(commands=["reset"])
def handle_reset(message):
    parts = message.text.split()
    target = parts[1].lower() if len(parts) >= 2 else ""
    if target not in ("tested", "work", "all"):
        _send_temp(
            message.chat.id,
            "⚙️ <b>Use:</b>\n"
            "<code>/reset tested</code> — Tested IDs ko wapas Fresh karein\n"
            "<code>/reset work</code> — Work IDs ko wapas Fresh karein\n"
            "<code>/reset all</code> — Saari IDs ko Fresh karein",
            message.message_id
        )
        return
    _request_password(message.chat.id, "reset", {"target": target}, req_msg_id=message.message_id)


# ==================== FILE & TEXT HANDLER (PASSWORD CHECK + AUTO-MERGE) ====================
@bot.message_handler(content_types=["document"])
def handle_document(message):
    doc = message.document
    fname = doc.file_name or "upload.txt"
    if not (fname.lower().endswith(".txt") or fname.lower().endswith(".json")):
        _send_temp(message.chat.id, "⚠️ <b>Sirf .txt ya .json files supported hain!</b>", message.message_id)
        return

    _schedule_delete(message.chat.id, message.message_id, AUTO_DELETE_SEC)
    status = bot.send_message(message.chat.id, f"⏳ <i>Reading &amp; merging</i> <code>{html.escape(fname)}</code>…")
    _schedule_delete(message.chat.id, status.message_id, AUTO_DELETE_SEC)
    try:
        file_info = bot.get_file(doc.file_id)
        raw_bytes = bot.download_file(file_info.file_path)
        records = _parse_uploaded_content(fname, raw_bytes)
        if not records:
            bot.edit_message_text(
                f"❌ <b>File mein koi valid UID:Password nahi mila!</b> (<code>{html.escape(fname)}</code>)",
                message.chat.id, status.message_id
            )
            return

        added, skipped, total, fresh, tested, work = _merge_records(records, fname, chat_id=message.chat.id)
        bot.edit_message_text(
            f"✅ <b>𝗦𝗣𝗬𝗥𝗢 𝗦𝗧𝗢𝗥𝗘 — 𝗠𝗘𝗥𝗚𝗘 𝗖𝗢𝗠𝗣𝗟𝗘𝗧𝗘</b>\n"
            f"━━━━━━━━━━━━━━━━━━━━━━\n"
            f"📄 <b>File :</b> <code>{html.escape(fname)}</code>\n"
            f"➕ <b>New Added :</b> <code>{added}</code>\n"
            f"♻️ <b>Duplicates Skipped :</b> <code>{skipped}</code>\n"
            f"━━━━━━━━━━━━━━━━━━━━━━\n"
            f"📦 <b>Total :</b> <code>{total}</code>  |  🟢 Fresh: <code>{fresh}</code>\n"
            f"🟡 Tested: <code>{tested}</code>  |  🔵 Work: <code>{work}</code>",
            message.chat.id, status.message_id
        )
    except Exception as e:
        bot.edit_message_text(
            f"❌ <b>Merge Error:</b> <code>{html.escape(str(e))}</code>",
            message.chat.id, status.message_id
        )


@bot.message_handler(content_types=["text"])
def handle_text_ingest(message):
    chat_id = message.chat.id
    text = (message.text or "").strip()
    if not text or text.startswith("/"):
        return

    # 1. Check if waiting for password
    pending = _PENDING_AUTH.get(chat_id)
    if pending:
        # Expire after 120s
        if time.time() - pending.get("ts", 0) > GET_MENU_TIMEOUT_SEC:
            _PENDING_AUTH.pop(chat_id, None)
        else:
            _safe_delete(chat_id, message.message_id)
            _safe_delete(chat_id, pending.get("prompt_msg_id"))
            if text != ACCESS_PASSWORD:
                _PENDING_AUTH.pop(chat_id, None)
                _send_temp(chat_id, "❌ <b>Galat password! Access denied.</b>")
                return

            _PENDING_AUTH.pop(chat_id, None)
            action = pending["action"]
            payload = pending["payload"]
            if action == "get":
                _ask_source(chat_id, int(payload["count"]))
            elif action == "check":
                _send_check_cards(chat_id)
            elif action == "export":
                _show_export_menu(chat_id)
            elif action == "backup":
                _do_backup(chat_id)
            elif action == "reset":
                _do_reset(chat_id, payload["target"])
            return

    # 2. Otherwise auto-merge incoming uid:password text from MasterBot
    pairs = re.findall(r"(\d{6,15})\s*[:|]\s*([A-Fa-f0-9]{16,128}|\S+)", text)
    if not pairs:
        return
    records = [{"uid": uid, "password": pw} for uid, pw in pairs]
    added, skipped, _, fresh, _, _ = _merge_records(records, "MasterBot_Live", chat_id=chat_id)
    if added > 0:
        _send_temp(
            chat_id,
            f"✅ <b>Auto-Saved:</b> <code>{added}</code> new (Skip: <code>{skipped}</code>) | Fresh: <code>{fresh}</code>",
            message.message_id
        )


# ==================== CALLBACK HANDLERS ====================
@bot.callback_query_handler(func=lambda call: True)
def handle_callbacks(call):
    chat_id = call.message.chat.id
    msg_id = call.message.message_id
    data = call.data or ""

    try:
        if data == "cancel_get":
            _safe_delete(chat_id, msg_id)
            bot.answer_callback_query(call.id, "Cancelled.")
            return

        if data == "menu_stats":
            _update_live_dashboard(chat_id=chat_id, force_new=False)
            bot.answer_callback_query(call.id, "Refreshed!")
            return

        if data == "menu_get":
            bot.answer_callback_query(call.id)
            _send_temp(chat_id, "🔢 Kitni IDs chahiye? Send karein: <code>/get 5</code>")
            return

        if data == "menu_export":
            bot.answer_callback_query(call.id)
            _request_password(chat_id, "export")
            return

        if data == "menu_check":
            bot.answer_callback_query(call.id)
            _request_password(chat_id, "check")
            return

        # Step 1 -> Step 2 (supports both "src:fresh:5" and legacy "src_fresh_5")
        if data.startswith("src:") or data.startswith("src_"):
            sep = ":" if ":" in data else "_"
            _, source, count_s = data.split(sep, 2)
            source = _norm_bucket(source)
            count = int(count_s)
            src_label = "🟢 Fresh IDs" if source == "fresh" else "🟡 Tested IDs"

            kb = types.InlineKeyboardMarkup(row_width=2)
            kb.add(
                types.InlineKeyboardButton("🧪 Testing ke liye", callback_data=f"pur:{source}:tested:{count}"),
                types.InlineKeyboardButton("💼 Work ke liye", callback_data=f"pur:{source}:work:{count}"),
            )
            kb.add(types.InlineKeyboardButton("❌ Cancel", callback_data="cancel_get"))

            bot.edit_message_text(
                f"⚡ <b>𝗦𝗣𝗬𝗥𝗢 𝗦𝗘𝗦𝗦𝗜𝗢𝗡 — 𝗦𝗧𝗘𝗣 𝟮/𝟮</b>\n"
                f"━━━━━━━━━━━━━━━━━━━━━━\n"
                f"📂 <b>Source :</b> {src_label}\n"
                f"🔢 <b>Count  :</b> <code>{count}</code>\n\n"
                f"❓ <b>Ye IDs kis kaam ke liye chahiye?</b>",
                chat_id, msg_id, reply_markup=kb
            )
            bot.answer_callback_query(call.id)
            return

        # Step 2 -> Deliver & Move Bucket (exact dict key update)
        if data.startswith("pur:") or data.startswith("pur_"):
            sep = ":" if ":" in data else "_"
            _, source, dest, count_s = data.split(sep, 3)
            source = _norm_bucket(source)
            dest = _norm_bucket(dest)
            count = int(count_s)
            now_s = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

            with _DB_LOCK:
                db = _load_db()
                pool_keys = [
                    k for k, v in db.items()
                    if isinstance(v, dict) and _norm_bucket(v.get("bucket")) == source
                ]
                if not pool_keys:
                    bot.edit_message_text(
                        f"⚠️ <b>{source.upper()} bucket mein abhi koi ID nahi hai!</b>",
                        chat_id, msg_id
                    )
                    bot.answer_callback_query(call.id, "Bucket empty!", show_alert=True)
                    return

                picked_keys = pool_keys[:count]
                picked = []
                for k in picked_keys:
                    db[k]["bucket"] = dest
                    db[k]["last_used_at"] = now_s
                    db[k]["last_purpose"] = dest
                    picked.append(db[k])
                _save_db(db)
                _, fresh, tested, work = _get_counts(db)

            _update_live_dashboard(chat_id=chat_id)
            dest_label = "🟡 Tested" if dest == "tested" else "🔵 Work"
            _safe_delete(chat_id, msg_id)

            if len(picked) <= 15:
                lines = [
                    f"⚡ <b>𝗦𝗣𝗬𝗥𝗢 𝗚𝗨𝗘𝗦𝗧 𝗦𝗧𝗢𝗥𝗘 — {len(picked)} IDs</b> ⚡\n"
                    f"━━━━━━━━━━━━━━━━━━━━━━\n"
                    f"📂 <b>From :</b> <code>{source.upper()}</code>  ➜  <b>Moved to :</b> {dest_label}\n"
                ]
                for i, r in enumerate(picked, 1):
                    lines.append(
                        f"<b>#{i}</b>  <code>{html.escape(str(r.get('uid', '')))}:{html.escape(str(r.get('password', '')))}</code>"
                    )
                lines.append(
                    f"\n━━━━━━━━━━━━━━━━━━━━━━\n"
                    f"🟢 Fresh: <code>{fresh}</code> | 🟡 Tested: <code>{tested}</code> | 🔵 Work: <code>{work}</code>"
                )
                bot.send_message(chat_id, "\n".join(lines))

            txt_path, json_path = _write_export_files(picked, f"{source}_to_{dest}")
            try:
                with open(txt_path, "rb") as f:
                    bot.send_document(chat_id, f, caption=f"📄 <b>SPYRO Session ({len(picked)} IDs)</b> — Moved to {dest_label}")
                if len(picked) > 15:
                    with open(json_path, "rb") as f:
                        bot.send_document(chat_id, f, caption=f"💎 <b>SPYRO Full JSON ({len(picked)} IDs)</b>")
            finally:
                _cleanup_exports()

            bot.answer_callback_query(call.id, f"✅ {len(picked)} IDs moved to {dest.upper()}!")
            return

        # Export Buckets
        if data.startswith("exp_"):
            bucket = data.split("_", 1)[1].strip().lower()
            with _DB_LOCK:
                db = _load_db()
            if bucket == "all":
                records = [v for v in db.values() if isinstance(v, dict)]
            else:
                records = [v for v in db.values() if isinstance(v, dict) and _norm_bucket(v.get("bucket")) == bucket]
            if not records:
                bot.answer_callback_query(call.id, f"No IDs in {bucket}.", show_alert=True)
                return
            txt_path, json_path = _write_export_files(records, bucket)
            try:
                with open(txt_path, "rb") as f:
                    bot.send_document(chat_id, f, caption=f"📄 <b>SPYRO — {bucket.upper()} ({len(records)} IDs)</b>")
                with open(json_path, "rb") as f:
                    bot.send_document(chat_id, f, caption=f"💎 <b>SPYRO — {bucket.upper()} JSON ({len(records)} IDs)</b>")
            finally:
                _cleanup_exports()
            bot.answer_callback_query(call.id, "Exported!")
    except Exception as e:
        print(f"[CALLBACK ERROR] {data} -> {e}", flush=True)
        try:
            bot.answer_callback_query(call.id, f"Error: {str(e)[:120]}", show_alert=True)
        except Exception:
            pass


# ==================== RENDER HEALTH SERVER ====================
app = Flask(__name__)
INGEST_SECRET = os.environ.get("MASTER_API_SECRET", "").strip()


@app.route("/ingest", methods=["POST"])
def ingest_from_master():
    data = request.get_json(silent=True) or {}
    if INGEST_SECRET and data.get("secret") != INGEST_SECRET:
        return jsonify({"ok": False, "error": "unauthorized"}), 401

    records = data.get("records") or []
    if not records and data.get("uid") and data.get("password"):
        records = [data]
    if not records:
        return jsonify({"ok": False, "error": "no records"}), 400

    added, skipped, total, fresh, tested, work = _merge_records(records, "MasterBot_Auto")
    return jsonify({
        "ok": True,
        "added": added,
        "skipped": skipped,
        "total": total,
        "fresh": fresh,
        "tested": tested,
        "work": work
    })


@app.route("/", methods=["GET", "HEAD"])
@app.route("/health", methods=["GET", "HEAD"])
def health():
    return jsonify({"ok": True, "service": "SPYRO_GUEST_STORE"})


def _run_http():
    app.run(host="0.0.0.0", port=PORT, debug=False, use_reloader=False)


if __name__ == "__main__":
    print(f"⚡ SPYRO GUEST STORE v6 listening on 0.0.0.0:{PORT}", flush=True)
    threading.Thread(target=_run_http, daemon=True).start()
    print("⚡ SPYRO GUEST STORE Telegram Bot is running...", flush=True)
    bot.infinity_polling(timeout=30, long_polling_timeout=30)
