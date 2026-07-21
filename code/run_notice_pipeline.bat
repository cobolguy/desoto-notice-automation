@echo off
REM ==========================================================================
REM  Nightly Paymentus Notice Export pipeline — called by Windows Task Scheduler.
REM  Runs from the project root using the project's venv Python, and appends all
REM  output to a task-level log (the pipeline also writes its own daily log).
REM ==========================================================================
setlocal

REM Project root = parent of this script's folder (code\).
set "SCRIPTDIR=%~dp0"
pushd "%SCRIPTDIR%.."
set "PROJ=%CD%"

if not exist "%PROJ%\paymentus\logs" mkdir "%PROJ%\paymentus\logs"

echo [%DATE% %TIME%] starting notice pipeline >> "%PROJ%\paymentus\logs\task_run.log"

"%PROJ%\.venv\Scripts\python.exe" "%PROJ%\code\notice_pipeline.py" >> "%PROJ%\paymentus\logs\task_run.log" 2>&1
set "RC=%ERRORLEVEL%"

echo [%DATE% %TIME%] pipeline exit code %RC% >> "%PROJ%\paymentus\logs\task_run.log"
popd
endlocal & exit /b %RC%
