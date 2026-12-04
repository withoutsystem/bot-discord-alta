import asyncio

import discord

from config import LOG_ROTULOS
from utils.ui import log_panel


async def send_log(
    bot,
    guild: discord.Guild,
    categoria: str,
    titulo: str,
    campos: list[str],
    *,
    thumb: str | None = None,
    botoes=None,
):
    canal_id = await bot.db.get_log_channel(guild.id, categoria)
    if not canal_id:
        return
    canal = guild.get_channel(canal_id)
    if canal is None:
        return
    try:
        await canal.send(
            view=log_panel(
                titulo, campos, guild=guild, thumb=thumb, botoes=botoes, rotulo=LOG_ROTULOS.get(categoria)
            ),
            allowed_mentions=discord.AllowedMentions.none(),
        )
    except discord.HTTPException:
        pass


async def find_audit(guild: discord.Guild, action: discord.AuditLogAction, target_id: int, within: int = 20):
    """Procura no audit log uma entrada recente contra o alvo. Precisa da permissão Ver Registro de Auditoria."""
    await asyncio.sleep(1)
    try:
        async for e in guild.audit_logs(limit=10, action=action):
            if e.target and getattr(e.target, "id", None) == target_id:
                if (discord.utils.utcnow() - e.created_at).total_seconds() <= within:
                    return e
    except (discord.Forbidden, discord.HTTPException):
        pass
    return None
