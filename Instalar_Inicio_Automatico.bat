@echo off
setlocal
set "STARTUP=%APPDATA%\Microsoft\Windows\Start Menu\Programs\Startup\RazerRGBHotkeys.vbs"
set "LAUNCHER=%~dp0Iniciar_Teclado_RGB.vbs"

if exist "%STARTUP%" (
    del /f /q "%STARTUP%"
    echo [OK] Inicio automatico con Windows DESACTIVADO.
) else (
    > "%STARTUP%" echo Set sh = CreateObject("WScript.Shell")
    >> "%STARTUP%" echo sh.Run """%LAUNCHER%""", 0, False
    echo [OK] Inicio automatico con Windows ACTIVADO.
    echo Se iniciara silenciosamente cada vez que enciendas el PC.
)
pause
