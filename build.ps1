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

pip install --upgrade customtkinter pyinstaller

pyinstaller --onefile --windowed --name YeelightControl app.py

Write-Output "Build feito: dist\YeelightControl.exe"
