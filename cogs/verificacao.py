"""Verificação de recrutados: o recrutado manda um ponto, o verificador usa /verificar."""
import re

import discord
from discord import app_commands
from discord.ext import commands

from utils.checks import staff
from utils.logger import send_log
from utils.ui import bloco, campo, panel, pessoa, reply

SEM_PING = discord.AllowedMentions.none()


def parse_id(texto: str) -> int | None:
    digitos = re.sub(r"\D", "", texto)
    return int(digitos) if digitos else None


def verificador():
    """Só quem tem o cargo de verificador (ou Administrador) pode usar."""

    async def predicate(interaction: discord.Interaction) -> bool:
        m = interaction.user
        if not isinstance(m, discord.Member):
            return False
        if m.guild_permissions.administrator:
            return True
        cfg = await interaction.client.db.get_verificacao_config(interaction.guild.id)
        return bool(cfg.get("verificador")) and any(r.id == cfg["verificador"] for r in m.roles)

    return app_commands.check(predicate)


class MotivoRecusa(discord.ui.Modal, title="Recusar verificação"):
    motivo = discord.ui.TextInput(
        label="Motivo da recusa", style=discord.TextStyle.paragraph, max_length=300, default="Não informado"
    )

    def __init__(self, cog: "Verificacao", autor: discord.Member, membro: discord.Member, nome: str | None):
        super().__init__()
        self.cog, self.autor, self.membro, self.nome = cog, autor, membro, nome

    async def on_submit(self, interaction: discord.Interaction):
        motivo = str(self.motivo)
        guild = interaction.guild
        await self.cog.bot.db.add_verificacao(guild.id, self.membro.id, self.autor.id, "recusada", self.nome, motivo)
        await send_log(
            self.cog.bot, guild, "verificacao", "Verificação recusada",
            [pessoa("Verificador", self.autor), pessoa("Recrutado", self.membro), bloco("Motivo", motivo)],
            thumb=self.membro.display_avatar.url,
        )
        await interaction.response.edit_message(
            view=panel("Verificação recusada", f"{self.membro.mention} foi recusado.\n**Motivo:** {motivo}")
        )


class Verificacao(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    # ---------- /configverificacao ----------
    @app_commands.command(name="configverificacao", description="Define os cargos da verificação")
    @app_commands.describe(
        verificador="Cargo de quem pode verificar",
        equipe="Cargo de equipe de recrutamento (entregue ao verificar)",
        rec="Cargo /rec (entregue ao verificar)",
    )
    @app_commands.guild_only()
    @staff()
    async def configverificacao(
        self,
        interaction: discord.Interaction,
        verificador: discord.Role | None = None,
        equipe: discord.Role | None = None,
        rec: discord.Role | None = None,
    ):
        g = interaction.guild
        if verificador or equipe or rec:
            await self.bot.db.set_verificacao_config(
                g.id, verificador.id if verificador else None, equipe.id if equipe else None, rec.id if rec else None
            )
        cfg = await self.bot.db.get_verificacao_config(g.id)

        def mostra(chave):
            r = g.get_role(cfg.get(chave) or 0)
            return r.mention if r else "*não definido*"

        corpo = "\n\n".join(
            [
                campo("Verificador", mostra("verificador")),
                campo("Equipe de recrutamento", mostra("equipe")),
                campo("/rec", mostra("rec")),
            ]
        )
        await reply(interaction, "Configuração da verificação", corpo)

    # ---------- /verificar ----------
    @app_commands.command(name="verificar", description="Verifica um recrutado e entrega os cargos de recrutamento")
    @app_commands.describe(usuario_id="ID do recrutado", nome="Nome para colocar no apelido do recrutado (opcional)")
    @app_commands.guild_only()
    @verificador()
    async def verificar(self, interaction: discord.Interaction, usuario_id: str, nome: str | None = None):
        guild = interaction.guild
        uid = parse_id(usuario_id)
        if not uid:
            return await reply(interaction, "ID inválido", "Informe o ID numérico do recrutado.")
        membro = guild.get_member(uid)
        if membro is None:
            try:
                membro = await guild.fetch_member(uid)
            except discord.NotFound:
                return await reply(interaction, "Membro não encontrado", f"O ID `{uid}` não está neste servidor.")
        if membro.bot:
            return await reply(interaction, "Não foi possível", "Não dá para verificar um bot.")

        cfg = await self.bot.db.get_verificacao_config(guild.id)
        cargos = [r for r in (guild.get_role(cfg.get("equipe") or 0), guild.get_role(cfg.get("rec") or 0)) if r]
        if not cargos:
            return await reply(
                interaction, "Verificação não configurada", "Peça a um administrador para usar `/configverificacao`."
            )
        for r in cargos:
            if r >= guild.me.top_role or r.managed:
                return await reply(
                    interaction, "Não foi possível", f"Não consigo entregar {r.mention}. Suba o meu cargo acima dele."
                )

        faltam = [r for r in cargos if r not in membro.roles]
        corpo = "\n\n".join(
            [
                pessoa("Recrutado", membro),
                campo("Nome no apelido", f"`{nome}`" if nome else "*não será alterado*"),
                campo("Cargos que serão entregues", ", ".join(r.mention for r in cargos)),
                campo("Conta criada", discord.utils.format_dt(membro.created_at, "R")),
                "-# Confirme para aprovar ou recuse para registrar a recusa.",
            ]
        )
        ok = discord.ui.Button(label="Confirmar", style=discord.ButtonStyle.success)
        no = discord.ui.Button(label="Recusar", style=discord.ButtonStyle.danger)
        view = panel("Verificação de recrutado", corpo, buttons=[ok, no], timeout=300, thumb=membro.display_avatar.url)
        dono = interaction.user

        async def guarda(i: discord.Interaction) -> bool:
            if i.user.id != dono.id:
                await i.response.send_message("Este painel não é seu.", ephemeral=True)
                return False
            return True

        async def on_ok(i: discord.Interaction):
            if not await guarda(i):
                return
            await i.response.defer()
            avisos = []
            self.bot.silence(f"role:{membro.id}")
            try:
                if faltam:
                    await membro.add_roles(*faltam, reason=f"Verificado por {dono}")
            except discord.HTTPException as e:
                view.stop()
                return await i.edit_original_response(view=panel("Erro", f"Não consegui entregar os cargos: {e}"))
            if nome:
                try:
                    await membro.edit(nick=nome[:32], reason=f"Verificado por {dono}")
                except discord.HTTPException:
                    avisos.append("Não consegui alterar o apelido (cargo dele é maior que o meu).")
            await self.bot.db.add_verificacao(guild.id, membro.id, dono.id, "aprovada", nome)
            campos = [
                pessoa("Verificador", dono),
                pessoa("Recrutado", membro),
                campo("Nome definido", f"`{nome}`" if nome else "*não alterado*"),
                campo("Cargos entregues", ", ".join(r.mention for r in cargos)),
            ]
            await send_log(
                self.bot, guild, "verificacao", "Verificação aprovada", campos, thumb=membro.display_avatar.url
            )
            view.stop()
            texto = f"{membro.mention} foi verificado e recebeu: {', '.join(r.mention for r in cargos)}."
            if avisos:
                texto += "\n\n*" + " ".join(avisos) + "*"
            await i.edit_original_response(view=panel("Verificação aprovada", texto))

        async def on_no(i: discord.Interaction):
            if not await guarda(i):
                return
            view.stop()
            await i.response.send_modal(MotivoRecusa(self, dono, membro, nome))

        ok.callback, no.callback = on_ok, on_no
        await interaction.response.send_message(view=view, ephemeral=True, allowed_mentions=SEM_PING)


async def setup(bot):
    await bot.add_cog(Verificacao(bot))
