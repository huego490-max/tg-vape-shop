from __future__ import annotations

import logging
from pathlib import Path
from typing import Any, Dict, List, Optional

from fastapi import Depends, FastAPI, Header, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from app.auth import InitDataError, TelegramUser, verify_telegram_init_data
from app.config import Settings, get_settings
from app.db import (
    InsufficientStockError,
    ORDER_STATUS_LABELS,
    ProductNotFoundError,
    create_order,
    create_product_request,
    get_categories,
    get_products,
    get_user_orders,
)

logger = logging.getLogger(__name__)


class OrderItemRequest(BaseModel):
    product_id: int
    quantity: int = Field(gt=0, le=99)
    flavor: str = Field(default="", max_length=120)


class CreateOrderRequest(BaseModel):
    items: List[OrderItemRequest] = Field(min_length=1)
    delivery_method: str = Field(pattern="^(pickup|courier)$")
    delivery_address: str = Field(default="", max_length=300)
    phone: str = Field(default="", max_length=50)
    comment: str = Field(default="", max_length=300)
    payment_method: str = Field(default="card", pattern="^(card|sbp)$")


class CreateProductRequestBody(BaseModel):
    category: str = Field(default="", max_length=50)
    model_name: str = Field(min_length=1, max_length=120)
    flavor: str = Field(min_length=1, max_length=120)
    comment: str = Field(default="", max_length=300)


def create_app(settings: Optional[Settings] = None, bot: Any = None) -> FastAPI:
    cfg = settings or get_settings()

    app = FastAPI(title="TG Vape & Snus Shop API", version="1.0.0")
    app.state.settings = cfg
    app.state.bot = bot

    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    async def get_current_user(
        x_telegram_init_data: Optional[str] = Header(default=None),
    ) -> TelegramUser:
        if not x_telegram_init_data:
            if cfg.DEV_MODE:
                return TelegramUser(id=999999999, username="dev_user", first_name="Dev")
            raise HTTPException(status_code=401, detail="Требуется авторизация через Telegram")

        try:
            return verify_telegram_init_data(x_telegram_init_data, cfg.BOT_TOKEN)
        except InitDataError as exc:
            raise HTTPException(status_code=401, detail=f"Ошибка авторизации: {exc}") from exc

    @app.get("/api/health")
    async def health() -> Dict[str, str]:
        return {"status": "ok"}

    @app.get("/api/config")
    async def public_config() -> Dict[str, str]:
        return {
            "payment_card": cfg.PAYMENT_CARD,
            "payment_sbp_phone": cfg.PAYMENT_SBP_PHONE,
            "payment_sbp_bank": cfg.PAYMENT_SBP_BANK,
            "support_username": cfg.SUPPORT_USERNAME,
        }

    @app.get("/api/catalog")
    async def catalog(
        category: Optional[str] = Query(default=None),
        brand: Optional[str] = Query(default=None),
        strength: Optional[str] = Query(default=None),
        search: Optional[str] = Query(default=None),
        in_stock: bool = Query(default=False),
    ) -> Dict[str, Any]:
        categories = await get_categories(cfg.DB_PATH)
        products = await get_products(
            cfg.DB_PATH,
            category_slug=category,
            brand=brand,
            strength=strength,
            search=search,
            in_stock_only=in_stock,
        )
        brands = sorted({p["brand"] for p in products if p.get("brand")})
        strengths = sorted({p["strength"] for p in products if p.get("strength")})
        return {
            "categories": categories,
            "products": products,
            "filters": {
                "brands": brands,
                "strengths": strengths,
            },
        }

    @app.get("/api/orders/my")
    async def my_orders(user: TelegramUser = Depends(get_current_user)) -> Dict[str, Any]:
        orders = await get_user_orders(cfg.DB_PATH, user.id)
        for o in orders:
            o["status_label"] = ORDER_STATUS_LABELS.get(o["status"], o["status"])
        return {"orders": orders}

    @app.post("/api/orders")
    async def place_order(
        payload: CreateOrderRequest,
        user: TelegramUser = Depends(get_current_user),
    ) -> Dict[str, Any]:
        if payload.delivery_method == "courier" and not payload.delivery_address.strip():
            raise HTTPException(status_code=400, detail="Укажите адрес доставки для курьера")

        try:
            order = await create_order(
                cfg.DB_PATH,
                user_id=user.id,
                username=user.username,
                first_name=user.first_name,
                items=[{"product_id": i.product_id, "quantity": i.quantity, "flavor": i.flavor} for i in payload.items],
                delivery_method=payload.delivery_method,
                delivery_address=payload.delivery_address.strip(),
                phone=payload.phone.strip(),
                comment=payload.comment.strip(),
                payment_method=payload.payment_method,
            )
        except InsufficientStockError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        except ProductNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

        # Notify customer & admins via Telegram Bot if running
        active_bot = app.state.bot
        if active_bot is not None:
            await _notify_new_order(active_bot, cfg, order)

        return {
            "order": order,
            "payment": {
                "method": payload.payment_method,
                "card": cfg.PAYMENT_CARD,
                "sbp_phone": cfg.PAYMENT_SBP_PHONE,
                "sbp_bank": cfg.PAYMENT_SBP_BANK,
                "amount": order["total_amount"],
                "comment": f"Заказ #{order['id']}",
            },
        }

    @app.post("/api/requests")
    async def submit_product_request(
        payload: CreateProductRequestBody,
        user: TelegramUser = Depends(get_current_user),
    ) -> Dict[str, Any]:
        req = await create_product_request(
            cfg.DB_PATH,
            user_id=user.id,
            username=user.username,
            first_name=user.first_name,
            category=payload.category.strip(),
            model_name=payload.model_name.strip(),
            flavor=payload.flavor.strip(),
            comment=payload.comment.strip(),
        )
        active_bot = app.state.bot
        if active_bot is not None:
            await _notify_product_request(active_bot, cfg, req)
        return {"request": req}

    webapp_dir = Path(__file__).resolve().parent.parent / "webapp"
    if webapp_dir.exists():
        app.mount("/", StaticFiles(directory=str(webapp_dir), html=True), name="webapp")

    return app


async def _notify_new_order(bot: Any, cfg: Settings, order: Dict[str, Any]) -> None:
    from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup

    items_text = "\n".join(
        f"• {item['product_name']} × {item['quantity']} = {item['price'] * item['quantity']} ₽"
        for item in order["items"]
    )
    delivery_label = "Самовывоз" if order["delivery_method"] == "pickup" else f"Курьер ({order['delivery_address']})"
    pay_details = (
        f"💳 Карта: <code>{cfg.PAYMENT_CARD}</code>"
        if order["payment_method"] == "card"
        else f"📲 СБП: <code>{cfg.PAYMENT_SBP_PHONE}</code> ({cfg.PAYMENT_SBP_BANK})"
    )

    user_msg = (
        f"🛍 <b>Заказ #{order['id']} оформлен!</b>\n\n"
        f"{items_text}\n\n"
        f"💰 <b>К оплате: {order['total_amount']} ₽</b>\n"
        f"🚚 Получение: {delivery_label}\n\n"
        f"<b>Реквизиты для перевода:</b>\n"
        f"{pay_details}\n"
        f"💬 Комментарий к переводу: <code>Заказ #{order['id']}</code>\n\n"
        f"После перевода нажмите кнопку ниже и отправьте скриншот чека."
    )
    user_kb = InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="📸 Отправить чек об оплате", callback_data=f"send_receipt:{order['id']}")]
        ]
    )
    try:
        await bot.send_message(order["user_id"], user_msg, parse_mode="HTML", reply_markup=user_kb)
    except Exception as exc:
        logger.warning("Failed to notify user %s: %s", order["user_id"], exc)

    username_str = f"@{order['username']}" if order.get("username") else f"ID {order['user_id']}"
    admin_msg = (
        f"🆕 <b>Новый заказ #{order['id']}</b>\n"
        f"👤 Покупатель: {order.get('first_name') or ''} ({username_str})\n"
        f"📞 Контакт: {order.get('phone') or 'не указан'}\n"
        f"🚚 Доставка: {delivery_label}\n"
        f"💬 Комментарий: {order.get('comment') or '—'}\n\n"
        f"<b>Состав заказа:</b>\n{items_text}\n\n"
        f"💰 <b>Итого: {order['total_amount']} ₽</b> (Оплата: {'Карта' if order['payment_method'] == 'card' else 'СБП'})"
    )
    admin_kb = InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text="✅ Оплата получена", callback_data=f"adm_ord:paid:{order['id']}"),
                InlineKeyboardButton(text="❌ Отменить", callback_data=f"adm_ord:cancelled:{order['id']}"),
            ]
        ]
    )
    for admin_id in cfg.admin_id_list:
        try:
            await bot.send_message(admin_id, admin_msg, parse_mode="HTML", reply_markup=admin_kb)
        except Exception as exc:
            logger.warning("Failed to notify admin %s: %s", admin_id, exc)


async def _notify_product_request(bot: Any, cfg: Settings, req: Dict[str, Any]) -> None:
    username_str = f"@{req['username']}" if req.get("username") else f"ID {req['user_id']}"
    msg = (
        f"✨ <b>Новая заявка на товар #{req['id']}</b>\n"
        f"👤 Покупатель: {req.get('first_name') or ''} ({username_str})\n"
        f"📂 Категория: {req.get('category') or 'Не указана'}\n"
        f"🏷 Модель / бренд: <b>{req['model_name']}</b>\n"
        f"🍓 Вкус / крепость: <b>{req['flavor']}</b>\n"
        f"💬 Комментарий: {req.get('comment') or '—'}"
    )
    for admin_id in cfg.admin_id_list:
        try:
            await bot.send_message(admin_id, msg, parse_mode="HTML")
        except Exception as exc:
            logger.warning("Failed to notify admin %s about request: %s", admin_id, exc)
