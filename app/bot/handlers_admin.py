from __future__ import annotations

import asyncio
import logging
from pathlib import Path
from typing import List

from aiogram import F, Router
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message

from app.bot.keyboards import (
    admin_menu_kb,
    admin_order_actions_kb,
    admin_product_actions_kb,
)
from app.config import Settings
from app.db import (
    ORDER_STATUS_LABELS,
    create_product,
    get_all_user_ids,
    get_categories,
    get_order,
    get_orders_by_status,
    get_product,
    get_product_requests,
    get_products,
    get_stats,
    toggle_product_active,
    update_order_status,
    update_product_image,
    update_product_price,
    update_product_stock,
)

logger = logging.getLogger(__name__)
router = Router(name="admin")

PRODUCTS_PER_PAGE = 8


class AdminEditStates(StatesGroup):
    waiting_stock = State()
    waiting_price = State()
    waiting_photo = State()
    waiting_broadcast = State()


class AddProductStates(StatesGroup):
    category = State()
    brand = State()
    name = State()
    flavor = State()
    specs = State()
    price = State()
    stock = State()


def _is_admin(user_id: int, settings: Settings) -> bool:
    return user_id in settings.admin_id_list


@router.message(Command("admin"))
@router.message(F.text == "⚙️ Админ-панель")
async def cmd_admin(message: Message, settings: Settings, state: FSMContext) -> None:
    if not _is_admin(message.from_user.id, settings):
        return
    await state.clear()
    await message.answer("⚙️ <b>Панель администратора</b>", parse_mode="HTML", reply_markup=admin_menu_kb())


@router.callback_query(F.data == "adm:menu")
async def cb_admin_menu(callback: CallbackQuery, settings: Settings, state: FSMContext) -> None:
    if not _is_admin(callback.from_user.id, settings):
        await callback.answer("Нет доступа", show_alert=True)
        return
    await state.clear()
    await callback.message.edit_text("⚙️ <b>Панель администратора</b>", parse_mode="HTML", reply_markup=admin_menu_kb())
    await callback.answer()


# --- Orders ---

@router.callback_query(F.data.startswith("adm:orders:"))
async def cb_admin_orders(callback: CallbackQuery, settings: Settings) -> None:
    if not _is_admin(callback.from_user.id, settings):
        await callback.answer("Нет доступа", show_alert=True)
        return

    mode = callback.data.split(":")[2]
    statuses = ["pending_payment", "checking_payment"] if mode == "pending" else None
    orders = await get_orders_by_status(settings.DB_PATH, statuses=statuses, limit=15)

    if not orders:
        await callback.message.edit_text(
            "📭 Заказов в этой категории нет.",
            reply_markup=InlineKeyboardMarkup(
                inline_keyboard=[[InlineKeyboardButton(text="⬅️ Меню", callback_data="adm:menu")]]
            ),
        )
        await callback.answer()
        return

    buttons: List[List[InlineKeyboardButton]] = []
    for o in orders:
        st_emoji = ORDER_STATUS_LABELS.get(o["status"], o["status"]).split(" ")[0]
        uname = f"@{o['username']}" if o.get("username") else str(o["user_id"])
        buttons.append([
            InlineKeyboardButton(
                text=f"{st_emoji} #{o['id']} | {o['total_amount']}₽ | {uname}",
                callback_data=f"adm_ord_view:{o['id']}",
            )
        ])
    buttons.append([InlineKeyboardButton(text="⬅️ Меню", callback_data="adm:menu")])

    title = "⏳ <b>Ожидающие заказы</b>" if mode == "pending" else "📋 <b>Последние заказы</b>"
    await callback.message.edit_text(title, parse_mode="HTML", reply_markup=InlineKeyboardMarkup(inline_keyboard=buttons))
    await callback.answer()


@router.callback_query(F.data.startswith("adm_ord_view:"))
async def cb_admin_order_view(callback: CallbackQuery, settings: Settings) -> None:
    if not _is_admin(callback.from_user.id, settings):
        await callback.answer("Нет доступа", show_alert=True)
        return

    order_id = int(callback.data.split(":")[1])
    o = await get_order(settings.DB_PATH, order_id)
    if not o:
        await callback.answer("Заказ не найден", show_alert=True)
        return

    items_str = "\n".join(
        f"• {i['product_name']} × {i['quantity']} = {i['price'] * i['quantity']} ₽"
        for i in o["items"]
    )
    uname = f"@{o['username']}" if o.get("username") else f"ID {o['user_id']}"
    delivery = "Самовывоз" if o["delivery_method"] == "pickup" else f"Курьер ({o['delivery_address']})"
    status_label = ORDER_STATUS_LABELS.get(o["status"], o["status"])

    text = (
        f"📦 <b>Заказ #{o['id']}</b> — {status_label}\n"
        f"👤 {o.get('first_name') or ''} ({uname})\n"
        f"📞 {o.get('phone') or '—'}\n"
        f"🚚 {delivery}\n"
        f"💬 {o.get('comment') or '—'}\n\n"
        f"{items_str}\n\n"
        f"💰 <b>Итого: {o['total_amount']} ₽</b>"
    )
    await callback.message.edit_text(text, parse_mode="HTML", reply_markup=admin_order_actions_kb(order_id))
    await callback.answer()


@router.callback_query(F.data.startswith("adm_ord:"))
async def cb_admin_order_status(callback: CallbackQuery, settings: Settings) -> None:
    if not _is_admin(callback.from_user.id, settings):
        await callback.answer("Нет доступа", show_alert=True)
        return

    _, new_status, order_id_str = callback.data.split(":")
    order_id = int(order_id_str)
    order = await update_order_status(settings.DB_PATH, order_id, new_status)
    if not order:
        await callback.answer("Заказ не найден", show_alert=True)
        return

    status_label = ORDER_STATUS_LABELS.get(new_status, new_status)
    await callback.answer(f"Статус: {status_label}")

    # Notify buyer
    try:
        await callback.bot.send_message(
            order["user_id"],
            f"🔔 <b>Статус заказа #{order_id} обновлён:</b>\n{status_label}",
            parse_mode="HTML",
        )
    except Exception as exc:
        logger.warning("Could not notify user %s: %s", order["user_id"], exc)

    # Update admin message (handle both text and photo/document receipt messages)
    try:
        if callback.message.text:
            await callback.message.edit_text(
                f"{callback.message.text}\n\n<b>Обновлено:</b> {status_label}",
                parse_mode="HTML",
                reply_markup=admin_order_actions_kb(order_id),
            )
        elif callback.message.caption is not None:
            await callback.message.edit_caption(
                caption=f"{callback.message.caption}\n\n<b>Обновлено:</b> {status_label}",
                parse_mode="HTML",
                reply_markup=admin_order_actions_kb(order_id),
            )
    except Exception:
        pass


# --- Products ---

@router.callback_query(F.data.startswith("adm:products:"))
async def cb_admin_products(callback: CallbackQuery, settings: Settings) -> None:
    if not _is_admin(callback.from_user.id, settings):
        await callback.answer("Нет доступа", show_alert=True)
        return

    page = int(callback.data.split(":")[2])
    products = await get_products(settings.DB_PATH, include_inactive=True)
    total_pages = max(1, (len(products) + PRODUCTS_PER_PAGE - 1) // PRODUCTS_PER_PAGE)
    page = max(0, min(page, total_pages - 1))
    chunk = products[page * PRODUCTS_PER_PAGE : (page + 1) * PRODUCTS_PER_PAGE]

    buttons: List[List[InlineKeyboardButton]] = []
    for p in chunk:
        vis = "" if p["is_active"] else "🙈 "
        buttons.append([
            InlineKeyboardButton(
                text=f"{vis}{p['name']} ({p['flavor']}) — {p['price']}₽ | Ост: {p['stock']}",
                callback_data=f"adm_prod_view:{p['id']}:{page}",
            )
        ])

    nav_row: List[InlineKeyboardButton] = []
    if page > 0:
        nav_row.append(InlineKeyboardButton(text="◀️", callback_data=f"adm:products:{page - 1}"))
    if page < total_pages - 1:
        nav_row.append(InlineKeyboardButton(text="▶️", callback_data=f"adm:products:{page + 1}"))
    if nav_row:
        buttons.append(nav_row)

    buttons.append([InlineKeyboardButton(text="⬅️ Меню", callback_data="adm:menu")])
    await callback.message.edit_text(
        f"🏷 <b>Товары (стр. {page + 1}/{total_pages})</b>\nНажмите на товар для редактирования:",
        parse_mode="HTML",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=buttons),
    )
    await callback.answer()


@router.callback_query(F.data.startswith("adm_prod_view:"))
async def cb_admin_product_view(callback: CallbackQuery, settings: Settings) -> None:
    if not _is_admin(callback.from_user.id, settings):
        await callback.answer("Нет доступа", show_alert=True)
        return

    parts = callback.data.split(":")
    product_id = int(parts[1])
    page = int(parts[2]) if len(parts) > 2 else 0
    p = await get_product(settings.DB_PATH, product_id)
    if not p:
        await callback.answer("Товар не найден", show_alert=True)
        return

    specs = " / ".join(x for x in [p["strength"], f"{p['puffs']} тяг" if p["puffs"] else ""] if x)
    text = (
        f"🏷 <b>{p['brand']} — {p['name']}</b>\n"
        f"🍓 Вкус: {p['flavor']}\n"
        f"⚡ Характеристики: {specs or '—'}\n"
        f"💰 Цена: <b>{p['price']} ₽</b>\n"
        f"📦 Остаток: <b>{p['stock']} шт.</b>\n"
        f"👁 Статус: {'Активен' if p['is_active'] else 'Скрыт'}"
    )
    await callback.message.edit_text(
        text,
        parse_mode="HTML",
        reply_markup=admin_product_actions_kb(product_id, p["is_active"], page),
    )
    await callback.answer()


@router.callback_query(F.data.startswith("adm_stock:"))
async def cb_admin_stock_delta(callback: CallbackQuery, settings: Settings) -> None:
    if not _is_admin(callback.from_user.id, settings):
        await callback.answer("Нет доступа", show_alert=True)
        return

    _, delta_str, pid_str, page_str = callback.data.split(":")
    new_stock = await update_product_stock(settings.DB_PATH, int(pid_str), int(delta_str), absolute=False)
    await callback.answer(f"Новый остаток: {new_stock} шт.")
    # Refresh view
    callback.data = f"adm_prod_view:{pid_str}:{page_str}"
    await cb_admin_product_view(callback, settings)


@router.callback_query(F.data.startswith("adm_toggle:"))
async def cb_admin_toggle(callback: CallbackQuery, settings: Settings) -> None:
    if not _is_admin(callback.from_user.id, settings):
        await callback.answer("Нет доступа", show_alert=True)
        return

    _, pid_str, page_str = callback.data.split(":")
    active = await toggle_product_active(settings.DB_PATH, int(pid_str))
    await callback.answer("Товар показан" if active else "Товар скрыт")
    callback.data = f"adm_prod_view:{pid_str}:{page_str}"
    await cb_admin_product_view(callback, settings)


@router.callback_query(F.data.startswith("adm_stock_set:"))
async def cb_admin_stock_set(callback: CallbackQuery, settings: Settings, state: FSMContext) -> None:
    if not _is_admin(callback.from_user.id, settings):
        return
    _, pid_str, page_str = callback.data.split(":")
    await state.set_state(AdminEditStates.waiting_stock)
    await state.update_data(product_id=int(pid_str), page=int(page_str))
    await callback.answer()
    await callback.message.answer("Введите новый остаток (целое число, например <code>20</code>):", parse_mode="HTML")


@router.message(AdminEditStates.waiting_stock)
async def on_admin_stock_input(message: Message, settings: Settings, state: FSMContext) -> None:
    if not _is_admin(message.from_user.id, settings):
        return
    if not message.text or not message.text.strip().isdigit():
        await message.answer("Введите целое неотрицательное число.")
        return
    data = await state.get_data()
    await state.clear()
    new_stock = await update_product_stock(settings.DB_PATH, data["product_id"], int(message.text.strip()), absolute=True)
    await message.answer(f"✅ Остаток обновлён: <b>{new_stock} шт.</b>", parse_mode="HTML", reply_markup=admin_menu_kb())


@router.callback_query(F.data.startswith("adm_price_set:"))
async def cb_admin_price_set(callback: CallbackQuery, settings: Settings, state: FSMContext) -> None:
    if not _is_admin(callback.from_user.id, settings):
        return
    _, pid_str, page_str = callback.data.split(":")
    await state.set_state(AdminEditStates.waiting_price)
    await state.update_data(product_id=int(pid_str), page=int(page_str))
    await callback.answer()
    await callback.message.answer("Введите новую цену в рублях (например <code>1200</code>):", parse_mode="HTML")


@router.message(AdminEditStates.waiting_price)
async def on_admin_price_input(message: Message, settings: Settings, state: FSMContext) -> None:
    if not _is_admin(message.from_user.id, settings):
        return
    if not message.text or not message.text.strip().isdigit():
        await message.answer("Введите число (цену в рублях).")
        return
    data = await state.get_data()
    await state.clear()
    price = int(message.text.strip())
    await update_product_price(settings.DB_PATH, data["product_id"], price)
    await message.answer(f"✅ Цена обновлена: <b>{price} ₽</b>", parse_mode="HTML", reply_markup=admin_menu_kb())


@router.callback_query(F.data.startswith("adm_photo_set:"))
async def cb_admin_photo_set(callback: CallbackQuery, settings: Settings, state: FSMContext) -> None:
    if not _is_admin(callback.from_user.id, settings):
        return
    _, pid_str, page_str = callback.data.split(":")
    await state.set_state(AdminEditStates.waiting_photo)
    await state.update_data(product_id=int(pid_str), page=int(page_str))
    await callback.answer()
    await callback.message.answer(
        "🖼 Отправьте <b>фотографию товара</b> в этот чат (или вставьте прямую ссылку <code>https://...</code>).",
        parse_mode="HTML",
    )


@router.message(AdminEditStates.waiting_photo, F.photo)
async def on_admin_photo_upload(message: Message, settings: Settings, state: FSMContext) -> None:
    if not _is_admin(message.from_user.id, settings):
        return
    data = await state.get_data()
    pid = data["product_id"]
    await state.clear()

    images_dir = Path(__file__).resolve().parent.parent.parent / "webapp" / "images"
    images_dir.mkdir(parents=True, exist_ok=True)
    dest_path = images_dir / f"product_{pid}.jpg"

    photo = message.photo[-1]
    await message.bot.download(photo, destination=dest_path)

    image_url = f"/images/product_{pid}.jpg"
    await update_product_image(settings.DB_PATH, pid, image_url)
    await message.answer(
        f"✅ Фото для товара <b>#{pid}</b> сохранено и обновлено в каталоге!",
        parse_mode="HTML",
        reply_markup=admin_menu_kb(),
    )


@router.message(AdminEditStates.waiting_photo, F.text)
async def on_admin_photo_url(message: Message, settings: Settings, state: FSMContext) -> None:
    if not _is_admin(message.from_user.id, settings):
        return
    url = message.text.strip()
    if not (url.startswith("http://") or url.startswith("https://") or url.startswith("/images/")):
        await message.answer("Отправьте фото как картинку или ссылку, начинающуюся с https://")
        return
    data = await state.get_data()
    pid = data["product_id"]
    await state.clear()
    await update_product_image(settings.DB_PATH, pid, url)
    await message.answer(
        f"✅ Ссылка на фото для товара <b>#{pid}</b> обновлена!",
        parse_mode="HTML",
        reply_markup=admin_menu_kb(),
    )


# --- Add Product FSM ---

@router.callback_query(F.data == "adm:add_product")
async def cb_add_product_start(callback: CallbackQuery, settings: Settings, state: FSMContext) -> None:
    if not _is_admin(callback.from_user.id, settings):
        return
    categories = await get_categories(settings.DB_PATH)
    kb = InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text=c["name"], callback_data=f"addcat:{c['id']}")]
            for c in categories
        ]
    )
    await state.set_state(AddProductStates.category)
    await callback.answer()
    await callback.message.answer("1/7. Выберите категорию товара:", reply_markup=kb)


@router.callback_query(AddProductStates.category, F.data.startswith("addcat:"))
async def on_add_cat(callback: CallbackQuery, state: FSMContext) -> None:
    cat_id = int(callback.data.split(":")[1])
    await state.update_data(category_id=cat_id)
    await state.set_state(AddProductStates.brand)
    await callback.answer()
    await callback.message.answer("2/7. Введите бренд (например: <code>ELF BAR</code> или <code>ICEBERG</code>):", parse_mode="HTML")


@router.message(AddProductStates.brand)
async def on_add_brand(message: Message, state: FSMContext) -> None:
    await state.update_data(brand=message.text.strip())
    await state.set_state(AddProductStates.name)
    await message.answer("3/7. Введите название модели (например: <code>Elf Bar BC10000</code>):", parse_mode="HTML")


@router.message(AddProductStates.name)
async def on_add_name(message: Message, state: FSMContext) -> None:
    await state.update_data(name=message.text.strip())
    await state.set_state(AddProductStates.flavor)
    await message.answer("4/7. Введите вкус (например: <code>Черника-лёд</code>):", parse_mode="HTML")


@router.message(AddProductStates.flavor)
async def on_add_flavor(message: Message, state: FSMContext) -> None:
    await state.update_data(flavor=message.text.strip())
    await state.set_state(AddProductStates.specs)
    await message.answer(
        "5/7. Введите крепость и/или затяжки через запятую (например: <code>20 мг, 10000</code> или <code>50 мг</code>):",
        parse_mode="HTML",
    )


@router.message(AddProductStates.specs)
async def on_add_specs(message: Message, state: FSMContext) -> None:
    parts = [p.strip() for p in message.text.split(",")]
    strength = parts[0] if len(parts) >= 1 else ""
    puffs = parts[1] if len(parts) >= 2 else ""
    await state.update_data(strength=strength, puffs=puffs)
    await state.set_state(AddProductStates.price)
    await message.answer("6/7. Введите цену в рублях (число):")


@router.message(AddProductStates.price)
async def on_add_price(message: Message, state: FSMContext) -> None:
    if not message.text.strip().isdigit():
        await message.answer("Введите целое число.")
        return
    await state.update_data(price=int(message.text.strip()))
    await state.set_state(AddProductStates.stock)
    await message.answer("7/7. Введите начальный остаток (количество штук):")


@router.message(AddProductStates.stock)
async def on_add_stock(message: Message, settings: Settings, state: FSMContext) -> None:
    if not message.text.strip().isdigit():
        await message.answer("Введите целое число.")
        return
    data = await state.get_data()
    await state.clear()
    pid = await create_product(
        settings.DB_PATH,
        category_id=data["category_id"],
        brand=data["brand"],
        name=data["name"],
        flavor=data["flavor"],
        strength=data["strength"],
        puffs=data["puffs"],
        price=data["price"],
        stock=int(message.text.strip()),
    )
    await message.answer(
        f"✅ Товар <b>#{pid} {data['name']} ({data['flavor']})</b> добавлен в каталог!",
        parse_mode="HTML",
        reply_markup=admin_menu_kb(),
    )


# --- Stats & Broadcast ---

@router.callback_query(F.data == "adm:stats")
async def cb_admin_stats(callback: CallbackQuery, settings: Settings) -> None:
    if not _is_admin(callback.from_user.id, settings):
        return
    st = await get_stats(settings.DB_PATH)
    low_str = "\n".join(f"  • {i['name']} ({i['flavor']}): {i['stock']} шт." for i in st["low_stock"][:8])
    text = (
        "📊 <b>Статистика магазина</b>\n\n"
        f"👥 Пользователей: <b>{st['users_count']}</b>\n"
        f"📦 Всего заказов: <b>{st['orders_total']}</b>\n"
        f"⏳ Ожидают оплаты/проверки: <b>{st['pending_orders']}</b>\n"
        f"💰 Выручка (оплаченные): <b>{st['revenue']} ₽</b>\n\n"
        f"⚠️ <b>Заканчиваются (≤5 шт.):</b>\n{low_str or '  Всё в достатке'}"
    )
    await callback.message.edit_text(
        text,
        parse_mode="HTML",
        reply_markup=InlineKeyboardMarkup(
            inline_keyboard=[[InlineKeyboardButton(text="⬅️ Меню", callback_data="adm:menu")]]
        ),
    )
    await callback.answer()


@router.callback_query(F.data == "adm:requests")
async def cb_admin_requests(callback: CallbackQuery, settings: Settings) -> None:
    if not _is_admin(callback.from_user.id, settings):
        return
    reqs = await get_product_requests(settings.DB_PATH, limit=10)
    if not reqs:
        text = "📝 <b>Заявки на товары</b>\n\nПока заявок нет."
    else:
        lines = []
        for r in reqs:
            uname = f"@{r['username']}" if r.get("username") else f"ID {r['user_id']}"
            cat = f"[{r['category']}] " if r.get("category") else ""
            comm = f"\n   💬 {r['comment']}" if r.get("comment") else ""
            lines.append(
                f"• <b>#{r['id']}</b> {cat}<b>{r['model_name']}</b> — {r['flavor']}\n"
                f"   👤 {uname}{comm}"
            )
        text = "📝 <b>Последние заявки на товары:</b>\n\n" + "\n\n".join(lines)

    await callback.message.edit_text(
        text,
        parse_mode="HTML",
        reply_markup=InlineKeyboardMarkup(
            inline_keyboard=[[InlineKeyboardButton(text="⬅️ Меню", callback_data="adm:menu")]]
        ),
    )
    await callback.answer()


@router.callback_query(F.data == "adm:broadcast")
async def cb_admin_broadcast(callback: CallbackQuery, settings: Settings, state: FSMContext) -> None:
    if not _is_admin(callback.from_user.id, settings):
        return
    await state.set_state(AdminEditStates.waiting_broadcast)
    await callback.answer()
    await callback.message.answer(
        "📢 Отправьте текст рассылки (поддерживается HTML). Для отмены введите /admin."
    )


@router.message(AdminEditStates.waiting_broadcast)
async def on_admin_broadcast_send(message: Message, settings: Settings, state: FSMContext) -> None:
    if not _is_admin(message.from_user.id, settings):
        return
    await state.clear()
    user_ids = await get_all_user_ids(settings.DB_PATH)
    sent, failed = 0, 0
    for uid in user_ids:
        try:
            await message.bot.send_message(uid, message.text, parse_mode="HTML")
            sent += 1
        except Exception:
            failed += 1
        await asyncio.sleep(0.05)

    await message.answer(
        f"✅ Рассылка завершена!\nДоставлено: <b>{sent}</b>, ошибок: <b>{failed}</b>.",
        parse_mode="HTML",
        reply_markup=admin_menu_kb(),
    )
