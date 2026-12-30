# Gera um .exe standalone do Yeelight Control (não precisa de Python
# instalado na máquina que for rodar).
#
# Rodar a partir do PowerShell (não cmd.exe -- ele não aceita o path
# UNC do WSL como diretório de trabalho):
#
#   cd \\wsl.localhost\Ubuntu\home\adilson\yeelight
#   .\build.ps1
#
# Precisa do Python 3.12 de 64 bits. Gera dist\YeelightControl.exe e as licencas

$ErrorActionPreference = "Stop"
Set-Location -LiteralPath $PSScriptRoot

python -m pip install --require-hashes -r requirements-build.txt
if ($LASTEXITCODE -ne 0) { throw "Falha ao instalar dependencias" }

New-Item -ItemType Directory -Force -Path dist | Out-Null
Copy-Item -LiteralPath LICENSE -Destination "dist\LICENSE.txt"
python tools/licenses.py dist/THIRD_PARTY_LICENSES.txt
if ($LASTEXITCODE -ne 0) { throw "Falha ao reunir as licencas" }

python -m PyInstaller --onefile --windowed --name YeelightControl `
    --icon "assets/yeelight.ico" --add-data "assets/yeelight.ico:assets" `
    --version-file "assets/version_info.txt" --noupx `
    --add-data "dist/LICENSE.txt:." --add-data "dist/THIRD_PARTY_LICENSES.txt:." `
    --collect-data customtkinter app.py
if ($LASTEXITCODE -ne 0) { throw "Falha ao empacotar o aplicativo" }

Write-Output "Build feito: dist\YeelightControl.exe"
