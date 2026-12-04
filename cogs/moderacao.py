import re
from datetime import timedelta

import discord
from discord import app_commands
from discord.ext import commands

from config import STAFF_ROLE_IDS
from utils.checks import hierarchy_error, staff
from utils.logger import send_log
from utils.ui import bloco, botao, campo, confirm, fu, panel, pessoa, reply

OK = discord.ButtonStyle.success


def parse_id(texto: str) -> int | None:
    digitos = re.sub(r"\D", "", texto)
    return int(digitos) if digitos else None


class Moderacao(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    # ---------- /ban ----------
    @app_commands.command(name="ban", description="Bane um usuário pelo ID")
    @app_commands.describe(usuario_id="ID do usuário", motivo="Motivo do banimento")
    @app_commands.guild_only()
    @staff()
    async def ban(self, interaction: discord.Interaction, usuario_id: str, motivo: str):
        uid = parse_id(usuario_id)
        if not uid:
            return await reply(interaction, "ID inválido", "Informe o ID numérico do usuário.")
        guild = interaction.guild
        membro = guild.get_member(uid)
        if membro and (err := hierarchy_error(interaction, membro)):
            return await reply(interaction, "Não foi possível", err)
        try:
            user = await self.bot.fetch_user(uid)
        except discord.NotFound:
            return await reply(interaction, "Usuário não encontrado", f"Nenhum usuário com o ID `{uid}`.")

        body = f"**Usuário:** {user} (`{uid}`)\n**Motivo:** {motivo}\n\nConfirme para aplicar o banimento."

        async def action():
            self.bot.silence(f"ban:{uid}")
            self.bot.silence(f"leave:{uid}")
            await guild.ban(discord.Object(uid), reason=f"{interaction.user} | {motivo}")
            await send_log(
                self.bot,
                guild,
                "moderacao",
                " | Banido",
                [pessoa("Moderador", interaction.user), pessoa("Membro", user), bloco("Motivo", motivo)],
                thumb=user.display_avatar.url,
                botoes=[
                    botao("Remover Banimento", f"log:unban:{uid}", OK),
                    botao("Adicionar à blacklist", f"log:blacklist:{uid}"),
                ],
            )
            return f" **{user}** foi banido.\n**Motivo:** {motivo}"

        await confirm(interaction, "Confirmar banimento", body, action)

    # ---------- /unban ----------
    @app_commands.command(name="unban", description="Remove o banimento de um usuário pelo ID")
    @app_commands.describe(usuario_id="ID do usuário", motivo="Motivo")
    @app_commands.guild_only()
    @staff()
    async def unban(self, interaction: discord.Interaction, usuario_id: str, motivo: str):
        uid = parse_id(usuario_id)
        if not uid:
            return await reply(interaction, "ID inválido", "Informe o ID numérico do usuário.")
        guild = interaction.guild
        try:
            await guild.fetch_ban(discord.Object(uid))
        except discord.NotFound:
            return await reply(interaction, "Não está banido", f"O ID `{uid}` não está na lista de banidos.")
        user = await self.bot.fetch_user(uid)
        body = f"**Usuário:** {user} (`{uid}`)\n**Motivo:** {motivo}"

        async def action():
            self.bot.silence(f"unban:{uid}")
            await guild.unban(discord.Object(uid), reason=f"{interaction.user} | {motivo}")
            await send_log(
                self.bot,
                guild,
                "moderacao",
                " | Desbanido",
                [pessoa("Moderador", interaction.user), pessoa("Membro", user), bloco("Motivo", motivo)],
                thumb=user.display_avatar.url,
            )
            return f" **{user}** foi desbanido."

        await confirm(interaction, "Confirmar desbanimento", body, action)

    # ---------- /kick ----------
    @app_commands.command(name="kick", description="Expulsa um membro do servidor")
    @app_commands.describe(usuario="Membro", motivo="Motivo")
    @app_commands.guild_only()
    @staff()
    async def kick(self, interaction: discord.Interaction, usuario: discord.Member, motivo: str):
        if err := hierarchy_error(interaction, usuario):
            return await reply(interaction, "Não foi possível", err)
        body = f"**Membro:** {fu(usuario)}\n**Motivo:** {motivo}"

        async def action():
            self.bot.silence(f"leave:{usuario.id}")
            await usuario.kick(reason=f"{interaction.user} | {motivo}")
            await send_log(
                self.bot,
                interaction.guild,
                "moderacao",
                " | Expulso",
                [pessoa("Moderador", interaction.user), pessoa("Membro", usuario), bloco("Motivo", motivo)],
                thumb=usuario.display_avatar.url,
            )
            return f" **{usuario}** foi expulso."

        await confirm(interaction, "Confirmar expulsão", body, action)

    # ---------- /mute ----------
    @app_commands.command(name="mute", description="Silencia um membro (timeout)")
    @app_commands.describe(usuario="Membro", minutos="Duração em minutos", motivo="Motivo")
    @app_commands.guild_only()
    @staff()
    async def mute(
        self,
        interaction: discord.Interaction,
        usuario: discord.Member,
        minutos: app_commands.Range[int, 1, 40320],
        motivo: str,
    ):
        if err := hierarchy_error(interaction, usuario):
            return await reply(interaction, "Não foi possível", err)
        body = f"**Membro:** {fu(usuario)}\n**Duração:** {minutos} min\n**Motivo:** {motivo}"

        async def action():
            self.bot.silence(f"mute:{usuario.id}")
            ate = discord.utils.utcnow() + timedelta(minutes=minutos)
            await usuario.timeout(timedelta(minutes=minutos), reason=f"{interaction.user} | {motivo}")
            await send_log(
                self.bot,
                interaction.guild,
                "moderacao",
                " | Mutado",
                [
                    pessoa("Moderador", interaction.user),
                    pessoa("Membro", usuario),
                    campo("Duração", f"{minutos} min (até {discord.utils.format_dt(ate, 'F')})"),
                    bloco("Motivo", motivo),
                ],
                thumb=usuario.display_avatar.url,
                botoes=[botao("Remover Mute", f"log:unmute:{usuario.id}", OK)],
            )
            return f" **{usuario}** foi silenciado por {minutos} min."

        await confirm(interaction, "Confirmar mute", body, action)

    # ---------- /unmute ----------
    @app_commands.command(name="unmute", description="Remove o silêncio (timeout) de um membro")
    @app_commands.describe(usuario="Membro", motivo="Motivo")
    @app_commands.guild_only()
    @staff()
    async def unmute(self, interaction: discord.Interaction, usuario: discord.Member, motivo: str = "Não informado"):
        if err := hierarchy_error(interaction, usuario):
            return await reply(interaction, "Não foi possível", err)
        body = f"**Membro:** {fu(usuario)}\n**Motivo:** {motivo}"

        async def action():
            self.bot.silence(f"mute:{usuario.id}")
            await usuario.timeout(None, reason=f"{interaction.user} | {motivo}")
            await send_log(
                self.bot,
                interaction.guild,
                "moderacao",
                " | Desmutado",
                [pessoa("Moderador", interaction.user), pessoa("Membro", usuario), bloco("Motivo", motivo)],
                thumb=usuario.display_avatar.url,
            )
            return f" **{usuario}** não está mais silenciado."

        await confirm(interaction, "Confirmar unmute", body, action)

    # ---------- /multicall ----------
    @app_commands.command(name="multicall", description="Move todos de uma call para outra")
    @app_commands.describe(
        destino="Call para onde todos serão movidos",
        origem="Call de origem (padrão: a call em que você está)",
    )
    @app_commands.guild_only()
    @staff()
    async def multicall(
        self,
        interaction: discord.Interaction,
        destino: discord.VoiceChannel,
        origem: discord.VoiceChannel | None = None,
    ):
        if origem is None:
            voz = interaction.user.voice
            if not voz or not voz.channel:
                return await reply(interaction, "Sem call de origem", "Entre em uma call ou escolha a origem.")
            origem = voz.channel
        if origem.id == destino.id:
            return await reply(interaction, "Mesma call", "Origem e destino são o mesmo canal.")
        membros = list(origem.members)
        if not membros:
            return await reply(interaction, "Call vazia", f"Não há ninguém em {origem.mention}.")
        body = f"**De:** {origem.mention}\n**Para:** {destino.mention}\n**Membros:** {len(membros)}"

        async def action():
            ok = falha = 0
            for m in membros:
                try:
                    await m.move_to(destino, reason=f"/multicall por {interaction.user}")
                    ok += 1
                except discord.HTTPException:
                    falha += 1
            await send_log(
                self.bot,
                interaction.guild,
                "call",
                " | Multicall",
                [
                    pessoa("Moderador", interaction.user),
                    campo("De", f"{origem.mention} (`{origem.name}`)"),
                    campo("Para", f"{destino.mention} (`{destino.name}`)"),
                    campo("Movidos", ok),
                    campo("Falhas", falha),
                ],
                thumb=interaction.user.display_avatar.url,
            )
            return f" {ok} membro(s) movidos para {destino.mention}." + (f"\n {falha} falha(s)." if falha else "")

        await confirm(interaction, "Confirmar multicall", body, action)

    # ---------- /lock e /unlock ----------
    async def _trancar(self, guild, canal: discord.TextChannel, bloquear: bool, autor, motivo: str) -> str | None:
        """Tranca/destranca o canal. Devolve uma mensagem de erro, ou None se deu certo."""
        everyone = guild.default_role
        ow = canal.overwrites_for(everyone)
        trancado = ow.send_messages is False
        if bloquear and trancado:
            return f"{canal.mention} já está trancado."
        if not bloquear and not trancado:
            return f"{canal.mention} não está trancado."

        valor = False if bloquear else None
        ow.send_messages = valor
        ow.send_messages_in_threads = valor
        ow.create_public_threads = valor
        ow.create_private_threads = valor
        try:
            if bloquear:  # garante que o bot (e a staff) continuem podendo falar no canal
                await canal.set_permissions(guild.me, send_messages=True, reason=f"/lock por {autor}")
            await canal.set_permissions(everyone, overwrite=None if ow.is_empty() else ow, reason=f"{autor} | {motivo}")
            for rid in STAFF_ROLE_IDS:
                role = guild.get_role(rid)
                if role:
                    r_ow = canal.overwrites_for(role)
                    r_ow.send_messages = True if bloquear else None
                    await canal.set_permissions(role, overwrite=None if r_ow.is_empty() else r_ow)
        except discord.Forbidden:
            return "Não tenho permissão para editar as permissões desse canal (Gerenciar Canais / Gerenciar Permissões)."

        titulo = " Canal trancado" if bloquear else " Canal destrancado"
        try:
            await canal.send(
                view=panel(titulo, f"Por {autor.mention}.\n**Motivo:** {motivo}", timeout=None),
                allowed_mentions=discord.AllowedMentions.none(),
            )
        except discord.HTTPException:
            pass
        await send_log(
            self.bot,
            guild,
            "moderacao",
            " | Canal trancado" if bloquear else " | Canal destrancado",
            [
                pessoa("Moderador", autor),
                campo("Canal", f"{canal.mention} (`#{canal.name}`)"),
                bloco("Motivo", motivo),
            ],
            thumb=autor.display_avatar.url,
            botoes=[botao("Destrancar Canal", f"log:unlock:{canal.id}", OK)] if bloquear else None,
        )
        return None

    @app_commands.command(name="lock", description="Tranca um canal de texto (ninguém consegue escrever)")
    @app_commands.describe(canal="Canal a trancar (padrão: o atual)", motivo="Motivo")
    @app_commands.guild_only()
    @staff()
    async def lock(
        self, interaction: discord.Interaction, canal: discord.TextChannel | None = None, motivo: str = "Não informado"
    ):
        canal = canal or interaction.channel
        if not isinstance(canal, discord.TextChannel):
            return await reply(interaction, "Canal inválido", "Use em um canal de texto ou escolha um.")
        if erro := await self._trancar(interaction.guild, canal, True, interaction.user, motivo):
            return await reply(interaction, "Não foi possível", erro)
        await reply(interaction, "Canal trancado", f"{canal.mention} foi trancado.")

    @app_commands.command(name="unlock", description="Destranca um canal de texto")
    @app_commands.describe(canal="Canal a destrancar (padrão: o atual)", motivo="Motivo")
    @app_commands.guild_only()
    @staff()
    async def unlock(
        self, interaction: discord.Interaction, canal: discord.TextChannel | None = None, motivo: str = "Não informado"
    ):
        canal = canal or interaction.channel
        if not isinstance(canal, discord.TextChannel):
            return await reply(interaction, "Canal inválido", "Use em um canal de texto ou escolha um.")
        if erro := await self._trancar(interaction.guild, canal, False, interaction.user, motivo):
            return await reply(interaction, "Não foi possível", erro)
        await reply(interaction, "Canal destrancado", f"{canal.mention} foi destrancado.")


async def setup(bot):
    await bot.add_cog(Moderacao(bot))
