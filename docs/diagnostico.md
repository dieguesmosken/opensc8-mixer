# Diagnóstico e capturas

Este documento reúne o que coletar quando algo não funciona, como testar as
fases 0 e 1 e como capturar o protocolo do FIFINE Genie com segurança. Ele
complementa [docs/hardware.md](hardware.md) (descritores e interfaces da mesa)
e [docs/uso.md](uso.md) (instalação e uso).

Seções:

1. [Regras de segurança](#1-regras-de-segurança)
2. [O que coletar num relatório de bug](#2-o-que-coletar-num-relatório-de-bug)
3. [Testes das fases 0 e 1](#3-testes-das-fases-0-e-1)
4. [Captura no Windows com USBPcap e Wireshark](#4-captura-no-windows-com-usbpcap-e-wireshark)
5. [Tabela de comandos HID lida do bundle do Genie (não validada)](#5-tabela-de-comandos-hid-lida-do-bundle-do-genie-não-validada)
6. [Alternativa com VM e usbmon](#6-alternativa-com-vm-e-usbmon)
7. [Diagnóstico no Linux: PipeWire e WirePlumber](#7-diagnóstico-no-linux-pipewire-e-wireplumber)

## 1. Regras de segurança

- **Nunca mande `SET_REPORT` para a interface HID 5 com bytes que não vieram
  de uma captura do Genie.** Isso pode alterar configurações salvas na mesa.
  Ler (`GET_REPORT`) é permitido. Veja a
  [regra de segurança](hardware.md#regra-de-segurança) em `docs/hardware.md`.
- A tabela da [seção 5](#5-tabela-de-comandos-hid-lida-do-bundle-do-genie-não-validada)
  foi **lida do código do Genie, não capturada no fio**. Ela serve para a
  captura já ir sabendo o que procurar — não é autorização para enviar nada
  à mesa.
- Identifique a SC8 pelo product ID `0c88` (`3142:0c88`). Outros aparelhos
  Fifine usam o mesmo vendor `3142` e o mesmo serial de firmware.
- Testes de áudio sempre com **volume baixo** e curtos: quem testa pode estar
  de fone.
- Nada aqui precisa de `sudo` no uso normal. Onde um comando precisar de root
  (por exemplo carregar o módulo `usbmon`), isso está dito explicitamente e
  quem roda é você, de forma consciente.

## 2. O que coletar num relatório de bug

Antes de abrir a issue, junte o mínimo para outra pessoa reproduzir:

- Distro e versão, e as versões do PipeWire e do WirePlumber:

  ```bash
  pipewire --version
  wireplumber --version
  lsusb -d 3142:0c88
  ```

- A saída de `wpctl status` (nós `OpenSC8 *`, `SC8 Chat`, `SC8 Game`,
  `SC8 Mic` e `SC8 Stream`, e qual é o sink/fonte padrão, marcado com `*`).
- A saída de `pw-link -l` (links entre canais, mixes e saídas).
- O que você fez, o que esperava e o que aconteceu, com a hora aproximada —
  ajuda a cruzar com o log:

  ```bash
  journalctl --user -u pipewire -u wireplumber -u opensc8-router --since "-30 min"
  ```

- Se a SC8 estava conectada, se a chave traseira estava na posição **PC** e
  se o problema some ao reconectar a mesa ou reiniciar o PipeWire.

### Privacidade: revise antes de anexar

Saídas de diagnóstico podem conter dados pessoais. Antes de colar ou anexar
qualquer arquivo numa issue pública:

- Apague nome de usuário, nome da máquina (hostname) e caminhos com
  `/home/<usuário>/` — troque por `~` ou `$HOME`.
- Não anexe o `config.json` inteiro sem revisar: ele pode ter regras com
  nomes de programas e nomes/caminhos dos sons da soundboard.
- `pw-dump` é verboso e lista todos os aparelhos e programas de áudio da
  máquina. Prefira `wpctl status` e `pw-link -l`; se pedirem o `pw-dump`,
  revise o arquivo antes de enviar.
- O serial `20190808` é o padrão público do firmware e não identifica a sua
  mesa; seriais de outros aparelhos, endereços IP/MAC e nomes de rede Wi-Fi
  devem ser removidos.
- Capturas `.pcapng` (seção 4) podem conter tráfego de outros dispositivos
  USB no mesmo hub. Capture só o hub da SC8 e revise antes de anexar.

## 3. Testes das fases 0 e 1

As fases 0 e 1 são só software sobre o PipeWire (canais virtuais, mix do
fone, mix da live, regras por programa, app e soundboard) e não falam com a
mesa por HID. Os testes abaixo precisam da SC8 conectada, com a chave
traseira na posição **PC** e o fone em volume baixo.

### Verificação rápida (sem som)

```bash
python3 -m compileall -q .   # sintaxe do Python
wpctl status                 # nós "OpenSC8 *", "SC8 Chat", "SC8 Game", "SC8 Stream"
pw-link -l                   # links entre canais, mixes e saídas
```

### Testes de áudio e latência (com a SC8)

```bash
python3 tests/test_audio.py      # tom de -30 dBFS em cada canal; confere fone/live e os sliders
python3 tests/test_latency.py    # latência extra dos caminhos virtuais
```

Os dois tocam tons curtos e baixos (-30 dBFS). Não rode esperando que passem
sem a mesa conectada: eles medem o caminho real até as saídas da SC8 e a
fonte `SC8 Stream`.

### Roteiro manual sugerido

1. Instale com `./install.sh` e confira no `wpctl status` as saídas
   **SC8 Chat** e **SC8 Game**, a fonte **SC8 Mic** e os canais `OpenSC8 *`.
2. Toque algo num navegador e num jogo (ou dois programas quaisquer) e veja
   cada um cair no canal certo pelas regras por programa; mova um programa
   de canal pela janela e confirme que o som acompanha.
3. Mexa nos sliders **Fone** e **Live** de um canal e confirme que um não
   altera o outro; teste **Mudo** e os **MASTER Fone**/**MASTER Live**.
4. No OBS, adicione a fonte **SC8 Stream** e confirme que ela traz o mix da
   live (canais + mic), sem o que estiver mutado só na live.
5. Toque um som da soundboard (canal **Efeitos**) e confira fone e live.
6. Desconecte e reconecte a SC8: o roteador deve religar saídas e mic
   sozinho, sem precisar reiniciar o app.
7. Rode `./rollback.sh` e confirme que o áudio volta ao estado anterior;
   depois reinstale se for continuar usando.

Ao relatar o resultado (issue ou PR), diga a distro, a versão do PipeWire e
se o teste foi com a SC8 conectada. Não invente resultado: se não deu para
testar no hardware, diga isso.

## 4. Captura no Windows com USBPcap e Wireshark

É a captura que destrava a fase 3 (funções internas da mesa pela interface
HID 5). O objetivo é registrar os `SET_REPORT` que o próprio Genie envia,
mudando **uma opção por vez**, para depois reproduzir só bytes capturados.

### Preparação

1. No Windows, instale o [USBPcap](https://desowin.org/usbpcap/) e o
   [Wireshark](https://www.wireshark.org/). A instalação do USBPcap pede
   administrador e pode pedir para reiniciar.
2. Conecte a SC8 (chave traseira na posição **PC**) e abra o FIFINE Genie.
   Confirme que ele enxerga a mesa antes de capturar.
3. **Não atualize nem reinstale o firmware durante a captura** e não use
   "restaurar padrões de fábrica": além do risco, isso mistura outro
   protocolo no arquivo e invalida a comparação com a tabela da seção 5.
4. Crie um arquivo `marcas.txt` ao lado da captura para anotar cada mudança
   (modelo abaixo). Use o relógio do próprio Windows, o mesmo da captura.

### Capturando

1. No Wireshark, escolha a interface USBPcap do hub onde a SC8 está
   conectada. Se houver vários hubs, desconecte e reconecte a mesa e veja
   em qual interface aparece tráfego novo — ou capture em todos e filtre
   depois pelo product ID.
2. Comece a captura **antes** de mexer em qualquer opção e deixe alguns
   segundos de silêncio no início: isso registra o estado inicial e as
   consultas que o Genie faz ao abrir.
3. Mude **uma** opção por vez no Genie (um preset de EQ, um modo de voz,
   uma cor de luz, um interruptor). Para cada mudança:
   - anote a hora e o que mudou no `marcas.txt`;
   - espere 2–3 segundos antes da próxima mudança, para os pacotes de uma
     opção não se misturarem com os da seguinte;
   - quando fizer sentido, volte a opção ao valor anterior (também anotado),
     para capturar o comando nos dois sentidos.
4. Para sliders (volumes, mix), mova em passos grandes e anotados (por
   exemplo 0% → 50% → 100%), em vez de arrastar devagar: arrastar gera uma
   enxurrada de pacotes difícil de separar.
5. Termine a captura e salve como `.pcapng`, junto do `marcas.txt`.

Modelo de `marcas.txt`:

```text
Data: AAAA-MM-DD
Windows: <versão>   Genie: <versão>
Estado inicial: EQ=Padrão, voz=Original, luz=preset 1, ruído=desligado

14:02:10  início da captura
14:02:25  EQ: Padrão -> Jogo
14:02:32  EQ: Jogo -> Padrão
14:02:45  redução de ruído: desligado -> ligado
14:02:52  redução de ruído: ligado -> desligado
14:03:10  fim da captura
```

### Conferindo a captura

Filtre primeiro só a SC8, pelo product ID:

```text
usb.idProduct == 0x0c88
```

Dentro disso, o que interessa são os `SET_REPORT` para a interface HID 5
(`wIndex` 5, `bRequest` 0x09, `wValue` 0x0200 — veja
[docs/hardware.md](hardware.md#hid-interface-5-canal-de-configuração)).
No Wireshark, abra um pacote candidato e confira na árvore do protocolo os
campos da requisição de controle (`SET_REPORT`, `wIndex: 5`) e os bytes do
report. Compare com a [tabela da seção 5](#5-tabela-de-comandos-hid-lida-do-bundle-do-genie-não-validada):
o esperado é um quadro começando com `A5 5A FE`, seguido do comando, do
valor e de `16`, dentro de um report de 256 bytes (o restante tende a ser
preenchimento). Se a captura mostrar outra coisa, **vale a captura** — anote
a diferença na issue em vez de forçar a tabela.

### Enviando

Abra uma issue com o `.pcapng`, o `marcas.txt` e a versão do Genie. Antes de
anexar, lembre da [privacidade](#privacidade-revise-antes-de-anexar): se o
hub tinha teclado/mouse ou outro aparelho, a captura pode conter o tráfego
deles. Nesse caso, recapture com a SC8 sozinha no hub, ou exporte só os
pacotes do filtro acima (Arquivo → Exportar pacotes especificados, com
"Exibidos" marcado) e anexe o arquivo filtrado, dizendo que ele foi filtrado.

## 5. Tabela de comandos HID lida do bundle do Genie (não validada)

> ⚠️ **NÃO VALIDADA — proibido enviar à mesa.** Esta tabela foi lida do
> código do FIFINE Genie (bundle do app), **não** de uma captura no fio.
> Pela regra do projeto, nenhum byte daqui pode ser usado num `SET_REPORT`
> antes de ser conferido, comando a comando, numa captura USBPcap como a da
> [seção 4](#4-captura-no-windows-com-usbpcap-e-wireshark). Se a captura
> discordar desta tabela, a captura vence e esta seção deve ser corrigida.

O que o bundle sugere:

- Transporte: interface HID 5, `SET_REPORT`, report ID 0, report de 256/257
  bytes — coerente com o descritor em
  [docs/hardware.md](hardware.md#hid-interface-5-canal-de-configuração).
- Quadro de comando (6 bytes úteis): `A5 5A FE <comando> <valor> 16`.
- Consulta de estado: `A5 5A FE 00 16` (a resposta traria os campos de
  estado em posições fixas — também a conferir na captura).
- Interruptores (toggles) usariam valor `0`/`1`; a interface do Genie mostra
  volumes em 0–100% mapeados para as faixas da tabela.

| Comando | Função (segundo o bundle) | Valores |
| --- | --- | --- |
| `00` | Preset de luz | 1–12 |
| `01` | Mudo do microfone | 0/1 (valor `20` = reset de fábrica, ver abaixo) |
| `02` | Redução de ruído | 0/1 |
| `03` | 7.1 virtual | 0/1 |
| `04` | Voz (voice changer) | 0 original, 1 elétrico/autotune, 2 velho, 3 monstro, 4 robô, 5 megafone, 6 desenho animado/bebê, 7 feminino, 8 masculino |
| `05` | Monitor em tempo real | 0/1 |
| `06` | 48V (phantom) | 0/1 |
| `07` | Mudo AUX | 0/1 |
| `08` | Mudo do fone | 0/1 |
| `09` | Modo EQ | 0 padrão, 1 filme, 2 música, 3 jogo |
| `0D` | Volume do microfone | 0–43 |
| `0E` | Volume do fone | 0–43 |
| `0F` | Volume do mix (Game/Chat) | 0–22 |
| `10` | Gravação interna | 0/1 (sentido a confirmar: no bundle a lógica aparece invertida em relação ao estado lido) |
| `11` | Interruptor de luz | 0/1 |
| `01` com valor `20` | Reset de fábrica | — (não capturar nem testar sem necessidade; apaga as configurações da mesa) |

Pendências que só a captura (ou a mesa) resolve: se os presets de luz são
mesmo 1–12 pelo Genie (o botão físico teria 15 modos), o sentido do toggle
de gravação interna, o formato exato da resposta à consulta de estado e os
quadros de cor do modo canvas de luz (12 zonas RGB), que não estão nesta
tabela.

## 6. Alternativa com VM e usbmon

Sem um Windows "de verdade" à mão, há dois caminhos — os dois servem para
capturar, mas o resultado vale menos que a captura da seção 4 e deve ser
conferido nela quando possível:

- **Windows em máquina virtual com passthrough USB da SC8 inteira** (não só
  de uma interface): rode o Genie e o USBPcap/Wireshark dentro da VM,
  seguindo a seção 4. Passe o dispositivo `3142:0c88` inteiro; passar só a
  interface de áudio esconde a HID 5 do Genie. Áudio dentro da VM pode
  falhar ou atrasar — para a captura de comandos isso costuma não importar,
  mas anote no `marcas.txt` que foi em VM.
- **usbmon no Linux, com o Genie rodando em VM**: o host Linux captura o
  tráfego USB bruto enquanto a VM (com passthrough) conversa com a mesa.

  ```bash
  lsusb -d 3142:0c88        # anote o número do barramento (Bus)
  sudo modprobe usbmon      # precisa de root; rode conscientemente
  ls /sys/kernel/debug/usb/usbmon/
  ```

  Capture com o Wireshark/tshark na interface `usbmon<N>` do barramento da
  mesa (por exemplo `tshark -i usbmon3 -w captura.pcapng`, também com
  permissão de root ou do grupo apropriado) e filtre depois por
  `usb.idProduct == 0x0c88`, como na seção 4. O usbmon enxerga **todos** os
  aparelhos do barramento: vale o mesmo cuidado de privacidade ao anexar.

Rodar o Genie direto no Wine não é um caminho de captura hoje: sem acesso
confiável à interface HID 5, ele não substitui o Windows para este fim.

## 7. Diagnóstico no Linux: PipeWire e WirePlumber

As fases 0 e 1 vivem no PipeWire; a maioria dos problemas é nó que não
apareceu, link que não foi feito ou padrão (default) que mudou. Comandos de
leitura, sem `sudo`:

```bash
wpctl status                 # aparelhos, sinks, fontes e streams; * = padrão
pw-link -l                   # links (quem está ligado em quem)
pw-link -I -l                # idem, com os IDs dos nós/portas
pactl info                   # servidor, sink/fonte padrão (camada PulseAudio)
pactl list sinks short       # sinks vistos pelos programas PulseAudio
systemctl --user status pipewire wireplumber opensc8-router
journalctl --user -u opensc8-router --since "-30 min"
```

O que conferir, nesta ordem:

1. **A mesa existe para o sistema?** `lsusb -d 3142:0c88` mostra a SC8 e
   `wpctl status` lista **SC8 Chat**, **SC8 Game** e **SC8 Mic**? Se só
   aparece uma saída, a regra do WirePlumber que põe a mesa no perfil
   **pro-audio** pode não ter sido aplicada — reinstale (`./install.sh`) e
   reconecte a mesa. Lembre que, com o perfil padrão, o PipeWire cria só o
   sink da saída Chat e a saída Game fica escondida (veja
   [docs/hardware.md](hardware.md#interfaces)).
2. **Os canais virtuais existem?** Os nós `OpenSC8 <canal>` e a fonte
   **SC8 Stream** aparecem no `wpctl status`? Se não, veja o log do
   roteador (`journalctl --user -u opensc8-router`) e se o serviço está de
   pé (`systemctl --user status opensc8-router`).
3. **Os links estão feitos?** No `pw-link -l`, cada canal deve estar ligado
   ao mix do fone e ao mix da live, e os mixes às saídas **SC8 Chat**/**SC8
   Game** e à fonte **SC8 Stream**. Programa tocando sem link = programa
   fora do canal (regra por programa) ou stream movido na mão.
4. **Volumes e mudo**: `wpctl get-volume @DEFAULT_AUDIO_SINK@` e o volume de
   cada nó no `wpctl status`. A saída Game pode vir de fábrica com volume
   baixo no ALSA; o instalador corrige, mas vale conferir se o fone está
   "quase mudo" só de um lado (Chat x Game).
5. **Reconexão**: ao reconectar a SC8, o roteador religa saídas e mic
   sozinho. Se uma saída travar ao abrir as duas juntas, ele reabre o
   dispositivo e, em último caso, reinicia o PipeWire (1–2 s sem áudio) —
   veja [docs/uso.md](uso.md#reconexão-da-sc8).

### A saída que às vezes muda

Sintoma: o som passa a sair por outro aparelho (HDMI, Bluetooth, saída da
placa-mãe) ou o sink padrão deixa de ser um canal `OpenSC8 *`, sem você ter
mudado nada — por exemplo depois de reconectar a SC8, acordar da suspensão
ou ligar outro aparelho de áudio.

Para diagnosticar, colete **antes e depois** de acontecer:

```bash
wpctl status                              # qual sink está com * (padrão)
wpctl inspect @DEFAULT_AUDIO_SINK@        # detalhes do sink padrão atual
pactl info | grep -i "default sink"       # o padrão visto pelos programas
journalctl --user -u wireplumber --since "-30 min"
```

Pontos de atenção:

- O WirePlumber guarda o aparelho padrão e tenta restaurá-lo; outro aparelho
  que aparece depois (HDMI ao ligar o monitor, fone Bluetooth) pode assumir
  o padrão conforme a prioridade de cada um.
- Se só **um programa** muda de saída e o padrão continua certo, o problema
  tende a ser a regra por programa ou um stream movido manualmente — veja o
  canal dele no `pw-link -l` e as regras em
  `$XDG_CONFIG_HOME/opensc8-mixer/config.json` (campo `rules`), sem anexar o
  arquivo inteiro numa issue pública.
- Anote o que aconteceu logo antes (reconexão, suspensão, outro aparelho
  ligado) e a hora: é isso que permite cruzar com o log do WirePlumber.
- Como contorno enquanto investiga, selecione de novo o canal `OpenSC8 *`
  como saída padrão nas configurações de som do sistema (ou
  `wpctl set-default <id>`, com o ID do `wpctl status`) e veja se ele se
  mantém até o próximo evento.

Se for abrir uma issue sobre isso, junte as saídas de antes/depois e o trecho
do log, revisando os dados pessoais como na
[seção 2](#2-o-que-coletar-num-relatório-de-bug).
