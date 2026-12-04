import os

import aiosqlite

SCHEMA = """
CREATE TABLE IF NOT EXISTS pontos (
    guild_id INTEGER NOT NULL,
    user_id  INTEGER NOT NULL,
    pontos   INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (guild_id, user_id)
);
CREATE TABLE IF NOT EXISTS historico_pontos (
    id        INTEGER PRIMARY KEY AUTOINCREMENT,
    guild_id  INTEGER NOT NULL,
    user_id   INTEGER NOT NULL,
    autor_id  INTEGER NOT NULL,
    delta     INTEGER NOT NULL,
    motivo    TEXT,
    criado_em TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS log_canais (
    guild_id  INTEGER NOT NULL,
    categoria TEXT NOT NULL,
    canal_id  INTEGER NOT NULL,
    PRIMARY KEY (guild_id, categoria)
);
CREATE TABLE IF NOT EXISTS patentes (
    guild_id INTEGER NOT NULL,
    pontos   INTEGER NOT NULL,
    cargo_id INTEGER NOT NULL,
    PRIMARY KEY (guild_id, cargo_id)
);
CREATE TABLE IF NOT EXISTS rank_painel (
    guild_id    INTEGER PRIMARY KEY,
    canal_id    INTEGER NOT NULL,
    mensagem_id INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS verificacao_config (
    guild_id       INTEGER PRIMARY KEY,
    verificador_id INTEGER,
    equipe_id      INTEGER,
    rec_id         INTEGER
);
CREATE TABLE IF NOT EXISTS verificacoes (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    guild_id       INTEGER NOT NULL,
    user_id        INTEGER NOT NULL,
    verificador_id INTEGER NOT NULL,
    status         TEXT NOT NULL,
    nome           TEXT,
    motivo         TEXT,
    criado_em      TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS advertencias (
    id        INTEGER PRIMARY KEY AUTOINCREMENT,
    guild_id  INTEGER NOT NULL,
    user_id   INTEGER NOT NULL,
    autor_id  INTEGER NOT NULL,
    motivo    TEXT,
    criado_em TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS blacklist (
    guild_id  INTEGER NOT NULL,
    user_id   INTEGER NOT NULL,
    motivo    TEXT,
    autor_id  INTEGER NOT NULL,
    criado_em TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (guild_id, user_id)
);
"""


class Database:
    def __init__(self, path: str):
        self.path = path
        self.conn: aiosqlite.Connection | None = None

    async def connect(self):
        os.makedirs(os.path.dirname(self.path) or ".", exist_ok=True)
        self.conn = await aiosqlite.connect(self.path)
        await self.conn.executescript(SCHEMA)
        await self.conn.commit()

    async def close(self):
        if self.conn:
            await self.conn.close()

    # ---------- pontos ----------
    async def add_points(self, guild_id, user_id, delta, autor_id, motivo) -> int:
        c = self.conn
        await c.execute(
            "INSERT INTO pontos(guild_id, user_id, pontos) VALUES(?,?,0) "
            "ON CONFLICT(guild_id, user_id) DO NOTHING",
            (guild_id, user_id),
        )
        await c.execute(
            "UPDATE pontos SET pontos = MAX(0, pontos + ?) WHERE guild_id=? AND user_id=?",
            (delta, guild_id, user_id),
        )
        await c.execute(
            "INSERT INTO historico_pontos(guild_id, user_id, autor_id, delta, motivo) VALUES(?,?,?,?,?)",
            (guild_id, user_id, autor_id, delta, motivo),
        )
        await c.commit()
        return await self.get_points(guild_id, user_id)

    async def get_points(self, guild_id, user_id) -> int:
        async with self.conn.execute(
            "SELECT pontos FROM pontos WHERE guild_id=? AND user_id=?", (guild_id, user_id)
        ) as cur:
            row = await cur.fetchone()
        return row[0] if row else 0

    async def top(self, guild_id, limit=10):
        async with self.conn.execute(
            "SELECT user_id, pontos FROM pontos WHERE guild_id=? AND pontos>0 "
            "ORDER BY pontos DESC LIMIT ?",
            (guild_id, limit),
        ) as cur:
            return await cur.fetchall()

    # ---------- logs ----------
    async def set_log_channel(self, guild_id, categoria, canal_id):
        await self.conn.execute(
            "INSERT INTO log_canais(guild_id, categoria, canal_id) VALUES(?,?,?) "
            "ON CONFLICT(guild_id, categoria) DO UPDATE SET canal_id=excluded.canal_id",
            (guild_id, categoria, canal_id),
        )
        await self.conn.commit()

    async def get_log_channel(self, guild_id, categoria):
        async with self.conn.execute(
            "SELECT canal_id FROM log_canais WHERE guild_id=? AND categoria=?",
            (guild_id, categoria),
        ) as cur:
            row = await cur.fetchone()
        return row[0] if row else None

    # ---------- patentes ----------
    async def set_patente(self, guild_id, pontos, cargo_id):
        await self.conn.execute(
            "INSERT INTO patentes(guild_id, pontos, cargo_id) VALUES(?,?,?) "
            "ON CONFLICT(guild_id, cargo_id) DO UPDATE SET pontos=excluded.pontos",
            (guild_id, pontos, cargo_id),
        )
        await self.conn.commit()

    async def remove_patente(self, guild_id, cargo_id):
        await self.conn.execute(
            "DELETE FROM patentes WHERE guild_id=? AND cargo_id=?", (guild_id, cargo_id)
        )
        await self.conn.commit()

    async def list_patentes(self, guild_id):
        async with self.conn.execute(
            "SELECT pontos, cargo_id FROM patentes WHERE guild_id=? ORDER BY pontos ASC",
            (guild_id,),
        ) as cur:
            return await cur.fetchall()

    # ---------- blacklist ----------
    async def add_blacklist(self, guild_id, user_id, motivo, autor_id):
        await self.conn.execute(
            "INSERT INTO blacklist(guild_id, user_id, motivo, autor_id) VALUES(?,?,?,?) "
            "ON CONFLICT(guild_id, user_id) DO UPDATE SET motivo=excluded.motivo, autor_id=excluded.autor_id",
            (guild_id, user_id, motivo, autor_id),
        )
        await self.conn.commit()

    async def remove_blacklist(self, guild_id, user_id) -> bool:
        cur = await self.conn.execute(
            "DELETE FROM blacklist WHERE guild_id=? AND user_id=?", (guild_id, user_id)
        )
        await self.conn.commit()
        return cur.rowcount > 0

    async def get_blacklist(self, guild_id, user_id):
        async with self.conn.execute(
            "SELECT motivo FROM blacklist WHERE guild_id=? AND user_id=?", (guild_id, user_id)
        ) as cur:
            row = await cur.fetchone()
        return (row[0] or "Não informado") if row else None

    async def list_blacklist(self, guild_id):
        async with self.conn.execute(
            "SELECT user_id, motivo FROM blacklist WHERE guild_id=? ORDER BY criado_em DESC", (guild_id,)
        ) as cur:
            return await cur.fetchall()

    # ---------- painel do rank ----------
    async def ranking(self, guild_id):
        async with self.conn.execute(
            "SELECT user_id, pontos FROM pontos WHERE guild_id=? AND pontos>0 "
            "ORDER BY pontos DESC, user_id ASC",
            (guild_id,),
        ) as cur:
            return await cur.fetchall()

    async def set_rank_painel(self, guild_id, canal_id, mensagem_id):
        await self.conn.execute(
            "INSERT INTO rank_painel(guild_id, canal_id, mensagem_id) VALUES(?,?,?) "
            "ON CONFLICT(guild_id) DO UPDATE SET canal_id=excluded.canal_id, mensagem_id=excluded.mensagem_id",
            (guild_id, canal_id, mensagem_id),
        )
        await self.conn.commit()

    async def get_rank_painel(self, guild_id):
        async with self.conn.execute(
            "SELECT canal_id, mensagem_id FROM rank_painel WHERE guild_id=?", (guild_id,)
        ) as cur:
            return await cur.fetchone()

    async def list_rank_paineis(self):
        async with self.conn.execute("SELECT guild_id, canal_id, mensagem_id FROM rank_painel") as cur:
            return await cur.fetchall()

    # ---------- verificação ----------
    async def set_verificacao_config(self, guild_id, verificador=None, equipe=None, rec=None):
        await self.conn.execute("INSERT OR IGNORE INTO verificacao_config(guild_id) VALUES(?)", (guild_id,))
        for coluna, valor in (("verificador_id", verificador), ("equipe_id", equipe), ("rec_id", rec)):
            if valor is not None:
                await self.conn.execute(
                    f"UPDATE verificacao_config SET {coluna}=? WHERE guild_id=?", (valor, guild_id)
                )
        await self.conn.commit()

    async def get_verificacao_config(self, guild_id) -> dict:
        async with self.conn.execute(
            "SELECT verificador_id, equipe_id, rec_id FROM verificacao_config WHERE guild_id=?", (guild_id,)
        ) as cur:
            row = await cur.fetchone()
        return {"verificador": row[0], "equipe": row[1], "rec": row[2]} if row else {}

    async def add_verificacao(self, guild_id, user_id, verificador_id, status, nome=None, motivo=None):
        await self.conn.execute(
            "INSERT INTO verificacoes(guild_id, user_id, verificador_id, status, nome, motivo) VALUES(?,?,?,?,?,?)",
            (guild_id, user_id, verificador_id, status, nome, motivo),
        )
        await self.conn.commit()

    # ---------- advertências ----------
    async def add_warn(self, guild_id, user_id, autor_id, motivo) -> int:
        cur = await self.conn.execute(
            "INSERT INTO advertencias(guild_id, user_id, autor_id, motivo) VALUES(?,?,?,?)",
            (guild_id, user_id, autor_id, motivo),
        )
        await self.conn.commit()
        return cur.lastrowid

    async def list_warns(self, guild_id, user_id):
        async with self.conn.execute(
            "SELECT id, autor_id, motivo, criado_em FROM advertencias WHERE guild_id=? AND user_id=? ORDER BY id DESC",
            (guild_id, user_id),
        ) as cur:
            return await cur.fetchall()

    async def count_warns(self, guild_id, user_id) -> int:
        async with self.conn.execute(
            "SELECT COUNT(*) FROM advertencias WHERE guild_id=? AND user_id=?", (guild_id, user_id)
        ) as cur:
            return (await cur.fetchone())[0]

    async def remove_warn(self, guild_id, warn_id):
        """Remove e devolve (user_id, motivo) da advertência, ou None."""
        async with self.conn.execute(
            "SELECT user_id, motivo FROM advertencias WHERE guild_id=? AND id=?", (guild_id, warn_id)
        ) as cur:
            row = await cur.fetchone()
        if row:
            await self.conn.execute("DELETE FROM advertencias WHERE guild_id=? AND id=?", (guild_id, warn_id))
            await self.conn.commit()
        return row

    async def zerar_pontos(self, guild_id):
        await self.conn.execute("DELETE FROM pontos WHERE guild_id=?", (guild_id,))
        await self.conn.commit()
