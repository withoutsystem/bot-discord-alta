"""Rank de recrutamento: painel fixo em um canal, atualizado a cada 5 minutos."""
import logging
import math

import discord
from discord import app_commands
from discord.ext import commands, tasks

from utils.checks import staff
from utils.ui import panel, reply

log = logging.getLogger("familia-bot.rank")

POR_PAGINA = 10
TITULO = " Rank de Recrutamento"
SEM_PING = discord.AllowedMentions.none()


def nome(guild: discord.Guild, uid: int) -> str:
    m = guild.get_member(uid)
    return discord.utils.escape_markdown(m.display_name) if m else f"<@{uid}>"


def total_paginas(ranking) -> int:
    return max(1, math.ceil(len(ranking) / POR_PAGINA))


def lista_pagina(guild: discord.Guild, ranking, pagina: int) -> str:
    ini = (pagina - 1) * POR_PAGINA
    linhas = []
    for i, (uid, pts) in enumerate(ranking[ini : ini + POR_PAGINA], start=ini):
        marca = f"**{i + 1}.**" if i < 3 else f"`{i + 1}.`"
        linhas.append(f"{marca} **{nome(guild, uid)}** — {pts} pts")
    return "\n".join(linhas) or "Ninguém pontuou ainda."


def painel_publico(guild: discord.Guild, ranking) -> discord.ui.LayoutView:
    paginas = total_paginas(ranking)
    agora = discord.utils.format_dt(discord.utils.utcnow(), "t")
    corpo = (
        f"{lista_pagina(guild, ranking, 1)}\n\n"
        f"-# Página 1/{paginas} • {len(ranking)} no rank\n"
        f"-#  O rank atualiza automaticamente a cada 5 minutos. Última atualização: {agora}"
    )
    botoes = [
        discord.ui.Button(label="◀", custom_id="rank:prev", style=discord.ButtonStyle.secondary, disabled=True),
        discord.ui.Button(label="▶", custom_id="rank:next", style=discord.ButtonStyle.secondary, disabled=paginas <= 1),
        discord.ui.Button(label="Meus pontos", custom_id="rank:me", style=discord.ButtonStyle.success),
    ]
    return panel(TITULO, corpo, buttons=botoes, timeout=None)


class Rank(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    async def cog_load(self):
        self.atualizar.start()

    async def cog_unload(self):
        self.atualizar.cancel()

    # ---------- atualização automática ----------
    @tasks.loop(minutes=5)
    async def atualizar(self):
        for guild_id, _, _ in await self.bot.db.list_rank_paineis():
            guild = self.bot.get_guild(guild_id)
            if guild:
                await self._atualizar_guild(guild)

    @atualizar.before_loop
    async def _antes(self):
        await self.bot.wait_until_ready()

    @atualizar.error
    async def _erro_loop(self, error):
        log.exception("Erro no loop do rank", exc_info=error)

    async def _atualizar_guild(self, guild: discord.Guild) -> bool:
        cfg = await self.bot.db.get_rank_painel(guild.id)
        if not cfg:
            return False
        canal_id, msg_id = cfg
        canal = guild.get_channel(canal_id)
        if not isinstance(canal, discord.TextChannel):
            return False
        view = painel_publico(guild, await self.bot.db.ranking(guild.id))
        try:
            await canal.get_partial_message(msg_id).edit(view=view, allowed_mentions=SEM_PING)
        except discord.NotFound:  # mensagem apagada: recria
            try:
                nova = await canal.send(view=view, allowed_mentions=SEM_PING)
                await self.bot.db.set_rank_painel(guild.id, canal.id, nova.id)
            except discord.HTTPException:
                return False
        except discord.HTTPException:
            return False
        return True

    # ---------- comandos ----------
    @app_commands.command(name="rankcanal", description="Define o canal do rank de recrutamento e envia o painel")
    @app_commands.describe(canal="Canal onde o painel do rank ficará")
    @app_commands.guild_only()
    @staff()
    async def rankcanal(self, interaction: discord.Interaction, canal: discord.TextChannel):
        guild = interaction.guild
        await interaction.response.defer(ephemeral=True)
        antigo = await self.bot.db.get_rank_painel(guild.id)
        if antigo:  # apaga o painel anterior
            velho = guild.get_channel(antigo[0])
            if isinstance(velho, discord.TextChannel):
                try:
                    await velho.get_partial_message(antigo[1]).delete()
                except discord.HTTPException:
                    pass
        try:
            msg = await canal.send(
                view=painel_publico(guild, await self.bot.db.ranking(guild.id)), allowed_mentions=SEM_PING
            )
        except discord.HTTPException as e:
            return await interaction.followup.send(
                view=panel("Erro", f"Não consegui enviar o painel em {canal.mention}: {e}"), ephemeral=True
            )
        await self.bot.db.set_rank_painel(guild.id, canal.id, msg.id)
        await interaction.followup.send(
            view=panel("Rank configurado", f"Painel enviado em {canal.mention}. Ele atualiza a cada 5 minutos."),
            ephemeral=True,
        )

    @app_commands.command(name="rankatualizar", description="Atualiza o painel do rank agora")
    @app_commands.guild_only()
    @staff()
    async def rankatualizar(self, interaction: discord.Interaction):
        await interaction.response.defer(ephemeral=True)
        ok = await self._atualizar_guild(interaction.guild)
        corpo = "Painel atualizado." if ok else "Não há painel configurado. Use `/rankcanal`."
        await interaction.followup.send(view=panel("Rank", corpo), ephemeral=True)

    # ---------- botões do painel (funcionam mesmo depois de reiniciar o bot) ----------
    @commands.Cog.listener()
    async def on_interaction(self, interaction: discord.Interaction):
        if interaction.type is not discord.InteractionType.component or not interaction.guild:
            return
        cid = (interaction.data or {}).get("custom_id", "")
        if cid == "rank:next":
            await self._pagina(interaction, 2, edit=False)
        elif cid == "rank:prev":
            await self._pagina(interaction, 1, edit=False)
        elif cid == "rank:me":
            await self._meus_pontos(interaction)

    async def _pagina(self, interaction: discord.Interaction, pagina: int, *, edit: bool):
        """Página navegável só para quem clicou (mensagem privada)."""
        guild = interaction.guild
        ranking = await self.bot.db.ranking(guild.id)
        paginas = total_paginas(ranking)
        pagina = max(1, min(pagina, paginas))
        dono = interaction.user.id

        ant = discord.ui.Button(label="◀", style=discord.ButtonStyle.secondary, disabled=pagina <= 1)
        prox = discord.ui.Button(label="▶", style=discord.ButtonStyle.secondary, disabled=pagina >= paginas)
        meus = discord.ui.Button(label="Meus pontos", style=discord.ButtonStyle.success)

        async def guarda(i: discord.Interaction) -> bool:
            if i.user.id != dono:
                await i.response.send_message("Esta lista não é sua.", ephemeral=True)
                return False
            return True

        async def on_ant(i: discord.Interaction):
            if await guarda(i):
                await self._pagina(i, pagina - 1, edit=True)

        async def on_prox(i: discord.Interaction):
            if await guarda(i):
                await self._pagina(i, pagina + 1, edit=True)

        async def on_meus(i: discord.Interaction):
            if await guarda(i):
                await self._meus_pontos(i)

        ant.callback, prox.callback, meus.callback = on_ant, on_prox, on_meus
        corpo = f"{lista_pagina(guild, ranking, pagina)}\n\n-# Página {pagina}/{paginas} • {len(ranking)} no rank"
        view = panel(TITULO, corpo, buttons=[ant, prox, meus], timeout=300)
        if edit:
            await interaction.response.edit_message(view=view)
        else:
            await interaction.response.send_message(view=view, ephemeral=True, allowed_mentions=SEM_PING)

    async def _meus_pontos(self, interaction: discord.Interaction):
        guild = interaction.guild
        ranking = await self.bot.db.ranking(guild.id)
        uid = interaction.user.id
        pos = next((i for i, (u, _) in enumerate(ranking) if u == uid), None)
        if pos is None:
            return await reply(interaction, " Meus pontos", "Você ainda não tem pontos no rank de recrutamento.")
        pts = ranking[pos][1]
        linhas = [f"**Seus pontos:** {pts}", f"**Posição:** #{pos + 1} de {len(ranking)}"]
        if pos == 0:
            linhas.append(" Você está em **1º lugar**!")
            if len(ranking) > 1:
                seg_uid, seg_pts = ranking[1]
                linhas.append(f"**Vantagem sobre {nome(guild, seg_uid)}:** {pts - seg_pts} pts")
        else:
            a_uid, a_pts = ranking[pos - 1]
            linhas.append(f"**Na sua frente:** {nome(guild, a_uid)} ({a_pts} pts)")
            linhas.append(f"**Faltam:** {a_pts - pts + 1} pts para passar {nome(guild, a_uid)}")
        await reply(interaction, " Meus pontos", "\n".join(linhas))


async def setup(bot):
    await bot.add_cog(Rank(bot))
