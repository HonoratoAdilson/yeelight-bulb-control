# Yeelight Control

**Português** · [English](README.en.md)

Aplicativo para Windows que controla uma lâmpada Yeelight Color direto pela rede
local, sem nuvem, sem conta e sem o celular. Ajusta temperatura, brilho e cor, e
guarda suas combinações como presets.

<img src="docs/yeelight-control.png" width="600" alt="Yeelight Control com a lâmpada acesa no preset Leitura, a 3500 K e 65% de brilho">

> Projeto independente, sem vínculo com a Yeelight ou a Xiaomi. As marcas
> pertencem aos seus donos.

## Instalar

1. No app oficial da Yeelight, ative o **Controle LAN** da lâmpada.
2. Baixe `YeelightControl.exe` na [página de releases](https://github.com/HonoratoAdilson/yeelight-bulb-control/releases/latest).
3. Abra o arquivo com o computador na mesma rede da lâmpada. Não há instalador.

**Requisitos:** Windows 11 de 64 bits. O Windows 10 deve funcionar, mas não foi
testado. O app foi desenvolvido com uma lâmpada de modelo `color`. Outros modelos
que usam o mesmo protocolo podem funcionar em parte.

### Aviso do Windows ao abrir

O Windows pode mostrar **O Windows protegeu o computador**, porque o executável
não tem um certificado de assinatura da Microsoft. Se você baixou da página
acima, clique em **Mais informações** e em **Executar assim mesmo**. Se o Controle
Inteligente de Aplicativos do Windows 11 estiver ativo, ele pode bloquear o app
sem oferecer essa opção.

### Conferir o download

A partir da versão 1.1.0, cada release é gerada pelo GitHub Actions com um
[atestado de procedência](https://docs.github.com/actions/security-for-github-actions/using-artifact-attestations)
assinado. Ele prova que o arquivo saiu do código deste repositório. Com o
[GitHub CLI](https://cli.github.com), execute

```powershell
gh attestation verify YeelightControl.exe --repo HonoratoAdilson/yeelight-bulb-control
```

Sem o GitHub CLI, compare o resultado de `Get-FileHash YeelightControl.exe` com o
arquivo `SHA256SUMS.txt` da mesma release.

## Usar

O botão **Ligar**/**Desligar** mostra a ação disponível. O ícone da lâmpada mostra
uma prévia aproximada do tom e do brilho, e o cabeçalho separa uma lâmpada apagada
de uma lâmpada sem conexão.

- **Temperatura** vai de 1700 K a 6500 K. Arraste a faixa ou ajuste em passos
  de 100 K com os botões **−** e **+**. O lado esquerdo é mais quente.
- **Brilho** vai de 1% a 100%. As duas barras atualizam a prévia durante o
  arraste e aplicam o ajuste ao soltar.
- **Cores** oferece sete atalhos e um seletor de cor. Ajuste a temperatura para
  voltar ao branco.
- **Teclado:** use Tab, Enter e Espaço. Nas barras, use as setas, Home e End.

### Presets

| Preset | Temperatura | Brilho |
|---|---:|---:|
| Noite | 1700 K | 10% |
| Relaxar | 2700 K | 35% |
| Leitura | 3500 K | 65% |
| Foco | 5000 K | 90% |
| Fria | 6500 K | 100% |

**Salvar preset** guarda o brilho e o tom ativo com o nome escolhido. Use o mesmo
nome para substituir um preset pessoal ou clique em **Excluir** para removê-lo.
Escolher um preset ou uma cor também acende a lâmpada se ela estiver apagada.

### Se a lâmpada não aparecer

- Confirme que o **Controle LAN** está ativo e que a lâmpada tem energia.
- Conecte o computador à mesma rede da lâmpada. Redes de convidados costumam
  isolar os aparelhos.
- Clique em **Procurar lâmpada**. Além da busca normal, o app testa os endereços
  da rede local.
- Se o Firewall do Windows perguntar, permita o acesso em redes privadas.

Quando perde a conexão, o app procura a lâmpada sozinho a cada oito segundos.
Se houver mais de uma lâmpada, ele usa a última conectada ou a primeira que responder.

## Privacidade e segurança

- O app fala só com a rede local. Não tem telemetria, conta nem atualização
  automática.
- Os presets e o último IP ficam em `%APPDATA%\YeelightControl\config.json`. O
  registro de erros fica em `error.log`, na mesma pasta, com até 256 KB e uma
  cópia anterior. Para remover tudo, apague a pasta e o executável.
- O protocolo da Yeelight não tem senha nem criptografia. Com o **Controle LAN**
  ativo, qualquer aparelho da sua rede pode controlar a lâmpada, com ou sem este app.

Para relatar uma falha de segurança, veja [SECURITY.md](SECURITY.md).

## Desenvolver

Use Python 3.12 com Tk. Na pasta do projeto, execute

```powershell
python -m pip install -r requirements.txt
python app.py
python -m unittest discover -s tests -v
```

Os testes usam lâmpadas simuladas e não acessam a rede local. Os da janela precisam
de uma tela gráfica. No Linux sem tela, use `xvfb-run -a`.

`build.ps1` gera `dist\YeelightControl.exe` no Windows, com as versões exatas de
`requirements-build.txt`. O fluxo `.github/workflows/build.yml` faz o mesmo a cada
alteração. Para publicar, atualize a versão em `assets/version_info.txt` e envie
uma tag igual, como `v1.1.0`.

As [notas sobre o protocolo](docs/protocolo.md) explicam a comunicação com a
lâmpada e o uso de `yeelight.py` pela linha de comando. Relatos e sugestões são
bem-vindos nas [issues](https://github.com/HonoratoAdilson/yeelight-bulb-control/issues).

## Licença

[MIT](LICENSE). O executável inclui bibliotecas de terceiros, com as licenças
reunidas em `THIRD_PARTY_LICENSES.txt` em cada release. O ícone da lâmpada foi
criado com um gerador de imagens por IA.
