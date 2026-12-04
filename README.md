![Bot de Discord](image.png)
# Bot da Família — Recrutamento e MIG

Bot de Discord em Python (discord.py 2.6+), 100% slash commands, painéis em Components V2
(sem cor por padrão), pontuação/rank em SQLite e logs completos.

## 1. Criar o bot
1. Acesse https://discord.com/developers/applications → **New Application**.
2. Aba **Bot** → **Reset Token** e copie o token.
3. Na mesma aba, ligue **Server Members Intent** e **Message Content Intent**.
4. Aba **OAuth2 → URL Generator**: marque `bot` + `applications.commands`, permissão **Administrator**
   (ou: Ban, Kick, Moderate Members, Manage Roles, Move Members, View Audit Log, Send Messages).
5. Abra a URL gerada e adicione o bot ao servidor.
6. **Importante:** o cargo do bot precisa ficar *acima* dos cargos que ele vai dar/tirar e dos membros que ele vai moderar.

## 2. Rodar no PC
Precisa de Python 3.10+ (python.org).

```
cd familia-bot
python -m venv venv
venv\Scripts\activate          (Windows)   |   source venv/bin/activate   (Linux/Mac)
pip install -r requirements.txt
copy .env.example .env         (Windows)   |   cp .env.example .env
```
Abra o `.env` e preencha `DISCORD_TOKEN` (e `GUILD_ID` para os comandos aparecerem na hora). Depois:

```
python main.py
```

## 3. Primeiro uso
1. Crie uma categoria vazia (ex: LOGS), copie o ID dela e use `/logscriar`, aperte **Criar automaticamente** e envie o ID da categoria no chat. O bot cria e configura todos os canais sozinho (precisa da permissão Gerenciar Canais).
2. `/patentedefinir pontos:100 cargo:@Recrutador` (opcional: o cargo muda sozinho conforme os pontos).
3. Use os comandos abaixo.

## Comandos
| Comando | O que faz |
|---|---|
| `/ban usuario_id motivo` | Painel Aplicar/Cancelar (só você vê) |
| `/unban usuario_id motivo` | Desbane pelo ID |
| `/kick usuario motivo` | Expulsa |
| `/mute usuario minutos motivo` · `/unmute` | Timeout |
| `/multicall destino [origem]` | Move todos de uma call para outra |
| `/adicionarpontuacao` · `/removerpontuacao` | Mexe no rank (banco de dados) |
| `/adicionarcargo` · `/removercargo` | Dá/tira cargo |
| `/blacklistadicionar` · `/blacklistremover` · `/blacklistlistar` | Blacklist: quem estiver nela é banido automaticamente ao entrar |
| `/pontos [usuario]` | Pontuação individual |
| `/rankcanal canal` | Envia o painel **Rank de Recrutamento** no canal (atualiza a cada 5 min, 10 por página com setas, botão *Meus pontos*) |
| `/rankatualizar` | Atualiza o painel na hora |
| `/verificar usuario_id [nome]` | Só verificadores: painel com Confirmar/Recusar. Confirmar entrega os cargos de equipe de recrutamento e /rec (e o apelido, se informado) |
| `/configverificacao [verificador] [equipe] [rec]` | Escolhe os 3 cargos da verificação (sem argumentos, mostra a configuração) |
| `/advertir` · `/advertencias` · `/removeradvertencia` | Sistema de advertências (avisa o membro por DM e registra no log) |
| `/limpar quantidade [usuario]` · `/slowmode` · `/nick` | Limpeza de mensagens, modo lento e apelido |
| `/zerarrank` | Zera o rank (só administrador, com confirmação) |
| `/info` · `/serverinfo` · `/avatar` · `/ping` · `/ajuda` | Utilidades |
| `/lock [canal] [motivo]` · `/unlock [canal] [motivo]` | Tranca e destranca o canal (o log tem botão *Destrancar Canal*) |
| `/patentedefinir` · `/patenteremover` · `/patentelistar` | Patentes automáticas por pontos |
| `/logscriar` | Painel: **Criar automaticamente** (o bot pede o ID da categoria no chat e cria todos os logs) ou **Criar manual** |
| `/logsatualizar` | Mesmo fluxo, recria canais que faltam e corrige nome, categoria e permissões |
| `/configlog` · `/configlogtodos` | Escolher canais de log manualmente (opcional) |

## Quem pode usar
Administradores e quem tiver cargo listado em `STAFF_ROLE_IDS` no `.env`.
Se deixar vazio, quem tem **Gerenciar Servidor**. `/pontos` e os botões do painel do rank são livres para todos.

## Logs
Categorias (um canal para cada, criados por `/logscriar` e completados por `/logsatualizar`): `membros`, `call`, `moderacao`, `mensagens`, `cargos`, `canais`, `servidor`, `convites`, `pontos`, `verificacao`, `comandos`.
Cada log mostra a foto de perfil, moderador, membro (menção, nome e ID), motivo, data e servidor.
Nos logs de ban/mute há botões de ação: **Remover Banimento**, **Remover Mute** e **Adicionar à blacklist** (funcionam mesmo depois de reiniciar o bot). Bans/mutes feitos manualmente no Discord também
são registrados (com o autor, lendo o Registro de Auditoria).

## Cor
Os painéis são sem cor. Para ligar o dourado: `COR=dourado` no `.env`.

## Estrutura
```
main.py            inicia o bot e carrega os módulos
config.py          .env, cor, categorias de log
database.py        SQLite: pontos, histórico, patentes, canais de log
cogs/moderacao.py  ban, unban, kick, mute, unmute, multicall
cogs/gestao.py     pontuação, patentes, cargos
cogs/rank.py       painel do rank de recrutamento (atualiza a cada 5 min)
cogs/logs.py       todos os logs automáticos + painel /logscriar
cogs/acoes.py      botões dos logs e blacklist
cogs/verificacao.py  /verificar e /configverificacao
cogs/extras.py     ajuda, info, advertências, limpar, slowmode, nick, zerarrank
utils/ui.py        painéis Components V2 e confirmação Aplicar/Cancelar
utils/checks.py    permissões e hierarquia de cargos
utils/logger.py    envio de logs e leitura do audit log
```
