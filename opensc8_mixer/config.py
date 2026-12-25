# OpenSC8 Mixer - configuração
# SPDX-License-Identifier: GPL-3.0-or-later
import copy
import json
import os
import re
import unicodedata

from . import eq as _eq

CONFIG_DIR = os.path.join(os.path.expanduser("~"), ".config", "opensc8-mixer")
CONFIG_PATH = os.path.join(CONFIG_DIR, "config.json")

# Nós físicos da SC8 (nomes definidos pela regra do WirePlumber da Fase 0)
SC8_CHAT = "sc8_chat"
SC8_GAME = "sc8_game"
SC8_MIC = "sc8_mic"
SC8_USB_ID = "3142:0c88"          # a SC8 é identificada pelo product ID 0c88
SC8_ALSA_CARD = "Chat"            # nome ALSA padrão (só usado se o USB ID não for achado)
SC8_GAME_PCM_NUMID = 9            # 'PCM Playback Volume',index=1 (saída Game)
STREAM_MIX = "opensc8_stream_mix" # sink interno do mix da live (monitor -> SC8 Stream)
STREAM_SOURCE = "sc8_stream"      # fonte virtual "SC8 Stream" (para o OBS)
MIC_LIVE = "opensc8_mic_live"     # loopback mic -> mix da live
MIC_BUS = "opensc8_mic_bus"       # sink interno que recebe o mic da SC8
# Barramentos de saída: sempre existem, mesmo com a SC8 desconectada.
# O roteador liga o monitor deles às saídas físicas quando a SC8 aparece.
BUS_FOR = {SC8_CHAT: "opensc8_bus_chat", SC8_GAME: "opensc8_bus_game"}

MAX_EXTRA_CHANNELS = 3

DEFAULT_CHANNELS = [
    {"id": "game", "name": "Game", "output": SC8_GAME},
    {"id": "navegador", "name": "Navegador", "output": SC8_GAME},
    {"id": "chat", "name": "Chat", "output": SC8_CHAT},
    {"id": "musica", "name": "Música", "output": SC8_GAME},
    {"id": "sistema", "name": "Sistema", "output": SC8_GAME},
    {"id": "efeitos", "name": "Efeitos", "output": SC8_GAME},  # soundboard
]
BUILTIN_IDS = [c["id"] for c in DEFAULT_CHANNELS]

# Clientes de Discord (oficiais e alternativos) vão para o canal Chat.
# A regra "discord" já cobre os oficiais (Discord, DiscordPTB, DiscordCanary
# e DiscordDevelopment, inclusive .exe no Wine) porque o match é por trecho
# do nome; os alternativos têm nome próprio e precisam de regra própria.
# Phoenix é o cliente oficial novo do Discord (em Rust): as regras são
# "discord phoenix"/"discord-phoenix", e NÃO "phoenix" sozinho, para não
# capturar outros programas com Phoenix no nome (jogos, navegadores etc.).
# Se o processo aparecer só como "phoenix", o usuário pode adicionar a
# regra manualmente na interface.
CHAT_APP_MATCHES = [
    "discord", "discord phoenix", "discord-phoenix",
    "vesktop", "webcord", "legcord", "armcord", "dorion",
    "goofcord", "equibop", "abaddon", "dissent", "ripcord",
]

DEFAULT_RULES = (
    # a ordem importa: a primeira regra que casar vence; apps de chat vêm
    # antes das regras genéricas de jogo (discord.exe é chat, não game)
    [{"match": m, "channel": "chat"} for m in CHAT_APP_MATCHES]
    + [
    {"match": "steam", "channel": "game"},
    {"match": "gamescope", "channel": "game"},
    {"match": "wine", "channel": "game"},
    {"match": "proton", "channel": "game"},
    {"match": ".exe", "channel": "game"},
    {"match": "spotify", "channel": "musica"},
    {"match": "firefox", "channel": "navegador"},
    {"match": "chrome", "channel": "navegador"},
    {"match": "chromium", "channel": "navegador"},
    {"match": "brave", "channel": "navegador"},
    ]
)

CONFIG_VERSION = 3

DEFAULT_CONFIG = {
    "version": CONFIG_VERSION,
    "channels": [dict(c, fone=1.0, live=1.0, mute=False) for c in DEFAULT_CHANNELS],
    "rules": DEFAULT_RULES,
    "default_channel": "sistema",
    "master": 1.0,
    "master_mute": False,
    "live_master": 1.0,
    "mic_live": 1.0,
    "mic_live_mute": False,
    "sc8_game_pcm": 4096,
    # soundboard: [{"name": "Aplausos", "file": "/caminho/a.ogg", "volume": 0.8, "hotkey": "F1"}]
    "soundboard": [],
    # EQ paramétrico (Fase 2): nasce desligado e sem interface ainda.
    # Ligar à mão só cria os nós de efeito; ver docs/eq.md.
    "eq": _eq.default_eq_config(),
}


def sink_name(channel_id):
    return "opensc8_" + channel_id


def fone_name(channel_id):
    return "opensc8_%s_fone" % channel_id


def live_name(channel_id):
    return "opensc8_%s_live" % channel_id


def slugify(name):
    s = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode()
    s = re.sub(r"[^a-z0-9]+", "_", s.lower()).strip("_")
    return s or "canal"


def migrate(cfg):
    """Migra configs antigas para a versão atual. Retorna True se mudou.

    v1/v2 -> v3: garante as regras dos clientes de Discord (incl. Phoenix)
    no topo (antes das
    genéricas de jogo, para discord.exe cair em Chat), sem apagar nem
    reordenar as demais regras. Se o usuário tiver regra própria mandando
    um desses apps para outro canal, ela vence e fica onde está — a
    migração não sobrescreve escolha explícita. Idempotente: rodar de
    novo numa config já migrada não muda nada.
    """
    version = cfg.get("version")
    if not isinstance(version, int) or isinstance(version, bool):
        version = 1
    if version >= CONFIG_VERSION:
        return False
    rules = cfg.get("rules") if isinstance(cfg.get("rules"), list) else []
    chat_rules, rest, seen = [], [], set()
    for r in rules:
        m = str(r.get("match", "")).lower() if isinstance(r, dict) else ""
        if m in CHAT_APP_MATCHES and r.get("channel") == "chat":
            if m not in seen:
                chat_rules.append({"match": m, "channel": "chat"})
                seen.add(m)
        else:
            rest.append(r)
            if m in CHAT_APP_MATCHES:
                seen.add(m)  # regra do usuário para outro canal: respeitar
    for m in CHAT_APP_MATCHES:
        if m not in seen:
            chat_rules.append({"match": m, "channel": "chat"})
    chat_rules.sort(key=lambda r: CHAT_APP_MATCHES.index(r["match"]))
    cfg["rules"] = chat_rules + rest
    cfg["version"] = CONFIG_VERSION
    return True


def load():
    try:
        with open(CONFIG_PATH, encoding="utf-8") as f:
            cfg = json.load(f)
    except (OSError, ValueError):
        cfg = copy.deepcopy(DEFAULT_CONFIG)
        save(cfg)
        return cfg
    if not isinstance(cfg, dict):
        cfg = copy.deepcopy(DEFAULT_CONFIG)
        save(cfg)
        return cfg
    # tipos errados numa edição manual não podem derrubar o app/roteador
    if not isinstance(cfg.get("channels"), list):
        cfg["channels"] = copy.deepcopy(DEFAULT_CONFIG["channels"])
    cfg["channels"] = [c for c in cfg["channels"]
                       if isinstance(c, dict) and c.get("id")]
    if not isinstance(cfg.get("rules"), list):
        cfg["rules"] = copy.deepcopy(DEFAULT_RULES)
    cfg["rules"] = [r for r in cfg["rules"] if isinstance(r, dict)]
    if not isinstance(cfg.get("soundboard"), list):
        cfg["soundboard"] = []
    old_version = cfg.get("version")
    if not isinstance(old_version, int) or isinstance(old_version, bool):
        old_version = 1
    if migrate(cfg):
        # guarda a config antiga ao lado, para desfazer se algo estranhar
        backup = CONFIG_PATH + f".bak-v{old_version}"
        if not os.path.exists(backup):
            try:
                with open(CONFIG_PATH, "rb") as src, open(backup, "wb") as dst:
                    dst.write(src.read())
            except OSError:
                pass
        save(cfg)
    # completa chaves que faltarem (configs antigas)
    for k, v in DEFAULT_CONFIG.items():
        cfg.setdefault(k, copy.deepcopy(v))
    have = {c["id"] for c in cfg["channels"]}
    for d in DEFAULT_CHANNELS:  # canais embutidos novos (ex.: Efeitos) em configs antigas
        if d["id"] not in have:
            cfg["channels"].append(dict(d, fone=1.0, live=1.0, mute=False))
    for ch in cfg["channels"]:
        ch.setdefault("fone", 1.0)
        ch.setdefault("live", 1.0)
        ch.setdefault("mute", False)
        ch.setdefault("output", SC8_GAME)
    # seção eq (Fase 2) em configs antigas ou editadas à mão: completa o
    # que faltar sem validar as bandas aqui (quem gera a config do PipeWire
    # ignora um EQ inválido em vez de derrubar as fases 0/1).
    if not isinstance(cfg.get("eq"), dict):
        cfg["eq"] = _eq.default_eq_config()
    cfg["eq"].setdefault("enabled", False)
    if not isinstance(cfg["eq"].get("targets"), dict):
        cfg["eq"]["targets"] = {}
    for target, default in _eq.default_eq_config()["targets"].items():
        cfg["eq"]["targets"].setdefault(target, default)
    return cfg


def save(cfg):
    os.makedirs(CONFIG_DIR, exist_ok=True)
    tmp = CONFIG_PATH + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(cfg, f, ensure_ascii=False, indent=2)
    os.replace(tmp, CONFIG_PATH)


def channel_for_app(cfg, props):
    """Retorna o id do canal para um stream, a partir das regras."""
    ids = {c["id"] for c in cfg["channels"]}
    hay = " ".join(
        str(props.get(k, "")) for k in
        ("application.process.binary", "application.name", "application.id")
    ).lower()
    for r in cfg["rules"]:
        m = r.get("match", "").lower()
        if m and m in hay and r.get("channel") in ids:
            return r["channel"]
    return None


def app_key(props):
    """Chave estável para 'lembrar' um programa."""
    return (props.get("application.process.binary")
            or props.get("application.name") or "").lower()


def remember(cfg, props, channel_id):
    key = app_key(props)
    if not key:
        return
    cfg["rules"] = [r for r in cfg["rules"] if r.get("match", "").lower() != key]
    cfg["rules"].insert(0, {"match": key, "channel": channel_id})
