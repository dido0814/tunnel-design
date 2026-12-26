@echo off
chcp 65001 >nul
cd /d "%~dp0"
if not exist .venv\Scripts\python.exe (
  py -3 -m venv .venv || goto err
)
.venv\Scripts\python.exe -c "import numpy, matplotlib, ezdxf, docx, comtypes" 2>nul || .venv\Scripts\python.exe -m pip install -r requirements.txt || goto err
.venv\Scripts\python.exe -m boxtunnel.web
pause
exit /b
:err
echo Setup failed. Install 64-bit Python 3.10+ from python.org and check the network.
pause
