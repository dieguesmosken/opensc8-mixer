# EQ paramétrico (Fase 2)

Estado atual: **núcleo pronto, desligado por padrão, sem interface e sem
roteamento**. Nada aqui fala com a mesa por HID — é só software sobre o
PipeWire, como as fases 0 e 1. Este núcleo **não foi testado com a SC8
conectada** nem com o PipeWire aplicando a config gerada; os testes são
unitários e sem hardware (`tests/test_eq.py`).

## O que já existe

Em `opensc8_mixer/eq.py`:

- **Bandas** `peaking` (bell), `lowshelf` e `highshelf`, até **10 pontos**
  por preset/alvo. Frequência de 20 Hz a 20 kHz, ganho de −15 a +15 dB e
  Q de 0,1 a 10. Criar uma banda pela API faz *clamp* desses valores;
  tipo desconhecido, texto no lugar de número, NaN/infinito e afins
  levantam `EqError`.
- **Presets próprios** `flat`, `game`, `music` e `movie` (também aceitos
  como plano/jogo/música/filme). Os valores foram criados para este
  projeto, inspirados só no conceito de cada modo — **não** são cópia dos
  presets proprietários do FIFINE Genie.
- **Importar/exportar preset em JSON** (formato `opensc8-eq-preset`,
  versão 1). A importação é estrita: arquivo malformado, campo
  desconhecido, mais de 10 bandas ou valor fora da faixa são erro, em vez
  de o preset ser alterado em silêncio.
- **Geração pura da config** do `libpipewire-module-filter-chain`, com um
  filtro builtin por banda (`bq_peaking`, `bq_lowshelf`, `bq_highshelf`,
  controles `Freq`/`Q`/`Gain`), por alvo:
  - `mic` — mono, nós `opensc8_eq_mic_in` → `opensc8_eq_mic`
    (`Audio/Source`);
  - `fone` — estéreo, nós `opensc8_eq_fone` (`Audio/Sink`) →
    `opensc8_eq_fone_out`;
  - `live` — estéreo, nós `opensc8_eq_live` (`Audio/Sink`) →
    `opensc8_eq_live_out`.

  Gerar não aplica: o módulo só devolve texto. Quem escreve a config e
  reinicia o PipeWire continua sendo o fluxo de sempre (`pwconf.py`).

## Configuração

A seção `eq` do `$XDG_CONFIG_HOME/opensc8-mixer/config.json` nasce
desligada, e com ela desligada a config do PipeWire gerada é **idêntica**
à das fases 0/1:

```json
"eq": {
  "enabled": false,
  "targets": {
    "mic":  {"enabled": false, "preset": "flat", "bands": []},
    "fone": {"enabled": false, "preset": "flat", "bands": []},
    "live": {"enabled": false, "preset": "flat", "bands": []}
  }
}
```

Por alvo, `bands` (lista de `{"type", "freq", "gain", "q", "enabled"}`)
tem prioridade; vazia, vale o `preset` nomeado. Valores fora da faixa na
config do app sofrem clamp; um EQ inválido (por exemplo alvo
desconhecido) é ignorado na geração para não derrubar o resto do áudio.

Ligar à mão hoje (`"enabled": true` no geral e no alvo, depois
`opensc8-mixer --apply`) só **cria os nós de efeito** na mesma config
gerada de sempre (`90-opensc8-mixer.conf`). O áudio ainda **não passa por
dentro deles**: falta o roteamento. Por isso não há arquivo novo de
instalação — `rollback.sh`/`uninstall.sh` já removem essa config como
antes, e desligar o EQ e reaplicar também desfaz.

## Formato do preset em JSON

```json
{
  "format": "opensc8-eq-preset",
  "version": 1,
  "name": "Meu preset",
  "target": "fone",
  "description": "opcional",
  "bands": [
    {"type": "lowshelf", "freq": 80.0, "gain": -2.0, "q": 0.7, "enabled": true},
    {"type": "peaking", "freq": 3000.0, "gain": 3.0, "q": 1.2, "enabled": true}
  ]
}
```

`target` pode ser `mic`, `fone`, `live` ou `null` (preset genérico).

## O que falta

1. **Interface gráfica** (PT-BR): editar bandas, trocar preset por alvo,
   importar/exportar pela janela.
2. **Aplicação real**: rotear o áudio por dentro dos nós de efeito —
   mic antes do mix da live, fone entre os barramentos e as saídas
   físicas, live antes da fonte "SC8 Stream" — incluindo o que o
   roteador faz quando a SC8 desconecta/reconecta, e um bypass que não
   derrube o áudio.
3. **Teste com a mesa e com o PipeWire de verdade**: aplicar a config
   gerada, conferir os nós com `wpctl status`/`pw-link -l`, medir a
   curva e a latência com volume baixo. Nada disso foi feito ainda.
4. Redução de ruído, a outra metade da Fase 2, nem começou.

## Testes

```bash
python3 -m unittest tests.test_eq -v   # sem SC8 e sem PipeWire
```

Cobrem validação, clamp, presets, JSON (roundtrip e inválido), geração
da config por alvo, o limite de 10 bandas e a integração desligada por
padrão com `config.py`/`pwconf.py`. Os testes de áudio e latência
(`tests/test_audio.py`, `tests/test_latency.py`) continuam exigindo a SC8.
