@echo off
chcp 65001 >nul
setlocal EnableExtensions DisableDelayedExpansion
cd /d "%~dp0" || goto folder_error
set "VENV_PY=.venv\Scripts\python.exe"

if exist "%VENV_PY%" goto check_version
py -3.12 -c "import sys; sys.exit(sys.version_info[:2] != (3, 12))" >nul 2>&1
if errorlevel 1 goto try_python
py -3.12 -m venv ".venv"
if errorlevel 1 goto venv_error
goto check_version

:try_python
python -c "import sys; sys.exit(sys.version_info[:2] != (3, 12))" >nul 2>&1
if errorlevel 1 goto python_error
python -m venv ".venv"
if errorlevel 1 goto venv_error

:check_version
"%VENV_PY%" -c "import sys; sys.exit(sys.version_info[:2] != (3, 12))" >nul 2>&1
if errorlevel 1 goto version_error
rem Check the pinned versions offline. A ready environment does not need pip.
"%VENV_PY%" -c "from importlib.metadata import version; from pathlib import Path; import streamlit, watchdog, tzdata; pins = (s.split('==') for s in Path('requirements.txt').read_text(encoding='utf-8').splitlines() if s.strip() and not s.lstrip().startswith('#')); raise SystemExit(any(version(name) != expected for name, expected in pins))" >nul 2>&1
if not errorlevel 1 goto run
echo Устанавливаем компоненты трекера. При первой установке нужен интернет.
"%VENV_PY%" -m pip --version >nul 2>&1
if not errorlevel 1 goto install
"%VENV_PY%" -m ensurepip
if errorlevel 1 goto install_error

:install
"%VENV_PY%" -m pip --disable-pip-version-check install -r "requirements.txt"
if errorlevel 1 goto install_error

:run
"%VENV_PY%" -m streamlit run "app.py" --server.address 127.0.0.1 --server.runOnSave true --browser.gatherUsageStats false
if errorlevel 1 goto server_error
exit /b 0

:folder_error
echo Не удалось открыть папку трекера. Распакуйте проект в доступную для записи папку.
goto failed

:python_error
echo Установите Python 3.12 с сайта python.org и включите Windows Launcher или добавление Python в PATH.
goto failed

:venv_error
echo Не удалось создать .venv. Проверьте установку Python 3.12 и права записи в папку проекта.
goto failed

:version_error
echo Окружению .venv нужен Python 3.12. Переименуйте .venv и повторите запуск с установленным Python 3.12.
goto failed

:install_error
echo Не удалось установить компоненты. Проверьте подключение к интернету и повторите запуск.
goto failed

:server_error
echo Не удалось запустить трекер. Подробности указаны выше.

:failed
pause
exit /b 1
