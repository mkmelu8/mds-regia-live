@echo off
title Regia live - installa il plugin delle camere
cd /d "%~dp0"
python\python.exe -m regia_live.plugin "%~dp0."
