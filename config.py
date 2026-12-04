import os

import discord
from dotenv import load_dotenv

load_dotenv()

TOKEN = os.getenv("DISCORD_TOKEN", "")
GUILD_ID = os.getenv("GUILD_ID", "").strip()
STAFF_ROLE_IDS = {
    int(x) for x in os.getenv("STAFF_ROLE_IDS", "").replace(" ", "").split(",") if x.isdigit()
}
DB_PATH = os.getenv("DB_PATH", "data/bot.db")

# Cor dos painéis: sem cor por padrão (COR=dourado para ligar o dourado)
ACCENT = discord.Colour(0xD4AF37) if os.getenv("COR", "nenhuma").lower() == "dourado" else None

LOG_CATEGORIAS = {
    "membros": "Entrada, saída, apelido, avatar, nome e impulsos",
    "call": "Entrada, saída, troca de call, mute, transmissão e câmera",
    "moderacao": "Ban, kick, mute, advertência, lock, blacklist e limpeza",
    "mensagens": "Mensagens editadas, apagadas e apagadas em massa",
    "cargos": "Cargos dados/removidos e cargos criados/editados/apagados",
    "canais": "Canais e tópicos criados, editados e apagados",
    "servidor": "Alterações do servidor, emojis e webhooks",
    "convites": "Convites criados e apagados",
    "pontos": "Pontuação, patentes e rank",
    "verificacao": "Verificações aprovadas e recusadas",
    "comandos": "Todos os comandos usados no bot",
}

LOG_ROTULOS = {
    "membros": "Membros",
    "call": "Chamadas de voz",
    "moderacao": "Moderação",
    "mensagens": "Mensagens",
    "cargos": "Cargos",
    "canais": "Canais",
    "servidor": "Servidor",
    "convites": "Convites",
    "pontos": "Pontuação e rank",
    "verificacao": "Verificação",
    "comandos": "Comandos",
}
