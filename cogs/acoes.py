"""Botões dos logs (Remover Banimento, Remover Mute, Adicionar à blacklist) e blacklist."""
import re

import discord
from discord import app_commands
from discord.ext import commands

from utils.checks import is_staff, staff
from utils.logger import send_log
from utils.ui import bloco, campo, pessoa, reply


def parse_id(texto: str) -> int | None:
    digitos = re.sub(r"\D", "", texto)
    return int(digitos) if digitos else None


class MotivoBlacklist(discord.ui.Modal, title="Adicionar à blacklist"):
    motivo = discord.ui.TextInput(
        label="Motivo",
        style=discord.TextStyle.paragraph,
        max_length=300,
        default="Adicionado pelo log de banimento",
    )

    def __init__(self, cog: "Acoes", uid: int):
        super().__init__()
        self.cog = cog
        self.uid = uid

    async def on_submit(self, interaction: discord.Interaction):
        await self.cog.blacklist_add(interaction, self.uid, str(self.motivo))


class Acoes(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    # ---------- botões dos logs (funcionam mesmo depois de reiniciar o bot) ----------
    @commands.Cog.listener()
    async def on_interaction(self, interaction: discord.Interaction):
        if interaction.type is not discord.InteractionType.component:
            return
        cid = (interaction.data or {}).get("custom_id", "")
        if not cid.startswith("log:"):
            return
        partes = cid.split(":")
        if len(partes) != 3 or not partes[2].isdigit():
            return
        acao, uid = partes[1], int(partes[2])

        if not interaction.guild or not is_staff(interaction.user):
            return await interaction.response.send_message("Você não tem permissão para usar este botão.", ephemeral=True)

        if acao == "unban":
            await self._unban(interaction, uid)
        elif acao == "unmute":
            await self._unmute(interaction, uid)
        elif acao == "blacklist":
            await interaction.response.send_modal(MotivoBlacklist(self, uid))
        elif acao == "unlock":
            await self._unlock(interaction, uid)

    async def _unban(self, interaction: discord.Interaction, uid: int):
        guild = interaction.guild
        try:
            await guild.fetch_ban(discord.Object(uid))
        except discord.NotFound:
            return await reply(interaction, "Não está banido", f"O ID `{uid}` já não está banido.")
        user = await self.bot.fetch_user(uid)
        self.bot.silence(f"unban:{uid}")
        try:
            await guild.unban(discord.Object(uid), reason=f"{interaction.user} | Botão do log")
        except discord.HTTPException as e:
            return await reply(interaction, "Erro", f"Não consegui remover o banimento: {e}")
        await send_log(
            self.bot,
            guild,
            "moderacao",
            " | Desbanido",
            [
                pessoa("Moderador", interaction.user),
                pessoa("Membro", user),
                bloco("Motivo", "Removido pelo botão do log"),
            ],
            thumb=user.display_avatar.url,
        )
        await reply(interaction, "Banimento removido", f"**{user}** foi desbanido.")

    async def _unmute(self, interaction: discord.Interaction, uid: int):
        guild = interaction.guild
        membro = guild.get_member(uid)
        if membro is None or not membro.is_timed_out():
            return await reply(interaction, "Nada a fazer", "Esse membro não está silenciado.")
        self.bot.silence(f"mute:{uid}")
        try:
            await membro.timeout(None, reason=f"{interaction.user} | Botão do log")
        except discord.HTTPException as e:
            return await reply(interaction, "Erro", f"Não consegui remover o mute: {e}")
        await send_log(
            self.bot,
            guild,
            "moderacao",
            " | Desmutado",
            [
                pessoa("Moderador", interaction.user),
                pessoa("Membro", membro),
                bloco("Motivo", "Removido pelo botão do log"),
            ],
            thumb=membro.display_avatar.url,
        )
        await reply(interaction, "Mute removido", f"**{membro}** pode falar de novo.")

    async def _unlock(self, interaction: discord.Interaction, canal_id: int):
        canal = interaction.guild.get_channel(canal_id)
        mod = self.bot.get_cog("Moderacao")
        if not isinstance(canal, discord.TextChannel) or mod is None:
            return await reply(interaction, "Canal não encontrado", "Esse canal não existe mais.")
        erro = await mod._trancar(interaction.guild, canal, False, interaction.user, "Destrancado pelo botão do log")
        if erro:
            return await reply(interaction, "Não foi possível", erro)
        await reply(interaction, "Canal destrancado", f"{canal.mention} foi destrancado.")

    # ---------- blacklist ----------
    async def blacklist_add(self, interaction: discord.Interaction, uid: int, motivo: str):
        guild = interaction.guild
        try:
            user = await self.bot.fetch_user(uid)
        except discord.NotFound:
            return await reply(interaction, "Usuário não encontrado", f"Nenhum usuário com o ID `{uid}`.")
        await self.bot.db.add_blacklist(guild.id, uid, motivo, interaction.user.id)
        await send_log(
            self.bot,
            guild,
            "moderacao",
            " | Adicionado à blacklist",
            [pessoa("Moderador", interaction.user), pessoa("Membro", user), bloco("Motivo", motivo)],
            thumb=user.display_avatar.url,
        )
        await reply(
            interaction,
            "Adicionado à blacklist",
            f"**{user}** será banido automaticamente se tentar entrar no servidor.",
        )

    @app_commands.command(name="blacklistadicionar", description="Adiciona um usuário à blacklist pelo ID")
    @app_commands.describe(usuario_id="ID do usuário", motivo="Motivo")
    @app_commands.guild_only()
    @staff()
    async def blacklistadicionar(self, interaction: discord.Interaction, usuario_id: str, motivo: str):
        uid = parse_id(usuario_id)
        if not uid:
            return await reply(interaction, "ID inválido", "Informe o ID numérico do usuário.")
        await self.blacklist_add(interaction, uid, motivo)

    @app_commands.command(name="blacklistremover", description="Remove um usuário da blacklist pelo ID")
    @app_commands.describe(usuario_id="ID do usuário")
    @app_commands.guild_only()
    @staff()
    async def blacklistremover(self, interaction: discord.Interaction, usuario_id: str):
        uid = parse_id(usuario_id)
        if not uid:
            return await reply(interaction, "ID inválido", "Informe o ID numérico do usuário.")
        if not await self.bot.db.remove_blacklist(interaction.guild.id, uid):
            return await reply(interaction, "Não está na blacklist", f"O ID `{uid}` não está na blacklist.")
        try:
            user = await self.bot.fetch_user(uid)
        except discord.NotFound:
            user = None
        campos = [pessoa("Moderador", interaction.user)]
        campos.append(pessoa("Membro", user) if user else campo("Membro", f"`{uid}`"))
        await send_log(
            self.bot,
            interaction.guild,
            "moderacao",
            " | Removido da blacklist",
            campos,
            thumb=user.display_avatar.url if user else None,
        )
        await reply(interaction, "Removido da blacklist", f"O ID `{uid}` saiu da blacklist.")

    @app_commands.command(name="blacklistlistar", description="Lista a blacklist")
    @app_commands.guild_only()
    @staff()
    async def blacklistlistar(self, interaction: discord.Interaction):
        linhas = await self.bot.db.list_blacklist(interaction.guild.id)
        corpo = "\n".join(f"<@{uid}> (`{uid}`) — {motivo or 'Não informado'}" for uid, motivo in linhas[:25])
        await reply(interaction, f"Blacklist ({len(linhas)})", corpo or "A blacklist está vazia.")

    @commands.Cog.listener()
    async def on_member_join(self, member: discord.Member):
        motivo = await self.bot.db.get_blacklist(member.guild.id, member.id)
        if motivo is None:
            return
        self.bot.silence(f"ban:{member.id}")
        self.bot.silence(f"leave:{member.id}")
        try:
            await member.ban(reason=f"Blacklist: {motivo}")
            resultado = "Banido automaticamente"
        except discord.HTTPException:
            resultado = " Não consegui banir (verifique minhas permissões)"
        await send_log(
            self.bot,
            member.guild,
            "moderacao",
            " | Blacklist: entrada bloqueada",
            [pessoa("Membro", member), bloco("Motivo", motivo), campo("Resultado", resultado)],
            thumb=member.display_avatar.url,
            botoes=None,
        )


async def setup(bot):
    await bot.add_cog(Acoes(bot))
