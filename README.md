# Yeelight Control

Aplicativo para Windows que controla uma lâmpada Yeelight Color pela rede local.
Ative o **Controle LAN** no app da Yeelight e conecte o computador à mesma rede da lâmpada.
Abra `YeelightControl.exe` ou siga as [instruções para executar o código](#executar-e-empacotar).

<img src="docs/yeelight-control.png" width="600" alt="Yeelight Control com a lâmpada simulada acesa no preset Leitura, a 3500 K e 65% de brilho">

## Controles

O cabeçalho permanece visível durante a rolagem. O ícone mostra uma prévia
aproximada do tom e do brilho. O botão **Ligar**/**Desligar** mostra a ação
disponível. A indicação de conexão é separada, para distinguir uma lâmpada
apagada de uma lâmpada inacessível.

O app consulta o estado a cada quatro segundos enquanto conectado. O ícone ao
lado de **Conectada** faz a leitura na hora. Uma falha isolada não muda a tela.
Na segunda seguida, o app mostra **Sem conexão** e passa a procurar a lâmpada
sozinho a cada oito segundos, no último endereço e por SSDP. **Procurar lâmpada**
também varre a rede.

Todos os controles funcionam com Tab, Enter, Espaço e, nas barras, as setas.

- **Temperatura** vai de 1700 K a 6500 K. Arraste a faixa ou ajuste em passos
  de 100 K com os botões **−** e **+**. O lado esquerdo é mais quente.
- **Brilho** vai de 1% a 100%. As duas barras atualizam a prévia durante o
  arraste e aplicam o ajuste ao soltar. Também aceitam as setas, Home e End.
- **Cores** oferece sete atalhos e um seletor de cor. O cabeçalho passa a
  exibir o código RGB em hexadecimal. Ajuste a temperatura para voltar ao branco.

### Presets

| Preset | Temperatura | Brilho |
|---|---:|---:|
| Noite | 1700 K | 10% |
| Relaxar | 2700 K | 35% |
| Leitura | 3500 K | 65% |
| Foco | 5000 K | 90% |
| Fria | 6500 K | 100% |

**Salvar preset** guarda o brilho e o tom ativo (temperatura ou cor) com o nome
escolhido. Os presets pessoais ficam abaixo das cores. Use o mesmo nome para
substituir um preset pessoal ou clique em **Excluir** para removê-lo. Escolher
um preset ou uma cor também acende a lâmpada se ela estiver apagada.

Os presets e o último IP ficam em `%APPDATA%\YeelightControl\config.json`.
Perdas de conexão e comandos recusados são registrados em
`%APPDATA%\YeelightControl\error.log`, limitado a 256 KB mais uma cópia anterior.

## Notas sobre o protocolo

O app usa os comandos de [controle local da Yeelight](https://www.yeelight.com/download/Yeelight_Inter-Operation_Spec.pdf).
O protocolo usa JSON-RPC sobre TCP sem autenticação. Qualquer equipamento na
mesma rede local pode controlar o dispositivo.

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

Sem `--ip`, procura por SSDP em todas as interfaces de rede e, 0,7 s depois,
começa também o scan do `/24`. Vale a primeira lâmpada que responder a uma leitura.

## Executar e empacotar

Use Python 3.12 com Tk. Na pasta do projeto, execute no PowerShell

```powershell
python -m pip install -r requirements.txt
python app.py
```

Para rodar os testes com uma lâmpada simulada, use

```powershell
python -m unittest discover -s tests -v
```

Os testes da janela precisam de uma tela gráfica. No Linux sem tela,
use `xvfb-run -a python -m unittest discover -s tests -v` com o Xvfb instalado.

Para criar o executável independente no Windows, execute

```powershell
.\build.ps1
```

O script instala as dependências e gera `dist\YeelightControl.exe`. O arquivo
`assets\yeelight.ico` fornece o ícone do executável e da janela em dez tamanhos,
de 16 a 256 pixels. A versão exibida pelo Windows fica em `assets\version_info.txt`.

### Aviso do SmartScreen

O executável não tem assinatura digital. Quando ele é baixado da internet, o
Windows mostra **O Windows protegeu o computador**, e cada versão nova começa
sem reputação. Nenhuma opção de empacotamento remove esse aviso.

- **Se você baixou o executável** e confia na origem, clique em **Mais informações**
  e em **Executar assim mesmo**. Outra opção é abrir **Propriedades**, marcar
  **Desbloquear** e confirmar antes de abrir.
- **Para distribuir sem aviso**, é preciso publicar na Microsoft Store ou assinar
  com um certificado reconhecido. Mesmo assinado, o programa precisa
  [acumular reputação](https://learn.microsoft.com/windows/apps/package-and-deploy/smartscreen-reputation).

Se o Controle Inteligente de Aplicativos do Windows 11 estiver ativo, ele pode
bloquear programas sem assinatura sem oferecer essa opção.

### Release automática (GitHub Actions)

O fluxo `.github/workflows/build.yml` roda os testes no Windows, usa o mesmo
script e disponibiliza o executável como artefato. Pode ser iniciado manualmente
ou pelo envio de uma tag `v*`. No segundo caso, também publica uma release com o
executável anexado.
