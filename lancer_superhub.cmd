@echo off
rem SuperHub for LV1/QLC+/ARENA : lance, arrete et surveille les programmes du spectacle (icone pres de l horloge).
rem Demande les droits administrateur (XTouch-LV1 et X32 Gain Recall en ont besoin).
cd /d "%~dp0"
start "" pyw "%~dp0hub.py" %*
