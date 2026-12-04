"""Helpers para painéis em Components V2 (LayoutView + Container)."""
import discord

from config import ACCENT


def cut(text: str, n: int = 3000) -> str:
    return text if len(text) <= n else text[: n - 3] + "..."


def fu(user) -> str:
    """Menção + ID, em uma linha."""
    return f"{user.mention} (`{user.id}`)"


# ---------- campos dos logs (sem emoji, só formatação) ----------
def pessoa(nome: str, user) -> str:
    if user is None:
        return f"**{nome}**\n*Desconhecido*"
    return f"**{nome}**\n{user.mention} · `{user.name}`\n-# ID: {user.id}"


def campo(nome: str, valor) -> str:
    return f"**{nome}** — {valor}"


def bloco(nome: str, texto: str | None) -> str:
    texto = cut((texto or "—").replace("```", "'''"), 900)
    return f"**{nome}**\n```\n{texto}\n```"


def citacao(nome: str, texto: str | None) -> str:
    texto = cut((texto or "—").strip() or "—", 900)
    return f"**{nome}**\n" + "\n".join(f"> {linha}" for linha in texto.splitlines())


def botao(label: str, custom_id: str, style=discord.ButtonStyle.secondary) -> discord.ui.Button:
    return discord.ui.Button(label=label, custom_id=custom_id, style=style)


# ---------- painéis ----------
def _sep(visible=True):
    return discord.ui.Separator(visible=visible, spacing=discord.SeparatorSpacing.small)


def panel(title: str, body: str = "", *, buttons=None, timeout: float | None = 120, thumb: str | None = None):
    view = discord.ui.LayoutView(timeout=timeout)
    titulo = discord.ui.TextDisplay(f"## {title.strip(' |')}")
    items: list[discord.ui.Item] = []
    if thumb:
        textos = [titulo] + ([discord.ui.TextDisplay(cut(body))] if body else [])
        items.append(discord.ui.Section(*textos, accessory=discord.ui.Thumbnail(thumb)))
    else:
        items.append(titulo)
        if body:
            items += [_sep(), discord.ui.TextDisplay(cut(body))]
    if buttons:
        items += [_sep(False), discord.ui.ActionRow(*buttons)]
    view.add_item(discord.ui.Container(*items, accent_colour=ACCENT))
    return view


def log_panel(titulo: str, campos: list[str], *, guild: discord.Guild, thumb: str | None = None, botoes=None, rotulo=None):
    """Painel de log: título + categoria, foto de perfil, campos, data/servidor e ações."""
    view = discord.ui.LayoutView(timeout=None)
    cab = [discord.ui.TextDisplay(f"## {titulo.strip(' |')}")]
    if rotulo:
        cab.append(discord.ui.TextDisplay(f"-# {rotulo}  ·  registro automático"))
    items: list[discord.ui.Item] = []
    if thumb:
        items.append(discord.ui.Section(*cab, accessory=discord.ui.Thumbnail(thumb)))
    else:
        items.extend(cab)
    items += [_sep(), discord.ui.TextDisplay(cut("\n\n".join(campos), 2800)), _sep()]
    items.append(discord.ui.TextDisplay(f"-# {discord.utils.format_dt(discord.utils.utcnow(), 'F')}  ·  {guild.name}"))
    if botoes:
        items += [discord.ui.TextDisplay("**Ações**"), discord.ui.ActionRow(*botoes)]
    view.add_item(discord.ui.Container(*items, accent_colour=ACCENT))
    return view


async def reply(interaction: discord.Interaction, title: str, body: str = ""):
    """Resposta simples, visível só para quem usou o comando."""
    await interaction.response.send_message(
        view=panel(title, body), ephemeral=True, allowed_mentions=discord.AllowedMentions.none()
    )


async def confirm(interaction: discord.Interaction, title: str, body: str, action):
    """Painel com Aplicar / Cancelar. `action` é uma coroutine que devolve o texto do resultado."""
    owner_id = interaction.user.id
    ok = discord.ui.Button(label="Aplicar", style=discord.ButtonStyle.success)
    no = discord.ui.Button(label="Cancelar", style=discord.ButtonStyle.secondary)
    view = panel(title, body, buttons=[ok, no])

    async def guard(i: discord.Interaction) -> bool:
        if i.user.id != owner_id:
            await i.response.send_message("Este painel não é seu.", ephemeral=True)
            return False
        return True

    async def on_ok(i: discord.Interaction):
        if not await guard(i):
            return
        await i.response.defer()
        try:
            result = await action()
        except discord.Forbidden:
            result = "Não tenho permissão para isso. Verifique meu cargo e minhas permissões."
        except discord.HTTPException as e:
            result = f"Erro do Discord: {e}"
        view.stop()
        await i.edit_original_response(view=panel(title, result))

    async def on_no(i: discord.Interaction):
        if not await guard(i):
            return
        view.stop()
        await i.response.edit_message(view=panel(title, "Ação cancelada."))

    ok.callback = on_ok
    no.callback = on_no
    await interaction.response.send_message(view=view, ephemeral=True)
