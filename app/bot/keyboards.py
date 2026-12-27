from __future__ import annotations

from typing import List, Optional

from aiogram.types import (
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    KeyboardButton,
    ReplyKeyboardMarkup,
    WebAppInfo,
)


def age_gate_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="🔞 Мне исполнилось 18 лет", callback_data="age_confirm")]
        ]
    )


def main_menu_kb(webapp_url: str, is_admin: bool = False) -> ReplyKeyboardMarkup:
    rows: List[List[KeyboardButton]] = [
        [KeyboardButton(text="🛍 Открыть магазин")],
        [KeyboardButton(text="📦 Мои заказы"), KeyboardButton(text="💬 Поддержка")],
    ]
    if is_admin:
        rows.append([KeyboardButton(text="⚙️ Админ-панель")])

    return ReplyKeyboardMarkup(keyboard=rows, resize_keyboard=True)


def shop_inline_kb(webapp_url: str) -> Optional[InlineKeyboardMarkup]:
    if not webapp_url.startswith("https://"):
        return None
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="🛍 Перейти в каталог", web_app=WebAppInfo(url=webapp_url))]
        ]
    )


def admin_menu_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text="⏳ Ожидают оплаты/проверки", callback_data="adm:orders:pending"),
                InlineKeyboardButton(text="📋 Все заказы", callback_data="adm:orders:all"),
            ],
            [
                InlineKeyboardButton(text="🏷 Товары и остатки", callback_data="adm:products:0"),
                InlineKeyboardButton(text="➕ Добавить товар", callback_data="adm:add_product"),
            ],
            [
                InlineKeyboardButton(text="📊 Статистика", callback_data="adm:stats"),
                InlineKeyboardButton(text="📝 Заявки", callback_data="adm:requests"),
                InlineKeyboardButton(text="📢 Рассылка", callback_data="adm:broadcast"),
            ],
        ]
    )


def admin_order_actions_kb(order_id: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text="✅ Оплачен", callback_data=f"adm_ord:paid:{order_id}"),
                InlineKeyboardButton(text="🚚 В доставке", callback_data=f"adm_ord:delivering:{order_id}"),
            ],
            [
                InlineKeyboardButton(text="🎉 Выполнен", callback_data=f"adm_ord:completed:{order_id}"),
                InlineKeyboardButton(text="❌ Отменить", callback_data=f"adm_ord:cancelled:{order_id}"),
            ],
            [InlineKeyboardButton(text="⬅️ К заказам", callback_data="adm:orders:pending")],
        ]
    )


def admin_product_actions_kb(product_id: int, is_active: int, page: int = 0) -> InlineKeyboardMarkup:
    toggle_text = "🙈 Скрыть товар" if is_active else "👁 Показать товар"
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text="➖ 1 шт", callback_data=f"adm_stock:-1:{product_id}:{page}"),
                InlineKeyboardButton(text="➕ 5 шт", callback_data=f"adm_stock:+5:{product_id}:{page}"),
                InlineKeyboardButton(text="✏️ Остаток", callback_data=f"adm_stock_set:{product_id}:{page}"),
            ],
            [
                InlineKeyboardButton(text="💰 Цена", callback_data=f"adm_price_set:{product_id}:{page}"),
                InlineKeyboardButton(text="🖼 Фото", callback_data=f"adm_photo_set:{product_id}:{page}"),
                InlineKeyboardButton(text=toggle_text, callback_data=f"adm_toggle:{product_id}:{page}"),
            ],
            [InlineKeyboardButton(text="⬅️ Назад к списку", callback_data=f"adm:products:{page}")],
        ]
    )
