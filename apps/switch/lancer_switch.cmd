@echo off
rem Switch (ex super bridge) : coeur X-Touch (LV1 <-> Lights par SHIFT + DISPLAY), icone pres de l'horloge.
rem Fermer cette fenetre (ou Quit dans l'icone) arrete le pont. Un seul pont X-Touch a la fois :
rem fermer d'abord l'ancien (qlcplus\lancer_lumiere.cmd).
chcp 65001 >nul
title Switch
cd /d "%~dp0"
py -I "%~dp0switch.py" %*
pause
