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
import crash_check   # почему закрылась игра (лог и отчёт о вылете)
import dark_ui       # тёмная шапка окон, тёмные окна сообщений, полоска с процентами
import tray_icon     # лиса у часов, пока идёт игра
import pack_share    # поделиться своей сборкой по коду, добавить сборку из файла .mrpack / .zip
import skins         # скины игроков (вместе с модом Aetherium Skins)
import skin_window   # окно «Мой скин»
from PIL import ImageTk   # картинки скинов в окне

# ---------- Настройки ----------
LAUNCHER_VERSION = "2.2"

# Запустили скачанный файл (не из папки установки)? Тогда ставим лаунчер,
# делаем ярлыки, открываем установленную копию — а сами сразу закрываемся.
if installer.install_if_needed(LAUNCHER_VERSION):
    sys.exit(0)

GAME_DIR = os.path.join(os.environ["APPDATA"], ".aetherium")   # папка игры
# Файлы самого лаунчера (настройки, ключ админа, логи установки, картинки модов) — в .aetherium\launcher
LAUNCHER_DIR = os.path.join(GAME_DIR, "launcher")
SETTINGS_FILE = os.path.join(LAUNCHER_DIR, "aetherium_settings.json")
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
#   dir      — папка игры этой сборки внутри .aetherium\packs\main: моды, миры, настройки игры.
#              У каждой сборки своя, чтобы моды и миры не смешивались.
#              Minecraft, Java и NeoForge у сборок общие — второй раз их не качаем.
#   key      — короткое имя сборки в файле настроек
MAIN_PACK = {"name": "TerraSouth Arkaim", "repo": "MAKC180/aetherium-pack", "folder": "",
             "dir": "terrasouth", "key": "main"}
STRONGMINE_PACK = {"name": "StrongMine", "repo": "MAKC180/aetherium-pack", "folder": "strongmine/",
                   "dir": "strongmine", "key": "strongmine"}
# EPIC MINI GAMES обновляет друг своей программой «EPIC обновление модов» — поэтому отдельный репозиторий
EPIC_PACK = {"name": "EPIC MINI GAMES", "repo": "MAKC180/aetherium-epic", "folder": "",
             "dir": "epic", "key": "epic"}
PACKS = [MAIN_PACK, EPIC_PACK, STRONGMINE_PACK]   # все сборки — для окна «Настройки Minecraft»

# «Мои моды»: у каждой сборки своя папка my_mods (см. my_mods_dir). Что лежит в ней —
# лаунчер добавляет в эту сборку.
OLD_MY_MODS_DIR = os.path.join(GAME_DIR, "my_mods")   # раньше одна папка на все сборки
SKINS_MOD_CACHE = os.path.join(LAUNCHER_DIR, "skins_mod")   # скачанный мод скинов (его кладём в сборки)
# Ключ администратора (меняет сборки на GitHub) — лежит только у админов
ADMIN_KEY_FILE = os.path.join(LAUNCHER_DIR, "admin_key.txt")

# Все сборки лежат в одной папке packs:
#   packs\main      — основные сборки (TerraSouth, EPIC, StrongMine)
#   packs\personal  — свои сборки игрока
PACKS_DIR = os.path.join(GAME_DIR, "packs")
MAIN_PACKS_DIR = os.path.join(PACKS_DIR, "main")
PERSONAL_PACKS_DIR = os.path.join(PACKS_DIR, "personal")
# «Мои моды», которые раньше были выключены во всех сборках
DISABLED_MY_MODS_DIR = os.path.join(MAIN_PACKS_DIR, "disabled_my_mods")

# Что остаётся прямо в .aetherium: общие файлы игры для всех сборок и папка лаунчера.
# launcher_profiles.json нужен установщику NeoForge именно здесь.
# my_mods раскладывает split_old_my_mods, а настройки и ключ админа — move_launcher_files
# (здесь они на случай, если их не удалось перенести: в TerraSouth их уносить нельзя).
# Всё остальное в .aetherium раньше было сборкой TerraSouth.
SHARED_ITEMS = {"assets", "libraries", "runtime", "versions", "packs", "launcher", "launcher_profiles.json",
                "my_mods", "aetherium_settings.json", "admin_key.txt"}


def move_launcher_files():
    # Раньше настройки, ключ админа, лог установки NeoForge и картинки модов лежали
    # прямо в .aetherium (вперемешку с файлами игры). Теперь — в .aetherium\launcher.
    # Вызываем до чтения настроек. Занятый файл не беда: перенесём в следующий раз.
    for name in ("aetherium_settings.json", "admin_key.txt"):
        old = os.path.join(GAME_DIR, name)
        new = os.path.join(LAUNCHER_DIR, name)
        if os.path.exists(old) and not os.path.exists(new):
            move_into(old, new)
    old_icons = os.path.join(GAME_DIR, "cache", "mod_icons")
    if os.path.isdir(old_icons):
        move_into(old_icons, os.path.join(LAUNCHER_DIR, "mod_icons"))
    old_log = os.path.join(GAME_DIR, "logs", "neoforge-install.txt")
    if os.path.exists(old_log):
        move_into(old_log, os.path.join(LAUNCHER_DIR, "logs", "neoforge-install.txt"))


def pack_key(pack):
    # Короткое имя сборки для файла настроек: "main", "epic", "strongmine"
    return pack["key"]


def move_into(source, target):
    # Переносим файл или папку source в target. Ничего не перезаписываем:
    # если в target уже есть папка с таким именем — переносим её содержимое по одному.
    # Возвращает False, если что-то перенести не вышло (например, файл занят игрой).
    if not os.path.exists(target):
        os.makedirs(os.path.dirname(target), exist_ok=True)
        try:
            os.rename(source, target)   # на одном диске — мгновенно, копий не делает
            return True
        except OSError:
            return False
    if not (os.path.isdir(source) and os.path.isdir(target)):
        # Такой файл уже есть на новом месте. Ничего не стираем: старый кладём рядом
        # с припиской «(старый)», например «options (старый).txt»
        base, ext = os.path.splitext(target)
        number = 1
        spare = base + " (старый)" + ext
        while os.path.exists(spare):
            number += 1
            spare = base + " (старый " + str(number) + ")" + ext
        try:
            os.rename(source, spare)
            return True
        except OSError:
            return False
    all_moved = True
    for name in os.listdir(source):
        if not move_into(os.path.join(source, name), os.path.join(target, name)):
            all_moved = False
    if all_moved:
        try:
            os.rmdir(source)   # старая папка опустела — убираем
        except OSError:
            all_moved = False
    return all_moved


def split_old_my_mods():
    # Раньше «Мои моды» лежали в одной папке .aetherium\my_mods, а галочками выбирали, в какие
    # сборки они идут. Теперь у каждой сборки своя папка my_mods. Раскладываем: каждый мод
    # копируем в папки тех сборок, где у него стояла галочка. Мод, выключенный во всех
    # сборках, — в packs\main\disabled_my_mods (ничего не теряем).
    # Возвращает False, если что-то не скопировалось.
    if not os.path.isdir(OLD_MY_MODS_DIR):
        return True
    try:
        for name in os.listdir(OLD_MY_MODS_DIR):
            source = os.path.join(OLD_MY_MODS_DIR, name)
            if not os.path.isfile(source):
                if not move_into(source, os.path.join(DISABLED_MY_MODS_DIR, name)):
                    return False
                continue
            copied = False
            for pack in PACKS:
                if name in settings.get("packs", {}).get(pack_key(pack), {}).get("disabled_own", []):
                    continue   # в этой сборке мод был выключен
                target = os.path.join(my_mods_dir(pack), name)
                os.makedirs(os.path.dirname(target), exist_ok=True)
                if not os.path.exists(target):
                    shutil.copy2(source, target)
                copied = True
            if copied:
                os.remove(source)
            elif not move_into(source, os.path.join(DISABLED_MY_MODS_DIR, name)):
                return False
        os.rmdir(OLD_MY_MODS_DIR)   # всё разложили — старая папка пустая
    except OSError:
        return False
    return True


def move_packs_to_new_place():
    # Раньше TerraSouth лежал прямо в .aetherium, EPIC и StrongMine — в .aetherium\epic и \strongmine,
    # свои сборки — в .aetherium\custom. Теперь все сборки в .aetherium\packs.
    # Переносим один раз. Если что-то занято (игра открыта) — доделаем при следующем запуске.
    # Возвращает True, если всё лежит по-новому.
    if settings.get("packs_moved"):
        return True
    if not os.path.isdir(GAME_DIR):
        settings["packs_moved"] = True   # лаунчер запущен впервые — переносить нечего
        write_settings()
        return True
    terrasouth = os.path.join(MAIN_PACKS_DIR, "terrasouth")
    # Папка mods TerraSouth — первой: если игра открыта, она занята, и мы ничего не трогаем
    old_mods = os.path.join(GAME_DIR, "mods")
    if os.path.exists(old_mods) and not move_into(old_mods, os.path.join(terrasouth, "mods")):
        return False
    all_moved = True
    for name in os.listdir(GAME_DIR):
        source = os.path.join(GAME_DIR, name)
        if name in SHARED_ITEMS:
            continue
        elif name in ("epic", "strongmine"):
            target = os.path.join(MAIN_PACKS_DIR, name)
        elif name == "custom":
            target = PERSONAL_PACKS_DIR
        else:
            target = os.path.join(terrasouth, name)
        if not move_into(source, target):
            all_moved = False
    if all_moved:
        all_moved = split_old_my_mods()
    if all_moved:
        settings["packs_moved"] = True
        write_settings()
    return all_moved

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
    path = SETTINGS_FILE
    old_path = os.path.join(GAME_DIR, "aetherium_settings.json")   # где они лежали до версии 2.1
    if not os.path.exists(path) and os.path.exists(old_path):
        path = old_path   # перенести не вышло — читаем со старого места
    try:
        with open(path, "r", encoding="utf-8") as f:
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
    os.makedirs(LAUNCHER_DIR, exist_ok=True)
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

class StoppedByPlayer(Exception):
    # Игрок нажал «Остановить» — фоновая работа выходит при следующем шаге
    pass


stop_requested = threading.Event()   # поднимает кнопка «Остановить»


def check_stop():
    if stop_requested.is_set():
        raise StoppedByPlayer()


def make_callback():
    # Эти функции не трогают окно напрямую — только кладут сообщения в ящик.
    # Заодно на каждом шаге проверяем, не нажали ли «Остановить»: скачивание Minecraft и модов
    # сообщает о каждом файле, поэтому останавливается почти сразу.
    def status(text):
        check_stop()
        messages.put(("status", text))

    def set_max(maximum):
        check_stop()
        messages.put(("max", maximum))

    def set_progress(value):
        check_stop()
        messages.put(("value", value))

    return {"setStatus": status, "setMax": set_max, "setProgress": set_progress}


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
    rounds = 0
    while True:
        # Раз в 5 минут (каждый 10-й круг) — объявление от админа
        if rounds % 10 == 0:
            try:
                messages.put(("announcement", accounts.get_announcement()))
            except Exception:
                pass   # нет связи — оставляем то, что уже показано
        rounds += 1
        if address is None:
            # Адрес сервера берём из сборки на GitHub (modpack.json -> "server")
            try:
                server = get_modpack(MAIN_PACK).get("server")
                own_mods.get_banned()   # заодно запоминаем свежий список запрещённых модов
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


# Инструкция, если связь оборвалась при скачивании
NETWORK_HELP = (
    "Связь оборвалась во время скачивания.\n"
    "Так бывает при плохом интернете или если провайдер режет зарубежные серверы (например, в Китае).\n\n"
    "Что сделать:\n"
    "1. Нажми «Играть» ещё раз. Уже скачанное лаунчер заново не качает.\n"
    "2. Не помогает — включи VPN на время установки. Потом для игры он не нужен."
)

# Что сказать игроку, когда игра закрылась с ошибкой (причину ищет crash_check.py).
# {log} — файл с причиной, {ram} — сколько памяти выставлено, {max_ram} — сколько в компьютере
CRASH_FILES_HELP = (
    "Игра закрылась с ошибкой: похоже, файлы игры испорчены или недокачаны\n"
    "(так бывает после обрыва связи).\n\n"
    "Нажми «Да» — лаунчер удалит файлы установки Minecraft и NeoForge\n"
    "(моды, миры и настройки останутся) и при следующем «Играть» проверит все моды.\n"
    "Потом нажми «Играть» — всё скачается заново.\n"
    "Если интернет плохой — включи VPN на время установки.\n\n"
    "Не помогло — пришли админу этот файл:\n{log}"
)
CRASH_MEMORY_LOW_HELP = (
    "Игре не хватило памяти.\n\n"
    "Открой «Настройки Minecraft» (шестерёнка) и прибавь память этой сборке.\n"
    "Сейчас выставлено {ram} ГБ, всего в компьютере {max_ram} ГБ.\n"
    "Оставь Windows хотя бы 3–4 ГБ и закрой лишние программы (браузер и т.п.)."
)
CRASH_MEMORY_HIGH_HELP = (
    "Windows не дала игре столько памяти, сколько выставлено ({ram} ГБ).\n\n"
    "Открой «Настройки Minecraft» (шестерёнка) и убавь память этой сборке\n"
    "или закрой лишние программы (браузер и т.п.)."
)
CRASH_MOD_HELP = (
    "Игра закрылась из-за мода.\n\n"
    "{details}"
    "Если это твой мод («Мои моды» или своя сборка) — убери его или поставь другую версию.\n"
    "Если мод из общей сборки — пришли админу файл с причиной:\n{log}"
)
CRASH_JAVA_HELP = (
    "Java упала во время игры. Чаще всего виноват драйвер видеокарты.\n\n"
    "Обнови драйвер видеокарты (NVIDIA / AMD / Intel) с сайта производителя.\n"
    "Не помогло — пришли админу этот файл:\n{log}"
)
CRASH_UNKNOWN_HELP = (
    "Игра закрылась с ошибкой. Лаунчер не смог понять причину.\n\n"
    "{details}"
    "При следующем «Играть» лаунчер заново проверит все моды.\n"
    "Не поможет — пришли админу файл с причиной:\n{log}"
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
    "Не помогло — пришли админу этот файл:\n{log}"
)


def install_neoforge(neoforge_version, java_path, status):
    # Ставим NeoForge. Сначала наш офлайн-установщик с GitHub (GitHub работает почти везде),
    # если его нет или он не сработал — официальный установщик, до 3 попыток
    # (уже скачанные им файлы он второй раз не качает, так что каждая попытка продвигается дальше).
    log_path = os.path.join(LAUNCHER_DIR, "logs", "neoforge-install.txt")   # сюда пишет установщик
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
    # Папка игры сборки, например .aetherium\packs\main\terrasouth
    return os.path.join(MAIN_PACKS_DIR, pack["dir"])


def my_mods_dir(pack):
    # Папка «Мои моды» сборки, например .aetherium\packs\main\terrasouth\my_mods
    return os.path.join(pack_game_dir(pack), "my_mods")


def own_mods_allowed():
    # «Мои моды» разрешены, если на этом компьютере вводили пароль администратора
    return admin_lock.is_admin_key(settings.get("admin_key"))


def get_modpack(pack):
    # Список модов сборки с GitHub (ходит в интернет — только в фоне).
    # Заодно запоминаем его копию: по ней окно «Настройки Minecraft» открывается без интернета
    modpack = pack_sync.get_modpack(pack["folder"], pack["repo"])
    try:
        os.makedirs(os.path.join(LAUNCHER_DIR, "modpacks"), exist_ok=True)
        with open(os.path.join(LAUNCHER_DIR, "modpacks", pack_key(pack) + ".json"), "w", encoding="utf-8") as f:
            json.dump(modpack, f, ensure_ascii=False)
    except OSError:
        pass
    return modpack


def load_modpack_copy(pack):
    # Копия списка модов сборки с прошлого раза (или None, если её ещё нет)
    try:
        with open(os.path.join(LAUNCHER_DIR, "modpacks", pack_key(pack) + ".json"), encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def sync_mods(pack, modpack, callback, full_check=False):
    # Приводим папку mods сборки в порядок: моды сборки + включённые «Мои моды» игрока.
    # full_check=True — пересчитать отпечатки всех модов (кнопка «Проверить моды»);
    # при «Играть» файлы, которые не менялись с прошлого раза, заново не читаем — так быстрее.
    # Возвращаем (сколько скачали, сколько удалили, список пропущенных «Моих модов»).
    game_dir = pack_game_dir(pack)
    own_settings = pack_settings(pack)
    # Моды сборки, выключенные в «Настройках Minecraft», не скачиваем (а если уже скачаны — удаляем)
    disabled_files = pack_sync.get_disabled_files(modpack, own_settings["disabled_mods"])
    # «Мои моды» этой сборки — всё, что лежит в её папке my_mods.
    # Без пароля администратора на этом компьютере свои моды не ставим вовсе.
    own_dir = my_mods_dir(pack)
    enabled_own = own_mods.list_own_mods(own_dir) if own_mods_allowed() else []
    keep = list(enabled_own)
    # Мод скинов: лаунчер кладёт его в каждую сборку, пока в «Настройках Minecraft» стоит галочка.
    # Галочку сняли — мод не в keep, и проверка сборки уберёт его как лишний
    if own_settings.get("skins_mod", True):
        jar = skins.mod_file(SKINS_MOD_CACHE)
        if jar:
            keep.append(skins.put_mod(os.path.join(game_dir, "mods"), jar))
    # keep — «Мои моды» и мод скинов в папке mods не удаляем как «лишние»
    downloaded, removed = pack_sync.sync_pack(game_dir, modpack, callback, disabled_files, keep=keep,
                                              full_check=full_check)
    pack_paths = [file["path"] for file in modpack["files"] if file["path"] not in disabled_files]
    # Копируем «Мои моды»; запрещённые и те, что уже есть в сборке, пропускаем
    banned = own_mods.get_banned()
    skipped = own_mods.install_own_mods(game_dir, own_dir, enabled_own, pack_paths, banned)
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


def java_for(mc_version):
    # Java, которую Mojang выбрал для этой версии Minecraft (ставится вместе с игрой)
    runtime = mll.runtime.get_version_runtime_information(mc_version, GAME_DIR)
    return mll.runtime.get_executable_path(runtime["name"], GAME_DIR)


def is_installed(version_id):
    return version_id in [v["id"] for v in mll.utils.get_installed_versions(GAME_DIR)]


def prepare_main_pack(pack, callback):
    # Наша сборка (TerraSouth, EPIC, StrongMine): Minecraft, NeoForge и моды с GitHub.
    # Возвращаем (какую версию запускать, папку игры, размер окна)
    status = callback["setStatus"]
    game_dir = pack_game_dir(pack)   # моды, миры и настройки игры этой сборки
    status("Проверяю моды " + pack["name"] + "...")
    modpack = get_modpack(pack)
    mc_version = modpack["minecraft"]
    neoforge_version = modpack["neoforge"]

    status("Проверяю Minecraft " + mc_version + "...")
    install_minecraft(mc_version, callback)
    java_path = java_for(mc_version)

    # NeoForge ставим, только если этой версии ещё нет (установщик долгий)
    neoforge = mll.mod_loader.get_mod_loader("neoforge")
    version_id = neoforge.get_installed_version(mc_version, neoforge_version)
    if not is_installed(version_id):
        status("Ставлю NeoForge " + neoforge_version + "...")
        install_neoforge(neoforge_version, java_path, status)

    # Моды сборки и «Мои моды». Пропущенные свои моды — показываем игроку.
    # После вылета игры проверяем все моды целиком (вдруг какой-то испорчен)
    full_check = bool(settings.get("full_check_next"))
    downloaded, removed, skipped = sync_mods(pack, modpack, callback, full_check=full_check)
    if full_check:
        messages.put(("full_check_done",))
    if skipped:
        messages.put(("warning", skipped_text(skipped)))

    # Наш сервер — в список «Сетевая игра» (если его там ещё нет).
    # Если что-то не получилось — не страшно, игра всё равно запустится.
    if modpack.get("server"):
        try:
            server_list.add_server(game_dir, modpack["server"])
        except Exception:
            pass
    return version_id, game_dir, pack_settings(pack)["window_size"]


# Загрузчики своих сборок: как их называет minecraft_launcher_lib
LOADER_IDS = {"NeoForge": "neoforge", "Fabric": "fabric", "Forge": "forge", "Quilt": "quilt"}


def prepare_own_pack(pack, callback):
    # Своя сборка игрока: выбранная версия Minecraft, загрузчик и моды из её папки.
    # Возвращаем (какую версию запускать, папку игры, размер окна)
    status = callback["setStatus"]
    mc_version = pack["minecraft"]
    game_dir = own_pack_dir(pack)
    os.makedirs(os.path.join(game_dir, "mods"), exist_ok=True)

    status("Проверяю Minecraft " + mc_version + "...")
    install_minecraft(mc_version, callback)
    java_path = java_for(mc_version)

    version_id = mc_version   # «Без модов» — обычный Minecraft
    loader_id = LOADER_IDS.get(pack["loader"])
    if loader_id:
        loader = mll.mod_loader.get_mod_loader(loader_id)
        # Версию загрузчика выбираем один раз (самую новую) и запоминаем в сборке,
        # чтобы при каждом «Играть» не ставить новую и не ломать моды
        loader_version = pack.get("loader_version")
        if not loader_version:
            status("Узнаю версию " + pack["loader"] + "...")
            if not loader.is_minecraft_version_supported(mc_version):
                raise RuntimeError(pack["loader"] + " не поддерживает Minecraft " + mc_version +
                                   ".\nСоздай сборку с другой версией или другим загрузчиком.")
            loader_version = loader.get_latest_loader_version(mc_version)
            messages.put(("own_loader_version", pack, loader_version))   # окно запишет в настройки
        version_id = loader.get_installed_version(mc_version, loader_version)
        if not is_installed(version_id):
            status("Ставлю " + pack["loader"] + " " + loader_version + "...")
            loader.install(mc_version, GAME_DIR, loader_version=loader_version, callback=callback, java=java_path)

    # Мод скинов (он для NeoForge 1.21.1): кладём в сборку один раз, дальше это обычный мод —
    # его можно выключить или удалить в окне «Моды», и сам он больше не появится.
    # Пока он включён — обновляем до новой версии
    if pack["loader"] == "NeoForge" and mc_version == "1.21.1":
        mods_dir = os.path.join(game_dir, "mods")
        enabled = any(n.startswith(skins.MOD_PREFIX) and n.endswith(".jar") for n in os.listdir(mods_dir))
        if not pack.get("skins_mod_added") or enabled:
            jar = skins.mod_file(SKINS_MOD_CACHE)
            if jar:
                skins.put_mod(mods_dir, jar)
                if not pack.get("skins_mod_added"):
                    messages.put(("call", mark_skins_mod_added, pack))

    # Запрещённые моды (X-ray и т.п.) и X-ray текстурпаки молча выключаем — как в наших сборках
    banned = own_mods.get_banned()
    hide_banned_mods(os.path.join(game_dir, "mods"), banned)
    try:
        xray_check.hide_xray_packs(game_dir, banned)
    except OSError:
        pass
    return version_id, game_dir, settings["window_size"]


def mark_skins_mod_added(pack):
    # Своей сборке мод скинов уже положили — больше сами не кладём (игрок мог его удалить)
    pack["skins_mod_added"] = True
    write_settings()


def hide_banned_mods(mods_dir, banned):
    # Запрещённый мод переименовываем в .jar.disabled — игра его не загрузит
    for name in os.listdir(mods_dir):
        path = os.path.join(mods_dir, name)
        if name.endswith(".jar") and own_mods.is_banned(name, own_mods.read_mod_ids(path), banned):
            try:
                os.replace(path, path + ".disabled")
            except OSError:
                pass


def played_text(seconds):
    # 50 -> "меньше минуты", 600 -> "10 мин", 5000 -> "1 ч 23 мин"
    minutes = int(seconds // 60)
    if minutes < 1:
        return "меньше минуты"
    if minutes < 60:
        return str(minutes) + " мин"
    return "{} ч {} мин".format(minutes // 60, minutes % 60)


def playtime_of(pack):
    # Сколько секунд всего наиграно в сборке (своя сборка хранит это в себе, наши — в настройках)
    if "loader" in pack:
        return pack.get("playtime", 0)
    return settings.get("playtime", {}).get(pack_key(pack), 0)


def add_playtime(pack, seconds):
    if "loader" in pack:
        pack["playtime"] = pack.get("playtime", 0) + seconds
    else:
        times = settings.setdefault("playtime", {})
        times[pack_key(pack)] = times.get(pack_key(pack), 0) + seconds
    write_settings()


def install_and_run(nickname, password, ram_gb, pack):
    # pack — наша сборка (из PACKS) или своя сборка игрока (у неё есть "loader")
    callback = make_callback()
    status = callback["setStatus"]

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

        if "loader" in pack:
            version_id, game_dir, window_size = prepare_own_pack(pack, callback)
        else:
            version_id, game_dir, window_size = prepare_main_pack(pack, callback)

        # Новым игрокам — русский язык в игре (если язык ещё не выбран)
        try:
            os.makedirs(game_dir, exist_ok=True)
            game_options.set_default_language(game_dir)
        except OSError:
            pass

        # Размер окна игры из «Настроек Minecraft» (в полноэкранном режиме игра его не использует)
        width, height = game_options.window_size(window_size)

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
        started = time.time()
        with open(log_path, "wb") as log_file:
            game = subprocess.run(command, cwd=game_dir, stdout=log_file, stderr=subprocess.STDOUT,
                                  creationflags=subprocess.CREATE_NO_WINDOW)
        discord_status.hide(discord)               # игра закрыта — убираем статус
        messages.put(("show",))   # игра закрыта — показываем окно снова
        messages.put(("played", pack, time.time() - started))   # время в игре — для счётчика часов
        if game.returncode != 0:
            # Обычный выход из игры — код 0. Другой код — игра упала: ищем причину
            # (после игры пишем в ящик напрямую: «Остановить» тут уже ни при чём)
            messages.put(("status", "Игра закрылась с ошибкой"))
            result = crash_check.analyze(game_dir, log_path, started)
            messages.put(("crashed", result, ram_gb))
        else:
            messages.put(("status", "Игра закрыта · сыграно " + played_text(time.time() - started) +
                          " · всего " + played_text(playtime_of(pack) + time.time() - started)))
    except StoppedByPlayer:
        messages.put(("status", "Остановлено"))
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
            modpack = get_modpack(pack)
            pack_downloaded, pack_removed, pack_skipped = sync_mods(pack, modpack, callback, full_check=True)
            downloaded += pack_downloaded
            removed += pack_removed
            skipped += pack_skipped
        if skipped:
            messages.put(("warning", skipped_text(sorted(set(skipped)))))
        if downloaded == 0 and removed == 0:
            callback["setStatus"]("Моды в порядке — ничего менять не нужно")
        else:
            callback["setStatus"]("Готово: скачано {}, удалено {}".format(downloaded, removed))
    except StoppedByPlayer:
        messages.put(("status", "Остановлено"))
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
    if not packs_ready():
        return
    set_busy(True)
    stop_requested.clear()
    show_stop_button(True)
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

    # Список запрещённых модов — запомненный с прошлой проверки (окно не ждёт интернет;
    # свежий список лаунчер скачивает при «Играть» и при запуске)
    banned = own_mods.get_saved_banned()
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
                "disabled_own": list(own_settings["disabled_own"]),
                "skins_mod": own_settings.get("skins_mod", True)}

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
        draft["skins_mod"] = shown["skins_mod"].get()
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
        # Берём список, запомненный при последнем «Играть» или запуске лаунчера:
        # окно не ждёт интернет и не зависает при плохой связи
        if key not in modpacks:
            modpacks[key] = load_modpack_copy(pack)
        shown["optional"] = {}
        # Мод скинов лаунчер кладёт в каждую сборку сам (его нет в списке сборки на GitHub)
        shown["skins_mod"] = make_check(body, "Скины Aetherium (видеть скины игроков)", draft["skins_mod"])
        if modpacks[key] is not None:
            for entry in modpacks[key].get("optional", []):
                name = entry["name"]
                shown["optional"][name] = make_check(body, name, name not in draft["disabled_mods"])
        add_hint("Сними галочку, чтобы выключить мод. На сервер и других игроков это не влияет.")
        if modpacks[key] is None:
            add_hint("Остальные моды сборки появятся здесь после первого «Играть» в ней.")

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
        # У каждой сборки своя папка «Мои моды»: что в ней лежит, то и ставится в эту сборку
        own_dir = my_mods_dir(pack)
        own_names = own_mods.list_own_mods(own_dir)
        if not own_names:
            add_hint("Пока пусто. Положи свои моды (.jar) в папку «Мои моды» этой сборки — кнопка ниже.")
        for name in own_names:
            ids = own_mods.read_mod_ids(os.path.join(own_dir, name))
            if own_mods.is_banned(name, ids, banned):
                continue   # запрещённый мод в списке не показываем вовсе
            tk.Label(body, text="•  " + name, font=("Segoe UI", 10), bg=BG, fg=FG).pack(anchor="w", padx=20)
        add_hint("Эти моды идут только в " + pack["name"] + ". Если такой мод уже есть в сборке,\n"
                 "лаунчер его пропустит.")

        def open_my_mods():
            os.makedirs(own_dir, exist_ok=True)
            os.startfile(own_dir)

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
                own_settings["skins_mod"] = draft["skins_mod"]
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


def packs_ready():
    # Сборки ещё не переехали в новую папку (при запуске лаунчера что-то было занято) — пробуем снова
    try:
        moved = move_packs_to_new_place()
    except Exception:
        moved = False
    if not moved:
        messagebox.showwarning("Перенос сборок",
                               "Лаунчер переносит сборки в новую папку, но часть файлов занята.\n\n"
                               "Закрой Minecraft (и другие программы, где открыты файлы игры) "
                               "и попробуй ещё раз.")
    return moved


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

    if not packs_ready():
        return

    set_busy(True)   # защита от двойного нажатия
    stop_requested.clear()
    show_stop_button(True)   # пока проверяем и качаем — можно остановить
    # Память из «Настроек Minecraft», но не больше, чем есть в компьютере
    # (у своей сборки память выбирают ползунком в окне «Моды»; не выбирали — общая по умолчанию)
    ram = pack.get("ram", settings["ram"]) if "loader" in pack else pack_settings(pack)["ram"]
    ram_gb = str(min(ram, max_ram))   # 6 -> "6" (для строки -Xmx6G)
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
    tray.hide()              # убираем лису у часов, если она там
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


def show_crash(result, ram_gb):
    # Игра закрылась с ошибкой. result — что нашёл crash_check.analyze: причина и файл с подробностями.
    # Переустановку файлов игры предлагаем, только когда файлы и правда испорчены.
    kind = result["kind"]
    report = result["report"]
    details = ""
    if result["details"]:
        details = "Что написала игра:\n" + "\n".join(result["details"]) + "\n\n"
    title = "Игра закрылась с ошибкой"
    if kind == "files":
        if messagebox.askyesno(title, CRASH_FILES_HELP.format(log=report), icon="warning"):
            repair_install()
            settings["full_check_next"] = True   # при следующем «Играть» проверить все моды целиком
            write_settings()
            status_label.config(text="Файлы установки удалены — нажми «Играть»")
        return
    if kind == "memory_low":
        text = CRASH_MEMORY_LOW_HELP.format(ram=ram_gb, max_ram=max_ram)
    elif kind == "memory_high":
        text = CRASH_MEMORY_HIGH_HELP.format(ram=ram_gb)
    elif kind == "mod":
        text = CRASH_MOD_HELP.format(details=details, log=report)
    elif kind == "java":
        text = CRASH_JAVA_HELP.format(log=report)
    else:
        text = CRASH_UNKNOWN_HELP.format(details=details, log=report)
        settings["full_check_next"] = True   # вдруг испорчен мод — в следующий раз проверим всё
        write_settings()
    if kind in ("memory_low", "memory_high"):
        messagebox.showwarning(title, text)
    elif messagebox.askyesno(title, text + "\n\nОткрыть файл с причиной?", icon="warning"):
        try:
            os.startfile(report)
        except OSError:
            pass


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
            show_stop_button(False)   # игра запускается — останавливать уже нечего
            radmin_plate.park()   # Radmin — на панель задач, чтобы его можно было открыть во время игры
            window.withdraw()
            tray.show("Aetherium — идёт игра")   # лиса у часов: клик — показать лаунчер
        elif kind == "tray_show":
            window.deiconify()   # клик по лисе у часов во время игры
            window.lift()
        elif kind == "show":
            tray.hide()
            window.deiconify()
            radmin_plate.unpark()   # игра закрыта — Radmin снова в плашку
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
            show_crash(message[1], message[2])
        elif kind == "admin":
            remember_admin(message[1])
        elif kind == "call":
            message[1](*message[2:])   # фоновая работа просит сделать что-то в окне (в главном потоке)
        elif kind == "announcement":
            show_announcement(message[1])
        elif kind == "played":
            add_playtime(message[1], message[2])   # прибавляем время этой игры к счётчику сборки
        elif kind == "own_loader_version":
            # Для своей сборки выбрали версию загрузчика — запоминаем, чтобы дальше была та же
            message[1]["loader_version"] = message[2]
            write_settings()
        elif kind == "full_check_done":
            settings.pop("full_check_next", None)   # полная проверка модов сделана
            write_settings()
        elif kind == "warning":
            # Предупреждение (например, пропущенные «Мои моды») — игра всё равно запускается
            messagebox.showwarning("Мои моды", message[1])
        elif kind == "done":
            if radmin_plate.paused:
                radmin_plate.unpark()   # на случай, если игра не запустилась из-за ошибки
            show_stop_button(False)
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
            refresh_head()
        elif kind == "register_error":
            if register_ui:
                register_ui["button"].config(state="normal")
                register_ui["info"].config(text="")
                messagebox.showerror("Регистрация", message[1], parent=register_ui["dialog"])
    window.after(100, check_messages)   # проверить ящик снова через 100 мс


window = tk.Tk()
# Запущен не .exe, а launcher.py (тестовая версия из папки проекта) — пишем это в заголовке
window.title("Aetherium " + LAUNCHER_VERSION + ("" if updater.is_exe() else " (тест)"))
window.geometry("672x468")   # широкое окно: слева вход, справа Radmin и кнопки «Играть»
window.resizable(False, False)
window.configure(bg=BG)
dark_ui.install_dark_messages()       # тёмные окна сообщений вместо белых системных
dark_ui.enable_dark_title_bars(window)   # тёмная шапка у всех окон лаунчера
dark_ui.enable_edit_shortcuts(window)    # Ctrl+V при русской раскладке и правый клик «Вставить» в полях

try:
    move_launcher_files()   # настройки и другие файлы лаунчера — в .aetherium\launcher
except Exception:
    pass   # не вышло — лаунчер прочитает настройки по-старому в следующий раз
settings = load_settings()
try:
    move_packs_to_new_place()   # один раз переносим сборки в .aetherium\packs
except Exception:
    pass   # не вышло — попробуем ещё раз при «Играть»

# Картинки логотипа: в .exe они лежат во временной папке программы (sys._MEIPASS),
# а при запуске launcher.py — рядом с кодом
PICTURES_DIR = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
logo_image = tk.PhotoImage(file=os.path.join(PICTURES_DIR, "logo.png"))          # лиса 64×64
icon_image = tk.PhotoImage(file=os.path.join(PICTURES_DIR, "logo_small.png"))    # лиса 32×32
window.iconphoto(True, icon_image)   # значок в углу окна и на панели задач (и у всех окон лаунчера)
# Лиса у часов, пока идёт игра (клик по ней — показать лаунчер)
tray = tray_icon.TrayIcon(os.path.join(PICTURES_DIR, "logo_small.png"), lambda: messages.put(("tray_show",)))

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

# Голова скина справа от ника. Клик — окно «Мой скин» (история, человечек, загрузить новый)
SKINS_CACHE = os.path.join(LAUNCHER_DIR, "skins")   # скачанные картинки скинов
head_label = tk.Label(window, text="👤", font=("Segoe UI Symbol", 13), bg=TROUGH, fg=MUTED, cursor="hand2")
head_label.place(x=279, y=91, width=30, height=30)
head_state = {"nick": None}


def local_skin(nick_name):
    # Свой скин, положенный в папку сборки (виден себе сразу) — если с GitHub ещё ничего нет
    folder = os.path.join(pack_game_dir(MAIN_PACK), "aetherium_skins")
    for name in ("my_skin_slim.png", "my_skin.png"):
        path = os.path.join(folder, name)
        if os.path.exists(path):
            with open(path, "rb") as f:
                return f.read()
    return None


def refresh_head(event=None):
    # Узнаём скин игрока (в фоне) и рисуем его голову
    nick_name = nick_entry.get().strip()
    head_state["nick"] = nick_name
    if not re.fullmatch(NICK_RULE, nick_name):
        set_head(nick_name, None)
        return

    def background():
        data = None
        try:
            entry = skins.skin_entry(nick_name)
            if entry:
                data = skins.load_picture(entry["file"], SKINS_CACHE)
        except Exception:
            pass   # нет связи — попробуем свой скин из папки
        if data is None and nick_name.lower() == settings.get("nickname", "").lower():
            data = local_skin(nick_name)
        messages.put(("call", set_head, nick_name, data))

    threading.Thread(target=background, daemon=True).start()


def set_head(nick_name, data):
    if nick_name != head_state["nick"]:
        return   # пока качали, ник уже поменяли
    if data:
        picture = ImageTk.PhotoImage(skins.head_image(data, 30))
        head_label.image = picture
        head_label.config(image=picture, text="")
    else:
        head_label.image = None
        head_label.config(image="", text="👤")


def open_my_skin(event=None):
    nick_name = nick_entry.get().strip()
    if not re.fullmatch(NICK_RULE, nick_name):
        messagebox.showinfo("Скин", "Сначала впиши свой ник")
        return
    skin_window.open_skin_window(window, nick_name, lambda: pass_entry.get(), [pack_game_dir(p) for p in PACKS],
                                 SKINS_CACHE, refresh_head)


head_label.bind("<Button-1>", open_my_skin)
nick_entry.bind("<FocusOut>", refresh_head, add="+")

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
server_label.place(x=517, y=178, anchor="center")
players_label = tk.Label(window, text="", font=("Segoe UI", 8), bg=BG, fg=MUTED, wraplength=287)
players_label.place(x=517, y=190, anchor="n")

# Кнопка «Играть»
play_button = tk.Button(window, text="Играть TerraSouth Arkaim", font=("Segoe UI", 14, "bold"),
                        bg=PLAY, fg=WHITE, activebackground=PLAY_PRESSED, activeforeground=WHITE, relief="flat",
                        command=on_play)
play_button.place(x=374, y=222, width=287, height=52)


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
epic_button.place(x=374, y=284, width=287, height=34)
epic_button.bind("<Enter>", lambda event: epic_button.config(bg=EPIC_HOVER)
                 if str(epic_button["state"]) == "normal" else None)
epic_button.bind("<Leave>", lambda event: epic_button.config(bg=EPIC))

# «Свои сборки» — слева под паролем: выпадающий список сборок и зелёная кнопка «Играть»
own_pack_var = tk.StringVar()
own_pack_box = ttk.Combobox(window, textvariable=own_pack_var, state="readonly", font=("Segoe UI", 10),
                            justify="center")
own_pack_box.place(x=26, y=248, width=180, height=28)
# Подпись над списком. Зелёная «Играть» стоит на одной высоте с EPIC справа — колонки ровные
tk.Label(window, text="Свои сборки", font=("Segoe UI", 9), bg=BG, fg=MUTED).place(x=24, y=224)


def own_packs():
    return settings.setdefault("own_packs", [])


last_own_pack = [None]   # какая своя сборка была выбрана в списке
NO_OWN_PACKS = "Нет своих сборок"   # надпись в списке, пока сборок нет (создать — кнопкой ⚙)


def refresh_own_packs(select=None):
    # Обновляем выпадающий список; select — какую сборку выбрать (иначе — ту, что была выбрана)
    # В списке — только сами сборки. Создать и настроить — кнопкой ⚙ справа
    packs = own_packs()
    own_pack_box.config(values=[custom_packs.pack_title(pack) for pack in packs])
    if select is None and last_own_pack[0] in packs:
        select = last_own_pack[0]
    if select is None and packs:
        select = packs[0]
    last_own_pack[0] = select
    own_pack_var.set(custom_packs.pack_title(select) if select is not None else NO_OWN_PACKS)


def on_own_pack_created(pack):
    own_packs().append(pack)
    os.makedirs(os.path.join(own_pack_dir(pack), "mods"), exist_ok=True)
    write_settings()
    refresh_own_packs(select=pack)


def ask_new_pack():
    colors = {"bg": BG, "fg": FG, "muted": MUTED, "field": FIELD, "accent": ACCENT, "white": WHITE,
              "trough": TROUGH, "light_blue": LIGHT_BLUE}
    custom_packs.open_new_pack_dialog(window, colors, [pack["name"] for pack in own_packs()], on_own_pack_created)


def on_own_pack_selected(event):
    # Выбрали сборку в списке — запоминаем её
    last_own_pack[0] = chosen_own_pack()


own_pack_box.bind("<<ComboboxSelected>>", on_own_pack_selected)


def chosen_own_pack():
    # Выбранная своя сборка (или None, если выбран пункт «＋ Создать сборку…»)
    for pack in own_packs():
        if custom_packs.pack_title(pack) == own_pack_var.get():
            return pack
    return None


def own_pack_dir(pack):
    return os.path.join(PERSONAL_PACKS_DIR, pack["folder"])


def open_own_mods():
    # Кнопка «Моды» — менеджер модов выбранной сборки
    pack = chosen_own_pack()
    if pack is None:
        ask_new_pack()
        return
    mod_manager.open_mod_manager(window, pack, own_pack_dir(pack))


def remove_own_pack(pack):
    # Удаляем сборку из списка и её папку (без вопросов — спрашивают те, кто вызывает)
    own_packs().remove(pack)
    write_settings()
    # Удаляем папку, только если она лежит прямо внутри packs\personal — чтобы не стереть лишнего
    folder = os.path.abspath(own_pack_dir(pack))
    if os.path.dirname(folder) == os.path.abspath(PERSONAL_PACKS_DIR):
        shutil.rmtree(folder, ignore_errors=True)
    refresh_own_packs()


def delete_own_pack():
    pack = chosen_own_pack()
    if pack is None:
        return
    if not messagebox.askyesno("Удалить сборку", "Удалить сборку «" + pack["name"] + "»?\n\n"
                               "Её моды, миры и настройки тоже удалятся."):
        return
    remove_own_pack(pack)


def own_pack_has_mods(pack):
    mods_dir = os.path.join(own_pack_dir(pack), "mods")
    return os.path.isdir(mods_dir) and any(name.endswith((".jar", ".jar.disabled")) for name in os.listdir(mods_dir))


# ---------- Поделиться сборкой и добавить чужую (pack_share.py) ----------

def run_pack_task(work):
    # Долгая работа со сборкой (скачивание модов) — в фоне. Кнопки «Играть» пока выключены.
    # work(say) делает дело; say(текст) — надпись внизу окна
    set_busy(True)

    def background():
        try:
            work(lambda text: messages.put(("status", text)))
        except Exception as error:
            messages.put(("error", str(error)))
        messages.put(("done",))

    threading.Thread(target=background, daemon=True).start()


def new_own_pack(name, minecraft, loader, loader_version=None):
    # Новая своя сборка с незанятым названием и папкой (в список она попадёт после скачивания)
    names = [p["name"].lower() for p in own_packs()]
    title, number = name, 2
    while title.lower() in names:
        title = "{} ({})".format(name, number)
        number += 1
    folder, number = custom_packs.folder_name(title), 2
    while os.path.exists(os.path.join(PERSONAL_PACKS_DIR, folder)):
        folder = custom_packs.folder_name(title) + "_" + str(number)
        number += 1
    pack = {"name": title, "folder": folder, "minecraft": minecraft, "loader": loader}
    if loader_version:
        pack["loader_version"] = loader_version
    return pack


def finish_import(pack, failed):
    # Сборка скачана — добавляем её в список (вызывается в главном потоке)
    own_packs().append(pack)
    write_settings()
    refresh_own_packs(select=pack)
    text = "Сборка «{}» добавлена: Minecraft {} · {}.".format(pack["name"], pack["minecraft"], pack["loader"])
    if failed:
        text += "\n\nНе получилось поставить ({}):\n".format(len(failed)) + "\n".join(failed[:15])
        if len(failed) > 15:
            text += "\n…и ещё {}".format(len(failed) - 15)
        text += "\n\nИх можно найти в окне «Моды» → «Найти моды»."
    messagebox.showinfo("Сборка добавлена", text)


def import_pack(make_pack, install):
    # Общая часть для «по коду» и «из файла»: создать папку, поставить моды, добавить в список.
    # Если что-то сломалось посередине — убираем недоделанную папку
    def work(say):
        pack = make_pack(say)
        pack_dir = own_pack_dir(pack)
        os.makedirs(os.path.join(pack_dir, "mods"), exist_ok=True)
        try:
            failed = install(pack, pack_dir, say)
        except Exception:
            shutil.rmtree(pack_dir, ignore_errors=True)
            raise
        messages.put(("call", finish_import, pack, failed))
        say("Сборка «" + pack["name"] + "» готова")

    run_pack_task(work)


def import_by_code():
    code = simpledialog.askstring("Добавить сборку по коду", "Код сборки, который тебе прислали:")
    if not code or not code.strip():
        return
    data = {}

    def make_pack(say):
        say("Ищу сборку по коду...")
        data["share"] = pack_share.load_share(code)
        share = data["share"]
        return new_own_pack(share["name"], share["minecraft"], share["loader"], share.get("loader_version"))

    import_pack(make_pack, lambda pack, pack_dir, say: pack_share.install_share(data["share"], pack_dir, say))


def import_from_file():
    path = filedialog.askopenfilename(title="Файл сборки Modrinth или CurseForge",
                                      filetypes=[("Файл сборки", "*.mrpack *.zip"), ("Все файлы", "*.*")])
    if not path:
        return
    data = {}

    def make_pack(say):
        say("Читаю файл сборки...")
        data["info"] = info = pack_share.read_pack_file(path)
        if not info.get("minecraft"):
            raise RuntimeError("В файле сборки не указана версия Minecraft")
        return new_own_pack(info["name"], info["minecraft"], info["loader"], info.get("loader_version"))

    import_pack(make_pack, lambda pack, pack_dir, say: pack_share.install_pack_file(path, data["info"], pack,
                                                                                    pack_dir, say))


def share_own_pack(pack):
    # «Поделиться»: код, по которому друг добавит такую же сборку
    author = settings.get("nickname", "")

    def work(say):
        code, missing = pack_share.make_share(pack, own_pack_dir(pack), author, say)
        messages.put(("call", show_share_code, pack, code, missing))
        say("Код сборки: " + code)

    run_pack_task(work)


def show_share_code(pack, code, missing):
    dark_ui.copy_to_clipboard(window, code)   # код сразу можно вставить в Discord (Ctrl+V)
    text = "Код скопирован в буфер обмена"
    if missing:
        text += ("\n\nЭти моды передать нельзя (их нет на Modrinth — ты ставил их вручную), "
                 "их придётся отправить файлами:\n" + "\n".join(missing[:15]))
    messagebox.showinfo("Поделиться сборкой", text)


def open_manage_packs():
    # Окно «Управление сборками»: переименовать, сменить версию, загрузчик и память, удалить
    colors = {"bg": BG, "fg": FG, "muted": MUTED, "field": FIELD, "accent": ACCENT, "white": WHITE,
              "trough": TROUGH, "light_blue": LIGHT_BLUE}

    def saved(pack):
        write_settings()
        refresh_own_packs(select=pack)

    def open_mods(pack):
        refresh_own_packs(select=pack)
        open_own_mods()

    actions = {"save": saved, "delete": remove_own_pack, "mods": open_mods, "has_mods": own_pack_has_mods,
               "folder": lambda pack: (os.makedirs(own_pack_dir(pack), exist_ok=True),
                                       os.startfile(own_pack_dir(pack))),
               "create": ask_new_pack, "share": share_own_pack, "import_code": import_by_code,
               "import_file": import_from_file}
    custom_packs.open_manage_dialog(window, colors, own_packs(), max_ram, settings["ram"], actions,
                                    select=chosen_own_pack())


# Кнопка-значок ⚙ справа от списка — «Управление сборками» (моды — там же, кнопкой «Моды…»).
# Размер как у прежней кнопки «Моды». При наведении внизу окна подсказка, что это за кнопка
def open_manage_or_create():
    if own_packs():
        open_manage_packs()
    else:
        ask_new_pack()   # своих сборок ещё нет — сразу предлагаем создать


manage_button = tk.Button(window, text="⚙", font=("Segoe UI Symbol", 13), bg=TROUGH, fg=FG,
                          activebackground=ACCENT, activeforeground=WHITE, relief="flat", cursor="hand2",
                          command=open_manage_or_create)
manage_button.place(x=211, y=248, width=60, height=28)
hint_before = [""]


def show_manage_hint(event):
    hint_before[0] = status_label.cget("text")
    status_label.config(text="Управление своими сборками: название, версия, память, моды, удаление")
    manage_button.config(bg=ACCENT)


def hide_manage_hint(event):
    if status_label.cget("text").startswith("Управление своими сборками"):
        status_label.config(text=hint_before[0])
    manage_button.config(bg=TROUGH)


manage_button.bind("<Enter>", show_manage_hint)
manage_button.bind("<Leave>", hide_manage_hint)

# Правый клик по списку своих сборок — меню
own_pack_menu = tk.Menu(window, tearoff=0, font=("Segoe UI", 10), bg=TROUGH, fg=FG,
                        activebackground=ACCENT, activeforeground=WHITE)
own_pack_menu.add_command(label="Моды", command=open_own_mods)
own_pack_menu.add_command(label="Открыть папку",
                          command=lambda: chosen_own_pack() and os.startfile(own_pack_dir(chosen_own_pack())))
own_pack_menu.add_command(label="Управление сборками", command=open_manage_packs)
own_pack_menu.add_separator()
own_pack_menu.add_command(label="Удалить сборку", command=delete_own_pack)
own_pack_box.bind("<Button-3>", lambda event: chosen_own_pack() and own_pack_menu.tk_popup(event.x_root,
                                                                                           event.y_root))


def on_own_play():
    # Зелёная «Играть» слева: запускаем выбранную свою сборку
    pack = chosen_own_pack()
    if pack is None:
        ask_new_pack()
        return
    on_play(pack)


own_play_button = tk.Button(window, text="Играть", font=("Segoe UI", 12, "bold"),
                            bg=BETA, fg=WHITE, activebackground=BETA_PRESSED, activeforeground=WHITE,
                            relief="flat", command=on_own_play)
own_play_button.place(x=26, y=284, width=245, height=34)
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
        beta_button.place(x=374, y=328, width=287, height=34)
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
    # (до версии 2.1 ключ лежал прямо в .aetherium — если перенести не вышло, читаем оттуда)
    for path in (ADMIN_KEY_FILE, os.path.join(GAME_DIR, "admin_key.txt")):
        try:
            with open(path, "r", encoding="utf-8") as f:
                return f.read().strip() or None
        except OSError:
            pass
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
    os.makedirs(LAUNCHER_DIR, exist_ok=True)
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
settings_menu.add_checkbutton(label="Бета-режим", variable=beta_var, command=toggle_beta)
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
# foreground — цвет текста. Тема clam делает его белым, пока список «в фокусе» (после выбора),
# и на светлом поле текст пропадал. Поэтому текст всегда чёрный
style.map("TCombobox", fieldbackground=[("readonly", FIELD)], selectbackground=[("readonly", FIELD)],
          selectforeground=[("readonly", "black")], foreground=[("readonly", "black")])
# Полоска загрузки с процентами посередине (dark_ui.PercentBar) и текст под ней
progress_bar = dark_ui.PercentBar(window)
progress_bar.place(x=24, y=390, width=637, height=16)
status_label = tk.Label(window, text="Готов к запуску", font=("Segoe UI", 9), bg=BG, fg=MUTED)
status_label.place(x=336, y=430, anchor="center")

# «Остановить» — справа под полоской, видна только пока идёт проверка или скачивание
stop_button = tk.Button(window, text="✕ Остановить", font=("Segoe UI", 9), bg=BG, fg=MUTED,
                        activebackground=BG, activeforeground=WHITE, relief="flat", bd=0, cursor="hand2",
                        command=lambda: request_stop())
stop_button.bind("<Enter>", lambda event: stop_button.config(fg=WHITE))
stop_button.bind("<Leave>", lambda event: stop_button.config(fg=MUTED))


def show_stop_button(visible):
    if visible:
        stop_button.config(text="✕ Остановить", state="normal")
        stop_button.place(x=661, y=430, anchor="e")
    else:
        stop_button.place_forget()


def request_stop():
    # Просим фоновую работу остановиться: она заметит это при следующем шаге
    stop_requested.set()
    stop_button.config(text="Останавливаю...", state="disabled")

# Плашка Radmin: находим окно Radmin (если не запущен — запускаем) и держим его в рамке
radmin_plate = radmin_embed.RadminPlate(radmin_frame)


def keep_radmin_plate():
    # Раз в полсекунды проверяем, что плашка Radmin на месте
    # (если Radmin закрыт или спрятан у часов, radmin_plate сам попросит его открыться)
    try:
        was_detached = radmin_plate.detached
        radmin_plate.keep()
        if was_detached != radmin_plate.detached:
            update_radmin_button()   # окно Radmin закрыли — оно снова в плашке
        if radmin_plate.gave_up:
            radmin_info.config(text="Не получилось показать Radmin здесь.\nОткрой его значком у часов.")
        elif not radmin_plate.detached and radmin_info.cget("text").startswith("Не получилось"):
            radmin_info.config(text="Запускаю Radmin VPN...")
    except Exception:
        pass   # что-то пошло не так с окном Radmin — лаунчер работает и без плашки
    window.after(500, keep_radmin_plate)


if radmin_embed.is_installed():
    window.after(300, keep_radmin_plate)
else:
    radmin_info.config(text="Radmin VPN не установлен")
    radmin_button.place_forget()

# Объявление от админа — слева внизу, под своими сборками (пишется в админ-панели → «Игроки» → «Объявление»)
announcement_label = tk.Label(window, text="", font=("Segoe UI", 9), bg=BG, fg="#f0b429", justify="left",
                              anchor="nw", wraplength=245)


def show_announcement(value):
    if value:
        announcement_label.config(text="📢 " + value["text"] + "\n— " + value.get("author", ""))
        announcement_label.place(x=26, y=328, width=245, height=56)
    else:
        announcement_label.place_forget()


def add_hover_hint(widget, make_text):
    # При наведении на кнопку — подсказка в строке внизу окна (make_text() — какой текст),
    # мышь ушла — возвращаем прежний текст. add="+" — не мешаем подсветке кнопки
    before = [""]

    def enter(event):
        text = make_text()
        if text and str(widget["state"]) == "normal":
            before[0] = status_label.cget("text")
            status_label.config(text=text)
            widget.hint_text = text

    def leave(event):
        if getattr(widget, "hint_text", None) and status_label.cget("text") == widget.hint_text:
            status_label.config(text=before[0])
        widget.hint_text = None

    widget.bind("<Enter>", enter, add="+")
    widget.bind("<Leave>", leave, add="+")


def playtime_hint(pack):
    # Время считается с версии 2.1: раньше лаунчер его не записывал
    seconds = playtime_of(pack)
    if seconds < 60:
        return "В " + pack["name"] + " ещё не играл"
    return "Наиграно в " + pack["name"] + ": " + played_text(seconds)


add_hover_hint(play_button, lambda: playtime_hint(MAIN_PACK))
add_hover_hint(epic_button, lambda: playtime_hint(EPIC_PACK))
add_hover_hint(beta_button, lambda: playtime_hint(STRONGMINE_PACK))
add_hover_hint(own_play_button, lambda: playtime_hint(chosen_own_pack()) if chosen_own_pack() else "")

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

window.after(300, refresh_head)   # голова скина рядом с ником
check_messages()     # начинаем проверять «почтовый ящик»
window.mainloop()    # показываем окно и ждём действий игрока
