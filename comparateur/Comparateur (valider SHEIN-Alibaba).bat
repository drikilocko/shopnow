@echo off
rem Lance le comparateur avec la fenetre du navigateur visible :
rem si SHEIN ou Alibaba demandent une verification, validez-la vous-meme une fois.
rem Le profil la garde ensuite ; relancez ensuite Comparateur.bat normalement.
cd /d "%~dp0.."
set NAVIGATEUR_VISIBLE=1
start "" http://127.0.0.1:5050
python -m comparateur
