@echo off
rem Start Orbis on Windows: double-click this file (or run start.bat in a terminal).
rem Builds the web interface when needed, starts the server and opens the browser.
rem Extra arguments go to "orbis serve", e.g. start.bat --port 8080
setlocal
pushd "%~dp0" || goto :failed

where uv >nul 2>nul
if errorlevel 1 (
  echo uv is not installed. See https://docs.astral.sh/uv/getting-started/installation/
  goto :failed
)
uv run --locked python scripts\ensure_frontend.py
if errorlevel 1 goto :failed
uv run --locked orbis serve --open %*
if errorlevel 1 goto :failed
popd
exit /b 0

:failed
echo.
echo Orbis could not start. See the messages above.
pause
popd
exit /b 1
