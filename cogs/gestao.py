import discord
from discord import app_commands
from discord.ext import commands

from utils.checks import role_error, staff
from utils.logger import send_log
from utils.ui import bloco, campo, panel, pessoa, reply


class Gestao(commands.Cog):
    """Pontuação, patentes (rank) e cargos."""

    def __init__(self, bot):
        self.bot = bot

    # ---------- patente automática ----------
    async def sync_patente(self, guild: discord.Guild, membro: discord.Member, total: int) -> str | None:
        patentes = await self.bot.db.list_patentes(guild.id)
        if not patentes:
            return None
        elegivel = None
        for pontos, cargo_id in patentes:
            if total >= pontos:
                elegivel = cargo_id
        ids = {cid for _, cid in patentes}
        atuais = {r.id for r in membro.roles}
        remover = [r for r in membro.roles if r.id in ids and r.id != elegivel]
        adicionar = guild.get_role(elegivel) if elegivel and elegivel not in atuais else None
        if not remover and not adicionar:
            return None
        self.bot.silence(f"role:{membro.id}")
        try:
            if remover:
                await membro.remove_roles(*remover, reason="Patente por pontuação")
            if adicionar:
                await membro.add_roles(adicionar, reason="Patente por pontuação")
        except discord.HTTPException:
            return " Não consegui atualizar a patente (verifique meu cargo)."
        novo = guild.get_role(elegivel) if elegivel else None
        return f" Patente atual: {novo.mention}" if novo else " Patente removida."

    async def _mexer_pontos(self, interaction, usuario: discord.Member, delta: int, motivo: str):
        guild = interaction.guild
        total = await self.bot.db.add_points(guild.id, usuario.id, delta, interaction.user.id, motivo)
        extra = await self.sync_patente(guild, usuario, total)
        sinal = "+" if delta > 0 else ""
        corpo = f"**Membro:** {usuario.mention}\n**Alteração:** {sinal}{delta}\n**Total:** {total} pts\n**Motivo:** {motivo}"
        if extra:
            corpo += f"\n{extra}"
        await interaction.response.send_message(view=panel("Pontuação atualizada", corpo), ephemeral=True)
        await send_log(
            self.bot,
            guild,
            "pontos",
            " | Pontuação alterada",
            [
                pessoa("Moderador", interaction.user),
                pessoa("Membro", usuario),
                campo("Alteração", f"{sinal}{delta} pts"),
                campo("Total", f"{total} pts"),
                bloco("Motivo", motivo),
            ],
            thumb=usuario.display_avatar.url,
        )

    # ---------- /adicionar e /remover pontuacao ----------
    @app_commands.command(name="adicionarpontuacao", description="Adiciona pontos a um membro no rank")
    @app_commands.guild_only()
    @app_commands.describe(usuario="Membro", pontos="Quantidade de pontos", motivo="Motivo")
    @staff()
    async def add_pontos(
        self,
        interaction: discord.Interaction,
        usuario: discord.Member,
        pontos: app_commands.Range[int, 1, 100000],
        motivo: str = "Não informado",
    ):
        await self._mexer_pontos(interaction, usuario, pontos, motivo)

    @app_commands.command(name="removerpontuacao", description="Remove pontos de um membro no rank")
    @app_commands.guild_only()
    @app_commands.describe(usuario="Membro", pontos="Quantidade de pontos", motivo="Motivo")
    @staff()
    async def rem_pontos(
        self,
        interaction: discord.Interaction,
        usuario: discord.Member,
        pontos: app_commands.Range[int, 1, 100000],
        motivo: str = "Não informado",
    ):
        await self._mexer_pontos(interaction, usuario, -pontos, motivo)

    # ---------- /adicionar e /remover cargo ----------
    @app_commands.command(name="adicionarcargo", description="Adiciona um cargo a um membro")
    @app_commands.guild_only()
    @app_commands.describe(usuario="Membro", cargo="Cargo", motivo="Motivo")
    @staff()
    async def add_cargo(
        self, interaction: discord.Interaction, usuario: discord.Member, cargo: discord.Role, motivo: str = "Não informado"
    ):
        if err := role_error(interaction, cargo):
            return await reply(interaction, "Não foi possível", err)
        if cargo in usuario.roles:
            return await reply(interaction, "Nada a fazer", f"{usuario.mention} já tem {cargo.mention}.")
        self.bot.silence(f"role:{usuario.id}")
        try:
            await usuario.add_roles(cargo, reason=f"{interaction.user} | {motivo}")
        except discord.HTTPException as e:
            return await reply(interaction, "Erro", f"Não consegui adicionar o cargo: {e}")
        await reply(interaction, "Cargo adicionado", f"{cargo.mention} → {usuario.mention}")
        await send_log(
            self.bot,
            interaction.guild,
            "cargos",
            " | Cargo adicionado",
            [
                pessoa("Moderador", interaction.user),
                pessoa("Membro", usuario),
                campo("Cargo", f"{cargo.mention} (`{cargo.name}`)"),
                bloco("Motivo", motivo),
            ],
            thumb=usuario.display_avatar.url,
        )

    @app_commands.command(name="removercargo", description="Remove um cargo de um membro")
    @app_commands.guild_only()
    @app_commands.describe(usuario="Membro", cargo="Cargo", motivo="Motivo")
    @staff()
    async def rem_cargo(
        self, interaction: discord.Interaction, usuario: discord.Member, cargo: discord.Role, motivo: str = "Não informado"
    ):
        if err := role_error(interaction, cargo):
            return await reply(interaction, "Não foi possível", err)
        if cargo not in usuario.roles:
            return await reply(interaction, "Nada a fazer", f"{usuario.mention} não tem {cargo.mention}.")
        self.bot.silence(f"role:{usuario.id}")
        try:
            await usuario.remove_roles(cargo, reason=f"{interaction.user} | {motivo}")
        except discord.HTTPException as e:
            return await reply(interaction, "Erro", f"Não consegui remover o cargo: {e}")
        await reply(interaction, "Cargo removido", f"{cargo.mention} ← {usuario.mention}")
        await send_log(
            self.bot,
            interaction.guild,
            "cargos",
            " | Cargo removido",
            [
                pessoa("Moderador", interaction.user),
                pessoa("Membro", usuario),
                campo("Cargo", f"{cargo.mention} (`{cargo.name}`)"),
                bloco("Motivo", motivo),
            ],
            thumb=usuario.display_avatar.url,
        )

    # ---------- /pontos ----------
    @app_commands.command(name="pontos", description="Mostra a pontuação de um membro")
    @app_commands.describe(usuario="Membro (padrão: você)")
    @app_commands.guild_only()
    async def pontos(self, interaction: discord.Interaction, usuario: discord.Member | None = None):
        usuario = usuario or interaction.user
        total = await self.bot.db.get_points(interaction.guild.id, usuario.id)
        await reply(interaction, "Pontuação", f"**Membro:** {usuario.mention}\n**Total:** {total} pts")

    # ---------- /patente ----------
    @app_commands.command(name="patentedefinir", description="Define a pontuação mínima para um cargo de patente")
    @app_commands.guild_only()
    @app_commands.describe(pontos="Pontos mínimos", cargo="Cargo da patente")
    @staff()
    async def patente_definir(
        self, interaction: discord.Interaction, pontos: app_commands.Range[int, 0, 1000000], cargo: discord.Role
    ):
        if err := role_error(interaction, cargo):
            return await reply(interaction, "Não foi possível", err)
        await self.bot.db.set_patente(interaction.guild.id, pontos, cargo.id)
        await reply(interaction, "Patente definida", f"{cargo.mention} a partir de **{pontos}** pts.")

    @app_commands.command(name="patenteremover", description="Remove um cargo da lista de patentes")
    @app_commands.guild_only()
    @app_commands.describe(cargo="Cargo da patente")
    @staff()
    async def patente_remover(self, interaction: discord.Interaction, cargo: discord.Role):
        await self.bot.db.remove_patente(interaction.guild.id, cargo.id)
        await reply(interaction, "Patente removida", f"{cargo.mention} saiu da lista de patentes.")

    @app_commands.command(name="patentelistar", description="Lista as patentes configuradas")
    @app_commands.guild_only()
    @staff()
    async def patente_listar(self, interaction: discord.Interaction):
        patentes = await self.bot.db.list_patentes(interaction.guild.id)
        corpo = "\n".join(f"**{p}** pts → <@&{cid}>" for p, cid in patentes) or "Nenhuma patente configurada."
        await reply(interaction, "Patentes", corpo)


async def setup(bot):
    await bot.add_cog(Gestao(bot))
