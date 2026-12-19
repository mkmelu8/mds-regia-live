@echo off
rem Regia live in modalita' OBS: nessuna finestra, i pannelli stanno dentro OBS.
rem Si chiude con "Chiudi la regia" nel pannello Comandi.
cd /d "%~dp0"
start "" python\pythonw.exe -m regia_live --obs
