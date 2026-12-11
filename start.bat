@echo off
rem Start Orbis on Windows: double-click this file (or run start.bat in a terminal).
rem Installs uv if you agree, builds the web interface when needed (source checkouts only),
rem starts the server and opens the browser.
rem Extra arguments go to "orbis serve", e.g. start.bat --port 8080
setlocal
pushd "%~dp0" || goto :failed

where uv >nul 2>nul
if errorlevel 1 call :install_uv
if errorlevel 1 goto :failed
uv run --locked --no-dev python scripts\ensure_frontend.py
if errorlevel 1 goto :failed
uv run --locked --no-dev orbis serve --open %*
if errorlevel 1 goto :failed
popd
exit /b 0

:install_uv
echo Orbis needs uv, a free tool by Astral that downloads Python and the libraries Orbis
echo uses. It installs into your user folder (%USERPROFILE%\.local\bin) and needs no
echo administrator rights. More: https://docs.astral.sh/uv/
echo.
set "answer=Y"
set /p "answer=Install uv now? [Y/n] "
if /i "%answer:~0,1%"=="n" (
  echo Orbis cannot start without uv.
  exit /b 1
)
powershell -NoProfile -ExecutionPolicy ByPass -Command "irm https://astral.sh/uv/install.ps1 | iex"
if errorlevel 1 (
  echo Installing uv failed. See the messages above.
  exit /b 1
)
set "PATH=%USERPROFILE%\.local\bin;%PATH%"
where uv >nul 2>nul
if errorlevel 1 (
  echo uv was installed but cannot be found. Close this window and start Orbis again.
  exit /b 1
)
echo.
exit /b 0

:failed
echo.
echo Orbis could not start. See the messages above.
pause
popd
exit /b 1
