# OpenSC8 Mixer - EQ paramétrico (Fase 2, núcleo sem interface)
# SPDX-License-Identifier: GPL-3.0-or-later
"""Núcleo testável do EQ paramétrico da Fase 2 (issue #15).

Este módulo é só software sobre o PipeWire: ele modela bandas, presets e
importação/exportação em JSON, e gera (sem aplicar) o texto do módulo
``libpipewire-module-filter-chain``. Ele não escreve arquivo de configuração,
não reinicia o PipeWire, não roteia áudio e não fala com a mesa por HID.

Decisões de desenho:

- Criar uma banda pela API (``EqBand``) faz *clamp* de frequência, ganho e Q
  para as faixas seguras abaixo. Isso protege uma futura interface com
  sliders de gerar valores absurdos.
- Importar um preset de JSON é *estrito*: estrutura errada, tipo de banda
  desconhecido, mais de 10 bandas ou valor fora da faixa levantam
  ``EqError`` em vez de o arquivo ser alterado em silêncio.
- Os presets Game/Music/Movie/Flat têm valores próprios, criados para este
  projeto a partir do conceito de cada modo. Não são cópia dos presets
  proprietários do FIFINE Genie.
- O EQ nasce desligado na configuração (ver ``default_eq_config``). Ligar
  manualmente hoje só cria os nós de efeito na config gerada pelo
  ``pwconf.py``; o roteamento do áudio por dentro deles e a interface
  gráfica ainda não existem (ver ``docs/eq.md``).
"""

import json
import math
import os
from dataclasses import dataclass

# Limites das bandas (até 10 pontos, como o conceito da Fase 2).
MAX_BANDS = 10
MIN_FREQ = 20.0        # Hz
MAX_FREQ = 20000.0     # Hz
MIN_GAIN = -15.0       # dB
MAX_GAIN = 15.0        # dB
MIN_Q = 0.1
MAX_Q = 10.0

PRESET_FORMAT = "opensc8-eq-preset"
PRESET_VERSION = 1

# Tipo da banda -> label do filtro builtin do filter-chain do PipeWire.
BAND_LABELS = {
    "peaking": "bq_peaking",      # bell
    "lowshelf": "bq_lowshelf",
    "highshelf": "bq_highshelf",
}

_BAND_ALIASES = {
    "peaking": "peaking",
    "peak": "peaking",
    "bell": "peaking",
    "lowshelf": "lowshelf",
    "low_shelf": "lowshelf",
    "low-shelf": "lowshelf",
    "low shelf": "lowshelf",
    "highshelf": "highshelf",
    "high_shelf": "highshelf",
    "high-shelf": "highshelf",
    "high shelf": "highshelf",
}

# Alvos do EQ. Os nomes de nó seguem o padrão "opensc8_*" do pwconf.py.
# mic é mono (como o mic da SC8); fone e live são estéreo.
TARGETS = {
    "mic": {
        "label": "Mic",
        "channels": 1,
        "positions": "MONO",
        "capture_name": "opensc8_eq_mic_in",
        "playback_name": "opensc8_eq_mic",
        "capture_class": None,            # entrada passiva (vem do mic)
        "playback_class": "Audio/Source",
    },
    "fone": {
        "label": "Fone",
        "channels": 2,
        "positions": "FL FR",
        "capture_name": "opensc8_eq_fone",
        "playback_name": "opensc8_eq_fone_out",
        "capture_class": "Audio/Sink",
        "playback_class": None,           # saída passiva (vai p/ a saída física)
    },
    "live": {
        "label": "Live",
        "channels": 2,
        "positions": "FL FR",
        "capture_name": "opensc8_eq_live",
        "playback_name": "opensc8_eq_live_out",
        "capture_class": "Audio/Sink",
        "playback_class": None,
    },
}
# Ordem fixa de geração, para a config gerada ser estável entre execuções.
TARGET_ORDER = ("mic", "fone", "live")

_TARGET_ALIASES = {
    "mic": "mic",
    "microfone": "mic",
    "fone": "fone",
    "headphone": "fone",
    "headset": "fone",
    "live": "live",
    "stream": "live",
}


class EqError(ValueError):
    """Preset, banda ou configuração de EQ inválidos."""


def _clamp(value, low, high):
    return max(low, min(high, value))


def clamp_freq(freq):
    return _clamp(float(freq), MIN_FREQ, MAX_FREQ)


def clamp_gain(gain):
    return _clamp(float(gain), MIN_GAIN, MAX_GAIN)


def clamp_q(q):
    return _clamp(float(q), MIN_Q, MAX_Q)


def _number(value, field):
    """Converte para float rejeitando bool, texto, NaN e infinito."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise EqError("%s precisa ser um número, não %r" % (field, value))
    number = float(value)
    if not math.isfinite(number):
        raise EqError("%s precisa ser finito, não %r" % (field, value))
    return number


def normalize_band_type(value):
    """Normaliza o tipo da banda; aceita 'bell' como apelido de peaking."""
    if not isinstance(value, str):
        raise EqError("tipo de banda precisa ser texto, não %r" % (value,))
    key = value.strip().lower()
    if key not in _BAND_ALIASES:
        raise EqError(
            "tipo de banda desconhecido: %r (use peaking, lowshelf ou highshelf)"
            % (value,))
    return _BAND_ALIASES[key]


def normalize_target(value):
    """Normaliza o alvo do EQ: mic, fone ou live."""
    if not isinstance(value, str):
        raise EqError("alvo do EQ precisa ser texto, não %r" % (value,))
    key = value.strip().lower()
    if key not in _TARGET_ALIASES:
        raise EqError("alvo do EQ desconhecido: %r (use mic, fone ou live)" % (value,))
    return _TARGET_ALIASES[key]


@dataclass(frozen=True)
class EqBand:
    """Uma banda do EQ. Valores fora da faixa sofrem clamp (ver módulo)."""

    type: str = "peaking"
    freq: float = 1000.0
    gain: float = 0.0
    q: float = 1.0
    enabled: bool = True

    def __post_init__(self):
        if not isinstance(self.enabled, bool):
            raise EqError("enabled precisa ser true/false, não %r" % (self.enabled,))
        object.__setattr__(self, "type", normalize_band_type(self.type))
        object.__setattr__(self, "freq", clamp_freq(_number(self.freq, "freq")))
        object.__setattr__(self, "gain", clamp_gain(_number(self.gain, "gain")))
        object.__setattr__(self, "q", clamp_q(_number(self.q, "q")))

    @property
    def label(self):
        """Label do filtro builtin do PipeWire para esta banda."""
        return BAND_LABELS[self.type]

    def to_dict(self):
        return {
            "type": self.type,
            "freq": self.freq,
            "gain": self.gain,
            "q": self.q,
            "enabled": self.enabled,
        }

    @classmethod
    def from_dict(cls, data, strict=False):
        """Cria a banda de um dict. Com strict=True, fora da faixa é erro."""
        if not isinstance(data, dict):
            raise EqError("banda precisa ser um objeto, não %r" % (data,))
        allowed = {"type", "freq", "gain", "q", "enabled"}
        unknown = sorted(set(data) - allowed)
        if unknown:
            raise EqError("campos desconhecidos na banda: %s" % ", ".join(unknown))
        values = {}
        if "type" in data:
            values["type"] = normalize_band_type(data["type"])
        for field, low, high in (("freq", MIN_FREQ, MAX_FREQ),
                                 ("gain", MIN_GAIN, MAX_GAIN),
                                 ("q", MIN_Q, MAX_Q)):
            if field not in data:
                continue
            number = _number(data[field], field)
            if strict and not low <= number <= high:
                raise EqError(
                    "%s fora da faixa (%s a %s): %r" % (field, low, high, data[field]))
            values[field] = number
        if "enabled" in data:
            values["enabled"] = data["enabled"]
        return cls(**values)


@dataclass(frozen=True)
class EqPreset:
    """Um preset de EQ: nome, até 10 bandas e, opcionalmente, um alvo."""

    name: str
    bands: tuple = ()
    target: str = None
    description: str = ""

    def __post_init__(self):
        if not isinstance(self.name, str) or not self.name.strip():
            raise EqError("nome do preset precisa ser um texto não vazio")
        object.__setattr__(self, "name", self.name.strip())
        if not isinstance(self.description, str):
            raise EqError("descrição do preset precisa ser texto")
        if self.target is not None:
            object.__setattr__(self, "target", normalize_target(self.target))
        try:
            bands = tuple(self.bands)
        except TypeError:
            raise EqError("bands precisa ser uma lista de bandas") from None
        for band in bands:
            if not isinstance(band, EqBand):
                raise EqError("cada banda precisa ser um EqBand, não %r" % (band,))
        if len(bands) > MAX_BANDS:
            raise EqError(
                "preset com %d bandas; o máximo é %d" % (len(bands), MAX_BANDS))
        object.__setattr__(self, "bands", bands)

    def with_band(self, band):
        """Retorna um preset novo com a banda a mais (respeita o teto de 10)."""
        return EqPreset(self.name, self.bands + (band,),
                        target=self.target, description=self.description)

    def enabled_bands(self):
        return tuple(band for band in self.bands if band.enabled)

    def to_dict(self):
        return {
            "format": PRESET_FORMAT,
            "version": PRESET_VERSION,
            "name": self.name,
            "target": self.target,
            "description": self.description,
            "bands": [band.to_dict() for band in self.bands],
        }

    @classmethod
    def from_dict(cls, data):
        """Cria o preset de um dict, validando tudo (modo estrito)."""
        if not isinstance(data, dict):
            raise EqError("preset precisa ser um objeto, não %r" % (data,))
        allowed = {"format", "version", "name", "target", "description", "bands"}
        unknown = sorted(set(data) - allowed)
        if unknown:
            raise EqError("campos desconhecidos no preset: %s" % ", ".join(unknown))
        if data.get("format", PRESET_FORMAT) != PRESET_FORMAT:
            raise EqError("formato desconhecido: %r" % (data.get("format"),))
        if data.get("version", PRESET_VERSION) != PRESET_VERSION:
            raise EqError("versão de preset não suportada: %r" % (data.get("version"),))
        if "name" not in data:
            raise EqError("preset sem nome")
        raw_bands = data.get("bands", [])
        if not isinstance(raw_bands, list):
            raise EqError("bands precisa ser uma lista")
        if len(raw_bands) > MAX_BANDS:
            raise EqError(
                "preset com %d bandas; o máximo é %d" % (len(raw_bands), MAX_BANDS))
        bands = tuple(EqBand.from_dict(band, strict=True) for band in raw_bands)
        return cls(data["name"], bands,
                   target=data.get("target"),
                   description=data.get("description", ""))


def _band(type_, freq, gain, q):
    return EqBand(type_, freq, gain, q)


# Presets próprios do OpenSC8 (valores criados para este projeto, inspirados
# apenas no conceito de cada modo; nada copiado do Genie).
PRESETS = {
    "flat": EqPreset(
        "Flat",
        (_band("lowshelf", 100, 0.0, 0.7),
         _band("peaking", 1000, 0.0, 1.0),
         _band("highshelf", 8000, 0.0, 0.7)),
        description="Sem alteração: ponto de partida neutro para editar."),
    "game": EqPreset(
        "Game",
        (_band("lowshelf", 80, -3.0, 0.7),     # menos grave embolado
         _band("peaking", 250, -2.0, 1.0),
         _band("peaking", 1000, 1.0, 1.0),
         _band("peaking", 3000, 3.5, 1.2),     # presença: passos e vozes
         _band("peaking", 6000, 2.5, 1.2),
         _band("highshelf", 10000, 1.5, 0.7)),
        description="Clareza para jogo: corta o grave embolado e levanta a presença."),
    "music": EqPreset(
        "Music",
        (_band("lowshelf", 60, 3.0, 0.7),
         _band("peaking", 250, -1.0, 1.0),
         _band("peaking", 1000, 0.5, 1.0),
         _band("peaking", 4000, 1.5, 1.0),
         _band("highshelf", 12000, 2.5, 0.7)),
        description="Curva suave em V para música: grave e brilho sem exagero."),
    "movie": EqPreset(
        "Movie",
        (_band("lowshelf", 50, 4.0, 0.7),      # peso das cenas
         _band("peaking", 300, -2.0, 1.0),     # menos lama nos diálogos
         _band("peaking", 2000, 2.5, 1.0),     # inteligibilidade da voz
         _band("peaking", 5000, 1.5, 1.0),
         _band("highshelf", 10000, 1.0, 0.7)),
        description="Filme: grave com peso e diálogo mais claro."),
}

_PRESET_ALIASES = {
    "flat": "flat", "plano": "flat", "padrao": "flat", "padrão": "flat",
    "game": "game", "jogo": "game",
    "music": "music", "musica": "music", "música": "music",
    "movie": "movie", "filme": "movie",
}


def preset_names():
    """Chaves dos presets embutidos, em ordem estável."""
    return tuple(PRESETS)


def get_preset(name):
    """Retorna um preset embutido pelo nome (aceita o nome em PT-BR)."""
    if not isinstance(name, str):
        raise EqError("nome do preset precisa ser texto, não %r" % (name,))
    key = _PRESET_ALIASES.get(name.strip().lower())
    if key is None:
        raise EqError(
            "preset desconhecido: %r (use %s)" % (name, ", ".join(PRESETS)))
    return PRESETS[key]


def preset_to_json(preset):
    """Exporta o preset como texto JSON (formato opensc8-eq-preset v1)."""
    if not isinstance(preset, EqPreset):
        raise EqError("só dá para exportar um EqPreset, não %r" % (preset,))
    return json.dumps(preset.to_dict(), ensure_ascii=False, indent=2) + "\n"


def preset_from_json(text):
    """Importa um preset de texto JSON, validando tudo."""
    if not isinstance(text, str):
        raise EqError("JSON do preset precisa ser texto")
    try:
        data = json.loads(text)
    except ValueError as exc:
        raise EqError("JSON do preset inválido: %s" % exc) from None
    return EqPreset.from_dict(data)


def export_preset(preset, path):
    """Grava o preset em JSON no caminho dado (cria as pastas pai)."""
    text = preset_to_json(preset)
    directory = os.path.dirname(os.path.abspath(path))
    os.makedirs(directory, exist_ok=True)
    tmp = str(path) + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(text)
    os.replace(tmp, path)


def import_preset(path):
    """Lê e valida um preset em JSON do caminho dado."""
    with open(path, encoding="utf-8") as f:
        return preset_from_json(f.read())


def default_eq_config():
    """Seção ``eq`` padrão do config.json: tudo desligado.

    Por alvo, ``bands`` (lista de bandas) tem prioridade; se estiver vazia,
    vale o ``preset`` nomeado. Sem UI ainda, isto só é editado à mão.
    """
    return {
        "enabled": False,
        "targets": {
            target: {"enabled": False, "preset": "flat", "bands": []}
            for target in TARGET_ORDER
        },
    }


def _bands_from_target_config(target, raw):
    if not isinstance(raw, dict):
        raise EqError("config do EQ do alvo %s precisa ser um objeto" % target)
    unknown = sorted(set(raw) - {"enabled", "preset", "bands"})
    if unknown:
        raise EqError(
            "campos desconhecidos no EQ do alvo %s: %s" % (target, ", ".join(unknown)))
    enabled = raw.get("enabled", False)
    if not isinstance(enabled, bool):
        raise EqError("enabled do EQ do alvo %s precisa ser true/false" % target)
    if not enabled:
        return ()
    raw_bands = raw.get("bands", [])
    if not isinstance(raw_bands, list):
        raise EqError("bands do EQ do alvo %s precisa ser uma lista" % target)
    if len(raw_bands) > MAX_BANDS:
        raise EqError(
            "EQ do alvo %s com %d bandas; o máximo é %d"
            % (target, len(raw_bands), MAX_BANDS))
    if raw_bands:
        # Config do app: clamp em vez de erro, para um valor digitado à mão
        # fora da faixa não derrubar a geração das fases 0/1.
        return tuple(EqBand.from_dict(band) for band in raw_bands)
    preset_name = raw.get("preset")
    if preset_name:
        return get_preset(preset_name).bands
    return ()


def enabled_bands_by_target(raw_eq):
    """Bandas ligadas por alvo a partir da seção ``eq`` do config.json.

    Retorna ``{}`` com o EQ desligado (o padrão). Config inválida levanta
    ``EqError``; quem gera a config do PipeWire decide o que fazer com isso.
    """
    if raw_eq is None:
        return {}
    if not isinstance(raw_eq, dict):
        raise EqError("seção eq da config precisa ser um objeto")
    unknown = sorted(set(raw_eq) - {"enabled", "targets"})
    if unknown:
        raise EqError("campos desconhecidos na seção eq: %s" % ", ".join(unknown))
    enabled = raw_eq.get("enabled", False)
    if not isinstance(enabled, bool):
        raise EqError("eq.enabled precisa ser true/false")
    if not enabled:
        return {}
    raw_targets = raw_eq.get("targets", {})
    if not isinstance(raw_targets, dict):
        raise EqError("eq.targets precisa ser um objeto")
    # apelidos (microfone, stream...) valem, mas duplicar o alvo é erro
    by_target = {}
    for name, raw in raw_targets.items():
        target = normalize_target(name)
        if target in by_target:
            raise EqError("alvo do EQ duplicado na config: %s" % target)
        by_target[target] = raw
    result = {}
    for target in TARGET_ORDER:
        if target not in by_target:
            continue
        bands = _bands_from_target_config(target, by_target[target])
        if any(band.enabled for band in bands):
            result[target] = bands
    return result


def _q(text):
    return '"' + str(text).replace("\\", "\\\\").replace('"', '\\"') + '"'


def _num(value):
    """Número no formato da config do PipeWire, sempre com casa decimal."""
    text = "%.4f" % value
    text = text.rstrip("0")
    if text.endswith("."):
        text += "0"
    if text == "-0.0":
        text = "0.0"
    return text


def _coerce_bands(bands):
    if isinstance(bands, EqPreset):
        bands = bands.bands
    try:
        bands = tuple(bands)
    except TypeError:
        raise EqError("bands precisa ser um EqPreset ou uma lista de EqBand") from None
    for band in bands:
        if not isinstance(band, EqBand):
            raise EqError("cada banda precisa ser um EqBand, não %r" % (band,))
    if len(bands) > MAX_BANDS:
        raise EqError("EQ com %d bandas; o máximo é %d" % (len(bands), MAX_BANDS))
    return tuple(band for band in bands if band.enabled)


def generate_filter_chain_module(target, bands):
    """Texto de um módulo filter-chain para o alvo, sem aplicar nada.

    Retorna ``""`` se não houver banda ligada (nada para gerar). O texto é
    um item de ``context.modules``, no mesmo estilo dos módulos que o
    ``pwconf.py`` já gera. Gerar não cria nó nenhum: só quem escreve a
    config e reinicia o PipeWire aplica, e o roteamento do áudio por
    dentro do EQ ainda não existe.
    """
    target = normalize_target(target)
    info = TARGETS[target]
    active = _coerce_bands(bands)
    if not active:
        return ""

    nodes = []
    links = []
    for index, band in enumerate(active, start=1):
        name = "eq_%s_band_%d" % (target, index)
        nodes.append(
            "          { type = builtin name = %s label = %s "
            'control = { "Freq" = %s "Q" = %s "Gain" = %s } }'
            % (name, band.label, _num(band.freq), _num(band.q), _num(band.gain)))
        if index > 1:
            links.append(
                '          { output = "eq_%s_band_%d:Out" '
                'input = "eq_%s_band_%d:In" }' % (target, index - 1, target, index))
    first = "eq_%s_band_1" % target
    last = "eq_%s_band_%d" % (target, len(active))
    links_text = "\n".join(links) if links else "          # banda única, sem links"

    def props(name, description, media_class, passive):
        lines = [
            "          node.name = %s" % _q(name),
            "          node.description = %s" % _q(description),
        ]
        if media_class:
            lines.append("          media.class = %s" % media_class)
        if passive:
            lines.append("          node.passive = true")
        lines += [
            "          audio.position = [ %s ]" % info["positions"],
            "          node.dont-fallback = true",
            "          node.dont-reconnect = false",
            "          opensc8.managed = true",
            "          opensc8.eq.target = %s" % _q(target),
        ]
        return "\n".join(lines)

    description = "OpenSC8 EQ %s" % info["label"]
    return """    {
      name = libpipewire-module-filter-chain
      args = {
        node.description = %s
        media.name = %s
        filter.graph = {
          nodes = [
%s
          ]
          links = [
%s
          ]
          inputs = [ "%s:In" ]
          outputs = [ "%s:Out" ]
        }
        audio.channels = %d
        audio.position = [ %s ]
        capture.props = {
%s
        }
        playback.props = {
%s
        }
      }
    }""" % (
        _q(description), _q(description),
        "\n".join(nodes), links_text, first, last,
        info["channels"], info["positions"],
        props(info["capture_name"], description,
              info["capture_class"], passive=info["capture_class"] is None),
        props(info["playback_name"], description,
              info["playback_class"], passive=info["playback_class"] is None),
    )


def generate_filter_chain_config(bands_by_target):
    """Config completa (``context.modules``) para os alvos dados, sem aplicar.

    ``bands_by_target`` é um dict alvo -> EqPreset ou lista de EqBand.
    Retorna ``""`` se nenhum alvo tiver banda ligada.
    """
    if not isinstance(bands_by_target, dict):
        raise EqError("bands_by_target precisa ser um dict alvo -> bandas")
    by_target = {}
    for name, bands in bands_by_target.items():
        target = normalize_target(name)
        if target in by_target:
            raise EqError("alvo do EQ duplicado: %s" % target)
        by_target[target] = bands
    modules = []
    for target in TARGET_ORDER:
        if target in by_target:
            module = generate_filter_chain_module(target, by_target[target])
            if module:
                modules.append(module)
    if not modules:
        return ""
    return ("# OpenSC8 Mixer - EQ (Fase 2), gerado sem aplicar.\n"
            "context.modules = [\n%s\n]\n" % "\n".join(modules))


def generate_modules_from_config(raw_eq):
    """Módulos filter-chain dos alvos ligados na seção ``eq`` da config.

    Com o padrão (tudo desligado) retorna ``[]`` e a config das fases 0/1
    sai idêntica à de antes da Fase 2.
    """
    modules = []
    for target, bands in enabled_bands_by_target(raw_eq).items():
        module = generate_filter_chain_module(target, bands)
        if module:
            modules.append(module)
    return modules
