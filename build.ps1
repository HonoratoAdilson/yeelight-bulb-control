# Gera um .exe standalone do Yeelight Control (não precisa de Python
# instalado na máquina que for rodar).
#
# Rodar a partir do PowerShell (não cmd.exe -- ele não aceita o path
# UNC do WSL como diretório de trabalho):
#
#   cd \\wsl.localhost\Ubuntu\home\adilson\yeelight
#   .\build.ps1
#
# Gera dist\YeelightControl.exe

$ErrorActionPreference = "Stop"
Set-Location -LiteralPath $PSScriptRoot

python -m pip install -r requirements.txt "pyinstaller>=6,<7"
if ($LASTEXITCODE -ne 0) { throw "Falha ao instalar dependencias" }

python -m PyInstaller --onefile --windowed --name YeelightControl `
    --icon "assets/yeelight.ico" --add-data "assets/yeelight.ico:assets" `
    --version-file "assets/version_info.txt" --noupx `
    --collect-data customtkinter app.py
if ($LASTEXITCODE -ne 0) { throw "Falha ao empacotar o aplicativo" }

Write-Output "Build feito: dist\YeelightControl.exe"
