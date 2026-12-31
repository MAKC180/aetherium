# launcher.py — Aetherium: окно лаунчера.
# Окно (tkinter) + работа в фоне (поток), чтобы окно не «зависало» во время скачивания.

import os
import sys           # где лежат картинки внутри .exe
import re           # проверка ника по шаблону
import json          # сохранение настроек в файл
import uuid
import queue         # «почтовый ящик» между фоновой работой и окном
import ctypes        # чтобы спросить у Windows, сколько памяти в компьютере
import hashlib
import shutil        # удаление папки целиком (испорченная Java)
import time          # пауза между проверками сервера
import threading     # запуск работы в фоне
import subprocess
import tempfile      # временная папка для установщика NeoForge
import zipfile       # проверка, что установщик скачался целым
import requests     # чтобы узнать ошибку «связь оборвалась»
import tkinter as tk
from tkinter import ttk, messagebox, simpledialog, filedialog

import minecraft_launcher_lib as mll
import pack_sync
import updater
import accounts      # вход и регистрация (репозиторий aetherium-players)
import server_status # включён ли сервер и кто на нём играет
import installer     # установка в постоянную папку, ярлыки, переезд со старого имени
import discord_status  # статус «Играет в Aetherium» в Discord
import server_list   # добавляем наш сервер в список «Сетевая игра»
import game_options  # настройки самой игры: полный экран, размер окна, язык
import own_mods      # «Мои моды» игрока и список запрещённых модов
import xray_check    # прячем X-ray текстурпаки
import guard_ticket  # «пропуск» на сервер для мода Aetherium Guard
import admin_lock    # пароль администратора для «Моих модов»
import admin_panel   # «Админ-панель»: игроки и моды сборок
import pack_admin    # проверка ключа администратора
import radmin_embed  # плашка Radmin VPN внутри окна лаунчера
import custom_packs  # «Свои сборки» (тестовая версия)
import mod_manager   # менеджер модов своей сборки (поиск на Modrinth)

# ---------- Настройки ----------
LAUNCHER_VERSION = "2.0"

# Запустили скачанный файл (не из папки установки)? Тогда ставим лаунчер,
# делаем ярлыки, открываем установленную копию — а сами сразу закрываемся.
if installer.install_if_needed(LAUNCHER_VERSION):
    sys.exit(0)

GAME_DIR = os.path.join(os.environ["APPDATA"], ".aetherium")   # папка игры
SETTINGS_FILE = os.path.join(GAME_DIR, "aetherium_settings.json")
MIN_RAM = 2           # меньше 2 ГБ сборка точно не запустится
NICK_RULE = r"[A-Za-z0-9_]{3,16}"   # ник: 3–16 символов, латиница, цифры и _ (так требует Minecraft)

# Цвета окна
BG = "#0f1e3a"          # фон — тёмно-синий
FG = "#d6dde8"          # обычный текст — светло-серый
WHITE = "#ffffff"       # белый — только заголовок и надписи на кнопках, чтобы не слепило
MUTED = "#93a6c2"       # подсказки и статус — серо-голубой
ACCENT = "#3b82d6"      # синие кнопки («Сохранить», «Создать аккаунт»)
LIGHT_BLUE = "#7cc4f5"  # голубой — ссылки и ползунок
TROUGH = "#1f3560"      # дорожка ползунка и подсветка шестерёнки
FIELD = "#e3e9f2"       # поля ввода — светло-серые, не ярко-белые
PLAY = "#f08c2a"        # оранжевая кнопка «Играть»
PLAY_HOVER = "#f6a24e"    # чуть светлее — когда на кнопку навели мышь
PLAY_PRESSED = "#d9771a"  # чуть темнее — в момент нажатия
BETA = "#2f9e6e"          # зелёная кнопка бета-сборки StrongMine
BETA_HOVER = "#41b884"
BETA_PRESSED = "#24805a"
EPIC = "#7b5cd6"          # фиолетовая кнопка EPIC MINI GAMES
EPIC_HOVER = "#9479e3"
EPIC_PRESSED = "#6446bd"

# Сборки, в которые можно играть.
#   repo     — репозиторий на GitHub, где лежит сборка;
#   folder   — где сборка лежит внутри репозитория ("" — в корне);
#   subdir   — папка игры этой сборки внутри .aetherium: моды, миры, настройки игры.
#              У StrongMine и EPIC MINI GAMES она своя, чтобы их моды и миры не смешивались
#              с основной. Minecraft, Java и NeoForge у сборок общие — второй раз их не качаем.
MAIN_PACK = {"name": "TerraSouth Arkaim", "repo": "MAKC180/aetherium-pack", "folder": "", "subdir": ""}
STRONGMINE_PACK = {"name": "StrongMine", "repo": "MAKC180/aetherium-pack", "folder": "strongmine/",
                   "subdir": "strongmine"}
# EPIC MINI GAMES обновляет друг своей программой «EPIC обновление модов» — поэтому отдельный репозиторий
EPIC_PACK = {"name": "EPIC MINI GAMES", "repo": "MAKC180/aetherium-epic", "folder": "", "subdir": "epic"}
PACKS = [MAIN_PACK, EPIC_PACK, STRONGMINE_PACK]   # все сборки — для окна «Настройки Minecraft»

# «Мои моды»: сюда игрок кладёт свои моды, лаунчер добавляет их в любую сборку
MY_MODS_DIR = os.path.join(GAME_DIR, "my_mods")
# Ключ администратора (меняет сборки на GitHub) — лежит только у админов
ADMIN_KEY_FILE = os.path.join(GAME_DIR, "admin_key.txt")


def pack_key(pack):
    # Короткое имя сборки для файла настроек: "main", "epic", "strongmine"
    return pack["subdir"] or "main"

# «Почтовый ящик»: фоновая работа кладёт сюда сообщения, окно их забирает.
# Так нужно, потому что менять окно tkinter можно только из главного потока.
messages = queue.Queue()


# ---------- Настройки игрока (ник и память) ----------

class MemoryStatus(ctypes.Structure):
    # «Анкета», которую заполняет Windows (функция GlobalMemoryStatusEx).
    # Поля должны идти именно в таком порядке — так их описывает Windows.
    _fields_ = [
        ("dwLength", ctypes.c_ulong),
        ("dwMemoryLoad", ctypes.c_ulong),
        ("ullTotalPhys", ctypes.c_ulonglong),      # всего памяти — это нам и нужно
        ("ullAvailPhys", ctypes.c_ulonglong),
        ("ullTotalPageFile", ctypes.c_ulonglong),
        ("ullAvailPageFile", ctypes.c_ulonglong),
        ("ullTotalVirtual", ctypes.c_ulonglong),
        ("ullAvailVirtual", ctypes.c_ulonglong),
        ("ullAvailExtendedVirtual", ctypes.c_ulonglong),
    ]


def get_max_ram():
    # Сколько всего памяти в компьютере (в ГБ) — это максимум ползунка
    status = MemoryStatus()
    status.dwLength = ctypes.sizeof(MemoryStatus)
    ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status))
    total_gb = round(status.ullTotalPhys / 1024 ** 3)
    return max(MIN_RAM, total_gb)


def load_settings():
    # Читаем сохранённые настройки. Если файла ещё нет — значения по умолчанию.
    try:
        with open(SETTINGS_FILE, "r", encoding="utf-8") as f:
            settings = json.load(f)
    except (OSError, ValueError):
        settings = {}
    # Раньше память хранилась текстом "6 ГБ", теперь числом 6 — понимаем оба варианта
    ram = settings.get("ram", 6)
    if isinstance(ram, str):
        ram = int(ram.split()[0])
    settings["ram"] = ram
    settings.setdefault("password", "")
    settings.setdefault("remember", True)
    settings.setdefault("window_size", "Автоматически")   # размер окна игры (окно «Настройки Minecraft»)
    settings.setdefault("disabled_mods", [])   # старое общее место выключенных модов (до версии 1.4)
    settings.setdefault("beta", False)         # бета-режим: видна кнопка сборки StrongMine
    # У каждой сборки свои настройки: память, размер окна, выключенные моды.
    # Раньше они были общими — те значения становятся стартовыми для всех сборок.
    packs = settings.setdefault("packs", {})
    for pack in PACKS:
        own = packs.setdefault(pack_key(pack), {})
        own.setdefault("ram", ram)
        own.setdefault("window_size", settings["window_size"])
        # выключенные необязательные моды сборки (по названию из списка сборки)
        own.setdefault("disabled_mods", settings["disabled_mods"] if pack is MAIN_PACK else [])
        own.setdefault("disabled_own", [])   # выключенные «Мои моды» (по имени файла)
    return settings


def pack_settings(pack):
    # Настройки одной сборки: {"ram": 6, "window_size": ..., "disabled_mods": [...], "disabled_own": [...]}
    return settings["packs"][pack_key(pack)]


def write_settings():
    # Записываем все настройки (словарь settings) в файл
    os.makedirs(GAME_DIR, exist_ok=True)
    with open(SETTINGS_FILE, "w", encoding="utf-8") as f:
        json.dump(settings, f, ensure_ascii=False)


def save_settings(nickname, password, remember):
    # Пароль сохраняем на компьютере игрока, только если стоит галочка «Запомнить»
    # (память и размер окна сохраняет окно «Настройки Minecraft»)
    settings["nickname"] = nickname
    settings["password"] = password if remember else ""
    settings["remember"] = remember
    write_settings()


def offline_uuid(name):
    # ID игрока из ника — как в офлайн-режиме Minecraft (объяснение в test_launch.py)
    digest = hashlib.md5(("OfflinePlayer:" + name).encode("utf-8")).digest()
    return str(uuid.UUID(bytes=digest, version=3))


# ---------- Фоновая работа ----------

def make_callback():
    # Эти функции не трогают окно напрямую — только кладут сообщения в ящик
    return {
        "setStatus": lambda text: messages.put(("status", text)),
        "setMax": lambda maximum: messages.put(("max", maximum)),
        "setProgress": lambda value: messages.put(("value", value)),
    }


def check_launcher_update():
    # Запускается один раз при старте лаунчера
    if not updater.is_exe():
        # Запущены как launcher.py (во время разработки) — обновлять нечего
        messages.put(("done",))
        return

    callback = make_callback()
    try:
        callback["setStatus"]("Проверяю обновления лаунчера...")
        update = updater.check_for_update(LAUNCHER_VERSION)
        if update:
            new_version, download_url = update
            callback["setStatus"]("Скачиваю новую версию лаунчера " + new_version + "...")
            updater.install_update(download_url, callback)
            messages.put(("restart",))   # новая версия запущена — закрываем эту
            return
        callback["setStatus"]("Готов к запуску")
    except Exception:
        # Обновление не удалось (нет интернета и т.п.) — играть всё равно можно
        callback["setStatus"]("Не удалось проверить обновления лаунчера")
    messages.put(("done",))


def watch_server():
    # Работает в фоне всё время, пока открыт лаунчер:
    # раз в 30 секунд узнаёт статус сервера и кладёт его в «почтовый ящик».
    address = None
    while True:
        if address is None:
            # Адрес сервера берём из сборки на GitHub (modpack.json -> "server")
            try:
                server = pack_sync.get_modpack().get("server")
            except Exception:
                server = None
            if server:
                address = server["address"]
        if address:
            messages.put(("server", server_status.get_status(address)))
        time.sleep(30)


def install_minecraft(mc_version, callback):
    # Ставим (или проверяем) Minecraft вместе с Java.
    # Если файл Java испорчен и Windows не даёт его заменить —
    # удаляем всю папку с Java (runtime) и ставим ещё раз.
    runtime_dir = os.path.join(GAME_DIR, "runtime")
    try:
        mll.install.install_minecraft_version(mc_version, GAME_DIR, callback=callback)
    except PermissionError as error:
        # Ошибка не в папке Java — такое не чиним, пусть покажется игроку
        bad_file = os.path.normcase(str(error.filename))
        if not bad_file.startswith(os.path.normcase(runtime_dir)):
            raise
        callback["setStatus"]("Java повреждена — скачиваю заново...")
        shutil.rmtree(runtime_dir)   # если файл всё ещё занят — здесь будет та же ошибка
        mll.install.install_minecraft_version(mc_version, GAME_DIR, callback=callback)


# Инструкция, если связь оборвалась при скачивании (по-русски и по-китайски — для друга из Китая)
NETWORK_HELP = (
    "Связь оборвалась во время скачивания.\n"
    "Так бывает при плохом интернете или если провайдер режет зарубежные серверы (например, в Китае).\n\n"
    "Что сделать:\n"
    "1. Нажми «Играть» ещё раз. Уже скачанное лаунчер заново не качает.\n"
    "2. Не помогает — включи VPN на время установки. Потом для игры он не нужен.\n\n"
    "下载时连接中断。\n"
    "1. 再次点击「Играть」（开始游戏）。已下载的文件不会重新下载。\n"
    "2. 如果仍然失败，请在安装期间开启 VPN。安装完成后玩游戏不需要 VPN。"
)

# Инструкция, если игра упала сразу после запуска. {log} — путь к файлу с причиной
CRASH_HELP = (
    "Игра закрылась с ошибкой.\n\n"
    "Чаще всего это недокачанные файлы игры после обрыва связи.\n"
    "Нажми «Да» — лаунчер удалит файлы установки Minecraft и NeoForge\n"
    "(моды, миры и настройки останутся). Потом нажми «Играть» — всё скачается заново.\n"
    "Если интернет плохой — включи VPN на время установки.\n\n"
    "Не помогло — пришли админу этот файл:\n{log}\n\n"
    "游戏异常关闭。通常是网络中断导致游戏文件下载不完整。\n"
    "点击「Да」（是）：启动器会删除 Minecraft 和 NeoForge 的安装文件（模组、存档和设置会保留）。\n"
    "然后点击「Играть」（开始游戏）重新下载。网络不好时请开启 VPN。\n"
    "如果还是不行，请把上面的文件发给管理员。"
)


# Откуда брать установщик NeoForge.
# OFFLINE — наш установщик на GitHub: всё нужное уже внутри, в интернет он не ходит
# (из Китая серверы NeoForge часто недоступны). Делает его Claude для каждой версии NeoForge.
# OFFICIAL — обычный установщик NeoForge: сам докачивает файлы с серверов NeoForge и Mojang.
NEOFORGE_OFFLINE_URL = "https://github.com/MAKC180/aetherium-pack/releases/download/neoforge/neoforge-{v}-offline.jar"
NEOFORGE_OFFICIAL_URL = "https://maven.neoforged.net/releases/net/neoforged/neoforge/{v}/neoforge-{v}-installer.jar"

# Если NeoForge так и не встал. {log} — файл, где написана причина
NEOFORGE_HELP = (
    "Не получилось установить NeoForge.\n\n"
    "Чаще всего это обрыв связи с серверами NeoForge или Mojang.\n"
    "Нажми «Играть» ещё раз. Не помогает — включи VPN на время установки.\n\n"
    "Не помогло — пришли админу этот файл:\n{log}\n\n"
    "NeoForge 安装失败。通常是与服务器的连接中断。\n"
    "请再次点击「Играть」（开始游戏）。如果仍然失败，请在安装期间开启 VPN。\n"
    "如果还是不行，请把上面的文件发给管理员。"
)


def install_neoforge(neoforge_version, java_path, status):
    # Ставим NeoForge. Сначала наш офлайн-установщик с GitHub (GitHub работает почти везде),
    # если его нет или он не сработал — официальный установщик, до 3 попыток
    # (уже скачанные им файлы он второй раз не качает, так что каждая попытка продвигается дальше).
    log_path = os.path.join(GAME_DIR, "logs", "neoforge-install.txt")   # сюда пишет установщик
    os.makedirs(os.path.dirname(log_path), exist_ok=True)
    open(log_path, "wb").close()   # очищаем файл от прошлой установки
    # Установщику нужен файл профилей, как у обычного лаунчера Minecraft
    if not mll.vanilla_launcher.do_vanilla_launcher_profiles_exists(GAME_DIR):
        mll.vanilla_launcher.create_empty_vanilla_launcher_profiles_file(GAME_DIR)

    # (ссылка, что добавить к команде, надпись для игрока)
    tries = [(NEOFORGE_OFFLINE_URL, ["--offline"], "")]
    for number in range(1, 4):
        tries.append((NEOFORGE_OFFICIAL_URL, [], " (попытка " + str(number) + " из 3)"))

    with tempfile.TemporaryDirectory(prefix="aetherium-") as temp_dir:
        installer = os.path.join(temp_dir, "installer.jar")
        downloaded = None   # какой установщик сейчас лежит в installer
        for url, extra, note in tries:
            url = url.format(v=neoforge_version)
            status("Ставлю NeoForge " + neoforge_version + note + "...")
            if downloaded != url:
                try:
                    pack_sync.download_file("", "", installer, url)
                except requests.RequestException:
                    continue   # этот установщик не скачался — пробуем следующий
                if not zipfile.is_zipfile(installer):
                    continue   # скачалось что-то не то
                downloaded = url
            with open(log_path, "ab") as log:
                log.write(("\n===== " + url + " " + " ".join(extra) + "\n").encode("utf-8"))
                log.flush()
                result = subprocess.run([java_path, "-jar", installer, "--install-client", GAME_DIR] + extra,
                                        cwd=temp_dir, stdout=log, stderr=subprocess.STDOUT,
                                        creationflags=subprocess.CREATE_NO_WINDOW)
            if result.returncode == 0:
                return   # NeoForge установлен
    raise RuntimeError(NEOFORGE_HELP.format(log=log_path))


def is_network_error(error):
    # Это обрыв связи при скачивании? (например, ошибка 10054 «хост разорвал подключение»)
    if isinstance(error, (requests.ConnectionError, requests.Timeout,
                          requests.exceptions.ChunkedEncodingError, ConnectionError, TimeoutError)):
        return True
    text = str(error)
    return "10054" in text or "Connection aborted" in text or "Не удалось скачать файл" in text


def repair_install():
    # Удаляем файлы установки Minecraft, Java и NeoForge — при «Играть» они скачаются заново.
    # Моды, миры и настройки лежат в других папках и не трогаются.
    for folder in ("versions", "runtime", os.path.join("libraries", "net", "neoforged")):
        shutil.rmtree(os.path.join(GAME_DIR, folder), ignore_errors=True)


def remember_admin(is_admin):
    # Запоминаем, админ ли игрок: только админам видно раздел «Мои моды»
    if settings.get("is_admin") != bool(is_admin):
        settings["is_admin"] = bool(is_admin)
        write_settings()


def pack_game_dir(pack):
    # Папка игры сборки: у основной — сама .aetherium, у StrongMine — .aetherium\strongmine
    return os.path.join(GAME_DIR, pack["subdir"]) if pack["subdir"] else GAME_DIR


def own_mods_allowed():
    # «Мои моды» разрешены, если на этом компьютере вводили пароль администратора
    return admin_lock.is_admin_key(settings.get("admin_key"))


def sync_mods(pack, modpack, callback):
    # Приводим папку mods сборки в порядок: моды сборки + включённые «Мои моды» игрока.
    # Возвращаем (сколько скачали, сколько удалили, список пропущенных «Моих модов»).
    game_dir = pack_game_dir(pack)
    own_settings = pack_settings(pack)
    # Моды сборки, выключенные в «Настройках Minecraft», не скачиваем (а если уже скачаны — удаляем)
    disabled_files = pack_sync.get_disabled_files(modpack, own_settings["disabled_mods"])
    # «Мои моды», включённые для этой сборки.
    # Без пароля администратора на этом компьютере свои моды не ставим вовсе.
    enabled_own = []
    if own_mods_allowed():
        enabled_own = [name for name in own_mods.list_own_mods(MY_MODS_DIR)
                       if name not in own_settings["disabled_own"]]
    # keep — «Мои моды» в папке mods не удаляем как «лишние»
    downloaded, removed = pack_sync.sync_pack(game_dir, modpack, callback, disabled_files, keep=enabled_own)
    pack_paths = [file["path"] for file in modpack["files"] if file["path"] not in disabled_files]
    # Копируем «Мои моды»; запрещённые и те, что уже есть в сборке, пропускаем
    banned = own_mods.get_banned()
    skipped = own_mods.install_own_mods(game_dir, MY_MODS_DIR, enabled_own, pack_paths, banned)
    # X-ray текстурпаки молча прячем (игроку ничего не сообщаем)
    try:
        xray_check.hide_xray_packs(game_dir, banned)
    except OSError:
        pass   # пак занят (например, игра ещё открыта) — проверим в следующий раз
    return downloaded, removed, skipped


def skipped_text(skipped):
    # Текст для игрока про пропущенные «Мои моды»
    return ("Эти твои моды не поставлены:\n\n" + "\n".join(skipped) +
            "\n\nВыключи их в «Настройках Minecraft» или убери из папки «Мои моды».")


def install_and_run(nickname, password, ram_gb, pack):
    callback = make_callback()
    status = callback["setStatus"]
    game_dir = pack_game_dir(pack)   # моды, миры и настройки игры этой сборки

    try:
        # Сначала проверяем ник и пароль — до долгих скачиваний
        status("Проверяю ник и пароль...")
        player = accounts.check_login(nickname, password)
        if player is None:
            raise RuntimeError("Неверный ник или пароль")
        # Берём ник точно как в списке (HE_MAKC, а не he_makc) —
        # от больших/маленьких букв зависит ID игрока, а с ним и вещи в мире
        nickname = player["nick"]
        messages.put(("nick", nickname))   # окно запишет этот ник в поле и в настройки
        messages.put(("admin", bool(player.get("admin"))))   # админ ли — для раздела «Мои моды»

        status("Проверяю моды " + pack["name"] + "...")
        modpack = pack_sync.get_modpack(pack["folder"], pack["repo"])
        mc_version = modpack["minecraft"]
        neoforge_version = modpack["neoforge"]

        status("Проверяю Minecraft " + mc_version + "...")
        install_minecraft(mc_version, callback)

        runtime = mll.runtime.get_version_runtime_information(mc_version, GAME_DIR)
        java_path = mll.runtime.get_executable_path(runtime["name"], GAME_DIR)

        # NeoForge ставим, только если этой версии ещё нет (установщик долгий)
        neoforge = mll.mod_loader.get_mod_loader("neoforge")
        version_id = neoforge.get_installed_version(mc_version, neoforge_version)
        installed = [v["id"] for v in mll.utils.get_installed_versions(GAME_DIR)]
        if version_id not in installed:
            status("Ставлю NeoForge " + neoforge_version + "...")
            install_neoforge(neoforge_version, java_path, status)

        # Моды сборки и «Мои моды». Пропущенные свои моды — показываем игроку
        downloaded, removed, skipped = sync_mods(pack, modpack, callback)
        if skipped:
            messages.put(("warning", skipped_text(skipped)))

        # Наш сервер — в список «Сетевая игра» (если его там ещё нет).
        # Если что-то не получилось — не страшно, игра всё равно запустится.
        if modpack.get("server"):
            try:
                server_list.add_server(game_dir, modpack["server"])
            except Exception:
                pass

        # Новым игрокам — русский язык в игре (если язык ещё не выбран)
        try:
            os.makedirs(game_dir, exist_ok=True)
            game_options.set_default_language(game_dir)
        except OSError:
            pass

        # Размер окна игры из «Настроек Minecraft» (в полноэкранном режиме игра его не использует)
        width, height = game_options.window_size(pack_settings(pack)["window_size"])

        options = {
            "username": nickname,
            "uuid": offline_uuid(nickname),
            "token": "0",
            # -Daetherium.ticket — «пропуск» на сервер: без него мод Aetherium Guard не пустит
            "jvmArguments": ["-Xmx" + ram_gb + "G", "-Daetherium.ticket=" + guard_ticket.make_ticket(nickname)],
            "launcherName": "Aetherium",
            "launcherVersion": LAUNCHER_VERSION,
            "customResolution": True,          # открыть окно игры нужного размера
            "resolutionWidth": str(width),
            "resolutionHeight": str(height),
            "gameDirectory": game_dir,         # где моды, миры и настройки этой сборки
        }
        command = mll.command.get_minecraft_command(version_id, GAME_DIR, options)

        status("Запускаю игру...")
        messages.put(("hide",))   # прячем окно, пока идёт игра
        # CREATE_NO_WINDOW — чтобы не выскакивало чёрное окно консоли Java
        discord = discord_status.show_playing(pack["name"])   # «Играет в Aetherium» в Discord
        # Всё, что пишет игра, сохраняем в файл: если она упадёт, там будет причина
        log_path = os.path.join(game_dir, "logs", "aetherium-launch.txt")
        os.makedirs(os.path.dirname(log_path), exist_ok=True)
        with open(log_path, "wb") as log_file:
            game = subprocess.run(command, cwd=game_dir, stdout=log_file, stderr=subprocess.STDOUT,
                                  creationflags=subprocess.CREATE_NO_WINDOW)
        discord_status.hide(discord)               # игра закрыта — убираем статус
        messages.put(("show",))   # игра закрыта — показываем окно снова
        if game.returncode != 0:
            # Обычный выход из игры — код 0. Другой код — игра упала
            status("Игра закрылась с ошибкой")
            messages.put(("crashed", log_path))
        else:
            status("Игра закрыта")
    except PermissionError as error:
        # Windows не дала изменить файл: он занят (игра ещё работает) или его держит антивирус
        messages.put(("error", "Windows не даёт изменить файл игры:\n" + str(error.filename) +
                      "\n\nСкорее всего, Minecraft ещё работает в фоне"
                      " или файл блокирует антивирус.\n"
                      "Перезагрузи компьютер и нажми «Играть» снова."))
    except Exception as error:
        if is_network_error(error):
            messages.put(("network", str(error)))   # обрыв связи — покажем инструкцию
        else:
            messages.put(("error", str(error)))

    messages.put(("done",))       # работа закончена — можно снова нажимать «Играть»


def check_mods_in_background():
    # Кнопка «Проверить моды»: то же, что делает «Играть» с модами, но без запуска игры.
    # Скачивает недостающие и изменённые моды, удаляет лишние.
    # Проверяет основную сборку и те, в которые игрок уже заходил (у них есть папка mods).
    callback = make_callback()
    try:
        downloaded, removed, skipped = 0, 0, []
        for pack in PACKS:
            if pack is not MAIN_PACK and not os.path.isdir(os.path.join(pack_game_dir(pack), "mods")):
                continue   # в эту сборку ещё не заходили — проверять нечего
            callback["setStatus"]("Проверяю моды " + pack["name"] + "...")
            modpack = pack_sync.get_modpack(pack["folder"], pack["repo"])
            pack_downloaded, pack_removed, pack_skipped = sync_mods(pack, modpack, callback)
            downloaded += pack_downloaded
            removed += pack_removed
            skipped += pack_skipped
        if skipped:
            messages.put(("warning", skipped_text(sorted(set(skipped)))))
        if downloaded == 0 and removed == 0:
            callback["setStatus"]("Моды в порядке — ничего менять не нужно")
        else:
            callback["setStatus"]("Готово: скачано {}, удалено {}".format(downloaded, removed))
    except PermissionError as error:
        messages.put(("error", "Windows не даёт изменить файл:\n" + str(error.filename) +
                      "\n\nСкорее всего, Minecraft ещё работает — закрой игру и попробуй снова."))
    except Exception as error:
        messages.put(("error", str(error)))
    messages.put(("done",))   # снова можно нажимать «Играть»


def check_mods():
    # Нажали «Проверить моды» в меню-шестерёнке.
    # Пока идёт игра или другая проверка, кнопка «Играть» выключена — тогда не начинаем.
    if str(play_button["state"]) == "disabled":
        messagebox.showinfo("Проверить моды", "Подожди: лаунчер сейчас занят")
        return
    set_busy(True)
    threading.Thread(target=check_mods_in_background, daemon=True).start()


def register_in_background(nickname, password):
    # Регистрация на GitHub (в фоне, чтобы окно не зависло)
    try:
        accounts.register(nickname, password)
        messages.put(("registered", nickname, password))
    except Exception as error:
        messages.put(("register_error", str(error)))


# ---------- Окно регистрации ----------

# Здесь храним части окна регистрации, пока оно открыто
register_ui = {}


def open_register(first_launch=False):
    # Окно «Регистрация» поверх основного.
    # first_launch=True — лаунчер открыл его сам при самом первом запуске.
    if register_ui.get("dialog"):
        register_ui["dialog"].lift()   # уже открыто — просто показать
        return

    dialog = tk.Toplevel(window)
    dialog.title("Регистрация")
    # Размер окна и место: по центру над окном лаунчера
    height = 290 if first_launch else 240
    x = window.winfo_rootx() + (window.winfo_width() - 360) // 2
    y = window.winfo_rooty() + 60
    dialog.geometry("360x{}+{}+{}".format(height, x, y))
    dialog.resizable(False, False)
    dialog.configure(bg=BG)
    dialog.transient(window)           # окно «привязано» к основному

    tk.Label(dialog, text="Новый аккаунт", font=("Segoe UI", 14, "bold"), bg=BG, fg=FG).pack(pady=(14, 8))
    if first_launch:
        # Подсказка для тех, кому аккаунт уже сделали
        tk.Label(dialog, text="Создай аккаунт, чтобы играть.\nУже есть аккаунт? Просто закрой это окно.",
                 font=("Segoe UI", 9), bg=BG, fg=MUTED).pack(pady=(0, 8))

    entries = {}
    for key, title, hidden in [("nick", "Ник:", False), ("pass1", "Пароль:", True), ("pass2", "Повтор:", True)]:
        row = tk.Frame(dialog, bg=BG)
        row.pack(pady=3)
        tk.Label(row, text=title, width=8, anchor="w", font=("Segoe UI", 11), bg=BG, fg=FG).pack(side="left")
        entry = tk.Entry(row, width=20, font=("Segoe UI", 11), show="•" if hidden else "",
                         bg=FIELD, relief="flat")
        entry.pack(side="left")
        entries[key] = entry

    button = tk.Button(dialog, text="Создать аккаунт", font=("Segoe UI", 11, "bold"),
                       bg=ACCENT, fg=WHITE, activebackground=LIGHT_BLUE, activeforeground=WHITE, relief="flat", command=on_register)
    button.pack(pady=10)
    info = tk.Label(dialog, text="", font=("Segoe UI", 9), bg=BG, fg=MUTED)
    info.pack()

    def on_close():
        register_ui.clear()
        dialog.destroy()

    dialog.protocol("WM_DELETE_WINDOW", on_close)   # нажали крестик
    register_ui.update(dialog=dialog, entries=entries, button=button, info=info, close=on_close)
    entries["nick"].focus()


def on_register():
    # Нажали «Создать аккаунт»
    entries = register_ui["entries"]
    nickname = entries["nick"].get().strip()
    password = entries["pass1"].get()
    if not re.fullmatch(NICK_RULE, nickname):
        messagebox.showwarning("Ник", "Ник должен быть 3–16 символов:\nлатинские буквы, цифры и _",
                               parent=register_ui["dialog"])
        return
    if len(password) < 4:
        messagebox.showwarning("Пароль", "Пароль должен быть хотя бы 4 символа", parent=register_ui["dialog"])
        return
    if entries["pass2"].get() != password:
        messagebox.showwarning("Пароль", "Пароли не совпадают", parent=register_ui["dialog"])
        return

    register_ui["button"].config(state="disabled")
    register_ui["info"].config(text="Создаю аккаунт...")
    threading.Thread(target=register_in_background, args=(nickname, password), daemon=True).start()


# ---------- Окно «Настройки Minecraft» ----------

def visible_packs():
    # Сборки в списке «Сборка:». StrongMine — только в бета-режиме.
    return [pack for pack in PACKS if pack is not STRONGMINE_PACK or settings["beta"]]


def make_check(parent, text, checked, enabled=True):
    # Галочка в цветах лаунчера. Возвращает переменную: var.get() — стоит ли галочка
    var = tk.BooleanVar(value=checked)
    tk.Checkbutton(parent, text=text, variable=var, anchor="w", font=("Segoe UI", 10),
                   bg=BG, fg=FG, selectcolor=BG, activebackground=BG, activeforeground=FG,
                   disabledforeground=MUTED, state="normal" if enabled else "disabled").pack(fill="x", padx=20)
    return var


def open_game_settings():
    # Окно настроек. Наверху выбираем сборку, ниже — её настройки:
    # полный экран, размер окна, язык, память, моды сборки и «Мои моды».
    # Пока не нажали «Сохранить», выбор хранится в черновиках (drafts) — по одному на сборку,
    # поэтому можно переключаться между сборками и ничего не потерять.
    dialog = tk.Toplevel(window)
    dialog.title("Настройки Minecraft")
    dialog.resizable(False, False)
    dialog.configure(bg=BG)
    dialog.transient(window)
    dialog.grab_set()   # пока окно открыто, основное окно не нажимается

    tk.Label(dialog, text="Настройки Minecraft", font=("Segoe UI", 14, "bold"),
             bg=BG, fg=FG).pack(pady=(12, 10), padx=20)

    # Выбор сборки — выпадающий список
    packs = visible_packs()
    pack_names = [pack["name"] for pack in packs]
    row = tk.Frame(dialog, bg=BG)
    row.pack(anchor="w", padx=20, pady=(0, 8))
    tk.Label(row, text="Сборка:", width=12, anchor="w", font=("Segoe UI", 11, "bold"), bg=BG, fg=FG).pack(side="left")
    pack_var = tk.StringVar(value=pack_names[0])
    pack_box = ttk.Combobox(row, textvariable=pack_var, state="readonly", width=20,
                            values=pack_names, font=("Segoe UI", 10))
    pack_box.pack(side="left")

    body = tk.Frame(dialog, bg=BG)   # сюда рисуем настройки выбранной сборки
    body.pack(fill="x")

    banned = own_mods.get_banned()                    # список запрещённых модов (один раз на окно)
    own_names = own_mods.list_own_mods(MY_MODS_DIR)   # что лежит в папке «Мои моды»
    modpacks = {}   # списки модов сборок с GitHub, чтобы не качать их второй раз
    drafts = {}     # pack_key -> черновик настроек сборки
    shown = {}      # что сейчас на экране: сборка и переменные галочек и списков

    def make_draft(pack):
        # Черновик из сохранённых настроек сборки и из её options.txt (полный экран и язык)
        options = game_options.read_options(pack_game_dir(pack))
        own_settings = pack_settings(pack)
        return {"pack": pack,
                "fullscreen": options.get("fullscreen") == "true",
                "lang": options.get("lang", game_options.DEFAULT_LANGUAGE),
                "window_size": own_settings["window_size"],
                "ram": min(own_settings["ram"], max_ram),
                "disabled_mods": list(own_settings["disabled_mods"]),
                "disabled_own": list(own_settings["disabled_own"])}

    def remember_shown():
        # Переписываем то, что сейчас на экране, в черновик этой сборки
        if not shown:
            return
        draft = drafts[pack_key(shown["pack"])]
        draft["fullscreen"] = shown["fullscreen"].get()
        draft["window_size"] = shown["size"].get()
        language = shown["language"].get()
        if language in game_options.LANGUAGES:   # язык не из нашего списка оставляем как был
            draft["lang"] = game_options.LANGUAGES[language]
        draft["ram"] = int(shown["ram"].get())
        # Галочки модов: снята — мод в списке выключенных, стоит — убираем из списка
        for list_name, checks in (("disabled_mods", shown["optional"]), ("disabled_own", shown["own"])):
            for name, var in checks.items():
                if var.get() and name in draft[list_name]:
                    draft[list_name].remove(name)
                elif not var.get() and name not in draft[list_name]:
                    draft[list_name].append(name)

    def add_row(title):
        # Строчка «Название: [выбор]» — возвращает рамку, куда положить выбор
        row = tk.Frame(body, bg=BG)
        row.pack(anchor="w", padx=20, pady=5)
        tk.Label(row, text=title, width=12, anchor="w", font=("Segoe UI", 11), bg=BG, fg=FG).pack(side="left")
        return row

    def add_title(text):
        # Заголовок раздела («Моды сборки», «Мои моды»)
        tk.Label(body, text=text, font=("Segoe UI", 11, "bold"), bg=BG, fg=FG).pack(anchor="w", padx=20, pady=(10, 2))

    def add_hint(text):
        # Мелкая серая подсказка
        tk.Label(body, text=text, font=("Segoe UI", 8), bg=BG, fg=MUTED, justify="left").pack(anchor="w", padx=20)

    def show_pack(pack):
        # Рисуем настройки сборки pack (старые убираем)
        for child in body.winfo_children():
            child.destroy()
        key = pack_key(pack)
        if key not in drafts:
            drafts[key] = make_draft(pack)
        draft = drafts[key]
        shown.clear()
        shown["pack"] = pack

        # 1) Полноэкранный режим — галочка
        shown["fullscreen"] = tk.BooleanVar(value=draft["fullscreen"])
        tk.Checkbutton(body, text="Полноэкранный режим", variable=shown["fullscreen"],
                       font=("Segoe UI", 11), bg=BG, fg=FG, selectcolor=BG,
                       activebackground=BG, activeforeground=FG).pack(anchor="w", padx=20)

        # 2) Размер окна — выпадающий список (readonly: вписать своё нельзя, только выбрать)
        shown["size"] = tk.StringVar(value=draft["window_size"])
        ttk.Combobox(add_row("Размер окна:"), textvariable=shown["size"], state="readonly", width=16,
                     values=game_options.size_choices(), font=("Segoe UI", 10)).pack(side="left")
        add_hint("Работает, когда полноэкранный режим выключен")

        # 3) Язык игры — выпадающий список
        names = list(game_options.LANGUAGES)       # ["Русский", "English", ...]
        language_name = draft["lang"]              # если язык не из нашего списка — покажем его код
        for name, language_code in game_options.LANGUAGES.items():
            if language_code == draft["lang"]:
                language_name = name
        if language_name not in names:
            names.append(language_name)
        shown["language"] = tk.StringVar(value=language_name)
        ttk.Combobox(add_row("Язык игры:"), textvariable=shown["language"], state="readonly", width=16,
                     values=names, font=("Segoe UI", 10)).pack(side="left")

        # 4) Память — ползунок и подпись «6 ГБ»
        ram_row = add_row("Память:")
        ram_value_label = tk.Label(ram_row, width=6, font=("Segoe UI", 11, "bold"), bg=BG, fg=FG)
        ram_hint_label = tk.Label(body, text="", font=("Segoe UI", 8), bg=BG, fg="#f0a030")

        def on_ram_change(value):
            # Ползунок вызывает эту функцию при каждом движении — обновляем подпись
            ram = int(float(value))
            ram_value_label.config(text=str(ram) + " ГБ")
            # Если Windows остаётся меньше 2 ГБ — предупреждаем оранжевым цветом
            if max_ram - ram < 2:
                ram_value_label.config(fg="#f0a030")
                ram_hint_label.config(text="Windows почти не останется памяти — компьютер может тормозить")
            else:
                ram_value_label.config(fg=FG)
                ram_hint_label.config(text="")

        ram_scale = tk.Scale(ram_row, from_=MIN_RAM, to=max_ram, resolution=1, orient="horizontal",
                             length=150, showvalue=False, command=on_ram_change,
                             bg=ACCENT, fg=FG, troughcolor=TROUGH, highlightthickness=0,   # bg — цвет «ручки»
                             activebackground=LIGHT_BLUE, sliderrelief="flat")
        ram_scale.set(draft["ram"])
        ram_scale.pack(side="left")
        ram_value_label.pack(side="left", padx=(8, 0))
        ram_hint_label.pack(anchor="w", padx=20)
        on_ram_change(ram_scale.get())
        shown["ram"] = ram_scale

        # 5) Моды сборки, которые можно выключить (список берём из сборки на GitHub)
        add_title("Моды сборки")
        if key not in modpacks:
            try:
                modpacks[key] = pack_sync.get_modpack(pack["folder"], pack["repo"])
            except Exception:
                modpacks[key] = None   # нет связи или сборку ещё не выложили
        shown["optional"] = {}
        if modpacks[key] is None:
            add_hint("Список недоступен: нет связи с GitHub или сборку ещё не выложили")
        elif not modpacks[key].get("optional"):
            add_hint("В этой сборке нет модов, которые можно выключить")
        else:
            for entry in modpacks[key]["optional"]:
                name = entry["name"]
                shown["optional"][name] = make_check(body, name, name not in draft["disabled_mods"])
            add_hint("Сними галочку, чтобы выключить мод. На сервер и других игроков это не влияет.")

        # 6) «Мои моды» — моды, которые игрок положил в свою папку.
        #    Обычные игроки этот раздел не видят вовсе: только админы
        #    или те, кто уже вводил пароль администратора на этом компьютере.
        shown["own"] = {}
        if not own_mods_allowed() and not settings.get("is_admin"):
            return
        add_title("Мои моды")
        if not own_mods_allowed():
            # Свои моды — только после пароля администратора (один раз на компьютере)
            add_hint("Свои моды можно ставить только с паролем администратора.")

            def ask_admin_password():
                password = simpledialog.askstring("Пароль администратора", "Введи пароль администратора:",
                                                  show="•", parent=dialog)
                dialog.grab_set()   # окно пароля забрало «захват» — возвращаем его окну настроек
                if password is None:
                    return   # нажали «Отмена»
                key = admin_lock.try_password(password.strip())
                if key is None:
                    messagebox.showerror("Пароль администратора", "Неверный пароль", parent=dialog)
                    return
                settings["admin_key"] = key   # запоминаем: на этом компьютере пароль уже вводили
                write_settings()
                remember_shown()
                show_pack(pack)   # перерисовываем — теперь «Мои моды» открыты

            tk.Button(body, text="Ввести пароль администратора", font=("Segoe UI", 9), bg=TROUGH, fg=FG,
                      activebackground=ACCENT, activeforeground=WHITE, relief="flat",
                      command=ask_admin_password).pack(anchor="w", padx=20, pady=(6, 0))
            return
        if not own_names:
            add_hint("Пока пусто. Положи свои моды (.jar) в папку «Мои моды» — кнопка ниже.")
        for name in own_names:
            ids = own_mods.read_mod_ids(os.path.join(MY_MODS_DIR, name))
            if own_mods.is_banned(name, ids, banned):
                continue   # запрещённый мод в списке не показываем вовсе
            shown["own"][name] = make_check(body, name, name not in draft["disabled_own"])
        add_hint("Свои моды работают в любой сборке. Если такой мод уже есть в сборке,\n"
                 "лаунчер его пропустит.")

        def open_my_mods():
            os.makedirs(MY_MODS_DIR, exist_ok=True)
            os.startfile(MY_MODS_DIR)

        tk.Button(body, text="Открыть папку «Мои моды»", font=("Segoe UI", 9), bg=TROUGH, fg=FG,
                  activebackground=ACCENT, activeforeground=WHITE, relief="flat",
                  command=open_my_mods).pack(anchor="w", padx=20, pady=(6, 0))

    def on_pack_change(event):
        # Выбрали другую сборку: запоминаем текущую и рисуем выбранную
        remember_shown()
        show_pack(packs[pack_names.index(pack_var.get())])

    pack_box.bind("<<ComboboxSelected>>", on_pack_change)

    def on_save():
        # Память, размер окна и моды — в настройки лаунчера; полный экран и язык — в options.txt сборки
        remember_shown()
        try:
            for draft in drafts.values():
                pack = draft["pack"]
                own_settings = pack_settings(pack)
                own_settings["ram"] = draft["ram"]
                own_settings["window_size"] = draft["window_size"]
                own_settings["disabled_mods"] = draft["disabled_mods"]
                own_settings["disabled_own"] = draft["disabled_own"]
                game_dir = pack_game_dir(pack)
                os.makedirs(game_dir, exist_ok=True)
                game_options.write_options(game_dir, {"fullscreen": "true" if draft["fullscreen"] else "false",
                                                      "lang": draft["lang"]})
            write_settings()
        except OSError as error:
            messagebox.showerror("Настройки Minecraft", "Не удалось сохранить настройки:\n" + str(error),
                                 parent=dialog)
            return
        dialog.destroy()
        status_label.config(text="Настройки сохранены — применятся при нажатии «Играть»")

    tk.Button(dialog, text="Сохранить", font=("Segoe UI", 11, "bold"), width=12,
              bg=ACCENT, fg=WHITE, activebackground=LIGHT_BLUE, activeforeground=WHITE,
              relief="flat", command=on_save).pack(pady=12)

    show_pack(packs[0])   # сначала показываем основную сборку


# ---------- Основное окно ----------

def set_busy(busy):
    # Пока идёт игра или проверка — все кнопки «Играть» выключены (защита от двойного нажатия)
    state = "disabled" if busy else "normal"
    play_button.config(state=state)
    epic_button.config(state=state)
    beta_button.config(state=state)
    own_play_button.config(state=state)


def on_play(pack=MAIN_PACK):
    # Вызывается при нажатии кнопки «Играть» (pack — какую сборку запускать)
    nickname = nick_entry.get().strip()
    if not re.fullmatch(NICK_RULE, nickname):
        messagebox.showwarning("Ник", "Ник должен быть 3–16 символов:\nлатинские буквы, цифры и _")
        return

    password = pass_entry.get()
    if not password:
        messagebox.showwarning("Пароль", "Введи пароль")
        return

    save_settings(nickname, password, remember_var.get())

    set_busy(True)   # защита от двойного нажатия
    # Память из «Настроек Minecraft», но не больше, чем есть в компьютере
    ram_gb = str(min(pack_settings(pack)["ram"], max_ram))   # 6 -> "6" (для строки -Xmx6G)
    # daemon=True — фоновая работа закончится вместе с окном
    threading.Thread(target=install_and_run, args=(nickname, password, ram_gb, pack), daemon=True).start()


def save_current_fields():
    # Сохраняем то, что сейчас написано в окне (ник и пароль).
    # Пустой или неправильный ник не сохраняем — пусть останется прежний.
    nickname = nick_entry.get().strip()
    if re.fullmatch(NICK_RULE, nickname):
        save_settings(nickname, pass_entry.get(), remember_var.get())


def on_window_close():
    # Нажали крестик лаунчера: сначала запоминаем последний ник, потом закрываем
    try:
        save_current_fields()
    except OSError:
        pass   # не получилось записать файл — всё равно закрываем
    radmin_plate.release()   # отдаём окно Radmin обратно — он продолжит работать сам
    window.destroy()


def show_server_status(result):
    # Показываем статус сервера под ползунком памяти
    state = result["state"]
    if state == "online":
        text = "● Сервер онлайн · {} из {} · {} мс".format(result["online"], result["max"], result["ping"])
        server_label.config(text=text, fg="#4cc35e")            # зелёный
        players_label.config(text=", ".join(result["players"]))  # ники через запятую
    elif state == "no_radmin":
        server_label.config(text="● Radmin VPN выключен", fg="#f0a030")   # оранжевый
        players_label.config(text="Включи Radmin VPN")
    else:
        server_label.config(text="● Сервер выключен", fg=MUTED)   # серый
        players_label.config(text="")


def check_messages():
    # Каждые 100 мс забираем все сообщения из ящика и обновляем окно
    while True:
        try:
            message = messages.get_nowait()
        except queue.Empty:
            break
        kind = message[0]
        if kind == "status":
            status_label.config(text=message[1])
        elif kind == "max":
            progress_bar.config(maximum=max(message[1], 1))
            progress_bar["value"] = 0
        elif kind == "value":
            progress_bar["value"] = message[1]
        elif kind == "hide":
            window.withdraw()
        elif kind == "show":
            window.deiconify()
        elif kind == "error":
            window.deiconify()
            status_label.config(text="Ошибка")
            messagebox.showerror("Ошибка", message[1])
        elif kind == "network":
            # Связь оборвалась при скачивании — объясняем, что делать
            window.deiconify()
            status_label.config(text="Связь оборвалась")
            messagebox.showwarning("Связь оборвалась", NETWORK_HELP + "\n\n(" + message[1][:200] + ")")
        elif kind == "crashed":
            # Игра закрылась с ошибкой — предлагаем переустановить файлы игры
            if messagebox.askyesno("Игра закрылась с ошибкой", CRASH_HELP.format(log=message[1]), icon="warning"):
                repair_install()
                status_label.config(text="Файлы установки удалены — нажми «Играть»")
        elif kind == "admin":
            remember_admin(message[1])
        elif kind == "warning":
            # Предупреждение (например, пропущенные «Мои моды») — игра всё равно запускается
            messagebox.showwarning("Мои моды", message[1])
        elif kind == "done":
            set_busy(False)
            progress_bar["value"] = 0
        elif kind == "restart":
            radmin_plate.release()   # отдаём окно Radmin обратно
            window.destroy()   # закрываем старую версию лаунчера
            return
        elif kind == "registered":
            # Аккаунт создан: закрываем окно регистрации и подставляем ник и пароль
            nickname, password = message[1], message[2]
            if register_ui:
                register_ui["close"]()
            nick_entry.delete(0, "end")
            nick_entry.insert(0, nickname)
            pass_entry.delete(0, "end")
            pass_entry.insert(0, password)
            save_current_fields()   # сразу запоминаем новый ник
            messagebox.showinfo("Регистрация", "Аккаунт " + nickname + " создан!\nТеперь нажми «Играть».")
        elif kind == "server":
            show_server_status(message[1])
        elif kind == "nick":
            # Вход удался — запоминаем ник точно таким, как он записан в списке аккаунтов
            nick_entry.delete(0, "end")
            nick_entry.insert(0, message[1])
            settings["nickname"] = message[1]
            write_settings()
        elif kind == "register_error":
            if register_ui:
                register_ui["button"].config(state="normal")
                register_ui["info"].config(text="")
                messagebox.showerror("Регистрация", message[1], parent=register_ui["dialog"])
    window.after(100, check_messages)   # проверить ящик снова через 100 мс


window = tk.Tk()
window.title("Aetherium " + LAUNCHER_VERSION)
window.geometry("672x468")   # широкое окно: слева вход, справа Radmin и кнопки «Играть»
window.resizable(False, False)
window.configure(bg=BG)

settings = load_settings()

# Картинки логотипа: в .exe они лежат во временной папке программы (sys._MEIPASS),
# а при запуске launcher.py — рядом с кодом
PICTURES_DIR = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
logo_image = tk.PhotoImage(file=os.path.join(PICTURES_DIR, "logo.png"))          # лиса 64×64
icon_image = tk.PhotoImage(file=os.path.join(PICTURES_DIR, "logo_small.png"))    # лиса 32×32
window.iconphoto(True, icon_image)   # значок в углу окна и на панели задач (и у всех окон лаунчера)

# Расположение — по макету владельца из Excalidraw (x, y — от левого верхнего угла окна, в пикселях).
# Левая колонка: лиса, «Aetherium», ник, пароль. Правая: плашка Radmin, статус сервера, кнопки «Играть».

# Заголовок: лиса слева, слово «Aetherium» справа
tk.Label(window, image=logo_image, bg=BG).place(x=20, y=18)
tk.Label(window, text="Aetherium", font=("Segoe UI", 22, "bold"), bg=BG, fg=WHITE).place(x=90, y=26)

# Строка «Ник»
tk.Label(window, text="Ник:", font=("Segoe UI", 11), bg=BG, fg=FG).place(x=26, y=94)
nick_entry = tk.Entry(window, font=("Segoe UI", 11), bg=FIELD, relief="flat")
nick_entry.insert(0, settings.get("nickname", ""))
nick_entry.place(x=90, y=94, width=181, height=23)

# Строка «Пароль» — show="•" прячет символы
tk.Label(window, text="Пароль:", font=("Segoe UI", 11), bg=BG, fg=FG).place(x=26, y=128)
pass_entry = tk.Entry(window, font=("Segoe UI", 11), show="•", bg=FIELD, relief="flat")
pass_entry.insert(0, settings["password"])
pass_entry.place(x=90, y=128, width=181, height=24)

# Галочка «Запомнить пароль»
remember_var = tk.BooleanVar(value=settings["remember"])
tk.Checkbutton(window, text="Запомнить пароль", variable=remember_var,
               font=("Segoe UI", 9), bg=BG, fg=FG, selectcolor=BG,
               activebackground=BG, activeforeground=FG).place(x=22, y=162)

max_ram = get_max_ram()   # сколько памяти в компьютере (для ползунка в «Настройках Minecraft»)

# Плашка Radmin VPN — сюда лаунчер вставит настоящую плашку из окна Radmin (см. radmin_embed.py)
radmin_frame = tk.Frame(window, width=radmin_embed.PLATE_W, height=radmin_embed.PLATE_H, bg=TROUGH)
radmin_frame.place(x=389, y=58)
radmin_info = tk.Label(radmin_frame, text="Запускаю Radmin VPN...", font=("Segoe UI", 9), bg=TROUGH, fg=MUTED)
radmin_info.place(relx=0.5, rely=0.5, anchor="center")


def on_radmin_button():
    # «Открыть Radmin ⤢» — показать окно Radmin целиком справа от лаунчера.
    # «Вернуть в лаунчер» — снова спрятать его в плашку.
    if radmin_plate.detached:
        radmin_plate.bring_back()
    else:
        x = window.winfo_rootx() + window.winfo_width() + 8
        y = window.winfo_rooty()
        radmin_plate.open_separately(x, y)
    update_radmin_button()


RADMIN_PLATE_BG = "#252e3d"   # цвет самой плашки Radmin — у значка ⤢ такой же фон


def update_radmin_button():
    if radmin_plate.detached:
        radmin_button.config(text="↩", bg=TROUGH, activebackground=TROUGH)   # вернуть в лаунчер
        radmin_info.config(text="Radmin открыт отдельным окном")
    else:
        radmin_button.config(text="⤢", bg=RADMIN_PLATE_BG, activebackground=RADMIN_PLATE_BG)
        radmin_info.config(text="Запускаю Radmin VPN...")


# Значок ⤢ в правом верхнем углу плашки: открыть Radmin целиком (↩ — вернуть обратно)
radmin_button = tk.Button(window, text="⤢", font=("Segoe UI Symbol", 10), bg=RADMIN_PLATE_BG, fg=LIGHT_BLUE,
                          activebackground=RADMIN_PLATE_BG, activeforeground=WHITE, relief="flat", bd=0,
                          cursor="hand2", command=on_radmin_button)
radmin_button.place(x=389 + radmin_embed.PLATE_W - 4, y=58 + 2, anchor="ne")
radmin_button.lift()   # поверх плашки Radmin

# Статус сервера: строка «● Сервер онлайн · ...» и ники игроков под ней — над кнопками «Играть»
server_label = tk.Label(window, text="● Проверяю сервер...", font=("Segoe UI", 10), bg=BG, fg=MUTED)
server_label.place(x=517, y=180, anchor="center")
players_label = tk.Label(window, text="", font=("Segoe UI", 8), bg=BG, fg=MUTED, wraplength=287)
players_label.place(x=517, y=192, anchor="n")

# Кнопка «Играть»
play_button = tk.Button(window, text="Играть TerraSouth Arkaim", font=("Segoe UI", 14, "bold"),
                        bg=PLAY, fg=WHITE, activebackground=PLAY_PRESSED, activeforeground=WHITE, relief="flat",
                        command=on_play)
play_button.place(x=374, y=232, width=287, height=52)


# Эффект при наведении мыши: кнопка чуть светлеет, а когда мышь уходит — снова обычная.
# <Enter> — мышь зашла на кнопку, <Leave> — ушла с неё.
def on_play_hover(event):
    if str(play_button["state"]) == "normal":   # выключенную кнопку не подсвечиваем
        play_button.config(bg=PLAY_HOVER)


def on_play_leave(event):
    play_button.config(bg=PLAY)


play_button.bind("<Enter>", on_play_hover)
play_button.bind("<Leave>", on_play_leave)

# Кнопка EPIC MINI GAMES — сразу под основной, видна всем
epic_button = tk.Button(window, text="Играть EPIC MINI GAMES", font=("Segoe UI", 12, "bold"),
                        bg=EPIC, fg=WHITE, activebackground=EPIC_PRESSED, activeforeground=WHITE, relief="flat",
                        command=lambda: on_play(EPIC_PACK))
epic_button.place(x=374, y=294, width=287, height=34)
epic_button.bind("<Enter>", lambda event: epic_button.config(bg=EPIC_HOVER)
                 if str(epic_button["state"]) == "normal" else None)
epic_button.bind("<Leave>", lambda event: epic_button.config(bg=EPIC))

# «Свои сборки» — слева под паролем: выпадающий список сборок и зелёная кнопка «Играть»
own_pack_var = tk.StringVar()
own_pack_box = ttk.Combobox(window, textvariable=own_pack_var, state="readonly", font=("Segoe UI", 10),
                            justify="center")
own_pack_box.place(x=26, y=222, width=180, height=26)


def own_packs():
    return settings.setdefault("own_packs", [])


def refresh_own_packs(select=None):
    # Обновляем выпадающий список; select — какую сборку выбрать
    titles = [custom_packs.pack_title(pack) for pack in own_packs()]
    own_pack_box.config(values=titles + [custom_packs.NEW_PACK_ITEM])
    if select is not None:
        own_pack_var.set(custom_packs.pack_title(select))
    elif titles:
        own_pack_var.set(titles[0])
    else:
        own_pack_var.set(custom_packs.NEW_PACK_ITEM)


def on_own_pack_created(pack):
    own_packs().append(pack)
    os.makedirs(os.path.join(GAME_DIR, "custom", pack["folder"], "mods"), exist_ok=True)
    write_settings()
    refresh_own_packs(select=pack)


def ask_new_pack():
    colors = {"bg": BG, "fg": FG, "muted": MUTED, "field": FIELD, "accent": ACCENT, "white": WHITE,
              "trough": TROUGH, "light_blue": LIGHT_BLUE}
    custom_packs.open_new_pack_dialog(window, colors, [pack["name"] for pack in own_packs()], on_own_pack_created)


def on_own_pack_selected(event):
    # Выбрали «＋ Создать сборку…» — открываем окно создания, а в списке оставляем прежнюю сборку
    if own_pack_var.get() == custom_packs.NEW_PACK_ITEM:
        refresh_own_packs()
        ask_new_pack()


own_pack_box.bind("<<ComboboxSelected>>", on_own_pack_selected)


def chosen_own_pack():
    # Выбранная своя сборка (или None, если выбран пункт «＋ Создать сборку…»)
    for pack in own_packs():
        if custom_packs.pack_title(pack) == own_pack_var.get():
            return pack
    return None


def own_pack_dir(pack):
    return os.path.join(GAME_DIR, "custom", pack["folder"])


def open_own_mods():
    # Кнопка «Моды» — менеджер модов выбранной сборки
    pack = chosen_own_pack()
    if pack is None:
        ask_new_pack()
        return
    mod_manager.open_mod_manager(window, pack, own_pack_dir(pack))


def delete_own_pack():
    pack = chosen_own_pack()
    if pack is None:
        return
    if not messagebox.askyesno("Удалить сборку", "Удалить сборку «" + pack["name"] + "»?\n\n"
                               "Её моды, миры и настройки тоже удалятся."):
        return
    own_packs().remove(pack)
    write_settings()
    # Удаляем папку, только если она лежит прямо внутри custom — чтобы не стереть лишнего
    folder = os.path.abspath(own_pack_dir(pack))
    if os.path.dirname(folder) == os.path.abspath(os.path.join(GAME_DIR, "custom")):
        shutil.rmtree(folder, ignore_errors=True)
    refresh_own_packs()


own_mods_button = tk.Button(window, text="Моды", font=("Segoe UI", 10, "bold"), bg=TROUGH, fg=FG,
                            activebackground=ACCENT, activeforeground=WHITE, relief="flat", cursor="hand2",
                            command=open_own_mods)
own_mods_button.place(x=211, y=222, width=60, height=26)

# Правый клик по списку своих сборок — меню
own_pack_menu = tk.Menu(window, tearoff=0, font=("Segoe UI", 10), bg=TROUGH, fg=FG,
                        activebackground=ACCENT, activeforeground=WHITE)
own_pack_menu.add_command(label="Моды", command=open_own_mods)
own_pack_menu.add_command(label="Открыть папку",
                          command=lambda: chosen_own_pack() and os.startfile(own_pack_dir(chosen_own_pack())))
own_pack_menu.add_separator()
own_pack_menu.add_command(label="Удалить сборку", command=delete_own_pack)
own_pack_box.bind("<Button-3>", lambda event: chosen_own_pack() and own_pack_menu.tk_popup(event.x_root,
                                                                                           event.y_root))


def on_own_play():
    if own_pack_var.get() == custom_packs.NEW_PACK_ITEM:
        ask_new_pack()
        return
    # ТЕСТОВАЯ ВЕРСИЯ: запуск своей сборки сделаем следующим шагом вместе с менеджером модов
    messagebox.showinfo("Своя сборка", "Это тестовая версия: запуск своей сборки\n"
                                       "и менеджер модов сделаю следующим шагом.")


own_play_button = tk.Button(window, text="Играть", font=("Segoe UI", 12, "bold"),
                            bg=BETA, fg=WHITE, activebackground=BETA_PRESSED, activeforeground=WHITE,
                            relief="flat", command=on_own_play)
own_play_button.place(x=26, y=258, width=245, height=30)
own_play_button.bind("<Enter>", lambda event: own_play_button.config(bg=BETA_HOVER)
                     if str(own_play_button["state"]) == "normal" else None)
own_play_button.bind("<Leave>", lambda event: own_play_button.config(bg=BETA))

# Кнопка бета-сборки StrongMine — под EPIC. Видна только в бета-режиме (шестерёнка -> «Бета-режим»).
beta_button = tk.Button(window, text="Играть StrongMine (бета)", font=("Segoe UI", 12, "bold"),
                        bg=BETA, fg=WHITE, activebackground=BETA_PRESSED, activeforeground=WHITE, relief="flat",
                        command=lambda: on_play(STRONGMINE_PACK))
beta_button.bind("<Enter>", lambda event: beta_button.config(bg=BETA_HOVER)
                 if str(beta_button["state"]) == "normal" else None)
beta_button.bind("<Leave>", lambda event: beta_button.config(bg=BETA))


def show_beta_button():
    # Бета-режим включён — кнопка StrongMine под EPIC; выключен — прячем
    if settings["beta"]:
        beta_button.place(x=374, y=338, width=287, height=34)
    else:
        beta_button.place_forget()


def toggle_beta():
    # Галочка «Бета-режим» в меню-шестерёнке
    settings["beta"] = beta_var.get()
    write_settings()
    show_beta_button()


# Кнопка «Настройки» (шестерёнка) в правом верхнем углу.
# При нажатии раскрывается меню: «Настройки Minecraft», «Проверить моды», «Расположение папки»,
# «Бета-режим», «Зарегистрироваться». Выключение модов теперь в «Настройках Minecraft».
def read_admin_key():
    # Ключ администратора с этого компьютера (или None, если его не загружали)
    try:
        with open(ADMIN_KEY_FILE, "r", encoding="utf-8") as f:
            return f.read().strip() or None
    except OSError:
        return None


def open_admin():
    # «Админ-панель»: только для админа (галочка в списке игроков) с ключом администратора.
    # Админ — тот, чей ник и пароль сейчас вписаны в окно лаунчера.
    nickname = nick_entry.get().strip()
    password = pass_entry.get()
    if not nickname or not password:
        messagebox.showinfo("Админ-панель", "Впиши в окне лаунчера ник и пароль админа")
        return
    status_label.config(text="Проверяю админа...")

    def check():
        # В фоне: пароль и галочка «Админ»
        player = accounts.check_login(nickname, password)
        return player

    def checked(player):
        status_label.config(text="Готов к запуску")
        if player is None:
            messagebox.showerror("Админ-панель", "Неверный ник или пароль")
            return
        remember_admin(player.get("admin"))
        if not player.get("admin"):
            messagebox.showerror("Админ-панель", "Админ-панель — только для админов")
            return
        token = read_admin_key()
        if token is None:
            token = load_admin_key()
            if token is None:
                return
        admin_panel.open_admin_panel(window, player["nick"], token, PACKS)

    def failed(error):
        status_label.config(text="Готов к запуску")
        messagebox.showerror("Админ-панель", str(error))

    admin_panel.run_in_background(window, check, checked, failed)


def load_admin_key():
    # Ключа на этом компьютере нет — просим выбрать файл, который прислал хозяин
    if not messagebox.askokcancel("Ключ администратора",
                                  "На этом компьютере нет ключа администратора.\n"
                                  "Выбери файл с ключом, который тебе прислали (admin_key.txt)."):
        return None
    path = filedialog.askopenfilename(title="Файл с ключом администратора",
                                      filetypes=[("Текстовый файл", "*.txt"), ("Все файлы", "*.*")])
    if not path:
        return None
    try:
        with open(path, "r", encoding="utf-8-sig") as f:
            token = f.read().strip()
    except OSError as error:
        messagebox.showerror("Ключ администратора", "Не получилось прочитать файл:\n" + str(error))
        return None
    # Проверяем, что ключ может менять все сборки
    bad = pack_admin.check_key(token, sorted(set(pack["repo"] for pack in PACKS)))
    if bad:
        messagebox.showerror("Ключ администратора", "Этот ключ не подходит: он не может менять\n" + "\n".join(bad))
        return None
    os.makedirs(GAME_DIR, exist_ok=True)
    with open(ADMIN_KEY_FILE, "w", encoding="utf-8") as f:
        f.write(token)
    messagebox.showinfo("Ключ администратора", "Ключ сохранён. Больше выбирать его не нужно.")
    return token


def open_game_folder():
    # Открываем папку лаунчера (%APPDATA%\.aetherium) в Проводнике
    os.makedirs(GAME_DIR, exist_ok=True)
    os.startfile(GAME_DIR)


settings_menu = tk.Menu(window, tearoff=0, font=("Segoe UI", 10), bg=TROUGH, fg=FG,
                        activebackground=ACCENT, activeforeground=WHITE)   # tearoff=0 — без лишней пунктирной строки
settings_menu.add_command(label="Настройки Minecraft", command=open_game_settings)
settings_menu.add_command(label="Проверить моды", command=check_mods)
settings_menu.add_command(label="Расположение папки", command=open_game_folder)
# Бета-режим: галочка в меню. Включаешь — под «Играть» появляется кнопка сборки StrongMine
beta_var = tk.BooleanVar(value=settings["beta"])
settings_menu.add_checkbutton(label="Бета-режим (StrongMine)", variable=beta_var, command=toggle_beta)
settings_menu.add_separator()   # тонкая черта — отделяет аккаунт от настроек игры
settings_menu.add_command(label="Зарегистрироваться", command=open_register)
# «Админ-панель» добавляется в меню только админам — см. show_settings_menu


def check_admin_in_background():
    # При запуске лаунчера узнаём, админ ли игрок с сохранённым ником
    # (чтобы показать ему «Админ-панель», даже если он сегодня ещё не нажимал «Играть»)
    nickname = settings.get("nickname")
    if not nickname:
        return
    try:
        players = accounts.list_players()
    except Exception:
        return   # нет связи — оставляем как было
    for player in players:
        if player["nick"].lower() == nickname.lower():
            messages.put(("admin", player["admin"]))
            return
    messages.put(("admin", False))   # такого игрока нет


def show_settings_menu():
    # «Админ-панель» в меню — только у админов: добавляем или убираем последний пункт
    has_admin_item = settings_menu.entrycget("end", "label") == "Админ-панель"
    if settings.get("is_admin") and not has_admin_item:
        settings_menu.add_command(label="Админ-панель", command=open_admin)
    elif not settings.get("is_admin") and has_admin_item:
        settings_menu.delete("end")
    # Показываем меню прямо под кнопкой-шестерёнкой
    x = settings_button.winfo_rootx()
    y = settings_button.winfo_rooty() + settings_button.winfo_height()
    settings_menu.tk_popup(x, y)


settings_button = tk.Button(window, text="⚙", font=("Segoe UI Symbol", 14),
                            bg=BG, fg=FG, activebackground=TROUGH, activeforeground=FG,
                            relief="flat", bd=0, cursor="hand2", command=show_settings_menu)
# place — поставить в точное место: в правый верхний угол с отступом 8 точек
settings_button.place(x=661, y=8, anchor="ne")

# Полоска загрузки и текст под ней
style = ttk.Style()
style.theme_use("clam")   # тема, у которой можно менять цвета полоски
style.configure("Horizontal.TProgressbar", background=LIGHT_BLUE, troughcolor=TROUGH,
                bordercolor=BG, lightcolor=LIGHT_BLUE, darkcolor=LIGHT_BLUE)
# Выпадающие списки (окно «Настройки Minecraft») — светло-серые, как поля ввода
style.configure("TCombobox", fieldbackground=FIELD, background=FIELD, arrowcolor=BG)
style.map("TCombobox", fieldbackground=[("readonly", FIELD)], selectbackground=[("readonly", FIELD)],
          selectforeground=[("readonly", "black")])
progress_bar = ttk.Progressbar(window, mode="determinate")
progress_bar.place(x=24, y=398, width=637, height=11)
status_label = tk.Label(window, text="Готов к запуску", font=("Segoe UI", 9), bg=BG, fg=MUTED)
status_label.place(x=336, y=430, anchor="center")

# Плашка Radmin: находим окно Radmin (если не запущен — запускаем) и держим его в рамке
radmin_plate = radmin_embed.RadminPlate(radmin_frame)
radmin_started = [False]   # запускали ли мы Radmin сами (чтобы не запускать его снова и снова)


def keep_radmin_plate():
    # Раз в полсекунды проверяем, что плашка Radmin на месте
    try:
        was_detached = radmin_plate.detached
        if not radmin_plate.keep() and not radmin_started[0]:
            radmin_started[0] = True
            radmin_embed.start_radmin()
        if was_detached != radmin_plate.detached:
            update_radmin_button()   # окно Radmin закрыли — оно снова в плашке
    except Exception:
        pass   # что-то пошло не так с окном Radmin — лаунчер работает и без плашки
    window.after(500, keep_radmin_plate)


if radmin_embed.is_installed():
    window.after(300, keep_radmin_plate)
else:
    radmin_info.config(text="Radmin VPN не установлен")
    radmin_button.place_forget()

show_beta_button()   # в бета-режиме сразу видна кнопка StrongMine
refresh_own_packs()  # список своих сборок
# Пока проверяем обновления лаунчера — кнопки выключены
set_busy(True)
threading.Thread(target=check_launcher_update, daemon=True).start()
# Отдельно, чтобы не задерживать проверку обновлений — убираем старый .exe (с окончанием .old)
threading.Thread(target=updater.cleanup_old, daemon=True).start()
# Следим за сервером (раз в 30 секунд)
threading.Thread(target=watch_server, daemon=True).start()
# Админ ли игрок — для пункта «Админ-панель» и раздела «Мои моды»
threading.Thread(target=check_admin_in_background, daemon=True).start()

window.protocol("WM_DELETE_WINDOW", on_window_close)   # что делать при нажатии крестика

def tell_about_install(old_file):
    # Лаунчер только что установился — объясняем, что произошло
    messagebox.showinfo("Aetherium установлен",
                        "Ярлык «Aetherium» теперь на рабочем столе и в меню «Пуск» — "
                        "дальше запускай лаунчер через него.\n\n"
                        "Файл, который ты запускал, больше не нужен, его можно удалить:\n" + old_file)


old_file = installer.installed_from()
if old_file:
    window.after(500, tell_about_install, old_file)

# Самый первый запуск (лаунчер ещё ни разу не запоминал ник) — сразу предлагаем регистрацию
if not settings.get("nickname"):
    window.after(900, open_register, True)

check_messages()     # начинаем проверять «почтовый ящик»
window.mainloop()    # показываем окно и ждём действий игрока
