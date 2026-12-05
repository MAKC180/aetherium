# installer.py — «установка» лаунчера.
#
# Лаунчер живёт в постоянной папке %LOCALAPPDATA%\Aetherium\Aetherium.exe,
# а на рабочем столе и в меню «Пуск» лежат ярлыки «Aetherium».
# Если запустить скачанный файл (например, из «Загрузок»), он копирует себя туда,
# делает ярлыки и открывает уже установленную копию.

import os
import sys
import shutil
import subprocess
import updater   # отсюда: is_exe(), version_tuple(), start_exe()

APP_NAME = "Aetherium"
INSTALL_DIR = os.path.join(os.environ["LOCALAPPDATA"], APP_NAME)   # куда ставим лаунчер
INSTALLED_EXE = os.path.join(INSTALL_DIR, APP_NAME + ".exe")
VERSION_FILE = os.path.join(INSTALL_DIR, "version.txt")             # какая версия там стоит



# ---------- Установка лаунчера ----------

def read_installed_version():
    # Какая версия лежит в папке установки ("0" — если ещё ничего не ставили)
    try:
        with open(VERSION_FILE, "r", encoding="utf-8") as f:
            return f.read().strip()
    except OSError:
        return "0"


def write_installed_version(version):
    os.makedirs(INSTALL_DIR, exist_ok=True)
    with open(VERSION_FILE, "w", encoding="utf-8") as f:
        f.write(version)


def make_shortcuts():
    # Ярлыки «Aetherium» на рабочем столе и в меню «Пуск».
    # Делаем их через PowerShell: у Windows для этого есть готовый объект WScript.Shell.
    # Путь к рабочему столу спрашиваем у Windows — так он правильный, даже если рабочий стол в OneDrive.
    script = (
        "$shell = New-Object -ComObject WScript.Shell; "
        "foreach ($folder in [Environment]::GetFolderPath('Desktop'), [Environment]::GetFolderPath('Programs')) { "
        "  $link = $shell.CreateShortcut((Join-Path $folder 'Aetherium.lnk')); "
        "  $link.TargetPath = $env:AETHERIUM_EXE; "
        "  $link.WorkingDirectory = $env:AETHERIUM_DIR; "
        "  $link.Save() }"
    )
    # Путь к exe передаём через переменные окружения — так не страшны пробелы и кавычки в пути
    env = os.environ.copy()
    env["AETHERIUM_EXE"] = INSTALLED_EXE
    env["AETHERIUM_DIR"] = INSTALL_DIR
    subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", script],
                   env=env, creationflags=subprocess.CREATE_NO_WINDOW, timeout=60)


def install_if_needed(version):
    # Вызывается в самом начале. Возвращает True, если запущена установленная копия
    # и этот лаунчер должен сразу закрыться.
    if not updater.is_exe():
        return False   # запущены как launcher.py (разработка) — ничего не ставим

    here = os.path.abspath(sys.executable)
    if os.path.normcase(here) == os.path.normcase(INSTALLED_EXE):
        write_installed_version(version)   # мы и есть установленная копия — запоминаем её версию
        return False

    try:
        os.makedirs(INSTALL_DIR, exist_ok=True)
        # Копируем себя, только если установленной копии нет или она старее.
        # (Иначе старый скачанный файл «откатывал» бы свежую версию.)
        installed = read_installed_version()
        if not os.path.exists(INSTALLED_EXE) or \
                updater.version_tuple(version) > updater.version_tuple(installed):
            shutil.copy2(here, INSTALLED_EXE)
            write_installed_version(version)
        make_shortcuts()
        # Открываем установленную копию и говорим ей, откуда нас запускали
        updater.start_exe(INSTALLED_EXE, ["--installed-from", here])
        return True
    except Exception:
        # Что-то не получилось (например, установленная копия сейчас открыта) —
        # просто работаем отсюда, как раньше
        return False


def installed_from():
    # Если нас открыл установщик — путь к файлу, из которого запускали (иначе None)
    if "--installed-from" in sys.argv:
        position = sys.argv.index("--installed-from")
        if position + 1 < len(sys.argv):
            return sys.argv[position + 1]
    return None
