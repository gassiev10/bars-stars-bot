import asyncio
import logging
import os
import re
import uuid

import aiohttp
import aiosqlite
from aiogram import Bot, Dispatcher, F, Router
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.filters import CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message

# ====== НАСТРОЙКИ МАГАЗИНА ======
ADMIN_ID = int(os.getenv("ADMIN_ID") or "1464355976")  # Сюда вместо 0 впиши свой ID от @userinfobot
PRICE_PER_STAR = float(os.getenv("PRICE_PER_STAR_USDT") or "0.018")
CRYPTO_PAY_TOKEN = os.getenv("CRYPTO_PAY_TOKEN", "").strip()
CRYPTO_PAY_TESTNET = os.getenv("CRYPTO_PAY_TESTNET", "true").lower() == "true"
# ================================

BOT_TOKEN = (os.getenv("BOT_TOKEN") or os.getenv("TELEGRAM_BOT_TOKEN") or "").strip()
DB_PATH = "shop.db"
MIN_STARS = 50
MAX_STARS = 1_000_000
PACKAGES = [50, 100, 250, 500, 1000, 2500]
USERNAME_RE = re.compile(r"^[a-zA-Z0-9_]{5,32}$")

router = Router()


class BuyStarsState(StatesGroup):
    waiting_custom_amount = State()
    waiting_recipient = State()


async def init_db() -> None:
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute(
            """
            CREATE TABLE IF NOT EXISTS orders (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                recipient_username TEXT NOT NULL,
                stars_amount INTEGER NOT NULL,
                price_usdt REAL NOT NULL,
                invoice_id TEXT,
                status TEXT NOT NULL DEFAULT 'pending',
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
            """
        )
        await db.commit()


async def create_order(
    user_id: int,
    recipient_username: str,
    stars_amount: int,
    price_usdt: float,
    invoice_id: str,
) -> int:
    async with aiosqlite.connect(DB_PATH) as db:
        cursor = await db.execute(
            """
            INSERT INTO orders (user_id, recipient_username, stars_amount, price_usdt, invoice_id, status)
            VALUES (?, ?, ?, ?, ?, 'pending')
            """,
            (user_id, recipient_username, stars_amount, price_usdt, invoice_id),
        )
        await db.commit()
        return cursor.lastrowid


async def get_order(order_id: int) -> dict | None:
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        cursor = await db.execute("SELECT * FROM orders WHERE id = ?", (order_id,))
        row = await cursor.fetchone()
        return dict(row) if row else None


async def update_order_status(order_id: int, status: str) -> None:
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("UPDATE orders SET status = ? WHERE id = ?", (status, order_id))
        await db.commit()


async def get_user_orders(user_id: int, limit: int = 10) -> list[dict]:
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        cursor = await db.execute(
            "SELECT * FROM orders WHERE user_id = ? ORDER BY id DESC LIMIT ?",
            (user_id, limit),
        )
        rows = await cursor.fetchall()
        return [dict(r) for r in rows]


class PaymentGateway:
    def __init__(self) -> None:
        self.token = CRYPTO_PAY_TOKEN
        self.base_url = (
            "https://testnet-pay.crypt.bot/api"
            if CRYPTO_PAY_TESTNET
            else "https://pay.crypt.bot/api"
        )

    @property
    def is_demo(self) -> bool:
        return not bool(self.token)

    async def create_invoice(self, amount_usdt: float, description: str) -> dict:
        if self.is_demo:
            return {
                "invoice_id": f"demo_{uuid.uuid4().hex[:8]}",
                "pay_url": "https://t.me/CryptoTestnetBot",
            }

        headers = {"Crypto-Pay-API-Token": self.token}
        payload = {
            "asset": "USDT",
            "amount": f"{amount_usdt:.2f}",
            "description": description,
        }
        async with aiohttp.ClientSession() as session:
            async with session.post(
                f"{self.base_url}/createInvoice", headers=headers, json=payload
            ) as resp:
                data = await resp.json()
                if not data.get("ok"):
                    raise RuntimeError(f"CryptoPay error: {data}")
                result = data["result"]
                return {
                    "invoice_id": str(result["invoice_id"]),
                    "pay_url": result["bot_invoice_url"],
                }

    async def check_invoice_paid(self, invoice_id: str) -> bool:
        if self.is_demo or invoice_id.startswith("demo_"):
            return True

        headers = {"Crypto-Pay-API-Token": self.token}
        async with aiohttp.ClientSession() as session:
            async with session.get(
                f"{self.base_url}/getInvoices",
                headers=headers,
                params={"invoice_ids": invoice_id},
            ) as resp:
                data = await resp.json()
                if not data.get("ok"):
                    return False
                items = data["result"].get("items", [])
                return bool(items) and items[0].get("status") == "paid"


gateway = PaymentGateway()


def main_menu_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="⭐ Купить звёзды", callback_data="buy_stars")],
            [InlineKeyboardButton(text="📦 Мои заказы", callback_data="my_orders")],
            [InlineKeyboardButton(text="ℹ️ Информация", callback_data="info")],
        ]
    )


def packages_kb() -> InlineKeyboardMarkup:
    rows = []
    for i in range(0, len(PACKAGES), 2):
        row = []
        for amount in PACKAGES[i : i + 2]:
            price = round(amount * PRICE_PER_STAR, 2)
            row.append(
                InlineKeyboardButton(
                    text=f"⭐ {amount} — {price:.2f} USDT",
                    callback_data=f"pkg:{amount}",
                )
            )
        rows.append(row)
    rows.append([InlineKeyboardButton(text="✏️ Своё количество", callback_data="pkg:custom")])
    rows.append([InlineKeyboardButton(text="⬅️ Назад", callback_data="back_home")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def recipient_kb(user_username: str | None) -> InlineKeyboardMarkup:
    rows = []
    if user_username:
        rows.append(
            [
                InlineKeyboardButton(
                    text=f"👤 Себе (@{user_username})",
                    callback_data=f"recipient_self:{user_username}",
                )
            ]
        )
    rows.append([InlineKeyboardButton(text="⬅️ Отмена", callback_data="back_home")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


@router.message(CommandStart())
async def cmd_start(message: Message, state: FSMContext) -> None:
    await state.clear()
    await message.answer(
        "<b>Магазин Telegram Stars ⭐</b>\n\n"
        f"Курс: <b>1 ⭐ = {PRICE_PER_STAR:.4f} USDT</b>\n"
        "Покупайте звёзды себе или в подарок без привязки карты.",
        reply_markup=main_menu_kb(),
    )


@router.callback_query(F.data == "back_home")
async def cb_back_home(callback: CallbackQuery, state: FSMContext) -> None:
    await state.clear()
    await callback.message.edit_text(
        "<b>Главное меню</b>\nВыберите действие:",
        reply_markup=main_menu_kb(),
    )
    await callback.answer()


@router.callback_query(F.data == "info")
async def cb_info(callback: CallbackQuery) -> None:
    mode = " (включён демо-режим проверки)" if gateway.is_demo else ""
    await callback.message.edit_text(
        "<b>Как купить звёзды:</b>\n"
        "1. Выберите пакет или введите своё число (от 50 ⭐).\n"
        "2. Укажите @username получателя.\n"
        f"3. Оплатите счёт{mode}.\n"
        "4. Звёзды придут на указанный аккаунт.",
        reply_markup=InlineKeyboardMarkup(
            inline_keyboard=[[InlineKeyboardButton(text="⬅️ Назад", callback_data="back_home")]]
        ),
    )
    await callback.answer()


@router.callback_query(F.data == "buy_stars")
async def cb_buy_stars(callback: CallbackQuery, state: FSMContext) -> None:
    await state.clear()
    await callback.message.edit_text(
        "Выберите пакет звёзд или укажите нужное количество вручную:",
        reply_markup=packages_kb(),
    )
    await callback.answer()


@router.callback_query(F.data == "pkg:custom")
async def cb_custom_amount(callback: CallbackQuery, state: FSMContext) -> None:
    await state.set_state(BuyStarsState.waiting_custom_amount)
    await callback.message.edit_text(
        f"Введите количество звёзд числом (от <b>{MIN_STARS}</b> до <b>{MAX_STARS:,}</b>):",
        reply_markup=InlineKeyboardMarkup(
            inline_keyboard=[[InlineKeyboardButton(text="⬅️ Отмена", callback_data="back_home")]]
        ),
    )
    await callback.answer()


@router.message(BuyStarsState.waiting_custom_amount)
async def process_custom_amount(message: Message, state: FSMContext) -> None:
    text = (message.text or "").strip()
    if not text.isdigit():
        await message.answer("Введите целое число, например: <code>150</code>")
        return

    amount = int(text)
    if not (MIN_STARS <= amount <= MAX_STARS):
        await message.answer(f"Количество должно быть от {MIN_STARS} до {MAX_STARS:,}.")
        return

    await state.update_data(stars_amount=amount)
    await state.set_state(BuyStarsState.waiting_recipient)
    await message.answer(
        f"Выбрано: <b>{amount} ⭐</b>\n\n"
        "Отправьте <code>@username</code> получателя или нажмите кнопку ниже:",
        reply_markup=recipient_kb(message.from_user.username),
    )


@router.callback_query(F.data.startswith("pkg:"))
async def cb_select_package(callback: CallbackQuery, state: FSMContext) -> None:
    amount = int(callback.data.split(":")[1])
    await state.update_data(stars_amount=amount)
    await state.set_state(BuyStarsState.waiting_recipient)
    await callback.message.edit_text(
        f"Выбрано: <b>{amount} ⭐</b>\n\n"
        "Отправьте <code>@username</code> получателя или нажмите кнопку ниже:",
        reply_markup=recipient_kb(callback.from_user.username),
    )
    await callback.answer()


async def create_and_send_invoice(
    target: Message | CallbackQuery, state: FSMContext, recipient: str
) -> None:
    data = await state.get_data()
    stars_amount = data["stars_amount"]
    price_usdt = round(stars_amount * PRICE_PER_STAR, 2)

    invoice = await gateway.create_invoice(
        amount_usdt=price_usdt,
        description=f"Покупка {stars_amount} Telegram Stars для @{recipient}",
    )
    order_id = await create_order(
        user_id=target.from_user.id,
        recipient_username=recipient,
        stars_amount=stars_amount,
        price_usdt=price_usdt,
        invoice_id=invoice["invoice_id"],
    )
    await state.clear()

    kb = InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text=f"💳 Оплатить {price_usdt:.2f} USDT", url=invoice["pay_url"])],
            [InlineKeyboardButton(text="🔄 Проверить оплату", callback_data=f"check_pay:{order_id}")],
            [InlineKeyboardButton(text="⬅️ В меню", callback_data="back_home")],
        ]
    )
    demo_hint = "\n<i>(Демо-режим: нажмите «Проверить оплату» сразу)</i>" if gateway.is_demo else ""
    text = (
        f"<b>Заказ #{order_id} создан</b>\n\n"
        f"⭐ Количество: <b>{stars_amount}</b>\n"
        f"👤 Получатель: <b>@{recipient}</b>\n"
        f"💵 К оплате: <b>{price_usdt:.2f} USDT</b>{demo_hint}"
    )

    if isinstance(target, CallbackQuery):
        await target.message.edit_text(text, reply_markup=kb)
        await target.answer()
    else:
        await target.answer(text, reply_markup=kb)


@router.callback_query(F.data.startswith("recipient_self:"), BuyStarsState.waiting_recipient)
async def cb_recipient_self(callback: CallbackQuery, state: FSMContext) -> None:
    username = callback.data.split(":", 1)[1]
    await create_and_send_invoice(callback, state, username)


@router.message(BuyStarsState.waiting_recipient)
async def process_recipient_text(message: Message, state: FSMContext) -> None:
    raw = (message.text or "").strip().lstrip("@")
    if not USERNAME_RE.match(raw):
        await message.answer(
            "Некорректный username. Используйте латиницу, цифры и «_» (от 5 символов), например: <code>@durov</code>"
        )
        return
    await create_and_send_invoice(message, state, raw)


@router.callback_query(F.data.startswith("check_pay:"))
async def cb_check_payment(callback: CallbackQuery, bot: Bot) -> None:
    order_id = int(callback.data.split(":")[1])
    order = await get_order(order_id)

    if not order:
        await callback.answer("Заказ не найден.", show_alert=True)
        return
    if order["status"] in ("paid", "completed"):
        await callback.answer("Этот заказ уже оплачен.", show_alert=True)
        return

    is_paid = await gateway.check_invoice_paid(order["invoice_id"])
    if not is_paid:
        await callback.answer("Оплата ещё не поступила. Попробуйте через пару секунд.", show_alert=True)
        return

    await update_order_status(order_id, "paid")
    await callback.message.edit_text(
        f"✅ <b>Оплата по заказу #{order_id} подтверждена!</b>\n\n"
        f"⭐ Звёзды ({order['stars_amount']} шт.) отправлены в обработку для <b>@{order['recipient_username']}</b>.\n"
        "Мы уведомим вас, как только они поступят.",
        reply_markup=main_menu_kb(),
    )
    await callback.answer("Оплата подтверждена!")

    if ADMIN_ID:
        admin_kb = InlineKeyboardMarkup(
            inline_keyboard=[
                [InlineKeyboardButton(text="✅ Звёзды отправлены", callback_data=f"admin_done:{order_id}")]
            ]
        )
        await bot.send_message(
            chat_id=ADMIN_ID,
            text=(
                f"🔔 <b>Новый оплаченный заказ #{order_id}</b>\n\n"
                f"Покупатель ID: <code>{order['user_id']}</code>\n"
                f"Получатель: <b>@{order['recipient_username']}</b>\n"
                f"Количество: <b>{order['stars_amount']} ⭐</b>\n"
                f"Сумма: <b>{order['price_usdt']:.2f} USDT</b>\n\n"
                "Отправьте звёзды через fragment.com/stars и нажмите кнопку ниже."
            ),
            reply_markup=admin_kb,
        )


@router.callback_query(F.data == "my_orders")
async def cb_my_orders(callback: CallbackQuery) -> None:
    orders = await get_user_orders(callback.from_user.id)
    if not orders:
        text = "У вас пока нет заказов."
    else:
        status_map = {
            "pending": "⏳ Ожидает оплаты",
            "paid": "🔄 В обработке",
            "completed": "✅ Выполнен",
            "cancelled": "❌ Отменён",
        }
        lines = ["<b>Ваши последние заказы:</b>\n"]
        for o in orders:
            st = status_map.get(o["status"], o["status"])
            lines.append(
                f"#{o['id']} — <b>{o['stars_amount']} ⭐</b> → @{o['recipient_username']} "
                f"({o['price_usdt']:.2f} USDT) | {st}"
            )
        text = "\n".join(lines)

    await callback.message.edit_text(
        text,
        reply_markup=InlineKeyboardMarkup(
            inline_keyboard=[[InlineKeyboardButton(text="⬅️ Назад", callback_data="back_home")]]
        ),
    )
    await callback.answer()


@router.callback_query(F.data.startswith("admin_done:"))
async def cb_admin_done(callback: CallbackQuery, bot: Bot) -> None:
    if callback.from_user.id != ADMIN_ID:
        await callback.answer("Недостаточно прав.", show_alert=True)
        return

    order_id = int(callback.data.split(":")[1])
    order = await get_order(order_id)
    if not order or order["status"] == "completed":
        await callback.answer("Заказ уже закрыт.", show_alert=True)
        return

    await update_order_status(order_id, "completed")
    base_text = callback.message.html_text or callback.message.text or ""
    await callback.message.edit_text(base_text + "\n\n<b>Статус: ✅ Выдано администратором</b>")
    await callback.answer("Статус обновлён.")

    await bot.send_message(
        chat_id=order["user_id"],
        text=(
            f"🎉 <b>Заказ #{order_id} выполнен!</b>\n"
            f"<b>{order['stars_amount']} ⭐</b> отправлены на аккаунт <b>@{order['recipient_username']}</b>."
        ),
    )


async def main() -> None:
    if not BOT_TOKEN:
        raise RuntimeError("BOT_TOKEN не задан! Укажите токен бота в поле Bot Token на Bothost.")
    logging.basicConfig(level=logging.INFO)
    await init_db()

    bot = Bot(token=BOT_TOKEN, default=DefaultBotProperties(parse_mode=ParseMode.HTML))
    dp = Dispatcher()
    dp.include_router(router)
    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())
