from __future__ import annotations

import logging
from aiogram import F, Router
from aiogram.filters import CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message

from app.bot.ai_assistant import ask_shop_assistant
from app.bot.keyboards import age_gate_kb, main_menu_kb, shop_inline_kb
from app.config import Settings
from app.db import (
    ORDER_STATUS_LABELS,
    attach_receipt,
    confirm_adult,
    get_order,
    get_user,
    get_user_orders,
    upsert_user,
)

logger = logging.getLogger(__name__)
router = Router(name="user")


class ReceiptStates(StatesGroup):
    waiting_photo = State()


@router.message(CommandStart())
async def cmd_start(message: Message, settings: Settings, state: FSMContext) -> None:
    await state.clear()
    user = await upsert_user(
        settings.DB_PATH,
        tg_id=message.from_user.id,
        username=message.from_user.username,
        first_name=message.from_user.first_name,
    )
    if not user["is_adult_confirmed"]:
        await message.answer(
            "🔞 <b>Подтверждение возраста</b>\n\n"
            "Продукция магазина предназначена строго для лиц старше 18 лет.\n"
            "Нажмите кнопку ниже, чтобы подтвердить возраст и открыть каталог.",
            parse_mode="HTML",
            reply_markup=age_gate_kb(),
        )
        return

    is_admin = message.from_user.id in settings.admin_id_list
    await message.answer(
        f"👋 Добро пожаловать, <b>{message.from_user.first_name or 'друг'}</b>!\n\n"
        "В нашем магазине вы найдёте снюс и одноразовые электронные сигареты.",
        parse_mode="HTML",
        reply_markup=main_menu_kb(settings.WEBAPP_URL, is_admin=is_admin),
    )
    inline_kb = shop_inline_kb(settings.WEBAPP_URL)
    if inline_kb:
        await message.answer("👇 Нажмите кнопку ниже, чтобы открыть каталог:", reply_markup=inline_kb)


@router.callback_query(F.data == "age_confirm")
async def on_age_confirm(callback: CallbackQuery, settings: Settings) -> None:
    await confirm_adult(settings.DB_PATH, callback.from_user.id)
    is_admin = callback.from_user.id in settings.admin_id_list
    await callback.answer("Доступ открыт!")
    try:
        await callback.message.delete()
    except Exception:
        pass
    await callback.message.answer(
        "✅ Возраст подтверждён!",
        parse_mode="HTML",
        reply_markup=main_menu_kb(settings.WEBAPP_URL, is_admin=is_admin),
    )
    inline_kb = shop_inline_kb(settings.WEBAPP_URL)
    if inline_kb:
        await callback.message.answer("👇 Нажмите кнопку ниже, чтобы открыть каталог:", reply_markup=inline_kb)


@router.message(F.text == "🛍 Открыть магазин")
async def on_open_shop(message: Message, settings: Settings) -> None:
    user = await get_user(settings.DB_PATH, message.from_user.id)
    if not user or not user["is_adult_confirmed"]:
        await message.answer("Подтвердите, что вам есть 18 лет:", reply_markup=age_gate_kb())
        return

    kb = shop_inline_kb(settings.WEBAPP_URL)
    if kb:
        await message.answer("Нажмите на кнопку, чтобы открыть каталог:", reply_markup=kb)
    else:
        await message.answer(
            f"ℹ️ Локальный режим: откройте Mini App в браузере по адресу:\n{settings.WEBAPP_URL}\n\n"
            "Для запуска внутри Telegram укажите HTTPS-ссылку в <code>WEBAPP_URL</code>.",
            parse_mode="HTML",
        )


@router.message(F.text == "📦 Мои заказы")
async def on_my_orders(message: Message, settings: Settings) -> None:
    orders = await get_user_orders(settings.DB_PATH, message.from_user.id, limit=10)
    if not orders:
        await message.answer("У вас пока нет заказов. Откройте магазин и выберите товары!")
        return

    for o in orders[:5]:
        status_label = ORDER_STATUS_LABELS.get(o["status"], o["status"])
        items_str = "\n".join(
            f"  • {i['product_name']} × {i['quantity']} = {i['price'] * i['quantity']} ₽"
            for i in o["items"]
        )
        kb = None
        if o["status"] == "pending_payment":
            kb = InlineKeyboardMarkup(
                inline_keyboard=[
                    [InlineKeyboardButton(text="📸 Отправить чек об оплате", callback_data=f"send_receipt:{o['id']}")]
                ]
            )
        await message.answer(
            f"<b>Заказ #{o['id']}</b> — {status_label}\n"
            f"{items_str}\n"
            f"💰 Итого: <b>{o['total_amount']} ₽</b>",
            parse_mode="HTML",
            reply_markup=kb,
        )


@router.message(F.text == "💬 Поддержка")
async def on_support(message: Message, settings: Settings) -> None:
    await message.answer(
        f"💬 По всем вопросам, наличию и доставке пишите менеджеру: @{settings.SUPPORT_USERNAME}\n\n"
        "💳 <b>Оплата:</b> перевод на карту или по СБП после оформления заказа в каталоге.",
        parse_mode="HTML",
    )


@router.callback_query(F.data.startswith("send_receipt:"))
async def on_send_receipt_btn(callback: CallbackQuery, settings: Settings, state: FSMContext) -> None:
    order_id = int(callback.data.split(":")[1])
    order = await get_order(settings.DB_PATH, order_id)
    if not order or order["user_id"] != callback.from_user.id:
        await callback.answer("Заказ не найден", show_alert=True)
        return

    await state.set_state(ReceiptStates.waiting_photo)
    await state.update_data(order_id=order_id)
    await callback.answer()
    await callback.message.answer(
        f"📸 Отправьте скриншот или фото чека для <b>заказа #{order_id}</b> (сумма: {order['total_amount']} ₽).\n"
        "Для отмены отправьте /start.",
        parse_mode="HTML",
    )


@router.message(ReceiptStates.waiting_photo, F.photo | F.document)
async def on_receipt_uploaded(message: Message, settings: Settings, state: FSMContext) -> None:
    data = await state.get_data()
    order_id = data.get("order_id")
    await state.clear()

    if not order_id:
        return

    file_id = message.photo[-1].file_id if message.photo else message.document.file_id
    order = await attach_receipt(settings.DB_PATH, order_id, file_id)
    if not order:
        await message.answer("Не удалось найти заказ.")
        return

    await message.answer(
        f"✅ Чек по заказу <b>#{order_id}</b> отправлен администратору на проверку!\n"
        "Мы уведомим вас, как только оплата будет подтверждена.",
        parse_mode="HTML",
    )

    username_str = f"@{message.from_user.username}" if message.from_user.username else f"ID {message.from_user.id}"
    caption = (
        f"🧾 <b>Чек по заказу #{order_id}</b>\n"
        f"👤 Покупатель: {username_str}\n"
        f"💰 Сумма: <b>{order['total_amount']} ₽</b>"
    )
    adm_kb = InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text="✅ Подтвердить оплату", callback_data=f"adm_ord:paid:{order_id}"),
                InlineKeyboardButton(text="❌ Отклонить", callback_data=f"adm_ord:cancelled:{order_id}"),
            ]
        ]
    )
    for admin_id in settings.admin_id_list:
        try:
            if message.photo:
                await message.bot.send_photo(admin_id, file_id, caption=caption, parse_mode="HTML", reply_markup=adm_kb)
            else:
                await message.bot.send_document(admin_id, file_id, caption=caption, parse_mode="HTML", reply_markup=adm_kb)
        except Exception as exc:
            logger.warning("Failed to forward receipt to admin %s: %s", admin_id, exc)


@router.message(ReceiptStates.waiting_photo)
async def on_receipt_invalid(message: Message) -> None:
    await message.answer("Пожалуйста, отправьте фото или файл (скриншот чека). Для отмены нажмите /start.")


@router.message(F.text)
async def on_user_free_text(message: Message, settings: Settings) -> None:
    if not message.text or message.text.startswith("/"):
        return
    user = await get_user(settings.DB_PATH, message.from_user.id)
    if not user or not user["is_adult_confirmed"]:
        await message.answer("🔞 Сначала подтвердите, что вам есть 18 лет:", reply_markup=age_gate_kb())
        return

    reply_text = await ask_shop_assistant(
        settings,
        user_message=message.text,
        user_name=message.from_user.first_name,
    )
    await message.answer(reply_text, parse_mode="HTML", reply_markup=shop_inline_kb(settings.WEBAPP_URL))


@router.business_message(F.text)
async def on_business_dm(message: Message, settings: Settings) -> None:
    """Auto-replies to personal DMs when connected via Telegram Business."""
    if not message.text or (message.from_user and message.from_user.id in settings.admin_id_list):
        return
    reply_text = await ask_shop_assistant(
        settings,
        user_message=message.text,
        user_name=message.from_user.first_name if message.from_user else None,
    )
    await message.answer(reply_text, parse_mode="HTML")
