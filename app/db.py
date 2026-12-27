from __future__ import annotations

import aiosqlite
from contextlib import asynccontextmanager
from typing import Any, AsyncIterator, Dict, List, Optional


SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS users (
    tg_id INTEGER PRIMARY KEY,
    username TEXT,
    first_name TEXT,
    is_adult_confirmed INTEGER DEFAULT 0,
    created_at TEXT DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS categories (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    slug TEXT UNIQUE NOT NULL,
    name TEXT NOT NULL,
    sort_order INTEGER DEFAULT 0
);

CREATE TABLE IF NOT EXISTS products (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    category_id INTEGER NOT NULL REFERENCES categories(id),
    brand TEXT NOT NULL,
    name TEXT NOT NULL,
    flavor TEXT NOT NULL,
    strength TEXT DEFAULT '',
    puffs TEXT DEFAULT '',
    price INTEGER NOT NULL,
    stock INTEGER NOT NULL DEFAULT 0,
    description TEXT DEFAULT '',
    image_url TEXT DEFAULT '',
    is_active INTEGER NOT NULL DEFAULT 1,
    created_at TEXT DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS orders (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL REFERENCES users(tg_id),
    total_amount INTEGER NOT NULL,
    status TEXT NOT NULL DEFAULT 'pending_payment',
    delivery_method TEXT NOT NULL,
    delivery_address TEXT DEFAULT '',
    phone TEXT DEFAULT '',
    comment TEXT DEFAULT '',
    payment_method TEXT NOT NULL DEFAULT 'card',
    receipt_file_id TEXT DEFAULT '',
    created_at TEXT DEFAULT CURRENT_TIMESTAMP,
    updated_at TEXT DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS order_items (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    order_id INTEGER NOT NULL REFERENCES orders(id) ON DELETE CASCADE,
    product_id INTEGER NOT NULL REFERENCES products(id),
    product_name TEXT NOT NULL,
    quantity INTEGER NOT NULL,
    price INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS product_requests (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL REFERENCES users(tg_id),
    category TEXT DEFAULT '',
    model_name TEXT NOT NULL,
    flavor TEXT NOT NULL,
    comment TEXT DEFAULT '',
    status TEXT NOT NULL DEFAULT 'new',
    created_at TEXT DEFAULT CURRENT_TIMESTAMP
);
"""

SEED_CATEGORIES = [
    ("snus", "Снюс", 1),
    ("disposables", "Одноразки", 2),
]

SEED_PRODUCTS = [
    # (category_slug, brand, name, flavor, strength, puffs, price, stock, description, image_url)
    ("snus", "ICEBERG", "Iceberg", "Мята, Ледяная вишня, Арбуз, Энергетик, Кола", "50 мг", "", 400, 25, "Сверхкрепкие бестабачные паучи. Выберите вкус прямо в карточке.", "/images/iceberg-emerald.png"),
    ("snus", "FEDRS", "Fedrs", "Ледяная мята, Малина, Яблоко, Банан, Энергетик", "65 мг", "", 400, 20, "Тонкие белые паучи с насыщенным холодком. Выберите вкус.", "/images/fedrs-mint.png"),
    ("snus", "GLITCH POUCHES", "Glitch Pouches", "Cool Ice, Вишня-кола, Малина, Ледяная мята", "50 мг", "", 400, 20, "Яркие бестабачные паучи Glitch. Выберите вкус.", "/images/glitch-pouches.jpg"),
    ("snus", "ARQA", "Arqa", "Банановая жвачка, Вишнёвый коктейль, Cold Dry, Мята", "70 мг", "", 400, 20, "Линейка Arqa с насыщенными вкусами. Выберите вкус.", "/images/arqa.jpg"),
    ("snus", "KASTA", "Kasta", "Энергетик, Бабл-гам, Холодная мята, Ягодный микс", "105 мг", "", 400, 20, "Экстра-крепкая линейка Kasta. Выберите вкус.", "/images/kasta.jpg"),
    ("snus", "SIBERIA", "Siberia -80°C", "Морозная мята, White Dry, Slim", "43 мг", "", 500, 14, "Легендарная шведская линейка с максимальной свежестью.", "/images/siberia-white.png"),
    ("snus", "ODENS", "Odens Cold Dry", "Холодная мята, Extreme, Slim", "22 мг", "", 500, 18, "Классический шведский снюс с ярким мятным охлаждением.", "/images/odens-cold.png"),
    ("disposables", "ELF BAR", "Elf Bar BC10000", "Черника-малина, Арбуз-лёд, Клубника-банан, Виноград, Персик-манго", "20 мг (2%)", "10000", 1290, 15, "Перезаряжаемая одноразовая система с экраном уровня заряда и жидкости.", "/images/elfbar-bc10000.jpg"),
    ("disposables", "LOST MARY", "Lost Mary OS5000", "Киви-маракуйя-гуава, Черника-лёд, Клубника-арбуз, Ананас-манго", "20 мг (2%)", "5000", 990, 22, "Сочный тропический микс с мягкой тягой и Type-C зарядкой.", "/images/lostmary-os5000.png"),
    ("disposables", "WAKA", "Waka soPro PA10000", "Арбузный лёд, Черника-малина, Клубника-киви, Вишня-лайм, Мята", "20 мг (2%)", "10000", 1500, 12, "Двойной mesh-испаритель, режим Boost и яркая передача вкуса.", "/images/waka-sopro.jpg"),
    ("disposables", "PAFOS", "Pafos 20000", "Черника-мята, Кислое яблоко, Арбуз-лёд, Вишня-кола, Манго-персик", "20 мг (2%)", "20000", 1600, 15, "Одноразовое устройство на 20000 затяжек с экраном и режимами 12W/24W.", "/images/pafos-20000.jpg"),
]


class InsufficientStockError(Exception):
    def __init__(self, product_name: str, available: int) -> None:
        self.product_name = product_name
        self.available = available
        super().__init__(f"Недостаточно товара '{product_name}' (в наличии: {available})")


class ProductNotFoundError(Exception):
    pass


@asynccontextmanager
async def get_db(db_path: str) -> AsyncIterator[aiosqlite.Connection]:
    conn = await aiosqlite.connect(db_path)
    conn.row_factory = aiosqlite.Row
    await conn.execute("PRAGMA foreign_keys = ON;")
    try:
        yield conn
    finally:
        await conn.close()


async def init_db(db_path: str) -> None:
    async with get_db(db_path) as db:
        await db.executescript(SCHEMA_SQL)
        cursor = await db.execute("SELECT COUNT(*) AS cnt FROM categories")
        row = await cursor.fetchone()
        if row["cnt"] == 0:
            await db.executemany(
                "INSERT INTO categories (slug, name, sort_order) VALUES (?, ?, ?)",
                SEED_CATEGORIES,
            )
            cat_rows = await (await db.execute("SELECT id, slug FROM categories")).fetchall()
            cat_map = {r["slug"]: r["id"] for r in cat_rows}
            for item in SEED_PRODUCTS:
                slug, brand, name, flavor, strength, puffs, price, stock, desc, img = item
                await db.execute(
                    """
                    INSERT INTO products
                    (category_id, brand, name, flavor, strength, puffs, price, stock, description, image_url)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (cat_map[slug], brand, name, flavor, strength, puffs, price, stock, desc, img),
                )
        else:
            for item in SEED_PRODUCTS:
                _, brand, name, _, _, _, _, _, _, img = item
                if img:
                    await db.execute(
                        "UPDATE products SET image_url = ? WHERE brand = ? AND name = ? AND (image_url IS NULL OR image_url = '')",
                        (img, brand, name),
                    )
        await db.commit()


# --- Users ---

async def upsert_user(
    db_path: str,
    tg_id: int,
    username: Optional[str] = None,
    first_name: Optional[str] = None,
) -> Dict[str, Any]:
    async with get_db(db_path) as db:
        await db.execute(
            """
            INSERT INTO users (tg_id, username, first_name)
            VALUES (?, ?, ?)
            ON CONFLICT(tg_id) DO UPDATE SET
                username = COALESCE(excluded.username, users.username),
                first_name = COALESCE(excluded.first_name, users.first_name)
            """,
            (tg_id, username, first_name),
        )
        await db.commit()
        row = await (await db.execute("SELECT * FROM users WHERE tg_id = ?", (tg_id,))).fetchone()
        return dict(row)


async def get_user(db_path: str, tg_id: int) -> Optional[Dict[str, Any]]:
    async with get_db(db_path) as db:
        row = await (await db.execute("SELECT * FROM users WHERE tg_id = ?", (tg_id,))).fetchone()
        return dict(row) if row else None


async def confirm_adult(db_path: str, tg_id: int) -> None:
    async with get_db(db_path) as db:
        await db.execute("UPDATE users SET is_adult_confirmed = 1 WHERE tg_id = ?", (tg_id,))
        await db.commit()


async def get_all_user_ids(db_path: str) -> List[int]:
    async with get_db(db_path) as db:
        rows = await (await db.execute("SELECT tg_id FROM users")).fetchall()
        return [r["tg_id"] for r in rows]


# --- Catalog ---

async def get_categories(db_path: str) -> List[Dict[str, Any]]:
    async with get_db(db_path) as db:
        rows = await (
            await db.execute("SELECT * FROM categories ORDER BY sort_order ASC, id ASC")
        ).fetchall()
        return [dict(r) for r in rows]


async def get_products(
    db_path: str,
    category_slug: Optional[str] = None,
    brand: Optional[str] = None,
    strength: Optional[str] = None,
    search: Optional[str] = None,
    in_stock_only: bool = False,
    include_inactive: bool = False,
) -> List[Dict[str, Any]]:
    query = """
        SELECT p.*, c.slug AS category_slug, c.name AS category_name
        FROM products p
        JOIN categories c ON p.category_id = c.id
        WHERE 1=1
    """
    params: List[Any] = []

    if not include_inactive:
        query += " AND p.is_active = 1"
    if in_stock_only:
        query += " AND p.stock > 0"
    if category_slug and category_slug != "all":
        query += " AND c.slug = ?"
        params.append(category_slug)
    if brand:
        query += " AND LOWER(p.brand) = LOWER(?)"
        params.append(brand)
    if strength:
        query += " AND LOWER(p.strength) LIKE LOWER(?)"
        params.append(f"%{strength}%")
    if search:
        query += " AND (LOWER(p.name) LIKE LOWER(?) OR LOWER(p.flavor) LIKE LOWER(?) OR LOWER(p.brand) LIKE LOWER(?))"
        like_q = f"%{search}%"
        params.extend([like_q, like_q, like_q])

    query += " ORDER BY c.sort_order ASC, p.stock > 0 DESC, p.id DESC"

    async with get_db(db_path) as db:
        rows = await (await db.execute(query, params)).fetchall()
        return [dict(r) for r in rows]


async def get_product(db_path: str, product_id: int) -> Optional[Dict[str, Any]]:
    async with get_db(db_path) as db:
        row = await (
            await db.execute(
                """
                SELECT p.*, c.slug AS category_slug, c.name AS category_name
                FROM products p
                JOIN categories c ON p.category_id = c.id
                WHERE p.id = ?
                """,
                (product_id,),
            )
        ).fetchone()
        return dict(row) if row else None


async def create_product(
    db_path: str,
    category_id: int,
    brand: str,
    name: str,
    flavor: str,
    strength: str,
    puffs: str,
    price: int,
    stock: int,
    description: str = "",
    image_url: str = "",
) -> int:
    async with get_db(db_path) as db:
        cursor = await db.execute(
            """
            INSERT INTO products
            (category_id, brand, name, flavor, strength, puffs, price, stock, description, image_url)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (category_id, brand, name, flavor, strength, puffs, price, stock, description, image_url),
        )
        await db.commit()
        return cursor.lastrowid


async def update_product_stock(db_path: str, product_id: int, value: int, absolute: bool = False) -> Optional[int]:
    async with get_db(db_path) as db:
        if absolute:
            new_stock = max(0, value)
            await db.execute("UPDATE products SET stock = ? WHERE id = ?", (new_stock, product_id))
        else:
            await db.execute(
                "UPDATE products SET stock = MAX(0, stock + ?) WHERE id = ?",
                (value, product_id),
            )
        await db.commit()
        row = await (await db.execute("SELECT stock FROM products WHERE id = ?", (product_id,))).fetchone()
        return row["stock"] if row else None


async def update_product_price(db_path: str, product_id: int, price: int) -> None:
    async with get_db(db_path) as db:
        await db.execute("UPDATE products SET price = ? WHERE id = ?", (max(1, price), product_id))
        await db.commit()


async def update_product_image(db_path: str, product_id: int, image_url: str) -> None:
    async with get_db(db_path) as db:
        await db.execute("UPDATE products SET image_url = ? WHERE id = ?", (image_url, product_id))
        await db.commit()


async def toggle_product_active(db_path: str, product_id: int) -> Optional[int]:
    async with get_db(db_path) as db:
        await db.execute(
            "UPDATE products SET is_active = CASE WHEN is_active = 1 THEN 0 ELSE 1 END WHERE id = ?",
            (product_id,),
        )
        await db.commit()
        row = await (await db.execute("SELECT is_active FROM products WHERE id = ?", (product_id,))).fetchone()
        return row["is_active"] if row else None


# --- Orders ---

ORDER_STATUS_LABELS = {
    "pending_payment": "⏳ Ожидает оплаты",
    "checking_payment": "🔍 Проверка чека",
    "paid": "✅ Оплачен",
    "delivering": "🚚 В доставке / Готов к выдаче",
    "completed": "🎉 Выполнен",
    "cancelled": "❌ Отменён",
}


async def create_order(
    db_path: str,
    user_id: int,
    username: Optional[str],
    first_name: Optional[str],
    items: List[Dict[str, int]],
    delivery_method: str,
    delivery_address: str,
    phone: str,
    comment: str,
    payment_method: str,
) -> Dict[str, Any]:
    """Atomically validates stock, decrements inventory, and creates an order."""
    if not items:
        raise ValueError("Корзина пуста")

    async with get_db(db_path) as db:
        await db.execute("BEGIN IMMEDIATE")
        try:
            await db.execute(
                """
                INSERT INTO users (tg_id, username, first_name)
                VALUES (?, ?, ?)
                ON CONFLICT(tg_id) DO UPDATE SET
                    username = COALESCE(excluded.username, users.username),
                    first_name = COALESCE(excluded.first_name, users.first_name)
                """,
                (user_id, username, first_name),
            )

            total_amount = 0
            resolved_items: List[Dict[str, Any]] = []

            for req_item in items:
                pid = int(req_item["product_id"])
                qty = int(req_item["quantity"])
                if qty <= 0:
                    raise ValueError("Количество должно быть больше 0")

                row = await (
                    await db.execute(
                        "SELECT id, name, flavor, price, stock, is_active FROM products WHERE id = ?",
                        (pid,),
                    )
                ).fetchone()
                if not row or not row["is_active"]:
                    raise ProductNotFoundError(f"Товар #{pid} не найден или снят с продажи")

                if row["stock"] < qty:
                    raise InsufficientStockError(f"{row['name']} ({row['flavor']})", row["stock"])

                cursor = await db.execute(
                    "UPDATE products SET stock = stock - ? WHERE id = ? AND stock >= ?",
                    (qty, pid, qty),
                )
                if cursor.rowcount == 0:
                    raise InsufficientStockError(f"{row['name']} ({row['flavor']})", row["stock"])

                line_price = row["price"]
                chosen_flavor = (req_item.get("flavor") or "").strip()
                if not chosen_flavor:
                    chosen_flavor = row["flavor"].split(",")[0].strip()
                total_amount += line_price * qty
                resolved_items.append({
                    "product_id": pid,
                    "product_name": f"{row['name']} — {chosen_flavor}",
                    "quantity": qty,
                    "price": line_price,
                })

            order_cursor = await db.execute(
                """
                INSERT INTO orders
                (user_id, total_amount, status, delivery_method, delivery_address, phone, comment, payment_method)
                VALUES (?, ?, 'pending_payment', ?, ?, ?, ?, ?)
                """,
                (user_id, total_amount, delivery_method, delivery_address, phone, comment, payment_method),
            )
            order_id = order_cursor.lastrowid

            for item in resolved_items:
                await db.execute(
                    """
                    INSERT INTO order_items (order_id, product_id, product_name, quantity, price)
                    VALUES (?, ?, ?, ?, ?)
                    """,
                    (order_id, item["product_id"], item["product_name"], item["quantity"], item["price"]),
                )

            await db.commit()
        except Exception:
            await db.rollback()
            raise

    return await get_order(db_path, order_id)  # type: ignore[return-value]


async def get_order(db_path: str, order_id: int) -> Optional[Dict[str, Any]]:
    async with get_db(db_path) as db:
        row = await (
            await db.execute(
                """
                SELECT o.*, u.username, u.first_name
                FROM orders o
                LEFT JOIN users u ON o.user_id = u.tg_id
                WHERE o.id = ?
                """,
                (order_id,),
            )
        ).fetchone()
        if not row:
            return None
        order = dict(row)
        items = await (
            await db.execute("SELECT * FROM order_items WHERE order_id = ?", (order_id,))
        ).fetchall()
        order["items"] = [dict(i) for i in items]
        return order


async def get_user_orders(db_path: str, user_id: int, limit: int = 20) -> List[Dict[str, Any]]:
    async with get_db(db_path) as db:
        rows = await (
            await db.execute(
                "SELECT * FROM orders WHERE user_id = ? ORDER BY id DESC LIMIT ?",
                (user_id, limit),
            )
        ).fetchall()
        orders: List[Dict[str, Any]] = []
        for r in rows:
            o = dict(r)
            items = await (
                await db.execute("SELECT * FROM order_items WHERE order_id = ?", (o["id"],))
            ).fetchall()
            o["items"] = [dict(i) for i in items]
            orders.append(o)
        return orders


async def get_orders_by_status(
    db_path: str,
    statuses: Optional[List[str]] = None,
    limit: int = 20,
) -> List[Dict[str, Any]]:
    async with get_db(db_path) as db:
        if statuses:
            placeholders = ",".join("?" for _ in statuses)
            rows = await (
                await db.execute(
                    f"""
                    SELECT o.*, u.username, u.first_name
                    FROM orders o
                    LEFT JOIN users u ON o.user_id = u.tg_id
                    WHERE o.status IN ({placeholders})
                    ORDER BY o.id DESC LIMIT ?
                    """,
                    (*statuses, limit),
                )
            ).fetchall()
        else:
            rows = await (
                await db.execute(
                    """
                    SELECT o.*, u.username, u.first_name
                    FROM orders o
                    LEFT JOIN users u ON o.user_id = u.tg_id
                    ORDER BY o.id DESC LIMIT ?
                    """,
                    (limit,),
                )
            ).fetchall()
        return [dict(r) for r in rows]


async def update_order_status(db_path: str, order_id: int, new_status: str) -> Optional[Dict[str, Any]]:
    async with get_db(db_path) as db:
        await db.execute("BEGIN IMMEDIATE")
        try:
            row = await (await db.execute("SELECT status FROM orders WHERE id = ?", (order_id,))).fetchone()
            if not row:
                await db.rollback()
                return None
            old_status = row["status"]
            if old_status == new_status:
                await db.rollback()
                return await get_order(db_path, order_id)

            # Restore stock when cancelling an active order
            if new_status == "cancelled" and old_status != "cancelled":
                items = await (
                    await db.execute("SELECT product_id, quantity FROM order_items WHERE order_id = ?", (order_id,))
                ).fetchall()
                for item in items:
                    await db.execute(
                        "UPDATE products SET stock = stock + ? WHERE id = ?",
                        (item["quantity"], item["product_id"]),
                    )

            await db.execute(
                "UPDATE orders SET status = ?, updated_at = CURRENT_TIMESTAMP WHERE id = ?",
                (new_status, order_id),
            )
            await db.commit()
        except Exception:
            await db.rollback()
            raise

    return await get_order(db_path, order_id)


async def attach_receipt(db_path: str, order_id: int, file_id: str) -> Optional[Dict[str, Any]]:
    async with get_db(db_path) as db:
        await db.execute(
            """
            UPDATE orders
            SET receipt_file_id = ?,
                status = CASE WHEN status = 'pending_payment' THEN 'checking_payment' ELSE status END,
                updated_at = CURRENT_TIMESTAMP
            WHERE id = ?
            """,
            (file_id, order_id),
        )
        await db.commit()
    return await get_order(db_path, order_id)


async def get_stats(db_path: str) -> Dict[str, Any]:
    async with get_db(db_path) as db:
        users_cnt = (await (await db.execute("SELECT COUNT(*) AS c FROM users")).fetchone())["c"]
        orders_total = (await (await db.execute("SELECT COUNT(*) AS c FROM orders")).fetchone())["c"]
        pending_cnt = (
            await (
                await db.execute(
                    "SELECT COUNT(*) AS c FROM orders WHERE status IN ('pending_payment', 'checking_payment')"
                )
            ).fetchone()
        )["c"]
        revenue = (
            await (
                await db.execute(
                    "SELECT COALESCE(SUM(total_amount), 0) AS s FROM orders WHERE status IN ('paid', 'delivering', 'completed')"
                )
            ).fetchone()
        )["s"]
        low_stock = await (
            await db.execute("SELECT name, flavor, stock FROM products WHERE is_active = 1 AND stock <= 5 ORDER BY stock ASC")
        ).fetchall()
        return {
            "users_count": users_cnt,
            "orders_total": orders_total,
            "pending_orders": pending_cnt,
            "revenue": revenue,
            "low_stock": [dict(r) for r in low_stock],
        }


# --- Product Requests (Custom Orders) ---

async def create_product_request(
    db_path: str,
    user_id: int,
    username: Optional[str],
    first_name: Optional[str],
    category: str,
    model_name: str,
    flavor: str,
    comment: str = "",
) -> Dict[str, Any]:
    await upsert_user(db_path, user_id, username=username, first_name=first_name)
    async with get_db(db_path) as db:
        cursor = await db.execute(
            """
            INSERT INTO product_requests (user_id, category, model_name, flavor, comment)
            VALUES (?, ?, ?, ?, ?)
            """,
            (user_id, category, model_name, flavor, comment),
        )
        await db.commit()
        row = await (
            await db.execute(
                """
                SELECT r.*, u.username, u.first_name
                FROM product_requests r
                LEFT JOIN users u ON r.user_id = u.tg_id
                WHERE r.id = ?
                """,
                (cursor.lastrowid,),
            )
        ).fetchone()
        return dict(row)


async def get_product_requests(db_path: str, limit: int = 20) -> List[Dict[str, Any]]:
    async with get_db(db_path) as db:
        rows = await (
            await db.execute(
                """
                SELECT r.*, u.username, u.first_name
                FROM product_requests r
                LEFT JOIN users u ON r.user_id = u.tg_id
                ORDER BY r.id DESC LIMIT ?
                """,
                (limit,),
            )
        ).fetchall()
        return [dict(r) for r in rows]
