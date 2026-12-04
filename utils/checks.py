import discord
from discord import app_commands

from config import STAFF_ROLE_IDS


def is_staff(m) -> bool:
    if not isinstance(m, discord.Member):
        return False
    if m.guild_permissions.administrator:
        return True
    if STAFF_ROLE_IDS:
        return any(r.id in STAFF_ROLE_IDS for r in m.roles)
    return m.guild_permissions.manage_guild


def staff():
    """Admin, cargos em STAFF_ROLE_IDS, ou (se vazio) quem tem Gerenciar Servidor."""

    async def predicate(interaction: discord.Interaction) -> bool:
        return is_staff(interaction.user)

    return app_commands.check(predicate)


def hierarchy_error(interaction: discord.Interaction, target: discord.Member) -> str | None:
    guild = interaction.guild
    author = interaction.user
    if target.id == author.id:
        return "Você não pode fazer isso consigo mesmo."
    if target.id == guild.owner_id:
        return "Não dá para agir contra o dono do servidor."
    if target.id == guild.me.id:
        return "Não posso fazer isso comigo mesmo."
    if author.id != guild.owner_id and target.top_role >= author.top_role:
        return "O cargo desse membro é igual ou maior que o seu."
    if target.top_role >= guild.me.top_role:
        return "O cargo desse membro é igual ou maior que o meu."
    return None


def role_error(interaction: discord.Interaction, role: discord.Role) -> str | None:
    guild = interaction.guild
    if role.is_default() or role.managed:
        return "Esse cargo não pode ser gerenciado (é @everyone ou de integração)."
    if interaction.user.id != guild.owner_id and role >= interaction.user.top_role:
        return "Esse cargo é igual ou maior que o seu."
    if role >= guild.me.top_role:
        return "Esse cargo é igual ou maior que o meu. Suba meu cargo acima dele."
    return None
