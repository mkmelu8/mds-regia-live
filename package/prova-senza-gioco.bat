@echo off
rem Prova senza gioco: gioco finto e piloti inventati, nessuna finestra nera.
cd /d "%~dp0"
set "REGIA_DATA=%LOCALAPPDATA%\MDS-Regia-prova"
start "" python\pythonw.exe -m regia_live --simulate
