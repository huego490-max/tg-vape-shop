from __future__ import annotations

import logging
from typing import Optional

import httpx

from app.config import Settings
from app.db import get_products

logger = logging.getLogger(__name__)

GEMINI_ENDPOINT = "https://generativelanguage.googleapis.com/v1beta/models/gemini-3.5-flash-lite:generateContent"


async def ask_shop_assistant(
    settings: Settings,
    user_message: str,
    user_name: Optional[str] = None,
) -> str:
    """Answers customer questions using live catalog data and Gemini API (with graceful fallback)."""
    products = await get_products(settings.DB_PATH, include_inactive=False)
    catalog_lines = []
    for p in products:
        specs = ", ".join(x for x in [p.get("strength"), f"{p['puffs']} тяг" if p.get("puffs") else ""] if x)
        stock_str = f"в наличии {p['stock']} шт." if p["stock"] > 0 else "нет в наличии"
        catalog_lines.append(
            f"- {p['category_name']} | {p['brand']} {p['name']} ({specs}) | "
            f"Цена: {p['price']} ₽ | Вкусы: {p['flavor']} | {stock_str}"
        )
    catalog_text = "\n".join(catalog_lines)

    if not settings.GEMINI_API_KEY:
        # Fallback if GEMINI_API_KEY is not configured yet
        q = user_message.lower()
        matches = [
            p for p in products
            if q in p["name"].lower() or q in p["brand"].lower() or q in p["flavor"].lower()
        ]
        if matches:
            lines = [f"• <b>{m['name']}</b> — {m['price']} ₽ (вкусы: {m['flavor']})" for m in matches[:5]]
            return "Вот что нашлось по вашему запросу:\n\n" + "\n".join(lines) + "\n\nДля заказа нажмите кнопку каталога ниже 👇"
        return (
            "Нажмите <b>«🛍 Перейти в каталог»</b> ниже, чтобы выбрать бренд и вкус, "
            f"или напишите менеджеру @{settings.SUPPORT_USERNAME}."
        )

    system_prompt = (
        "Ты — вежливый и живой продавец-консультант магазина CLOUD & POUCH (снюс и одноразки, строго 18+).\n"
        "Отвечай кратко, по-русски и по делу (2–5 предложений).\n"
        "Опирайся ТОЛЬКО на актуальный прайс-лист ниже, не придумывай товары и цены.\n"
        f"Оплата: перевод на карту ({settings.PAYMENT_CARD}) или СБП ({settings.PAYMENT_SBP_PHONE}, {settings.PAYMENT_SBP_BANK}).\n"
        "Доставка: самовывоз или курьер.\n"
        "Если клиент хочет купить или посмотреть всё — предложи нажать кнопку «🛍 Перейти в каталог».\n"
        f"Если вопрос сложный или нестандартный — предложи написать менеджеру @{settings.SUPPORT_USERNAME}.\n\n"
        f"АКТУАЛЬНЫЙ КАТАЛОГ:\n{catalog_text}"
    )

    payload = {
        "system_instruction": {"parts": [{"text": system_prompt}]},
        "contents": [
            {
                "role": "user",
                "parts": [{"text": f"Покупатель ({user_name or 'клиент'}): {user_message}"}],
            }
        ],
        "generationConfig": {"temperature": 0.4, "maxOutputTokens": 350},
    }

    try:
        async with httpx.AsyncClient(timeout=15.0) as client:
            resp = await client.post(
                GEMINI_ENDPOINT,
                params={"key": settings.GEMINI_API_KEY},
                json=payload,
            )
            resp.raise_for_status()
            data = resp.json()
            text = (
                data.get("candidates", [{}])[0]
                .get("content", {})
                .get("parts", [{}])[0]
                .get("text", "")
                .strip()
            )
            if text:
                return text
    except Exception as exc:
        logger.warning("Gemini API error: %s", exc)

    return (
        "Могу помочь с выбором снюса или одноразок! "
        f"Откройте каталог по кнопке ниже или напишите менеджеру @{settings.SUPPORT_USERNAME}."
    )
