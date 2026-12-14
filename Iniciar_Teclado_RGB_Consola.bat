@echo off
cd /d "%~dp0"
echo Iniciando Razer BlackWidow V3 TKL RGB Hotkeys en modo consola...
python -m razer_rgb_hotkeys.app --verbose
pause
