"""Comandos extras: ajuda, info, advertências, limpeza e utilidades."""
import re

import discord
from discord import app_commands
from discord.ext import commands

from utils.checks import hierarchy_error, is_staff, staff
from utils.logger import send_log
from utils.ui import bloco, campo, confirm, panel, pessoa, reply

SEM_PING = discord.AllowedMentions.none()


async def mostrar(interaction: discord.Interaction, view):
    await interaction.response.send_message(view=view, ephemeral=True, allowed_mentions=SEM_PING)


class Extras(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    # ---------- /ajuda ----------
    @app_commands.command(name="ajuda", description="Lista todos os comandos do bot")
    async def ajuda(self, interaction: discord.Interaction):
        corpo = "\n\n".join(
            [
                "**Moderação**\n`/ban` `/unban` `/kick` `/mute` `/unmute` `/advertir` `/advertencias` "
                "`/removeradvertencia` `/limpar` `/slowmode` `/lock` `/unlock` `/multicall` `/nick`",
                "**Recrutamento**\n`/verificar` `/configverificacao` `/adicionarpontuacao` `/removerpontuacao` "
                "`/pontos` `/rankcanal` `/rankatualizar` `/zerarrank` `/patentedefinir` `/patenteremover` `/patentelistar`",
                "**Cargos**\n`/adicionarcargo` `/removercargo`",
                "**Blacklist**\n`/blacklistadicionar` `/blacklistremover` `/blacklistlistar`",
                "**Logs**\n`/logscriar` `/logsatualizar` `/configlog` `/configlogtodos`",
                "**Utilidades**\n`/info` `/serverinfo` `/avatar` `/ping` `/ajuda`",
            ]
        )
        await mostrar(interaction, panel("Comandos do bot", corpo))

    # ---------- /ping ----------
    @app_commands.command(name="ping", description="Mostra a latência do bot")
    async def ping(self, interaction: discord.Interaction):
        await reply(interaction, "Ping", campo("Latência", f"**{round(self.bot.latency * 1000)} ms**"))

    # ---------- /info ----------
    @app_commands.command(name="info", description="Mostra as informações de um membro")
    @app_commands.describe(usuario="Membro (padrão: você)")
    @app_commands.guild_only()
    async def info(self, interaction: discord.Interaction, usuario: discord.Member | None = None):
        m = usuario or interaction.user
        g = interaction.guild
        pontos = await self.bot.db.get_points(g.id, m.id)
        cargos = [r.mention for r in reversed(m.roles) if not r.is_default()]
        campos = [
            pessoa("Membro", m),
            campo("Conta criada", f"{discord.utils.format_dt(m.created_at, 'D')} *({discord.utils.format_dt(m.created_at, 'R')})*"),
            campo("Entrou no servidor", f"{discord.utils.format_dt(m.joined_at, 'D')} *({discord.utils.format_dt(m.joined_at, 'R')})*" if m.joined_at else "—"),
            campo("Pontos de recrutamento", f"**{pontos}** pts"),
            campo("Cargos", ", ".join(cargos[:15]) if cargos else "*Nenhum*"),
        ]
        if is_staff(interaction.user):
            avisos = await self.bot.db.count_warns(g.id, m.id)
            black = await self.bot.db.get_blacklist(g.id, m.id)
            campos.append(campo("Advertências", f"**{avisos}**"))
            campos.append(campo("Blacklist", "sim" if black is not None else "não"))
        await mostrar(interaction, panel("Informações do membro", "\n\n".join(campos), thumb=m.display_avatar.url))

    # ---------- /serverinfo ----------
    @app_commands.command(name="serverinfo", description="Mostra as informações do servidor")
    @app_commands.guild_only()
    async def serverinfo(self, interaction: discord.Interaction):
        g = interaction.guild
        campos = [
            campo("Nome", f"**{g.name}**"),
            campo("Dono", f"<@{g.owner_id}>"),
            campo("Criado", f"{discord.utils.format_dt(g.created_at, 'D')} *({discord.utils.format_dt(g.created_at, 'R')})*"),
            campo("Membros", f"**{g.member_count}**"),
            campo("Canais", f"**{len(g.text_channels)}** de texto · **{len(g.voice_channels)}** de voz"),
            campo("Cargos", f"**{len(g.roles) - 1}**"),
            campo("Impulsos", f"**{g.premium_subscription_count}** (nível {g.premium_tier})"),
            campo("ID", f"`{g.id}`"),
        ]
        await mostrar(interaction, panel("Informações do servidor", "\n\n".join(campos), thumb=g.icon.url if g.icon else None))

    # ---------- /avatar ----------
    @app_commands.command(name="avatar", description="Mostra o avatar de um membro")
    @app_commands.describe(usuario="Membro (padrão: você)")
    async def avatar(self, interaction: discord.Interaction, usuario: discord.Member | None = None):
        m = usuario or interaction.user
        url = m.display_avatar.replace(size=1024, static_format="png").url
        corpo = f"{m.mention} · `{m.name}`\n\n[Abrir em tamanho grande]({url})"
        await mostrar(interaction, panel("Avatar", corpo, thumb=url))

    # ---------- advertências ----------
    @app_commands.command(name="advertir", description="Registra uma advertência para um membro")
    @app_commands.describe(usuario="Membro", motivo="Motivo da advertência")
    @app_commands.guild_only()
    @staff()
    async def advertir(self, interaction: discord.Interaction, usuario: discord.Member, motivo: str):
        if err := hierarchy_error(interaction, usuario):
            return await reply(interaction, "Não foi possível", err)
        g = interaction.guild
        wid = await self.bot.db.add_warn(g.id, usuario.id, interaction.user.id, motivo)
        total = await self.bot.db.count_warns(g.id, usuario.id)
        try:
            await usuario.send(
                view=panel("Você recebeu uma advertência", f"**Servidor:** {g.name}\n**Motivo:** {motivo}\n**Total:** {total}", timeout=None)
            )
            dm = "O membro foi avisado por mensagem privada."
        except discord.HTTPException:
            dm = "Não consegui avisar por mensagem privada (DM fechada)."
        await send_log(
            self.bot, g, "moderacao", "Advertência",
            [
                pessoa("Moderador", interaction.user), pessoa("Membro", usuario),
                campo("Advertência", f"`#{wid}`"), campo("Total do membro", f"**{total}**"), bloco("Motivo", motivo),
            ],
            thumb=usuario.display_avatar.url,
        )
        await reply(interaction, "Advertência registrada", f"{usuario.mention} agora tem **{total}** advertência(s).\n-# {dm}")

    @app_commands.command(name="advertencias", description="Lista as advertências de um membro")
    @app_commands.describe(usuario="Membro")
    @app_commands.guild_only()
    @staff()
    async def advertencias(self, interaction: discord.Interaction, usuario: discord.Member):
        avisos = await self.bot.db.list_warns(interaction.guild.id, usuario.id)
        if not avisos:
            return await reply(interaction, "Advertências", f"{usuario.mention} não tem advertências.")
        linhas = []
        for wid, autor, motivo, criado in avisos[:10]:
            linhas.append(f"**#{wid}** · por <@{autor}> · *{criado[:10]}*\n> {motivo or '—'}")
        extra = f"\n\n-# Mostrando 10 de {len(avisos)}." if len(avisos) > 10 else ""
        await reply(interaction, f"Advertências de {usuario.display_name}", "\n\n".join(linhas) + extra)

    @app_commands.command(name="removeradvertencia", description="Remove uma advertência pelo número")
    @app_commands.describe(numero="Número da advertência (aparece em /advertencias)")
    @app_commands.guild_only()
    @staff()
    async def removeradvertencia(self, interaction: discord.Interaction, numero: int):
        g = interaction.guild
        row = await self.bot.db.remove_warn(g.id, numero)
        if not row:
            return await reply(interaction, "Não encontrada", f"Não existe a advertência `#{numero}`.")
        uid, motivo = row
        await send_log(
            self.bot, g, "moderacao", "Advertência removida",
            [pessoa("Moderador", interaction.user), campo("Membro", f"<@{uid}> · `{uid}`"), campo("Advertência", f"`#{numero}`"), bloco("Motivo original", motivo)],
            thumb=interaction.user.display_avatar.url,
        )
        await reply(interaction, "Advertência removida", f"A advertência `#{numero}` foi removida.")

    # ---------- /limpar ----------
    @app_commands.command(name="limpar", description="Apaga mensagens do canal")
    @app_commands.describe(quantidade="Quantas mensagens verificar (1 a 100)", usuario="Apagar só as mensagens deste membro")
    @app_commands.guild_only()
    @staff()
    async def limpar(
        self, interaction: discord.Interaction, quantidade: app_commands.Range[int, 1, 100], usuario: discord.Member | None = None
    ):
        canal = interaction.channel
        if not hasattr(canal, "purge"):
            return await reply(interaction, "Canal inválido", "Use em um canal de texto.")
        await interaction.response.defer(ephemeral=True)
        self.bot.silence(f"purge:{canal.id}")
        try:
            apagadas = await canal.purge(
                limit=quantidade,
                check=(lambda m: m.author.id == usuario.id) if usuario else None,
                reason=f"/limpar por {interaction.user}",
            )
        except discord.HTTPException as e:
            return await interaction.followup.send(view=panel("Erro", f"Não consegui apagar: {e}"), ephemeral=True)
        campos = [pessoa("Moderador", interaction.user), campo("Canal", f"{canal.mention} · `#{canal.name}`"), campo("Apagadas", f"**{len(apagadas)}**")]
        if usuario:
            campos.append(pessoa("Filtrado por membro", usuario))
        await send_log(self.bot, interaction.guild, "moderacao", "Limpeza de mensagens", campos, thumb=interaction.user.display_avatar.url)
        await interaction.followup.send(view=panel("Limpeza concluída", f"**{len(apagadas)}** mensagem(ns) apagada(s)."), ephemeral=True)

    # ---------- /slowmode ----------
    @app_commands.command(name="slowmode", description="Define o modo lento de um canal")
    @app_commands.describe(segundos="Segundos entre mensagens (0 desliga)", canal="Canal (padrão: o atual)")
    @app_commands.guild_only()
    @staff()
    async def slowmode(
        self, interaction: discord.Interaction, segundos: app_commands.Range[int, 0, 21600], canal: discord.TextChannel | None = None
    ):
        canal = canal or interaction.channel
        if not isinstance(canal, discord.TextChannel):
            return await reply(interaction, "Canal inválido", "Use em um canal de texto ou escolha um.")
        try:
            await canal.edit(slowmode_delay=segundos, reason=f"/slowmode por {interaction.user}")
        except discord.HTTPException as e:
            return await reply(interaction, "Erro", f"Não consegui alterar: {e}")
        await send_log(
            self.bot, interaction.guild, "moderacao", "Modo lento alterado",
            [pessoa("Moderador", interaction.user), campo("Canal", f"{canal.mention} · `#{canal.name}`"), campo("Intervalo", f"**{segundos}s**" if segundos else "desligado")],
            thumb=interaction.user.display_avatar.url,
        )
        await reply(interaction, "Modo lento", f"{canal.mention}: " + (f"**{segundos}s** entre mensagens." if segundos else "desligado."))

    # ---------- /nick ----------
    @app_commands.command(name="nick", description="Altera o apelido de um membro")
    @app_commands.describe(usuario="Membro", novo_nome="Novo apelido (vazio remove)")
    @app_commands.guild_only()
    @staff()
    async def nick(self, interaction: discord.Interaction, usuario: discord.Member, novo_nome: str | None = None):
        if err := hierarchy_error(interaction, usuario):
            return await reply(interaction, "Não foi possível", err)
        try:
            await usuario.edit(nick=novo_nome[:32] if novo_nome else None, reason=f"/nick por {interaction.user}")
        except discord.HTTPException as e:
            return await reply(interaction, "Erro", f"Não consegui alterar o apelido: {e}")
        await reply(interaction, "Apelido alterado", f"{usuario.mention}: " + (f"`{novo_nome[:32]}`" if novo_nome else "apelido removido."))

    # ---------- /zerarrank ----------
    @app_commands.command(name="zerarrank", description="Zera a pontuação de todos os recrutadores")
    @app_commands.guild_only()
    @staff()
    async def zerarrank(self, interaction: discord.Interaction):
        if not interaction.user.guild_permissions.administrator:
            return await reply(interaction, "Sem permissão", "Só administradores podem zerar o rank.")
        g = interaction.guild
        total = len(await self.bot.db.ranking(g.id))

        async def action():
            await self.bot.db.zerar_pontos(g.id)
            rank = self.bot.get_cog("Rank")
            if rank:
                await rank._atualizar_guild(g)
            await send_log(
                self.bot, g, "pontos", "Rank zerado",
                [pessoa("Moderador", interaction.user), campo("Pessoas zeradas", f"**{total}**")],
                thumb=interaction.user.display_avatar.url,
            )
            return f"Rank zerado. **{total}** pessoa(s) voltaram a 0 pontos."

        await confirm(
            interaction, "Zerar o rank de recrutamento",
            f"Isso apaga a pontuação de **{total}** pessoa(s). **Não dá para desfazer.**", action,
        )


async def setup(bot):
    await bot.add_cog(Extras(bot))
