#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
BuildCore — FastAPI + SQLite.

Локально:
  python3 -m venv .venv
  source .venv/bin/activate
  pip install -r requirements.txt
  python server.py

Прод / Docker:
  uvicorn server:app --host 0.0.0.0 --port $PORT
"""

from __future__ import annotations

import hashlib
import json
import os
import secrets
import sqlite3
from contextlib import asynccontextmanager
from typing import Any

from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DB_DIR = os.environ.get("BUILDCORE_DB_DIR", os.path.join(BASE_DIR, "database"))
DB_PATH = os.path.join(DB_DIR, "buildcore.db")
SCHEMA_PATH = os.path.join(BASE_DIR, "database", "schema.sql")

SESSION_COOKIE = "buildcore_session"
SESSION_MAX_AGE = 60 * 60 * 24 * 14
MAX_ITEM_QTY = 99
DISCOUNT_THRESHOLD = 100000
DISCOUNT_RATE = 0.08

CATALOG: dict[str, dict[str, Any]] = {
    "cpu-i5": {"name": "Intel Core i5-14600K", "price": 28990, "category": "cpu", "socket": "LGA1700"},
    "cpu-r5": {"name": "AMD Ryzen 5 7600X", "price": 24490, "category": "cpu", "socket": "AM5"},
    "gpu-4070": {"name": "GeForce RTX 4070 Super", "price": 64990, "category": "gpu", "socket": None},
    "gpu-7800": {"name": "Radeon RX 7800 XT", "price": 54990, "category": "gpu", "socket": None},
    "ram-32": {"name": "Kingston Fury 32 ГБ", "price": 11490, "category": "ram", "socket": None},
    "ram-16": {"name": "Corsair Vengeance 16 ГБ", "price": 7290, "category": "ram", "socket": None},
    "mb-b650": {"name": "ASUS TUF B650-PLUS", "price": 18490, "category": "mb", "socket": "AM5"},
    "mb-b760": {"name": "MSI MAG B760", "price": 17990, "category": "mb", "socket": "LGA1700"},
    "ssd-990": {"name": "Samsung 990 PRO 1 ТБ", "price": 10990, "category": "ssd", "socket": None},
    "ssd-sn850": {"name": "WD Black SN850X 2 ТБ", "price": 16490, "category": "ssd", "socket": None},
    "psu-750": {"name": "Corsair RM750e", "price": 9990, "category": "psu", "socket": None},
    "psu-850": {"name": "be quiet! 850W", "price": 12490, "category": "psu", "socket": None},
    "case-h5": {"name": "NZXT H5 Flow", "price": 8990, "category": "case", "socket": None},
    "cooler-ak620": {"name": "DeepCool AK620", "price": 5490, "category": "cooler", "socket": None},
    "cpu-i7": {"name": "Intel Core i7-14700K", "price": 42990, "category": "cpu", "socket": "LGA1700"},
    "cpu-r7": {"name": "AMD Ryzen 7 7800X3D", "price": 44990, "category": "cpu", "socket": "AM5"},
    "gpu-4060": {"name": "GeForce RTX 4060", "price": 34990, "category": "gpu", "socket": None},
    "gpu-4080": {"name": "GeForce RTX 4080 Super", "price": 119990, "category": "gpu", "socket": None},
    "ram-64": {"name": "G.Skill Trident Z5 64 ГБ", "price": 22990, "category": "ram", "socket": None},
    "ssd-500": {"name": "Kingston NV2 500 ГБ", "price": 4490, "category": "ssd", "socket": None},
    "mb-x670": {"name": "Gigabyte X670 Aorus Elite", "price": 28990, "category": "mb", "socket": "AM5"},
    "psu-650": {"name": "be quiet! System Power 10 650W", "price": 6990, "category": "psu", "socket": None},
    "case-lancool": {"name": "Lian Li Lancool 216", "price": 10990, "category": "case", "socket": None},
    "cooler-liquid": {"name": "Arctic Liquid Freezer II 240", "price": 9990, "category": "cooler", "socket": None},
}

SINGLE_QTY_CATEGORIES = {"cpu", "mb"}
REQUIRED_CATEGORIES = {
    "cpu": "процессор",
    "mb": "материнская плата",
    "ram": "оперативная память",
    "ssd": "накопитель",
    "psu": "блок питания",
    "case": "корпус",
}
STATIC_DIRS = {"css", "js", "images"}
STATIC_EXTS = {".html", ".css", ".js", ".svg", ".png", ".jpg", ".jpeg", ".gif", ".webp", ".ico"}


def hash_password(password: str) -> str:
    return hashlib.sha256(password.encode("utf-8")).hexdigest()


def get_connection() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def init_db() -> None:
    os.makedirs(DB_DIR, exist_ok=True)
    with open(SCHEMA_PATH, "r", encoding="utf-8") as schema_file:
        schema = schema_file.read()
    conn = get_connection()
    try:
        conn.executescript(schema)
        cols = [r[1] for r in conn.execute("PRAGMA table_info(users)").fetchall()]
        if "is_admin" not in cols:
            conn.execute(
                "ALTER TABLE users ADD COLUMN is_admin INTEGER NOT NULL DEFAULT 0"
            )

        demo = conn.execute(
            "SELECT id FROM users WHERE email = ?",
            ("demo@buildcore.local",),
        ).fetchone()
        if not demo:
            conn.execute(
                "INSERT INTO users (name, email, password, is_admin) VALUES (?, ?, ?, 0)",
                ("Demo", "demo@buildcore.local", hash_password("demo1234")),
            )

        admin_email = "admin@buildcore.local"
        admin_pass = hash_password("123456")
        admin = conn.execute(
            "SELECT id FROM users WHERE email = ?",
            (admin_email,),
        ).fetchone()
        if admin:
            conn.execute(
                "UPDATE users SET name = ?, password = ?, is_admin = 1 WHERE id = ?",
                ("Администратор", admin_pass, admin["id"]),
            )
        else:
            conn.execute(
                "INSERT INTO users (name, email, password, is_admin) VALUES (?, ?, ?, 1)",
                ("Администратор", admin_email, admin_pass),
            )
        conn.commit()
    finally:
        conn.close()


def user_to_dict(row: sqlite3.Row) -> dict[str, Any]:
    return {
        "id": row["id"],
        "name": row["name"],
        "email": row["email"],
        "is_admin": int(row["is_admin"]) if "is_admin" in row.keys() else 0,
        "created_at": row["created_at"],
    }


def order_to_dict(row: sqlite3.Row) -> dict[str, Any]:
    data = dict(row)
    try:
        data["items"] = json.loads(data.pop("items_json"))
    except (TypeError, json.JSONDecodeError):
        data["items"] = []
        data.pop("items_json", None)
    return data


def session_token_from_request(request: Request) -> str | None:
    auth = request.headers.get("Authorization") or ""
    if auth.lower().startswith("bearer "):
        token = auth[7:].strip()
        if token:
            return token
    cookie = request.cookies.get(SESSION_COOKIE)
    if cookie:
        return cookie.strip()
    return None


def create_session(conn: sqlite3.Connection, user_id: int) -> str:
    token = secrets.token_urlsafe(32)
    conn.execute(
        "INSERT INTO sessions (token, user_id) VALUES (?, ?)",
        (token, user_id),
    )
    return token


def set_session_cookie(response: Response, token: str) -> None:
    response.set_cookie(
        key=SESSION_COOKIE,
        value=token,
        max_age=SESSION_MAX_AGE,
        httponly=True,
        samesite="lax",
        path="/",
    )


def clear_session_cookie(response: Response) -> None:
    response.delete_cookie(key=SESSION_COOKIE, path="/")


def get_user_by_session(request: Request) -> sqlite3.Row | None:
    token = session_token_from_request(request)
    if not token:
        return None
    conn = get_connection()
    try:
        return conn.execute(
            """
            SELECT u.*
            FROM sessions s
            JOIN users u ON u.id = s.user_id
            WHERE s.token = ?
            """,
            (token,),
        ).fetchone()
    finally:
        conn.close()


def require_user(request: Request) -> sqlite3.Row:
    user = get_user_by_session(request)
    if not user:
        raise HTTPException(status_code=401, detail="Нужна авторизация")
    return user


def require_admin(request: Request) -> sqlite3.Row:
    user = require_user(request)
    if not int(user["is_admin"] or 0):
        raise HTTPException(status_code=403, detail="Доступ только для администратора")
    return user


def price_order_items(raw_items: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], int]:
    if not raw_items:
        raise HTTPException(status_code=400, detail="Сборка пуста")

    priced: list[dict[str, Any]] = []
    subtotal = 0
    seen_categories: set[str] = set()
    cpu_socket: str | None = None
    mb_socket: str | None = None

    for item in raw_items:
        product_id = str(item.get("id") or "").strip()
        product = CATALOG.get(product_id)
        if not product:
            raise HTTPException(status_code=400, detail="Неизвестный товар в сборке")
        try:
            qty = int(item.get("qty") or 0)
        except (TypeError, ValueError) as exc:
            raise HTTPException(status_code=400, detail="Некорректное количество") from exc
        if qty < 1 or qty > MAX_ITEM_QTY:
            raise HTTPException(status_code=400, detail="Некорректное количество")

        category = str(product["category"])
        if category in seen_categories:
            raise HTTPException(
                status_code=400,
                detail="В сборке может быть только одна деталь каждой категории",
            )
        seen_categories.add(category)
        if category in SINGLE_QTY_CATEGORIES and qty != 1:
            raise HTTPException(
                status_code=400,
                detail="В сборке может быть только одна деталь каждой категории",
            )

        if category == "cpu":
            cpu_socket = product.get("socket")
        elif category == "mb":
            mb_socket = product.get("socket")

        line = product["price"] * qty
        subtotal += line
        priced.append(
            {
                "id": product_id,
                "name": product["name"],
                "qty": qty,
                "price": product["price"],
            }
        )

    if cpu_socket and mb_socket and cpu_socket != mb_socket:
        raise HTTPException(
            status_code=400,
            detail="Процессор и плата с разными сокетами",
        )

    missing = [name for category, name in REQUIRED_CATEGORIES.items() if category not in seen_categories]
    if missing:
        raise HTTPException(
            status_code=400,
            detail="Добавьте обязательные детали: " + ", ".join(missing),
        )

    discount = round(subtotal * DISCOUNT_RATE) if subtotal >= DISCOUNT_THRESHOLD else 0
    return priced, subtotal - discount


class RegisterIn(BaseModel):
    name: str = Field(min_length=2)
    email: str
    password: str = Field(min_length=4)


class LoginIn(BaseModel):
    email: str
    password: str


class OrderIn(BaseModel):
    phone: str = Field(min_length=10)
    comment: str = ""
    items: list[dict[str, Any]]


class FeedbackIn(BaseModel):
    name: str = Field(min_length=2)
    email: str
    topic: str = ""
    message: str = Field(min_length=10)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    init_db()
    yield


app = FastAPI(title="BuildCore API", version="1.0.0", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/api/health")
def health() -> dict[str, str]:
    return {"ok": "true", "service": "BuildCore"}


@app.post("/api/register")
def register(payload: RegisterIn, response: Response) -> dict[str, Any]:
    name = payload.name.strip()
    email = payload.email.strip().lower()
    if "@" not in email or "." not in email:
        raise HTTPException(status_code=400, detail="Введите корректный email")

    conn = get_connection()
    try:
        try:
            cur = conn.execute(
                "INSERT INTO users (name, email, password, is_admin) VALUES (?, ?, ?, 0)",
                (name, email, hash_password(payload.password)),
            )
        except sqlite3.IntegrityError as exc:
            raise HTTPException(
                status_code=409, detail="Такой email уже зарегистрирован"
            ) from exc

        token = create_session(conn, cur.lastrowid)
        conn.commit()
        row = conn.execute(
            "SELECT * FROM users WHERE id = ?", (cur.lastrowid,)
        ).fetchone()
        set_session_cookie(response, token)
        return {"ok": True, "user": user_to_dict(row), "token": token}
    finally:
        conn.close()


@app.post("/api/login")
def login(payload: LoginIn, response: Response) -> dict[str, Any]:
    login_value = payload.email.strip().lower()
    password = payload.password
    if not login_value or not password:
        raise HTTPException(status_code=400, detail="Заполните логин и пароль")

    conn = get_connection()
    try:
        row = conn.execute(
            """
            SELECT * FROM users
            WHERE lower(email) = ? AND password = ?
            """,
            (login_value, hash_password(password)),
        ).fetchone()
        if not row:
            raise HTTPException(status_code=401, detail="Неверный логин или пароль")
        token = create_session(conn, row["id"])
        conn.commit()
        set_session_cookie(response, token)
        return {"ok": True, "user": user_to_dict(row), "token": token}
    finally:
        conn.close()


@app.post("/api/logout")
def logout(request: Request, response: Response) -> dict[str, Any]:
    token = session_token_from_request(request)
    if token:
        conn = get_connection()
        try:
            conn.execute("DELETE FROM sessions WHERE token = ?", (token,))
            conn.commit()
        finally:
            conn.close()
    clear_session_cookie(response)
    return {"ok": True}


@app.get("/api/users")
def list_users(request: Request) -> dict[str, Any]:
    require_admin(request)
    conn = get_connection()
    try:
        rows = conn.execute(
            "SELECT id, name, email, is_admin, created_at FROM users ORDER BY id"
        ).fetchall()
        return {"ok": True, "users": [dict(row) for row in rows]}
    finally:
        conn.close()


@app.post("/api/orders")
def create_order(payload: OrderIn, request: Request) -> dict[str, Any]:
    user = require_user(request)
    items, total = price_order_items(payload.items)

    conn = get_connection()
    try:
        cur = conn.execute(
            """
            INSERT INTO orders (user_id, phone, comment, items_json, total)
            VALUES (?, ?, ?, ?, ?)
            """,
            (
                user["id"],
                payload.phone.strip(),
                payload.comment.strip(),
                json.dumps(items, ensure_ascii=False),
                total,
            ),
        )
        conn.commit()
        row = conn.execute(
            "SELECT * FROM orders WHERE id = ?", (cur.lastrowid,)
        ).fetchone()
        return {"ok": True, "order": order_to_dict(row)}
    finally:
        conn.close()


@app.get("/api/orders")
def list_orders(request: Request, mine: bool = False) -> dict[str, Any]:
    user = require_user(request)
    conn = get_connection()
    try:
        if int(user["is_admin"] or 0) and not mine:
            rows = conn.execute(
                """
                SELECT o.*, u.email AS user_email, u.name AS user_name
                FROM orders o
                JOIN users u ON u.id = o.user_id
                ORDER BY o.id DESC
                """
            ).fetchall()
            orders = []
            for row in rows:
                item = order_to_dict(row)
                item["user_email"] = row["user_email"]
                item["user_name"] = row["user_name"]
                orders.append(item)
            return {"ok": True, "orders": orders}

        rows = conn.execute(
            "SELECT * FROM orders WHERE user_id = ? ORDER BY id DESC",
            (user["id"],),
        ).fetchall()
        return {"ok": True, "orders": [order_to_dict(row) for row in rows]}
    finally:
        conn.close()


@app.post("/api/feedback")
def create_feedback(payload: FeedbackIn) -> dict[str, Any]:
    name = payload.name.strip()
    email = payload.email.strip().lower()
    topic = payload.topic.strip()
    message = payload.message.strip()
    if "@" not in email or "." not in email:
        raise HTTPException(status_code=400, detail="Введите корректный email")
    if len(message) < 10:
        raise HTTPException(status_code=400, detail="Сообщение слишком короткое")

    conn = get_connection()
    try:
        cur = conn.execute(
            """
            INSERT INTO feedback (name, email, topic, message)
            VALUES (?, ?, ?, ?)
            """,
            (name, email, topic, message),
        )
        conn.commit()
        row = conn.execute(
            "SELECT * FROM feedback WHERE id = ?", (cur.lastrowid,)
        ).fetchone()
        return {"ok": True, "feedback": dict(row)}
    finally:
        conn.close()


@app.get("/api/feedback")
def list_feedback(request: Request) -> dict[str, Any]:
    require_admin(request)
    conn = get_connection()
    try:
        rows = conn.execute(
            "SELECT * FROM feedback ORDER BY id DESC"
        ).fetchall()
        return {"ok": True, "feedback": [dict(row) for row in rows]}
    finally:
        conn.close()


@app.get("/")
def root() -> FileResponse:
    return FileResponse(os.path.join(BASE_DIR, "index.html"))


@app.get("/{file_path:path}")
def static_file(file_path: str) -> FileResponse:
    rel = file_path.replace("\\", "/").lstrip("/")
    if not rel or rel.startswith("api/") or ".." in rel.split("/"):
        raise HTTPException(status_code=404, detail="Not found")

    full = os.path.normpath(os.path.join(BASE_DIR, rel))
    if not full.startswith(BASE_DIR + os.sep) or not os.path.isfile(full):
        raise HTTPException(status_code=404, detail="File not found")

    ext = os.path.splitext(full)[1].lower()
    if ext not in STATIC_EXTS:
        raise HTTPException(status_code=404, detail="File not found")

    if "/" not in rel:
        if ext != ".html":
            raise HTTPException(status_code=404, detail="File not found")
    elif rel.split("/", 1)[0] not in STATIC_DIRS:
        raise HTTPException(status_code=404, detail="File not found")

    return FileResponse(full)


if __name__ == "__main__":
    import uvicorn

    port = int(os.environ.get("PORT", "8000"))
    reload = os.environ.get("BUILDCORE_RELOAD", "1") == "1"
    uvicorn.run("server:app", host="0.0.0.0", port=port, reload=reload)
