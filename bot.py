import os
import html
import math
import random
import sqlite3
import logging
import telebot
from telebot import types

logging.basicConfig(level=logging.INFO)

BOT_TOKEN = os.getenv("BOT_TOKEN", "").strip()
PAYMENT_DETAILS = os.getenv(
    "PAYMENT_DETAILS",
    "Реквизиты не заданы. Добавьте PAYMENT_DETAILS в Railway."
).strip()
ENV_ADMIN_ID = os.getenv("ADMIN_ID", "").strip()
GIVEAWAY_END_DATE = os.getenv("GIVEAWAY_END_DATE", "20 декабря в 20:00 МСК").strip()

if not BOT_TOKEN:
    raise RuntimeError("Не задана переменная окружения BOT_TOKEN!")

bot = telebot.TeleBot(BOT_TOKEN, parse_mode="HTML")
BOT_USERNAME = bot.get_me().username

# === ВЫГОДНЫЙ ПРАЙС-ЛИСТ ===
# Цены на 15–25% ниже App Store / Google Play, с чистой маржой 21,5–25,9% на звёздах и 12,2–15,6% на Premium
STARS_PACKAGES = [
    {"id": "s50", "stars": 50, "price": 89, "label": "⭐ 50 звёзд — 89 ₽"},
    {"id": "s100", "stars": 100, "price": 169, "label": "⭐ 100 звёзд — 169 ₽"},
    {"id": "s250", "stars": 250, "price": 419, "label": "⭐ 250 звёзд — 419 ₽"},
    {"id": "s500", "stars": 500, "price": 825, "label": "⭐ 500 звёзд — 825 ₽ (выгодно)"},
    {"id": "s1000", "stars": 1000, "price": 1620, "label": "⭐ 1 000 звёзд — 1 620 ₽ 🔥"},
    {"id": "s2500", "stars": 2500, "price": 3990, "label": "⭐ 2 500 звёзд — 3 990 ₽ 💎"},
]

PREMIUM_PACKAGES = [
    {"id": "p3", "months": 3, "price": 1190, "label": "💎 ТГ Премиум 3 мес. — 1 190 ₽ (397 ₽/мес)"},
    {"id": "p6", "months": 6, "price": 1650, "label": "💎 ТГ Премиум 6 мес. — 1 650 ₽ 🔥 (275 ₽/мес)"},
    {"id": "p12", "months": 12, "price": 2890, "label": "💎 ТГ Премиум 12 мес. — 2 890 ₽ (241 ₽/мес)"},
]

EXACT_STARS_PRICES = {p["stars"]: p["price"] for p in STARS_PACKAGES}

ALL_ITEMS = {
    p["id"]: {"type": "stars", "title": f"{p['stars']} ⭐", "price": p["price"]}
    for p in STARS_PACKAGES
}
ALL_ITEMS.update({
    p["id"]: {"type": "premium", "title": f"Telegram Premium ({p['months']} мес.)", "price": p["price"]}
    for p in PREMIUM_PACKAGES
})

# Стартовые отзывы (без имён — только сумма звёзд и живой текст)
STARTER_REVIEWS = [
    ("50 ⭐", "брал первый раз на пробу, пришли минуты за 2, все норм"),
    ("150 ⭐", "норм бот, оплатил по сбп и сразу закинули на акк, спс"),
    ("100 ⭐", "переживал сначала, но не кинули, звезды уже на месте"),
    ("500 ⭐", "закупался на подарки, пришло быстро без лишней возни, рекомендую"),
    ("250 ⭐", "удобно что не надо на сайтах регаться, 2 минуты и все готово"),
]

MIN_CUSTOM_STARS = 50
MAX_CUSTOM_STARS = 100000
TICKETS_PER_ORDER = 1
TICKETS_FOR_REFERRAL_ORDER = 2

pending_recipient = {}
pending_custom_stars = set()
pending_review = set()


def calc_stars_price(stars: int) -> int:
    if stars in EXACT_STARS_PRICES:
        return EXACT_STARS_PRICES[stars]
    if stars < 100:
        return min(169, max(89, math.ceil(stars * 1.75)))
    if stars < 250:
        return min(419, math.ceil(stars * 1.69))
    if stars < 500:
        return min(825, math.ceil(stars * 1.67))
    if stars < 1000:
        return min(1620, math.ceil(stars * 1.65))
    if stars < 2500:
        return min(3990, math.ceil(stars * 1.62))
    return math.ceil(stars * 1.60)


def get_item_info(item_id: str):
    if item_id in ALL_ITEMS:
        return ALL_ITEMS[item_id]
    if item_id.startswith("custom_"):
        raw = item_id.replace("custom_", "", 1)
        if raw.isdigit():
            stars = int(raw)
            if MIN_CUSTOM_STARS <= stars <= MAX_CUSTOM_STARS:
                return {"type": "stars", "title": f"{stars} ⭐", "price": calc_stars_price(stars)}
    return None


def clear_states(user_id: int):
    pending_recipient.pop(user_id, None)
    pending_custom_stars.discard(user_id)
    pending_review.discard(user_id)


# === БАЗА ДАННЫХ (SQLite) ===
def init_db():
    conn = sqlite3.connect("shop.db")
    c = conn.cursor()
    c.execute("""
        CREATE TABLE IF NOT EXISTS users (
            user_id INTEGER PRIMARY KEY,
            username TEXT,
            referrer_id INTEGER,
            joined_giveaway INTEGER DEFAULT 0,
            tickets INTEGER DEFAULT 0
        )
    """)
    cols = [row[1] for row in c.execute("PRAGMA table_info(users)").fetchall()]
    if "referrer_id" not in cols:
        c.execute("ALTER TABLE users ADD COLUMN referrer_id INTEGER")

    c.execute("""
        CREATE TABLE IF NOT EXISTS orders (
            order_id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER,
            buyer_username TEXT,
            item_title TEXT,
            price INTEGER,
            recipient TEXT,
            status TEXT DEFAULT 'pending'
        )
    """)
    c.execute("""
        CREATE TABLE IF NOT EXISTS settings (
            key TEXT PRIMARY KEY,
            value TEXT
        )
    """)
    c.execute("""
        CREATE TABLE IF NOT EXISTS reviews (
            review_id INTEGER PRIMARY KEY AUTOINCREMENT,
            amount TEXT,
            text TEXT
        )
    """)
    count = c.execute("SELECT COUNT(*) FROM reviews").fetchone()[0]
    if count == 0:
        c.executemany(
            "INSERT INTO reviews (amount, text) VALUES (?, ?)",
            STARTER_REVIEWS,
        )
    conn.commit()
    conn.close()


def db_execute(query, params=(), fetchone=False, fetchall=False):
    conn = sqlite3.connect("shop.db")
    c = conn.cursor()
    c.execute(query, params)
    res = None
    if fetchone:
        res = c.fetchone()
    elif fetchall:
        res = c.fetchall()
    conn.commit()
    last_id = c.lastrowid
    conn.close()
    return res if (fetchone or fetchall) else last_id


def get_admin_id():
    if ENV_ADMIN_ID.isdigit():
        return int(ENV_ADMIN_ID)
    row = db_execute("SELECT value FROM settings WHERE key = 'admin_id'", fetchone=True)
    return int(row[0]) if row else None


def register_user(user, referrer_id=None):
    existing = db_execute("SELECT user_id, referrer_id FROM users WHERE user_id = ?", (user.id,), fetchone=True)
    uname = f"@{user.username}" if user.username else f"id{user.id}"
    valid_ref = referrer_id if (referrer_id and referrer_id != user.id) else None

    if not existing:
        db_execute(
            "INSERT INTO users (user_id, username, referrer_id, joined_giveaway, tickets) VALUES (?, ?, ?, 0, 0)",
            (user.id, uname, valid_ref),
        )
    else:
        db_execute("UPDATE users SET username = ? WHERE user_id = ?", (uname, user.id))


def main_menu_kb():
    kb = types.ReplyKeyboardMarkup(resize_keyboard=True)
    kb.row("⭐ Купить звёзды", "💎 ТГ Премиум")
    kb.row("🎉 Розыгрыш 250 ⭐", "💬 Отзывы")
    kb.row("ℹ️ Как это работает")
    return kb


def send_stars_menu(chat_id):
    kb = types.InlineKeyboardMarkup(row_width=1)
    for p in STARS_PACKAGES:
        kb.add(types.InlineKeyboardButton(p["label"], callback_data=f"buy:{p['id']}"))
    kb.add(types.InlineKeyboardButton("✏️ Ввести своё количество (от 50 ⭐)", callback_data="custom_stars"))
    bot.send_message(
        chat_id,
        "⭐ <b>Выберите пакет Telegram Stars или введите нужное число сами:</b>\n"
        f"Чем больше звёзд, тем выгоднее цена за 1 ⭐. За каждый оплаченный заказ вы автоматически получаете <b>+{TICKETS_PER_ORDER} билет</b> в розыгрыш 250 ⭐!",
        reply_markup=kb,
    )


def send_premium_menu(chat_id):
    kb = types.InlineKeyboardMarkup(row_width=1)
    for p in PREMIUM_PACKAGES:
        kb.add(types.InlineKeyboardButton(p["label"], callback_data=f"buy:{p['id']}"))
    bot.send_message(
        chat_id,
        "💎 <b>Telegram
