# -*- coding: utf-8 -*-
"""
⚡ SPYRO GUEST STORE — Master ID Manager & Session Bot ⚡
Developer : 🜲 𝗦𝗣𝗬𝗥𝗢 !!
Platform  : Termux / Android / Wispbyte / Bot Hosting
"""

# ==================== TELEGRAM BOT CONFIG ====================
# Yahan apna BotFather token paste karein:
TELEGRAM_BOT_TOKEN = "9158114860:AAHCCAE_i-gXZom9f8nyQMMy-QU4AmLV1Ek"
# Optional: Sirf apna Telegram user ID daal sakte hain security ke liye (e.g. [123456789])
# Khali [] rehne par sab use kar sakte hain.
ADMIN_IDS = []
# =============================================================

import os
import sys
import json
import html
import time
import random
import threading
from datetime import datetime
from typing import Dict, List, Any, Tuple

import telebot
from telebot import types

# ==================== PATHS & STORAGE ====================
CURRENT_DIR = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.path.join(CURRENT_DIR, "SPYRO-STORE")
MASTER_FILE = os.path.join(DATA_DIR, "master_store.json")
EXPORT_DIR = os.path.join(DATA_DIR, "exports")

os.makedirs(DATA_DIR, exist_ok=True)
os.makedirs(EXPORT_DIR, exist_ok=True)

_DB_LOCK = threading.Lock()
_PENDING_GET: Dict[int, Dict[str, Any]] = {}


def _is_allowed(user_id: int) -> bool:
    if not ADMIN_IDS:
        return True
    return user_id in ADMIN_IDS


def _load_db() -> Dict[str, Dict[str, Any]]:
    if not os.path.exists(MASTER_FILE):
        return {}
    try:
        with open(MASTER_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def _save_db(db: Dict[str, Dict[str, Any]]) -> None:
    tmp = MASTER_FILE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(db, f, indent=2, ensure_ascii=False)
    os.replace(tmp, MASTER_FILE)


def _get_counts(db: Dict[str, Dict[str, Any]]) -> Tuple[int, int, int, int]:
    total = len(db)
    fresh = sum(1 for v in db.values() if v.get("bucket", "fresh") == "fresh")
    tested = sum(1 for v in db.values() if v.get("bucket") == "tested")
    work = sum(1 for v in db.values() if v.get("bucket") == "work")
    return total, fresh, tested, work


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
                # Support dict-of-dicts format (like master_store.json)
                if "uid" in obj:
                    parsed.append(obj)
                else:
                    for k, v in obj.items():
                        if isinstance(v, dict) and v.get("uid"):
                            parsed.append(v)
            if parsed:
                return parsed
        except Exception:
            pass

    # Fallback: parse line-by-line txt (uid:password or uid|password or uid password)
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


# ==================== TELEGRAM BOT ====================
if TELEGRAM_BOT_TOKEN == "YOUR_BOT_TOKEN_HERE" or not TELEGRAM_BOT_TOKEN.strip():
    print("❌ ERROR: Please set TELEGRAM_BOT_TOKEN at the top of store_bot.py!", flush=True)
    sys.exit(1)

bot = telebot.TeleBot(TELEGRAM_BOT_TOKEN, parse_mode="HTML")


def _safe_delete(chat_id: int, message_id: int):
    try:
        bot.delete_message(chat_id, message_id)
    except Exception:
        pass


def _stats_text() -> str:
    with _DB_LOCK:
        db = _load_db()
    total, fresh, tested, work = _get_counts(db)
    return (
        "⚡ <b>𝗦𝗣𝗬𝗥𝗢 𝗚𝗨𝗘𝗦𝗧 𝗦𝗧𝗢𝗥𝗘 — 𝗗𝗔𝗦𝗛𝗕𝗢𝗔𝗥𝗗</b> ⚡\n"
        "━━━━━━━━━━━━━━━━━━━━━━\n"
        f"📦 <b>Total Saved :</b> <code>{total}</code>\n"
        f"🟢 <b>Fresh IDs   :</b> <code>{fresh}</code>\n"
        f"🟡 <b>Tested IDs  :</b> <code>{tested}</code>\n"
        f"🔵 <b>Work (Used) :</b> <code>{work}</code>\n"
        "━━━━━━━━━━━━━━━━━━━━━━\n"
        "💡 <i>Koi bhi .txt / .json file yahan send karein merge karne ke liye!</i>"
    )


def _main_menu_kb() -> types.InlineKeyboardMarkup:
    kb = types.InlineKeyboardMarkup(row_width=2)
    kb.add(
        types.InlineKeyboardButton("📥 Get IDs", callback_data="menu_get"),
        types.InlineKeyboardButton("📊 Stats", callback_data="menu_stats"),
        types.InlineKeyboardButton("📤 Export Files", callback_data="menu_export"),
        types.InlineKeyboardButton("🔍 Quick Check", callback_data="menu_check"),
    )
    return kb


@bot.message_handler(commands=["start", "help"])
def handle_start(message):
    if not _is_allowed(message.from_user.id):
        return
    text = (
        "⚡ <b>𝗪𝗘𝗟𝗖𝗢𝗠𝗘 𝗧𝗢 𝗦𝗣𝗬𝗥𝗢 𝗚𝗨𝗘𝗦𝗧 𝗦𝗧𝗢𝗥𝗘</b> ⚡\n"
        "━━━━━━━━━━━━━━━━━━━━━━\n"
        "🗂 <b>All-in-One Master File Storer &amp; Session Manager</b>\n\n"
        "📌 <b>Commands:</b>\n"
        "🔹 <i>Send any .txt / .json file</i> — Auto merge into Master Store\n"
        "🔹 <code>/get &lt;count&gt;</code> — Interactive session se IDs nikaalein\n"
        "🔹 <code>/stats</code> — Fresh / Tested / Work live count\n"
        "🔹 <code>/check</code> — 3 random Fresh IDs bina move kiye dekhein\n"
        "🔹 <code>/export</code> — Fresh / Tested / Work / All files download\n"
        "🔹 <code>/backup</code> — Master store JSON backup\n"
        "🔹 <code>/reset &lt;tested|work|all&gt;</code> — IDs wapas Fresh karein\n"
        "━━━━━━━━━━━━━━━━━━━━━━\n"
        "👑 <i>Powered by 🜲 𝗦𝗣𝗬𝗥𝗢 !!</i>"
    )
    bot.reply_to(message, text, reply_markup=_main_menu_kb())


@bot.message_handler(commands=["stats"])
def handle_stats(message):
    if not _is_allowed(message.from_user.id):
        return
    bot.reply_to(message, _stats_text(), reply_markup=_main_menu_kb())


@bot.message_handler(commands=["backup"])
def handle_backup(message):
    if not _is_allowed(message.from_user.id):
        return
    if not os.path.exists(MASTER_FILE):
        bot.reply_to(message, "📭 <b>Store abhi khali hai!</b> Pehle koi file upload karein.")
        return
    with open(MASTER_FILE, "rb") as f:
        bot.send_document(message.chat.id, f, caption="💾 <b>SPYRO GUEST STORE — Master Backup</b>")


@bot.message_handler(commands=["check"])
def handle_check(message):
    if not _is_allowed(message.from_user.id):
        return
    with _DB_LOCK:
        db = _load_db()
    fresh_list = [v for v in db.values() if v.get("bucket", "fresh") == "fresh"]
    if not fresh_list:
        bot.reply_to(message, "⚠️ <b>Koi Fresh ID nahi hai check karne ke liye!</b>")
        return
    sample = random.sample(fresh_list, min(3, len(fresh_list)))
    lines = ["🔍 <b>𝗦𝗣𝗬𝗥𝗢 — 𝗤𝗨𝗜𝗖𝗞 𝗖𝗛𝗘𝗖𝗞 (Fresh)</b>\n━━━━━━━━━━━━━━━━━━━━━━"]
    for i, r in enumerate(sample, 1):
        lines.append(
            f"<b>#{i}</b>  🆔 <code>{html.escape(str(r.get('uid', '')))}</code>\n"
            f"🔑 <code>{html.escape(str(r.get('password', '')))}</code>\n"
            f"👤 {html.escape(str(r.get('nickname', r.get('name', '-'))))}  |  🌍 <code>{html.escape(str(r.get('region', '-')))}</code>\n"
        )
    lines.append("━━━━━━━━━━━━━━━━━━━━━━\n<i>(Ye IDs abhi bhi Fresh bucket mein hi hain)</i>")
    bot.reply_to(message, "\n".join(lines))


# ==================== FILE UPLOAD / MERGE ====================
@bot.message_handler(content_types=["document"])
def handle_document(message):
    if not _is_allowed(message.from_user.id):
        return
    doc = message.document
    fname = doc.file_name or "upload.txt"
    if not (fname.lower().endswith(".txt") or fname.lower().endswith(".json")):
        bot.reply_to(message, "⚠️ <b>Sirf .txt ya .json files supported hain!</b>")
        return

    status = bot.reply_to(message, f"⏳ <i>Reading &amp; merging</i> <code>{html.escape(fname)}</code>…")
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

        added = 0
        skipped = 0
        now_s = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        with _DB_LOCK:
            db = _load_db()
            for rec in records:
                uid = str(rec.get("uid", "")).strip()
                if not uid:
                    continue
                if uid in db:
                    skipped += 1
                    continue
                entry = dict(rec)
                entry["uid"] = uid
                entry["bucket"] = "fresh"
                entry["added_at"] = now_s
                entry["source_file"] = fname
                db[uid] = entry
                added += 1
            _save_db(db)
            total, fresh, tested, work = _get_counts(db)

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


# ==================== INTERACTIVE /GET SESSION ====================
def _ask_source(chat_id: int, count: int):
    with _DB_LOCK:
        db = _load_db()
    _, fresh, tested, _ = _get_counts(db)
    _PENDING_GET[chat_id] = {"count": count}

    kb = types.InlineKeyboardMarkup(row_width=2)
    kb.add(
        types.InlineKeyboardButton(f"🟢 Fresh IDs ({fresh})", callback_data=f"src_fresh_{count}"),
        types.InlineKeyboardButton(f"🟡 Tested IDs ({tested})", callback_data=f"src_tested_{count}"),
    )
    kb.add(types.InlineKeyboardButton("❌ Cancel", callback_data="cancel_get"))

    bot.send_message(
        chat_id,
        f"⚡ <b>𝗦𝗣𝗬𝗥𝗢 𝗦𝗘𝗦𝗦𝗜𝗢𝗡 — 𝗦𝗧𝗘𝗣 𝟭/𝟮</b>\n"
        f"━━━━━━━━━━━━━━━━━━━━━━\n"
        f"🔢 <b>Requested :</b> <code>{count}</code> IDs\n\n"
        f"❓ <b>Kaunsi IDs nikaalni hain?</b>",
        reply_markup=kb
    )


@bot.message_handler(commands=["get"])
def handle_get(message):
    if not _is_allowed(message.from_user.id):
        return
    parts = message.text.split()
    if len(parts) < 2:
        bot.reply_to(message, "❌ <b>Use:</b> <code>/get &lt;count&gt;</code>\n<i>Example:</i> <code>/get 5</code>")
        return
    try:
        count = int(parts[1])
        if count <= 0:
            raise ValueError()
    except ValueError:
        bot.reply_to(message, "⚠️ <b>Sahi number daalein!</b> (e.g. <code>/get 5</code>)")
        return
    _safe_delete(message.chat.id, message.message_id)
    _ask_source(message.chat.id, count)


@bot.message_handler(commands=["export"])
def handle_export(message):
    if not _is_allowed(message.from_user.id):
        return
    kb = types.InlineKeyboardMarkup(row_width=2)
    kb.add(
        types.InlineKeyboardButton("🟢 Fresh", callback_data="exp_fresh"),
        types.InlineKeyboardButton("🟡 Tested", callback_data="exp_tested"),
        types.InlineKeyboardButton("🔵 Work", callback_data="exp_work"),
        types.InlineKeyboardButton("📦 All IDs", callback_data="exp_all"),
    )
    bot.reply_to(message, "📤 <b>Kaunsi bucket ki file export karni hai?</b>", reply_markup=kb)


@bot.message_handler(commands=["reset"])
def handle_reset(message):
    if not _is_allowed(message.from_user.id):
        return
    parts = message.text.split()
    target = parts[1].lower() if len(parts) >= 2 else ""
    if target not in ("tested", "work", "all"):
        bot.reply_to(
            message,
            "⚙️ <b>Use:</b>\n"
            "<code>/reset tested</code> — Tested IDs ko wapas Fresh karein\n"
            "<code>/reset work</code> — Work IDs ko wapas Fresh karein\n"
            "<code>/reset all</code> — Saari IDs ko Fresh karein"
        )
        return
    moved = 0
    with _DB_LOCK:
        db = _load_db()
        for uid, rec in db.items():
            if target == "all" or rec.get("bucket") == target:
                if rec.get("bucket") != "fresh":
                    rec["bucket"] = "fresh"
                    moved += 1
        _save_db(db)
    bot.reply_to(message, f"♻️ <b>Reset Done!</b> <code>{moved}</code> IDs wapas 🟢 <b>Fresh</b> mein move kar di gayi hain.")


# ==================== CALLBACK HANDLERS ====================
@bot.callback_query_handler(func=lambda call: True)
def handle_callbacks(call):
    if not _is_allowed(call.from_user.id):
        bot.answer_callback_query(call.id, "Not allowed.", show_alert=True)
        return

    chat_id = call.message.chat.id
    msg_id = call.message.message_id
    data = call.data

    if data == "cancel_get":
        _safe_delete(chat_id, msg_id)
        bot.answer_callback_query(call.id, "Cancelled.")
        return

    if data == "menu_stats":
        bot.edit_message_text(_stats_text(), chat_id, msg_id, reply_markup=_main_menu_kb())
        bot.answer_callback_query(call.id)
        return

    if data == "menu_get":
        bot.answer_callback_query(call.id)
        bot.send_message(chat_id, "🔢 Kitni IDs chahiye? Send karein: <code>/get 5</code>")
        return

    if data == "menu_export":
        kb = types.InlineKeyboardMarkup(row_width=2)
        kb.add(
            types.InlineKeyboardButton("🟢 Fresh", callback_data="exp_fresh"),
            types.InlineKeyboardButton("🟡 Tested", callback_data="exp_tested"),
            types.InlineKeyboardButton("🔵 Work", callback_data="exp_work"),
            types.InlineKeyboardButton("📦 All IDs", callback_data="exp_all"),
        )
        bot.edit_message_text("📤 <b>Kaunsi bucket ki file export karni hai?</b>", chat_id, msg_id, reply_markup=kb)
        bot.answer_callback_query(call.id)
        return

    if data == "menu_check":
        bot.answer_callback_query(call.id)
        handle_check(call.message)
        return

    # Step 1 -> Step 2: Source chosen, now ask Purpose (Testing or Work)
    if data.startswith("src_"):
        _, source, count_s = data.split("_", 2)
        count = int(count_s)
        src_label = "🟢 Fresh IDs" if source == "fresh" else "🟡 Tested IDs"

        kb = types.InlineKeyboardMarkup(row_width=2)
        kb.add(
            types.InlineKeyboardButton("🧪 Testing ke liye", callback_data=f"pur_{source}_tested_{count}"),
            types.InlineKeyboardButton("💼 Work ke liye", callback_data=f"pur_{source}_work_{count}"),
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

    # Step 2 -> Deliver IDs & Move to Target Bucket
    if data.startswith("pur_"):
        _, source, dest, count_s = data.split("_", 3)
        count = int(count_s)
        now_s = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

        with _DB_LOCK:
            db = _load_db()
            pool = [v for v in db.values() if v.get("bucket", "fresh") == source]
            if not pool:
                bot.edit_message_text(
                    f"⚠️ <b>{source.upper()} bucket mein abhi koi ID nahi hai!</b>",
                    chat_id, msg_id
                )
                bot.answer_callback_query(call.id)
                return

            picked = pool[:count]
            for item in picked:
                uid = str(item["uid"])
                db[uid]["bucket"] = dest
                db[uid]["last_used_at"] = now_s
                db[uid]["last_purpose"] = dest
            _save_db(db)
            total, fresh, tested, work = _get_counts(db)

        dest_label = "🟡 Tested" if dest == "tested" else "🔵 Work"
        _safe_delete(chat_id, msg_id)

        # If small batch (<= 15), send directly in chat for easy copy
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

        # Always send TXT + JSON export for the session
        txt_path, json_path = _write_export_files(picked, f"{source}_to_{dest}")
        try:
            with open(txt_path, "rb") as f:
                bot.send_document(
                    chat_id, f,
                    caption=f"📄 <b>SPYRO Session ({len(picked)} IDs)</b> — Moved to {dest_label}"
                )
            if len(picked) > 15:
                with open(json_path, "rb") as f:
                    bot.send_document(chat_id, f, caption=f"💎 <b>SPYRO Full JSON ({len(picked)} IDs)</b>")
        except Exception:
            pass

        bot.answer_callback_query(call.id, f"✅ {len(picked)} IDs delivered!")
        return

    # Export buckets
    if data.startswith("exp_"):
        bucket = data.split("_", 1)[1]
        with _DB_LOCK:
            db = _load_db()
        if bucket == "all":
            records = list(db.values())
        else:
            records = [v for v in db.values() if v.get("bucket", "fresh") == bucket]
        if not records:
            bot.answer_callback_query(call.id, f"No IDs in {bucket}.", show_alert=True)
            return
        txt_path, json_path = _write_export_files(records, bucket)
        with open(txt_path, "rb") as f:
            bot.send_document(chat_id, f, caption=f"📄 <b>SPYRO — {bucket.upper()} ({len(records)} IDs)</b>")
        with open(json_path, "rb") as f:
            bot.send_document(chat_id, f, caption=f"💎 <b>SPYRO — {bucket.upper()} JSON ({len(records)} IDs)</b>")
        bot.answer_callback_query(call.id, "Exported!")


if __name__ == "__main__":
    print("⚡ SPYRO GUEST STORE Bot is running... Press Ctrl+C to stop.", flush=True)
    bot.infinity_polling(timeout=30, long_polling_timeout=30)