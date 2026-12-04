import logging
import time

import discord
from discord import app_commands
from discord.ext import commands

from config import DB_PATH, GUILD_ID, TOKEN
from database import Database

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("familia-bot")

EXTENSIONS = ["cogs.moderacao", "cogs.gestao", "cogs.logs", "cogs.acoes", "cogs.rank", "cogs.verificacao", "cogs.extras"]


class FamiliaBot(commands.Bot):
    def __init__(self):
        intents = discord.Intents.default()
        intents.members = True          # entrada/saída e cargos (ligar no Developer Portal)
        intents.message_content = True  # conteúdo das mensagens nos logs (ligar no Developer Portal)
        super().__init__(command_prefix=commands.when_mentioned, intents=intents)
        self.db = Database(DB_PATH)
        self._silenced: dict[str, float] = {}

    # Marca ações já logadas pelos comandos, para o evento correspondente não duplicar o log.
    def silence(self, key: str, seconds: int = 20):
        self._silenced[key] = time.monotonic() + seconds

    def is_silenced(self, key: str) -> bool:
        exp = self._silenced.get(key)
        if exp is None:
            return False
        if exp < time.monotonic():
            del self._silenced[key]
            return False
        return True

    async def setup_hook(self):
        await self.db.connect()
        for ext in EXTENSIONS:
            await self.load_extension(ext)
        self.tree.on_error = self.on_tree_error
        if GUILD_ID.isdigit():
            guild = discord.Object(int(GUILD_ID))
            self.tree.copy_global_to(guild=guild)
            await self.tree.sync(guild=guild)
        else:
            await self.tree.sync()

    async def on_ready(self):
        log.info("Online como %s (%s)", self.user, self.user.id)

    async def on_tree_error(self, interaction: discord.Interaction, error: app_commands.AppCommandError):
        if isinstance(error, app_commands.CheckFailure):
            msg = "Você não tem permissão para usar este comando."
        else:
            log.exception("Erro em comando", exc_info=error)
            msg = "Ocorreu um erro ao executar o comando."
        if interaction.response.is_done():
            await interaction.followup.send(msg, ephemeral=True)
        else:
            await interaction.response.send_message(msg, ephemeral=True)

    async def close(self):
        await self.db.close()
        await super().close()


if __name__ == "__main__":
    if not TOKEN:
        raise SystemExit("Defina DISCORD_TOKEN no arquivo .env")
    FamiliaBot().run(TOKEN, log_handler=None)
