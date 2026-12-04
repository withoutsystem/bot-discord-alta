import asyncio
import re
from datetime import timedelta

import discord
from discord import app_commands
from discord.ext import commands

from config import LOG_CATEGORIAS, STAFF_ROLE_IDS
from utils.checks import staff
from utils.logger import find_audit, send_log
from utils.ui import bloco, botao, campo, citacao, cut, panel, pessoa, reply

CATEGORIAS_CHOICES = [app_commands.Choice(name=f"{k} — {v}", value=k) for k, v in LOG_CATEGORIAS.items()]


def fmt(dt, estilo="F") -> str:
    return discord.utils.format_dt(dt, estilo)


TIPOS_CANAL = {
    "text": "Texto", "voice": "Voz", "category": "Categoria", "news": "Anúncios",
    "stage_voice": "Palco", "forum": "Fórum", "media": "Mídia",
}


def tipo_canal(c) -> str:
    return TIPOS_CANAL.get(str(c.type), str(c.type))


def perms_diff(antes: discord.Permissions, depois: discord.Permissions):
    add = [n.replace("_", " ") for (n, a), (_, d) in zip(antes, depois) if not a and d]
    rem = [n.replace("_", " ") for (n, a), (_, d) in zip(antes, depois) if a and not d]
    return add, rem


def icone(guild):
    return guild.icon.url if guild.icon else None


def dur(td) -> str:
    s = int(td.total_seconds())
    h, r = divmod(s, 3600)
    m, s = divmod(r, 60)
    return (f"{h}h " if h else "") + (f"{m}min " if (m or h) else "") + f"{s}s"


OK = discord.ButtonStyle.success


class Logs(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        self._voz: dict[tuple[int, int], object] = {}  # (guild, user) -> hora que entrou na call

    async def _autor(self, guild, acoes, alvo_id):
        """Autor de uma alteração, lido do Registro de Auditoria. Devolve a entrada ou None."""
        for acao in acoes:
            e = await find_audit(guild, acao, alvo_id)
            if e:
                return e
        return None

    def _do_bot(self, entrada) -> bool:
        return bool(entrada and entrada.user and entrada.user.id == self.bot.user.id)

    async def _criar_logs(self, guild: discord.Guild, categoria_id: str, atualizar: bool) -> tuple[bool, str]:
        """Cria/atualiza os canais de log. Devolve (id_valido, texto)."""
        digitos = re.sub(r"\D", "", categoria_id)
        cat = guild.get_channel(int(digitos)) if digitos else None
        if not isinstance(cat, discord.CategoryChannel):
            return False, (
                "Não achei uma **categoria** com esse ID. Ative o Modo Desenvolvedor, clique com o botão "
                "direito na categoria e escolha *Copiar ID*."
            )

        # Canais privados: só staff e o bot enxergam; ninguém escreve além do bot.
        overwrites = {
            guild.default_role: discord.PermissionOverwrite(view_channel=False),
            guild.me: discord.PermissionOverwrite(
                view_channel=True, send_messages=True, read_message_history=True, embed_links=True
            ),
        }
        for rid in STAFF_ROLE_IDS:
            role = guild.get_role(rid)
            if role:
                overwrites[role] = discord.PermissionOverwrite(
                    view_channel=True, read_message_history=True, send_messages=False
                )

        linhas = []
        try:
            for chave, descricao in LOG_CATEGORIAS.items():
                nome = f"log-{chave}"
                topico = f"Logs automáticos: {descricao}."
                canal = None
                salvo = await self.bot.db.get_log_channel(guild.id, chave)
                if salvo:
                    canal = guild.get_channel(salvo)
                if not isinstance(canal, discord.TextChannel):
                    canal = discord.utils.get(cat.text_channels, name=nome)

                if canal is None:
                    canal = await guild.create_text_channel(
                        nome, category=cat, topic=topico, overwrites=overwrites, reason="Criação automática de logs"
                    )
                    await canal.send(
                        view=panel(f"Log de {chave}", descricao, timeout=None),
                        allowed_mentions=discord.AllowedMentions.none(),
                    )
                    estado = "criado"
                elif atualizar:
                    await canal.edit(
                        name=nome, topic=topico, category=cat, overwrites=overwrites, reason="Atualização de logs"
                    )
                    estado = "atualizado"
                else:
                    estado = "já existia (mantido)"
                await self.bot.db.set_log_channel(guild.id, chave, canal.id)
                linhas.append(f"{canal.mention} — {estado}")
        except discord.Forbidden:
            linhas.append(" Não tenho permissão **Gerenciar Canais**. Dê essa permissão ao meu cargo e tente de novo.")
        except discord.HTTPException as e:
            linhas.append(f" Erro do Discord: {e}")
        return True, "\n".join(linhas)

    async def _painel_logs(self, interaction: discord.Interaction, atualizar: bool):
        owner = interaction.user.id
        verbo = "Atualizar" if atualizar else "Criar"
        auto = discord.ui.Button(label=f"{verbo} automaticamente", style=discord.ButtonStyle.success)
        botoes = [auto]
        manual = None
        if not atualizar:
            manual = discord.ui.Button(label="Criar manual", style=discord.ButtonStyle.secondary)
            botoes.append(manual)
        view = panel(
            "Logs do servidor",
            "**Automático:** o bot cria todos os canais de log dentro de uma categoria e já liga cada log no seu canal.\n"
            "**Manual:** você cria os canais e escolhe qual log vai em qual." if not atualizar else
            "O bot recria os canais que faltam e corrige nome, categoria e permissões dos que já existem.",
            buttons=botoes,
        )

        async def guard(i: discord.Interaction) -> bool:
            if i.user.id != owner:
                await i.response.send_message("Este painel não é seu.", ephemeral=True)
                return False
            return True

        async def on_auto(i: discord.Interaction):
            if not await guard(i):
                return
            view.stop()
            await i.response.edit_message(
                view=panel(
                    "Envie o ID da categoria",
                    "Envie aqui no chat o **ID da categoria** onde os logs serão criados.\n-# Você tem 90 segundos.",
                )
            )
            for _ in range(3):
                try:
                    msg = await self.bot.wait_for(
                        "message",
                        timeout=90,
                        check=lambda m: m.author.id == owner and m.channel.id == i.channel_id,
                    )
                except asyncio.TimeoutError:
                    return await i.edit_original_response(
                        view=panel("Tempo esgotado", "Use o comando de novo para recomeçar.")
                    )
                try:
                    await msg.delete()
                except discord.HTTPException:
                    pass
                await i.edit_original_response(view=panel("Criando logs...", "Aguarde alguns segundos."))
                valido, texto = await self._criar_logs(i.guild, msg.content, atualizar)
                if valido:
                    titulo = "Logs atualizados" if atualizar else "Logs criados"
                    return await i.edit_original_response(view=panel(titulo, texto))
                await i.edit_original_response(view=panel("ID inválido", texto + "\n\nEnvie o ID de novo."))
            await i.edit_original_response(view=panel("Cancelado", "Muitas tentativas inválidas."))

        async def on_manual(i: discord.Interaction):
            if not await guard(i):
                return
            view.stop()
            tipos = ", ".join(f"`{k}`" for k in LOG_CATEGORIAS)
            await i.response.edit_message(
                view=panel(
                    "Criar manual",
                    "Crie os canais que quiser e ligue cada log com:\n"
                    "`/configlog categoria:<tipo> canal:<#canal>`\n\n"
                    "Ou mande todos os logs para um único canal:\n"
                    "`/configlogtodos canal:<#canal>`\n\n"
                    f"**Tipos:** {tipos}",
                )
            )

        auto.callback = on_auto
        if manual:
            manual.callback = on_manual
        await interaction.response.send_message(view=view, ephemeral=True)

    @app_commands.command(name="logscriar", description="Painel para criar os canais de log (automático ou manual)")
    @app_commands.guild_only()
    @staff()
    async def logs_criar(self, interaction: discord.Interaction):
        await self._painel_logs(interaction, atualizar=False)

    @app_commands.command(name="logsatualizar", description="Painel para atualizar os canais de log")
    @app_commands.guild_only()
    @staff()
    async def logs_atualizar(self, interaction: discord.Interaction):
        await self._painel_logs(interaction, atualizar=True)

    # ---------- /config log ----------
    @app_commands.command(name="configlog", description="Define o canal de uma categoria de log")
    @app_commands.guild_only()
    @app_commands.describe(categoria="Categoria de log", canal="Canal onde os logs serão enviados")
    @app_commands.choices(categoria=CATEGORIAS_CHOICES)
    @staff()
    async def config_log(
        self, interaction: discord.Interaction, categoria: app_commands.Choice[str], canal: discord.TextChannel
    ):
        await self.bot.db.set_log_channel(interaction.guild.id, categoria.value, canal.id)
        await reply(interaction, "Log configurado", f"**{categoria.value}** → {canal.mention}")

    @app_commands.command(name="configlogtodos", description="Envia todas as categorias de log para um único canal")
    @app_commands.guild_only()
    @app_commands.describe(canal="Canal dos logs")
    @staff()
    async def config_log_todos(self, interaction: discord.Interaction, canal: discord.TextChannel):
        for cat in LOG_CATEGORIAS:
            await self.bot.db.set_log_channel(interaction.guild.id, cat, canal.id)
        await reply(interaction, "Logs configurados", f"Todas as categorias → {canal.mention}")

    # ================= MEMBROS =================
    @commands.Cog.listener()
    async def on_member_join(self, member: discord.Member):
        if await self.bot.db.get_blacklist(member.guild.id, member.id) is not None:
            return  # o log da blacklist já cobre essa entrada
        await send_log(
            self.bot, member.guild, "membros", "Entrou no servidor",
            [
                pessoa("Membro", member),
                campo("Conta criada", f"{fmt(member.created_at)} *({fmt(member.created_at, 'R')})*"),
                campo("Total de membros", f"**{member.guild.member_count}**"),
                campo("Tipo de conta", "Bot" if member.bot else "Usuário"),
            ],
            thumb=member.display_avatar.url,
        )

    @commands.Cog.listener()
    async def on_member_remove(self, member: discord.Member):
        if self.bot.is_silenced(f"leave:{member.id}"):
            return
        kick = await find_audit(member.guild, discord.AuditLogAction.kick, member.id)
        if kick:
            if self._do_bot(kick):
                return
            await send_log(
                self.bot, member.guild, "moderacao", "Expulso manualmente",
                [pessoa("Moderador", kick.user), pessoa("Membro", member), bloco("Motivo", kick.reason or "Não informado")],
                thumb=member.display_avatar.url,
            )
            return
        roles = [r.mention for r in reversed(member.roles) if not r.is_default()]
        campos = [pessoa("Membro", member)]
        if member.joined_at:
            campos.append(campo("Entrou", f"{fmt(member.joined_at)} *({fmt(member.joined_at, 'R')})*"))
        campos.append(campo("Total de membros", f"**{member.guild.member_count}**"))
        campos.append(campo("Cargos", ", ".join(roles[:15]) if roles else "*Nenhum*"))
        await send_log(self.bot, member.guild, "membros", "Saiu do servidor", campos, thumb=member.display_avatar.url)

    @commands.Cog.listener()
    async def on_member_ban(self, guild: discord.Guild, user: discord.User):
        if self.bot.is_silenced(f"ban:{user.id}"):
            return
        e = await find_audit(guild, discord.AuditLogAction.ban, user.id)
        if self._do_bot(e):
            return
        await send_log(
            self.bot, guild, "moderacao", "Banido manualmente",
            [pessoa("Moderador", e.user if e else None), pessoa("Membro", user), bloco("Motivo", (e.reason if e else None) or "Não informado")],
            thumb=user.display_avatar.url,
            botoes=[botao("Remover Banimento", f"log:unban:{user.id}", OK), botao("Adicionar à blacklist", f"log:blacklist:{user.id}")],
        )

    @commands.Cog.listener()
    async def on_member_unban(self, guild: discord.Guild, user: discord.User):
        if self.bot.is_silenced(f"unban:{user.id}"):
            return
        e = await find_audit(guild, discord.AuditLogAction.unban, user.id)
        if self._do_bot(e):
            return
        await send_log(
            self.bot, guild, "moderacao", "Desbanido manualmente",
            [pessoa("Moderador", e.user if e else None), pessoa("Membro", user), bloco("Motivo", (e.reason if e else None) or "Não informado")],
            thumb=user.display_avatar.url,
        )

    @commands.Cog.listener()
    async def on_member_update(self, before: discord.Member, after: discord.Member):
        guild = after.guild
        thumb = after.display_avatar.url

        # mute / unmute (timeout)
        if before.timed_out_until != after.timed_out_until and not self.bot.is_silenced(f"mute:{after.id}"):
            e = await find_audit(guild, discord.AuditLogAction.member_update, after.id)
            autor = e.user if e and e.user else None
            motivo = (e.reason if e else None) or "Não informado"
            if self._do_bot(e):
                pass
            elif after.timed_out_until and after.timed_out_until > discord.utils.utcnow():
                await send_log(
                    self.bot, guild, "moderacao", "Mutado manualmente",
                    [
                        pessoa("Moderador", autor), pessoa("Membro", after),
                        campo("Até", f"{fmt(after.timed_out_until)} *({fmt(after.timed_out_until, 'R')})*"),
                        bloco("Motivo", motivo),
                    ],
                    thumb=thumb, botoes=[botao("Remover Mute", f"log:unmute:{after.id}", OK)],
                )
            elif before.timed_out_until:
                await send_log(
                    self.bot, guild, "moderacao", "Desmutado manualmente",
                    [pessoa("Moderador", autor), pessoa("Membro", after), bloco("Motivo", motivo)],
                    thumb=thumb,
                )

        # cargos do membro
        if before.roles != after.roles and not self.bot.is_silenced(f"role:{after.id}"):
            add, rem = set(after.roles) - set(before.roles), set(before.roles) - set(after.roles)
            if add or rem:
                e = await find_audit(guild, discord.AuditLogAction.member_role_update, after.id)
                if not self._do_bot(e):
                    titulo = "Cargos alterados" if add and rem else ("Cargo adicionado" if add else "Cargo removido")
                    campos = [pessoa("Moderador", e.user if e else None), pessoa("Membro", after)]
                    if add:
                        campos.append(campo("Adicionados", ", ".join(r.mention for r in add)))
                    if rem:
                        campos.append(campo("Removidos", ", ".join(r.mention for r in rem)))
                    await send_log(self.bot, guild, "cargos", titulo, campos, thumb=thumb)

        # apelido
        if before.nick != after.nick:
            e = await find_audit(guild, discord.AuditLogAction.member_update, after.id)
            campos = [pessoa("Membro", after)]
            if e and e.user and e.user.id != after.id:
                campos.append(pessoa("Alterado por", e.user))
            campos += [bloco("Antes", before.nick or "—"), bloco("Depois", after.nick or "—")]
            await send_log(self.bot, guild, "membros", "Apelido alterado", campos, thumb=thumb)

        # impulso (boost)
        if before.premium_since != after.premium_since:
            comecou = after.premium_since is not None
            await send_log(
                self.bot, guild, "membros", "Impulsionou o servidor" if comecou else "Removeu o impulso",
                [pessoa("Membro", after), campo("Impulsos do servidor", f"**{guild.premium_subscription_count}**")],
                thumb=thumb,
            )

    @commands.Cog.listener()
    async def on_user_update(self, before: discord.User, after: discord.User):
        mudancas = []
        if before.name != after.name:
            mudancas.append(bloco("Nome de usuário antes", before.name))
            mudancas.append(bloco("Nome de usuário depois", after.name))
        if before.global_name != after.global_name:
            mudancas.append(bloco("Nome de exibição antes", before.global_name or "—"))
            mudancas.append(bloco("Nome de exibição depois", after.global_name or "—"))
        if before.avatar != after.avatar:
            mudancas.append(campo("Avatar", "*foto de perfil alterada (a nova aparece ao lado)*"))
        if not mudancas:
            return
        for g in self.bot.guilds:
            if g.get_member(after.id):
                await send_log(self.bot, g, "membros", "Perfil alterado", [pessoa("Membro", after), *mudancas], thumb=after.display_avatar.url)

    # ================= CALLS =================
    @commands.Cog.listener()
    async def on_voice_state_update(self, member: discord.Member, before: discord.VoiceState, after: discord.VoiceState):
        g = member.guild
        chave = (g.id, member.id)
        thumb = member.display_avatar.url

        def canal_txt(c):
            return f"{c.mention} · `{c.name}`"

        if before.channel != after.channel:
            if before.channel is None:
                self._voz[chave] = discord.utils.utcnow()
                await send_log(
                    self.bot, g, "call", "Entrou na call",
                    [pessoa("Membro", member), campo("Canal", canal_txt(after.channel)), campo("Pessoas na call agora", f"**{len(after.channel.members)}**")],
                    thumb=thumb,
                )
            elif after.channel is None:
                entrou = self._voz.pop(chave, None)
                campos = [pessoa("Membro", member), campo("Canal", canal_txt(before.channel))]
                if entrou:
                    campos.append(campo("Tempo na call", f"**{dur(discord.utils.utcnow() - entrou)}**"))
                await send_log(self.bot, g, "call", "Saiu da call", campos, thumb=thumb)
            else:
                await send_log(
                    self.bot, g, "call", "Trocou de call",
                    [pessoa("Membro", member), campo("De", canal_txt(before.channel)), campo("Para", canal_txt(after.channel))],
                    thumb=thumb,
                )

        canal = after.channel or before.channel
        if not canal:
            return
        base = [pessoa("Membro", member), campo("Canal", canal_txt(canal))]
        if before.mute != after.mute:
            await send_log(self.bot, g, "call", "Mutado na call (servidor)" if after.mute else "Desmutado na call (servidor)", base, thumb=thumb)
        if before.deaf != after.deaf:
            await send_log(self.bot, g, "call", "Ensurdecido na call (servidor)" if after.deaf else "Desensurdecido na call (servidor)", base, thumb=thumb)
        if before.self_stream != after.self_stream:
            await send_log(self.bot, g, "call", "Iniciou transmissão" if after.self_stream else "Parou a transmissão", base, thumb=thumb)
        if before.self_video != after.self_video:
            await send_log(self.bot, g, "call", "Ligou a câmera" if after.self_video else "Desligou a câmera", base, thumb=thumb)

    # ================= MENSAGENS =================
    @commands.Cog.listener()
    async def on_message_delete(self, message: discord.Message):
        if not message.guild or message.author.bot:
            return
        campos = [
            pessoa("Autor", message.author),
            campo("Canal", f"{message.channel.mention} · `#{message.channel.name}`"),
            citacao("Conteúdo", message.content or "*(vazio ou só anexo)*"),
            campo("ID da mensagem", f"`{message.id}`"),
        ]
        if message.attachments:
            campos.append(campo("Anexos", "\n" + "\n".join(f"-# {a.url}" for a in message.attachments[:5])))
        await send_log(self.bot, message.guild, "mensagens", "Mensagem apagada", campos, thumb=message.author.display_avatar.url)

    @commands.Cog.listener()
    async def on_bulk_message_delete(self, messages: list[discord.Message]):
        if not messages or not messages[0].guild:
            return
        canal = messages[0].channel
        if self.bot.is_silenced(f"purge:{canal.id}"):
            return
        await send_log(
            self.bot, messages[0].guild, "mensagens", "Mensagens apagadas em massa",
            [campo("Canal", f"{canal.mention} · `#{canal.name}`"), campo("Quantidade", f"**{len(messages)}**")],
            thumb=icone(messages[0].guild),
        )

    @commands.Cog.listener()
    async def on_message_edit(self, before: discord.Message, after: discord.Message):
        if not after.guild or after.author.bot or before.content == after.content:
            return
        await send_log(
            self.bot, after.guild, "mensagens", "Mensagem editada",
            [
                pessoa("Autor", after.author),
                campo("Canal", f"{after.channel.mention} · `#{after.channel.name}` · [ir para a mensagem]({after.jump_url})"),
                citacao("Antes", before.content or "—"),
                citacao("Depois", after.content or "—"),
                campo("ID da mensagem", f"`{after.id}`"),
            ],
            thumb=after.author.display_avatar.url,
        )

    # ================= CANAIS =================
    @commands.Cog.listener()
    async def on_guild_channel_create(self, canal):
        e = await self._autor(canal.guild, [discord.AuditLogAction.channel_create], canal.id)
        if self._do_bot(e):
            return
        campos = [pessoa("Criado por", e.user if e else None), campo("Canal", f"{canal.mention} · `{canal.name}`"), campo("Tipo", tipo_canal(canal))]
        if canal.category:
            campos.append(campo("Categoria", f"`{canal.category.name}`"))
        await send_log(self.bot, canal.guild, "canais", "Canal criado", campos, thumb=icone(canal.guild))

    @commands.Cog.listener()
    async def on_guild_channel_delete(self, canal):
        e = await self._autor(canal.guild, [discord.AuditLogAction.channel_delete], canal.id)
        if self._do_bot(e):
            return
        campos = [pessoa("Apagado por", e.user if e else None), campo("Canal", f"`{canal.name}`"), campo("Tipo", tipo_canal(canal))]
        if canal.category:
            campos.append(campo("Categoria", f"`{canal.category.name}`"))
        await send_log(self.bot, canal.guild, "canais", "Canal apagado", campos, thumb=icone(canal.guild))

    @commands.Cog.listener()
    async def on_guild_channel_update(self, antes, depois):
        mud = []
        if antes.name != depois.name:
            mud.append(campo("Nome", f"`{antes.name}` → `{depois.name}`"))
        if getattr(antes, "topic", None) != getattr(depois, "topic", None):
            mud.append(campo("Tópico", f"`{getattr(antes, 'topic', None) or '—'}` → `{getattr(depois, 'topic', None) or '—'}`"))
        if getattr(antes, "slowmode_delay", 0) != getattr(depois, "slowmode_delay", 0):
            mud.append(campo("Modo lento", f"`{antes.slowmode_delay}s` → `{depois.slowmode_delay}s`"))
        if getattr(antes, "nsfw", None) != getattr(depois, "nsfw", None):
            mud.append(campo("Conteúdo sensível", "ativado" if depois.nsfw else "desativado"))
        if getattr(antes, "user_limit", None) != getattr(depois, "user_limit", None):
            mud.append(campo("Limite de usuários", f"`{antes.user_limit}` → `{depois.user_limit}`"))
        if antes.category != depois.category:
            mud.append(campo("Categoria", f"`{antes.category.name if antes.category else '—'}` → `{depois.category.name if depois.category else '—'}`"))
        if antes.overwrites != depois.overwrites:
            mud.append(campo("Permissões do canal", "*alteradas*"))
        if not mud:
            return
        acoes = [discord.AuditLogAction.channel_update, discord.AuditLogAction.overwrite_update,
                 discord.AuditLogAction.overwrite_create, discord.AuditLogAction.overwrite_delete]
        e = await self._autor(depois.guild, acoes, depois.id)
        if self._do_bot(e):
            return
        await send_log(
            self.bot, depois.guild, "canais", "Canal editado",
            [pessoa("Editado por", e.user if e else None), campo("Canal", f"{depois.mention} · `{depois.name}`"), *mud],
            thumb=icone(depois.guild),
        )

    @commands.Cog.listener()
    async def on_thread_create(self, thread: discord.Thread):
        await send_log(
            self.bot, thread.guild, "canais", "Tópico criado",
            [pessoa("Criado por", thread.owner) if thread.owner else campo("Criado por", "*desconhecido*"),
             campo("Tópico", f"{thread.mention} · `{thread.name}`"), campo("Canal", f"{thread.parent.mention}" if thread.parent else "—")],
            thumb=icone(thread.guild),
        )

    @commands.Cog.listener()
    async def on_thread_delete(self, thread: discord.Thread):
        await send_log(
            self.bot, thread.guild, "canais", "Tópico apagado",
            [campo("Tópico", f"`{thread.name}`"), campo("Canal", f"{thread.parent.mention}" if thread.parent else "—")],
            thumb=icone(thread.guild),
        )

    # ================= CARGOS (do servidor) =================
    @commands.Cog.listener()
    async def on_guild_role_create(self, role: discord.Role):
        e = await self._autor(role.guild, [discord.AuditLogAction.role_create], role.id)
        if self._do_bot(e):
            return
        await send_log(self.bot, role.guild, "cargos", "Cargo criado", [pessoa("Criado por", e.user if e else None), campo("Cargo", f"{role.mention} · `{role.name}`"), campo("ID", f"`{role.id}`")], thumb=icone(role.guild))

    @commands.Cog.listener()
    async def on_guild_role_delete(self, role: discord.Role):
        e = await self._autor(role.guild, [discord.AuditLogAction.role_delete], role.id)
        if self._do_bot(e):
            return
        await send_log(self.bot, role.guild, "cargos", "Cargo apagado", [pessoa("Apagado por", e.user if e else None), campo("Cargo", f"`{role.name}`"), campo("ID", f"`{role.id}`")], thumb=icone(role.guild))

    @commands.Cog.listener()
    async def on_guild_role_update(self, antes: discord.Role, depois: discord.Role):
        mud = []
        if antes.name != depois.name:
            mud.append(campo("Nome", f"`{antes.name}` → `{depois.name}`"))
        if antes.color != depois.color:
            mud.append(campo("Cor", f"`{antes.color}` → `{depois.color}`"))
        if antes.hoist != depois.hoist:
            mud.append(campo("Separado na lista", "sim" if depois.hoist else "não"))
        if antes.mentionable != depois.mentionable:
            mud.append(campo("Mencionável", "sim" if depois.mentionable else "não"))
        add, rem = perms_diff(antes.permissions, depois.permissions)
        if add:
            mud.append(campo("Permissões liberadas", ", ".join(f"`{p}`" for p in add[:15])))
        if rem:
            mud.append(campo("Permissões removidas", ", ".join(f"`{p}`" for p in rem[:15])))
        if not mud:
            return
        e = await self._autor(depois.guild, [discord.AuditLogAction.role_update], depois.id)
        if self._do_bot(e):
            return
        await send_log(self.bot, depois.guild, "cargos", "Cargo editado", [pessoa("Editado por", e.user if e else None), campo("Cargo", f"{depois.mention} · `{depois.name}`"), *mud], thumb=icone(depois.guild))

    # ================= SERVIDOR =================
    @commands.Cog.listener()
    async def on_guild_update(self, antes: discord.Guild, depois: discord.Guild):
        mud = []
        if antes.name != depois.name:
            mud.append(campo("Nome", f"`{antes.name}` → `{depois.name}`"))
        if antes.icon != depois.icon:
            mud.append(campo("Ícone", "*alterado (o novo aparece ao lado)*"))
        if antes.verification_level != depois.verification_level:
            mud.append(campo("Nível de verificação", f"`{antes.verification_level}` → `{depois.verification_level}`"))
        if antes.afk_channel != depois.afk_channel:
            mud.append(campo("Canal AFK", f"`{antes.afk_channel or '—'}` → `{depois.afk_channel or '—'}`"))
        if antes.owner_id != depois.owner_id:
            mud.append(campo("Dono", f"<@{antes.owner_id}> → <@{depois.owner_id}>"))
        if not mud:
            return
        e = await self._autor(depois, [discord.AuditLogAction.guild_update], depois.id)
        if self._do_bot(e):
            return
        await send_log(self.bot, depois, "servidor", "Servidor editado", [pessoa("Editado por", e.user if e else None), *mud], thumb=icone(depois))

    @commands.Cog.listener()
    async def on_guild_emojis_update(self, guild, antes, depois):
        ids_a, ids_d = {x.id for x in antes}, {x.id for x in depois}
        novos = [x for x in depois if x.id not in ids_a]
        fora = [x for x in antes if x.id not in ids_d]
        if not novos and not fora:
            return
        campos = []
        if novos:
            campos.append(campo("Emojis adicionados", ", ".join(f"`:{x.name}:`" for x in novos)))
        if fora:
            campos.append(campo("Emojis removidos", ", ".join(f"`:{x.name}:`" for x in fora)))
        await send_log(self.bot, guild, "servidor", "Emojis alterados", campos, thumb=novos[0].url if novos else icone(guild))

    @commands.Cog.listener()
    async def on_webhooks_update(self, canal):
        await send_log(self.bot, canal.guild, "servidor", "Webhooks alterados", [campo("Canal", f"{canal.mention} · `#{canal.name}`")], thumb=icone(canal.guild))

    # ================= CONVITES =================
    @commands.Cog.listener()
    async def on_invite_create(self, invite: discord.Invite):
        if not invite.guild:
            return
        expira = "Nunca" if not invite.max_age else f"em {dur(timedelta(seconds=invite.max_age))}"
        await send_log(
            self.bot, invite.guild, "convites", "Convite criado",
            [
                pessoa("Criado por", invite.inviter) if invite.inviter else campo("Criado por", "*desconhecido*"),
                campo("Código", f"`{invite.code}`"),
                campo("Canal", f"{invite.channel.mention}" if invite.channel else "—"),
                campo("Usos máximos", str(invite.max_uses) if invite.max_uses else "Ilimitado"),
                campo("Expira", expira),
            ],
            thumb=invite.inviter.display_avatar.url if invite.inviter else icone(invite.guild),
        )

    @commands.Cog.listener()
    async def on_invite_delete(self, invite: discord.Invite):
        if not invite.guild:
            return
        await send_log(
            self.bot, invite.guild, "convites", "Convite apagado",
            [campo("Código", f"`{invite.code}`"), campo("Canal", f"{invite.channel.mention}" if invite.channel else "—")],
            thumb=icone(invite.guild),
        )

    # ================= COMANDOS =================
    @commands.Cog.listener()
    async def on_app_command_completion(self, interaction: discord.Interaction, command):
        if not interaction.guild:
            return
        try:
            params = ", ".join(f"{k}={v}" for k, v in interaction.namespace)
        except Exception:
            params = ""
        campos = [
            pessoa("Usuário", interaction.user),
            campo("Comando", f"`/{command.qualified_name}`"),
            campo("Canal", f"{interaction.channel.mention}" if interaction.channel else "—"),
        ]
        if params:
            campos.append(bloco("Parâmetros", params))
        await send_log(self.bot, interaction.guild, "comandos", "Comando usado", campos, thumb=interaction.user.display_avatar.url)


async def setup(bot):
    await bot.add_cog(Logs(bot))
