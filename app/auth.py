from __future__ import annotations

import hashlib
import hmac
import json
import time
from dataclasses import dataclass
from typing import Optional
from urllib.parse import parse_qsl


@dataclass
class TelegramUser:
    id: int
    username: Optional[str] = None
    first_name: Optional[str] = None


class InitDataError(Exception):
    pass


def verify_telegram_init_data(
    init_data: str,
    bot_token: str,
    max_age_seconds: int = 86400,
) -> TelegramUser:
    """Validates Telegram Mini App initData using HMAC-SHA256."""
    if not init_data:
        raise InitDataError("Missing initData")

    parsed = dict(parse_qsl(init_data, keep_blank_values=True))
    received_hash = parsed.pop("hash", None)
    if not received_hash:
        raise InitDataError("Missing hash in initData")

    auth_date_str = parsed.get("auth_date")
    if auth_date_str and auth_date_str.isdigit():
        auth_date = int(auth_date_str)
        if max_age_seconds > 0 and (time.time() - auth_date) > max_age_seconds:
            raise InitDataError("initData expired")

    data_check_string = "\n".join(f"{k}={v}" for k, v in sorted(parsed.items()))
    secret_key = hmac.new(b"WebAppData", bot_token.encode("utf-8"), hashlib.sha256).digest()
    calculated_hash = hmac.new(
        secret_key,
        data_check_string.encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()

    if not hmac.compare_digest(calculated_hash, received_hash):
        raise InitDataError("Invalid initData signature")

    user_raw = parsed.get("user")
    if not user_raw:
        raise InitDataError("Missing user in initData")

    try:
        user_data = json.loads(user_raw)
        return TelegramUser(
            id=int(user_data["id"]),
            username=user_data.get("username"),
            first_name=user_data.get("first_name"),
        )
    except (ValueError, KeyError, TypeError) as exc:
        raise InitDataError("Malformed user JSON") from exc
