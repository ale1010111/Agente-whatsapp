@echo off
rem ============================================================
rem  Abre un tunel de Cloudflare hacia el servidor local (puerto 8000).
rem  1. Primero arranca el servidor (iniciar.bat).
rem  2. Copia la direccion https://....trycloudflare.com que aparece abajo.
rem  3. En Meta, la URL del webhook es esa direccion + /webhook/whatsapp
rem  Ojo: la direccion cambia cada vez que abres el tunel.
rem ============================================================
cd /d "%~dp0"

rem Buscamos cloudflared: primero en el PATH y luego en las carpetas habituales.
set "CLOUDFLARED=cloudflared"
where cloudflared >nul 2>nul
if not errorlevel 1 goto abrir
set "CLOUDFLARED=%ProgramFiles%\cloudflared\cloudflared.exe"
if exist "%CLOUDFLARED%" goto abrir
set "CLOUDFLARED=%ProgramFiles(x86)%\cloudflared\cloudflared.exe"
if exist "%CLOUDFLARED%" goto abrir
set "CLOUDFLARED=%~dp0cloudflared.exe"
if exist "%CLOUDFLARED%" goto abrir
echo No encuentro cloudflared. Instalalo con:  winget install Cloudflare.cloudflared
echo y luego vuelve a abrir este archivo.
pause
exit /b 1

:abrir
rem --protocol http2: usa TCP (puerto 443) en vez de QUIC/UDP, que algunas redes bloquean o cortan.
rem --edge-ip-version 4: usa IPv4, para evitar errores de "red no accesible" con IPv6.
"%CLOUDFLARED%" tunnel --protocol http2 --edge-ip-version 4 --url http://localhost:8000
pause