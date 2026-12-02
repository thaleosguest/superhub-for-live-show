@echo off
rem SuperHub en mode demo : faux modules, pour essayer la fenetre sans toucher aux vrais programmes.
cd /d "%~dp0"
start "" pyw "%~dp0hub.py" --demo
