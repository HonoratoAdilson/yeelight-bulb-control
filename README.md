# Yeelight LAN Control — notas e wrapper

Investigação da API local (LAN Control) da lâmpada Yeelight, como
alternativa ao app oficial. Protocolo é JSON-RPC simples sobre TCP, sem
autenticação nenhuma — qualquer host na mesma rede local pode controlar
o dispositivo.

## Dispositivo encontrado

| | |
|---|---|
| Hostname | `YeelightColorBulb-8628.local` |
| IP (na rede de casa) | `192.168.1.107` (DHCP — pode mudar; considerar reserva no roteador) |
| Porta | `55443/tcp` |
| Modelo | `color` (bulbo de cor simples, sem camada de luz ambiente) |
| Firmware | `65` |

## Como foi descoberto

O método "correto" do protocolo é SSDP: mandar um `M-SEARCH` multicast
para `239.255.255.250:1982` com `ST: wifi_bulb` e ouvir a resposta, que
inclui um header `Location: yeelight://<ip>:<port>`.

Isso **não funciona rodando dentro do WSL2**, porque o WSL2 fica atrás
de uma sub-rede NAT própria (`172.21.64.0/20` neste caso) e multicast
não atravessa esse NAT até a LAN física do roteador
(`192.168.1.0/24`). Rodando o mesmo código direto no Windows/Mac/Linux
"de verdade" na LAN, o SSDP deve funcionar de primeira.

Fallback usado aqui: varrer o `/24` da rede testando a porta `55443`
em paralelo (ver `discover_scan` em `yeelight.py`). Foi assim que o
dispositivo foi achado (`nmap -p 55443 -Pn --open 192.168.1.0/24`,
depois portado para Python).

Detalhe que gerou falso-negativo na primeira tentativa: o timeout de
conexão precisa ser generoso (usamos 1s) — a latência via NAT do WSL2
até a lâmpada ficou em ~300-400ms, e um timeout de 0.3s descartava a
conexão real antes dela completar.

## Protocolo

Conecta via TCP na porta 55443, manda uma linha JSON terminada em
`\r\n`, recebe uma linha JSON de volta:

```
→ {"id":1,"method":"get_prop","params":["power","bright"]}\r\n
← {"id":1,"result":["on","100"]}
```

Erros vêm como `{"id":1,"error":{"code":...,"message":"..."}}`.

## Dados que dá pra ler (`get_prop`)

| Campo | Exemplo lido | O que é |
|---|---|---|
| `power` | `on` | ligado/desligado |
| `bright` | `1` | brilho, 1-100% |
| `ct` | `3500` | temperatura de cor em Kelvin |
| `rgb` | `16711680` | última cor RGB usada (inteiro 0xRRGGBB), fica salva mesmo fora do modo cor |
| `hue` / `sat` | `359` / `100` | mesma cor em HSV |
| `color_mode` | `2` | modo ativo: `1`=RGB, `2`=temperatura de cor, `3`=HSV |
| `flowing` | `0` | se está rodando um efeito de transição (color flow) |
| `delayoff` | `0` | minutos restantes do timer de auto-desligar (0 = nenhum) |
| `music_on` | `0` | modo música ligado/desligado |
| `name` | `''` | nome customizado salvo no firmware (vazio = nunca setado) |
| `model` | `color` | modelo do dispositivo |
| `fw_ver` | `65` | versão do firmware |
| `bg_*`, `nl_br`, `active_mode` | `''` | específicos de luminárias com camada de luz ambiente — este modelo não tem, sempre vêm vazios |

Campo pedido que o firmware não reconhece/suporta volta como `""`, não
como erro — então dá pra sempre pedir a lista cheia (`ALL_PROPS` em
`yeelight.py`) sem medo de quebrar em modelos diferentes.

Também dá pra consultar `cron_get` (timer de desligamento automático) —
neste dispositivo veio vazio (`[]`), nenhum timer configurado.

## Até onde a API vai

O que existe:
- Estado completo e em tempo real (tudo listado acima).
- **Notificações push**: mantendo a conexão TCP aberta, a lâmpada
  manda sozinha `{"method":"props","params":{...}}` sempre que algo
  muda — inclusive mudanças feitas pelo app oficial ou pelo
  interruptor físico. Ainda não implementado no wrapper (próximo
  passo natural: um `monitor()` que fica lendo esse socket).

O que **não** existe:
- Histórico de uso / log de eventos.
- Consumo de energia.
- Timestamp de última alteração.

É um protocolo de controle e leitura de estado atual, não de
telemetria — não guarda nada além do estado corrente do dispositivo.

## Uso do wrapper (`yeelight.py`)

```
python3 yeelight.py status                          # resumo (power/bright/mode/model)
python3 yeelight.py props                            # todas as propriedades, raw
python3 yeelight.py cron                             # timer de auto-desligar
python3 yeelight.py on / off / toggle

python3 yeelight.py --ip 192.168.1.107 status        # pula discovery
python3 yeelight.py --subnet 192.168.1.0/24 status   # força a sub-rede pro fallback de scan
```

Sem `--ip`, tenta SSDP e cai pro scan do `/24` se não achar nada.

## App Windows (`app.py`)

Janela simples (customtkinter): botão de liga/desliga e slider de
brilho com botão "Aplicar". Descobre a lâmpada sozinho ao abrir
(cache do último IP + rescan manual).

```
python app.py
```

Build local do `.exe` (precisa rodar no Windows, não no WSL — ver
`build.ps1`):

```
pip install customtkinter pyinstaller
pyinstaller --onefile --windowed --name YeelightControl app.py
```

### Release automática (GitHub Actions)

`.github/workflows/build.yml` builda o `.exe` num runner Windows e:
- em qualquer push/dispatch: publica o `.exe` como build artifact;
- em push de uma tag `v*` (ex: `v1.0.0`): cria um Release no GitHub
  com o `.exe` anexado.

Pra gerar um release: `git tag v1.0.0 && git push origin v1.0.0`.
