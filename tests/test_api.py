from __future__ import annotations

import hashlib
import hmac
import json
import time
from pathlib import Path
from urllib.parse import urlencode

import pytest
from fastapi.testclient import TestClient

from app.api import create_app
from app.auth import InitDataError, verify_telegram_init_data
from app.config import Settings
from app.db import init_db, update_order_status


def build_init_data(bot_token: str, user_id: int = 12345, username: str = "buyer") -> str:
    user_json = json.dumps({"id": user_id, "username": username, "first_name": "Test"})
    params = {
        "auth_date": str(int(time.time())),
        "query_id": "AAHdF6IQAAAAAN0XohDhrOrc",
        "user": user_json,
    }
    data_check = "\n".join(f"{k}={v}" for k, v in sorted(params.items()))
    secret_key = hmac.new(b"WebAppData", bot_token.encode(), hashlib.sha256).digest()
    sig = hmac.new(secret_key, data_check.encode(), hashlib.sha256).hexdigest()
    params["hash"] = sig
    return urlencode(params)


@pytest.fixture()
def client(tmp_path: Path) -> TestClient:
    db_file = str(tmp_path / "test_shop.db")
    import asyncio
    asyncio.run(init_db(db_file))

    settings = Settings(
        BOT_TOKEN="123456:TEST_BOT_TOKEN",
        ADMIN_IDS="111",
        DB_PATH=db_file,
        DEV_MODE=False,
    )
    app = create_app(settings=settings, bot=None)
    return TestClient(app)


def test_verify_init_data_valid_and_invalid() -> None:
    token = "123456:TEST_BOT_TOKEN"
    raw = build_init_data(token, user_id=777, username="vaper")
    user = verify_telegram_init_data(raw, token)
    assert user.id == 777
    assert user.username == "vaper"

    with pytest.raises(InitDataError):
        verify_telegram_init_data(raw + "tamper", token)


def test_catalog_and_filters(client: TestClient) -> None:
    res = client.get("/api/catalog")
    assert res.status_code == 200
    data = res.json()
    assert len(data["categories"]) == 2
    assert len(data["products"]) == 11

    snus_res = client.get("/api/catalog?category=snus")
    assert snus_res.status_code == 200
    assert all(p["category_slug"] == "snus" for p in snus_res.json()["products"])


def test_order_lifecycle_and_stock_restore(client: TestClient) -> None:
    init_data = build_init_data("123456:TEST_BOT_TOKEN", user_id=555)
    headers = {"X-Telegram-Init-Data": init_data}

    # Unauthenticated order must fail
    unauth = client.post("/api/orders", json={
        "items": [{"product_id": 1, "quantity": 1}],
        "delivery_method": "pickup",
    })
    assert unauth.status_code == 401

    # Check initial stock of product 1
    prods = client.get("/api/catalog").json()["products"]
    p1 = next(p for p in prods if p["id"] == 1)
    initial_stock = p1["stock"]

    # Place valid order with chosen flavor
    order_res = client.post(
        "/api/orders",
        headers=headers,
        json={
            "items": [{"product_id": 1, "quantity": 2, "flavor": "Арбуз"}],
            "delivery_method": "courier",
            "delivery_address": "ул. Ленина 10",
            "phone": "+79991112233",
            "payment_method": "sbp",
        },
    )
    assert order_res.status_code == 200
    order_data = order_res.json()["order"]
    assert order_data["total_amount"] == p1["price"] * 2
    assert order_data["status"] == "pending_payment"
    assert "Арбуз" in order_data["items"][0]["product_name"]

    # Verify stock decremented
    prods_after = client.get("/api/catalog").json()["products"]
    p1_after = next(p for p in prods_after if p["id"] == 1)
    assert p1_after["stock"] == initial_stock - 2

    # Insufficient stock must fail with 409
    too_much = client.post(
        "/api/orders",
        headers=headers,
        json={
            "items": [{"product_id": 1, "quantity": 99}],
            "delivery_method": "pickup",
        },
    )
    assert too_much.status_code == 409

    # Cancel order and verify stock restored
    import asyncio
    db_path = client.app.state.settings.DB_PATH
    asyncio.run(update_order_status(db_path, order_data["id"], "cancelled"))
    prods_restored = client.get("/api/catalog").json()["products"]
    p1_restored = next(p for p in prods_restored if p["id"] == 1)
    assert p1_restored["stock"] == initial_stock

    # Check my orders
    my_orders = client.get("/api/orders/my", headers=headers)
    assert my_orders.status_code == 200
    assert len(my_orders.json()["orders"]) == 1


def test_custom_product_request(client: TestClient) -> None:
    unauth = client.post("/api/requests", json={
        "category": "Одноразки",
        "model_name": "Waka 10000",
        "flavor": "Киви-клубника",
    })
    assert unauth.status_code == 401

    init_data = build_init_data("123456:TEST_BOT_TOKEN", user_id=888, username="requester")
    res = client.post(
        "/api/requests",
        headers={"X-Telegram-Init-Data": init_data},
        json={
            "category": "Снюс",
            "model_name": "Iceberg",
            "flavor": "Арбуз-мята 50 мг",
            "comment": "Нужно 3 шайбы",
        },
    )
    assert res.status_code == 200
    req = res.json()["request"]
    assert req["model_name"] == "Iceberg"
    assert req["flavor"] == "Арбуз-мята 50 мг"
    assert req["username"] == "requester"


def test_ai_assistant_fallback(tmp_path: Path) -> None:
    import asyncio
    from app.bot.ai_assistant import ask_shop_assistant

    db_file = str(tmp_path / "ai_test.db")
    asyncio.run(init_db(db_file))
    settings = Settings(BOT_TOKEN="123:TEST", DB_PATH=db_file, GEMINI_API_KEY="")
    reply = asyncio.run(ask_shop_assistant(settings, "pafos", "Тест"))
    assert "Pafos 20000" in reply
