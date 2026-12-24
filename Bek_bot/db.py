import os

import asyncpg


_pool = None


def _get_pool():
    if _pool is None:
        raise RuntimeError("Ma'lumotlar bazasi ulanmagan; avval await init_db() chaqiring")
    return _pool


async def init_db():
    global _pool

    if _pool is not None:
        return

    database_url = os.getenv("DATABASE_URL")
    if not database_url:
        raise RuntimeError("DATABASE_URL environment o'zgaruvchisi sozlanmagan")

    pool = await asyncpg.create_pool(dsn=database_url)
    try:
        await pool.execute(
            """
            CREATE TABLE IF NOT EXISTS users (
                user_id BIGINT PRIMARY KEY,
                balance BIGINT DEFAULT 0,
                used_free BOOLEAN DEFAULT FALSE,
                lang VARCHAR(5) DEFAULT 'uz'
            )
            """
        )
    except Exception:
        await pool.close()
        raise

    _pool = pool


async def close_db():
    global _pool

    if _pool is not None:
        await _pool.close()
        _pool = None


async def has_used_free(user_id):
    async with _get_pool().acquire() as connection:
        value = await connection.fetchval(
            "SELECT used_free FROM users WHERE user_id = $1",
            user_id,
        )
    return bool(value) if value is not None else False


async def mark_free_used(user_id):
    async with _get_pool().acquire() as connection:
        await connection.execute(
            """
            INSERT INTO users (user_id, used_free)
            VALUES ($1, TRUE)
            ON CONFLICT (user_id) DO UPDATE SET used_free = TRUE
            """,
            user_id,
        )


async def get_balance(user_id):
    async with _get_pool().acquire() as connection:
        balance = await connection.fetchval(
            "SELECT balance FROM users WHERE user_id = $1",
            user_id,
        )
    return int(balance) if balance is not None else 0


async def change_balance(user_id, amount):
    async with _get_pool().acquire() as connection:
        return await connection.fetchval(
            """
            INSERT INTO users (user_id, balance)
            VALUES ($1, $2)
            ON CONFLICT (user_id) DO UPDATE
            SET balance = users.balance + EXCLUDED.balance
            RETURNING balance
            """,
            user_id,
            amount,
        )


async def get_lang(user_id):
    async with _get_pool().acquire() as connection:
        lang = await connection.fetchval(
            "SELECT lang FROM users WHERE user_id = $1",
            user_id,
        )
    return lang


async def set_lang(user_id, lang):
    if not isinstance(lang, str) or not 1 <= len(lang) <= 5:
        raise ValueError("lang 1 dan 5 tagacha belgidan iborat bo'lishi kerak")

    async with _get_pool().acquire() as connection:
        await connection.execute(
            """
            INSERT INTO users (user_id, lang)
            VALUES ($1, $2)
            ON CONFLICT (user_id) DO UPDATE SET lang = EXCLUDED.lang
            """,
            user_id,
            lang,
        )
