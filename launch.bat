@echo off
:: Launches the recorder using pythonw so no console window appears.
:: Falls back to regular python if pythonw is not found.
where pythonw >nul 2>&1
if %errorlevel%==0 (
    start "" pythonw "%~dp0app.py"
) else (
    start "" python "%~dp0app.py"
)
