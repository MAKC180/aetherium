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
import tkinter as tk
from tkinter import ttk, messagebox

import minecraft_launcher_lib as mll
import pack_sync
import updater
import accounts      # вход и регистрация (репозиторий aetherium-players)
import server_status # включён ли сервер и кто на нём играет
import installer     # установка в постоянную папку, ярлыки, переезд со старого имени
import discord_status  # статус «Играет в Aetherium» в Discord
import server_list   # добавляем наш сервер в список «Сетевая игра»
import game_options  # настройки самой игры: полный экран, размер окна, язык

# ---------- Настройки ----------
LAUNCHER_VERSION = "1.3.1"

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
    settings.setdefault("disabled_mods", [])   # названия выключенных модов (окно «Моды»)
    settings.setdefault("beta", False)         # бета-режим: видна кнопка сборки StrongMine
    return settings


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


def pack_game_dir(pack):
    # Папка игры сборки: у основной — сама .aetherium, у StrongMine — .aetherium\strongmine
    return os.path.join(GAME_DIR, pack["subdir"]) if pack["subdir"] else GAME_DIR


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
            neoforge.install(mc_version, GAME_DIR, loader_version=neoforge_version,
                             callback=callback, java=java_path)

        # Моды, выключенные в окне «Моды», не скачиваем (а если уже скачаны — удаляем)
        disabled_files = pack_sync.get_disabled_files(modpack, settings["disabled_mods"])
        pack_sync.sync_pack(game_dir, modpack, callback, disabled_files)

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
        width, height = game_options.window_size(settings["window_size"])

        options = {
            "username": nickname,
            "uuid": offline_uuid(nickname),
            "token": "0",
            "jvmArguments": ["-Xmx" + ram_gb + "G"],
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
        subprocess.run(command, cwd=game_dir, creationflags=subprocess.CREATE_NO_WINDOW)
        discord_status.hide(discord)               # игра закрыта — убираем статус
        messages.put(("show",))   # игра закрыта — показываем окно снова
        status("Игра закрыта")
    except PermissionError as error:
        # Windows не дала изменить файл: он занят (игра ещё работает) или его держит антивирус
        messages.put(("error", "Windows не даёт изменить файл игры:\n" + str(error.filename) +
                      "\n\nСкорее всего, Minecraft ещё работает в фоне"
                      " или файл блокирует антивирус.\n"
                      "Перезагрузи компьютер и нажми «Играть» снова."))
    except Exception as error:
        messages.put(("error", str(error)))

    messages.put(("done",))       # работа закончена — можно снова нажимать «Играть»


def check_mods_in_background():
    # Кнопка «Проверить моды»: то же, что делает «Играть» с модами, но без запуска игры.
    # Скачивает недостающие и изменённые моды, удаляет лишние.
    callback = make_callback()
    try:
        callback["setStatus"]("Проверяю моды...")
        modpack = pack_sync.get_modpack()
        disabled_files = pack_sync.get_disabled_files(modpack, settings["disabled_mods"])
        downloaded, removed = pack_sync.sync_pack(GAME_DIR, modpack, callback, disabled_files)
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


# ---------- Окно «Моды» ----------

def open_mods():
    # Окно с галочками: какие необязательные моды включены
    try:
        modpack = pack_sync.get_modpack()   # список берём из сборки на GitHub
    except Exception as error:
        messagebox.showerror("Моды", "Не удалось получить список модов:\n" + str(error))
        return
    optional = modpack.get("optional", [])
    if not optional:
        messagebox.showinfo("Моды", "В сборке нет модов, которые можно выключить")
        return

    dialog = tk.Toplevel(window)
    dialog.title("Моды")
    dialog.resizable(False, False)
    dialog.configure(bg=BG)
    dialog.transient(window)
    dialog.grab_set()   # пока окно открыто, основное окно не нажимается

    tk.Label(dialog, text="Необязательные моды", font=("Segoe UI", 14, "bold"),
             bg=BG, fg=FG).pack(pady=(12, 2), padx=20)
    tk.Label(dialog, text="Сними галочку, чтобы выключить мод.\nНа сервер и других игроков это не влияет.",
             font=("Segoe UI", 9), bg=BG, fg=MUTED).pack(pady=(0, 8))

    # Для каждого мода — галочка. Галочка стоит, если мода нет в списке выключенных.
    checks = {}
    for entry in optional:
        name = entry["name"]
        var = tk.BooleanVar(value=name not in settings["disabled_mods"])
        tk.Checkbutton(dialog, text=name, variable=var, anchor="w",
                       font=("Segoe UI", 10), bg=BG, fg=FG, selectcolor=BG,
                       activebackground=BG, activeforeground=FG).pack(fill="x", padx=20)
        checks[name] = var

    def on_save():
        # Запоминаем названия модов, у которых галочка снята
        settings["disabled_mods"] = [name for name, var in checks.items() if not var.get()]
        write_settings()
        dialog.destroy()
        status_label.config(text="Моды сохранены — применятся при нажатии «Играть»")

    tk.Button(dialog, text="Сохранить", font=("Segoe UI", 11, "bold"), width=12,
              bg=ACCENT, fg=WHITE, activebackground=LIGHT_BLUE, activeforeground=WHITE, relief="flat", command=on_save).pack(pady=12)


# ---------- Окно «Настройки Minecraft» ----------

def open_game_settings():
    # Окно: полноэкранный режим, размер окна игры, язык, память
    current = game_options.read_options(GAME_DIR)   # что сейчас стоит в самой игре

    dialog = tk.Toplevel(window)
    dialog.title("Настройки Minecraft")
    dialog.resizable(False, False)
    dialog.configure(bg=BG)
    dialog.transient(window)
    dialog.grab_set()   # пока окно открыто, основное окно не нажимается

    tk.Label(dialog, text="Настройки Minecraft", font=("Segoe UI", 14, "bold"),
             bg=BG, fg=FG).pack(pady=(12, 10), padx=20)

    # 1) Полноэкранный режим — галочка
    fullscreen_var = tk.BooleanVar(value=current.get("fullscreen") == "true")
    tk.Checkbutton(dialog, text="Полноэкранный режим", variable=fullscreen_var,
                   font=("Segoe UI", 11), bg=BG, fg=FG, selectcolor=BG,
                   activebackground=BG, activeforeground=FG).pack(anchor="w", padx=20)

    def add_row(title):
        # Строчка «Название: [выбор]» — возвращает рамку, куда положить выбор
        row = tk.Frame(dialog, bg=BG)
        row.pack(anchor="w", padx=20, pady=5)
        tk.Label(row, text=title, width=12, anchor="w", font=("Segoe UI", 11), bg=BG, fg=FG).pack(side="left")
        return row

    # 2) Размер окна — выпадающий список (readonly: вписать своё нельзя, только выбрать)
    size_var = tk.StringVar(value=settings["window_size"])
    size_box = ttk.Combobox(add_row("Размер окна:"), textvariable=size_var, state="readonly", width=16,
                            values=game_options.size_choices(), font=("Segoe UI", 10))
    size_box.pack(side="left")
    tk.Label(dialog, text="Работает, когда полноэкранный режим выключен",
             font=("Segoe UI", 8), bg=BG, fg=MUTED).pack(anchor="w", padx=20)

    # 3) Язык игры — выпадающий список
    names = list(game_options.LANGUAGES)                     # ["Русский", "English", "Українська"]
    code = current.get("lang", game_options.DEFAULT_LANGUAGE)
    language_name = code                                     # если язык не из нашего списка — покажем его код
    for name, language_code in game_options.LANGUAGES.items():
        if language_code == code:
            language_name = name
    if language_name not in names:
        names.append(language_name)
    language_var = tk.StringVar(value=language_name)
    ttk.Combobox(add_row("Язык игры:"), textvariable=language_var, state="readonly", width=16,
                 values=names, font=("Segoe UI", 10)).pack(side="left")

    # 4) Память — ползунок и подпись «6 ГБ»
    ram_row = add_row("Память:")
    ram_value_label = tk.Label(ram_row, width=6, font=("Segoe UI", 11, "bold"), bg=BG, fg=FG)
    ram_hint_label = tk.Label(dialog, text="", font=("Segoe UI", 8), bg=BG, fg="#f0a030")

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
    ram_scale.set(min(settings["ram"], max_ram))   # не больше, чем есть памяти
    ram_scale.pack(side="left")
    ram_value_label.pack(side="left", padx=(8, 0))
    ram_hint_label.pack(anchor="w", padx=20)
    on_ram_change(ram_scale.get())

    def on_save():
        # Память и размер окна — в настройки лаунчера, полный экран и язык — в options.txt игры
        settings["ram"] = int(ram_scale.get())
        settings["window_size"] = size_var.get()
        write_settings()
        changes = {"fullscreen": "true" if fullscreen_var.get() else "false"}
        language = language_var.get()
        if language in game_options.LANGUAGES:   # язык не из нашего списка оставляем как был
            changes["lang"] = game_options.LANGUAGES[language]
        try:
            game_options.write_options(GAME_DIR, changes)
            # У StrongMine и EPIC MINI GAMES свои настройки игры — меняем и их, если эти сборки уже запускали
            for pack in [STRONGMINE_PACK, EPIC_PACK]:
                pack_dir = pack_game_dir(pack)
                if os.path.exists(os.path.join(pack_dir, "options.txt")):
                    game_options.write_options(pack_dir, changes)
        except OSError as error:
            messagebox.showerror("Настройки Minecraft", "Не удалось сохранить настройки игры:\n" + str(error),
                                 parent=dialog)
            return
        dialog.destroy()
        status_label.config(text="Настройки сохранены — применятся при нажатии «Играть»")

    tk.Button(dialog, text="Сохранить", font=("Segoe UI", 11, "bold"), width=12,
              bg=ACCENT, fg=WHITE, activebackground=LIGHT_BLUE, activeforeground=WHITE,
              relief="flat", command=on_save).pack(pady=12)


# ---------- Основное окно ----------

def set_busy(busy):
    # Пока идёт игра или проверка — все кнопки «Играть» выключены (защита от двойного нажатия)
    state = "disabled" if busy else "normal"
    play_button.config(state=state)
    epic_button.config(state=state)
    beta_button.config(state=state)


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
    ram_gb = str(min(settings["ram"], max_ram))   # 6 -> "6" (для строки -Xmx6G)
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
        elif kind == "done":
            set_busy(False)
            progress_bar["value"] = 0
        elif kind == "restart":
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
window.geometry("420x470")
window.resizable(False, False)
window.configure(bg=BG)

settings = load_settings()

# Картинки логотипа: в .exe они лежат во временной папке программы (sys._MEIPASS),
# а при запуске launcher.py — рядом с кодом
PICTURES_DIR = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
logo_image = tk.PhotoImage(file=os.path.join(PICTURES_DIR, "logo.png"))          # лиса 64×64
icon_image = tk.PhotoImage(file=os.path.join(PICTURES_DIR, "logo_small.png"))    # лиса 32×32
window.iconphoto(True, icon_image)   # значок в углу окна и на панели задач (и у всех окон лаунчера)

# Заголовок: лиса слева, слово «Aetherium» справа
title_row = tk.Frame(window, bg=BG)
title_row.pack(pady=(12, 6))
tk.Label(title_row, image=logo_image, bg=BG).pack(side="left", padx=(0, 8))
tk.Label(title_row, text="Aetherium", font=("Segoe UI", 22, "bold"), bg=BG, fg=WHITE).pack(side="left")

# Строка «Ник»
row = tk.Frame(window, bg=BG)
row.pack(pady=5)
tk.Label(row, text="Ник:", width=8, anchor="w", font=("Segoe UI", 11), bg=BG, fg=FG).pack(side="left")
nick_entry = tk.Entry(row, width=22, font=("Segoe UI", 11), bg=FIELD, relief="flat")
nick_entry.insert(0, settings.get("nickname", ""))
nick_entry.pack(side="left")

# Строка «Пароль» — show="•" прячет символы
row = tk.Frame(window, bg=BG)
row.pack(pady=5)
tk.Label(row, text="Пароль:", width=8, anchor="w", font=("Segoe UI", 11), bg=BG, fg=FG).pack(side="left")
pass_entry = tk.Entry(row, width=22, font=("Segoe UI", 11), show="•", bg=FIELD, relief="flat")
pass_entry.insert(0, settings["password"])
pass_entry.pack(side="left")

# Галочка «Запомнить пароль»
remember_var = tk.BooleanVar(value=settings["remember"])
tk.Checkbutton(window, text="Запомнить пароль", variable=remember_var,
               font=("Segoe UI", 9), bg=BG, fg=FG, selectcolor=BG,
               activebackground=BG, activeforeground=FG).pack()

max_ram = get_max_ram()   # сколько памяти в компьютере (для ползунка в «Настройках Minecraft»)

# Статус сервера: строка «● Сервер онлайн · ...» и ники игроков под ней
server_label = tk.Label(window, text="● Проверяю сервер...", font=("Segoe UI", 10), bg=BG, fg=MUTED)
server_label.pack(pady=(6, 0))
players_label = tk.Label(window, text="", font=("Segoe UI", 9), bg=BG, fg=MUTED, wraplength=380)
players_label.pack()

# Кнопка «Играть»
play_button = tk.Button(window, text="Играть TerraSouth Arkaim", font=("Segoe UI", 14, "bold"), padx=16,
                        bg=PLAY, fg=WHITE, activebackground=PLAY_PRESSED, activeforeground=WHITE, relief="flat",
                        command=on_play)
play_button.pack(pady=(8, 12))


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
epic_button = tk.Button(window, text="Играть EPIC MINI GAMES", font=("Segoe UI", 12, "bold"), padx=16,
                        bg=EPIC, fg=WHITE, activebackground=EPIC_PRESSED, activeforeground=WHITE, relief="flat",
                        command=lambda: on_play(EPIC_PACK))
epic_button.pack(pady=(0, 12))
epic_button.bind("<Enter>", lambda event: epic_button.config(bg=EPIC_HOVER)
                 if str(epic_button["state"]) == "normal" else None)
epic_button.bind("<Leave>", lambda event: epic_button.config(bg=EPIC))

# Кнопка бета-сборки StrongMine — под EPIC. Видна только в бета-режиме (шестерёнка -> «Бета-режим»).
beta_button = tk.Button(window, text="Играть StrongMine (бета)", font=("Segoe UI", 12, "bold"), padx=16,
                        bg=BETA, fg=WHITE, activebackground=BETA_PRESSED, activeforeground=WHITE, relief="flat",
                        command=lambda: on_play(STRONGMINE_PACK))
beta_button.bind("<Enter>", lambda event: beta_button.config(bg=BETA_HOVER)
                 if str(beta_button["state"]) == "normal" else None)
beta_button.bind("<Leave>", lambda event: beta_button.config(bg=BETA))


def show_beta_button():
    # Бета-режим включён — кнопка StrongMine под EPIC и окно чуть выше; выключен — прячем
    if settings["beta"]:
        beta_button.pack(after=epic_button, pady=(0, 12))
        window.geometry("420x520")
    else:
        beta_button.pack_forget()
        window.geometry("420x470")


def toggle_beta():
    # Галочка «Бета-режим» в меню-шестерёнке
    settings["beta"] = beta_var.get()
    write_settings()
    show_beta_button()


# Кнопка «Настройки» (шестерёнка) в правом верхнем углу.
# При нажатии раскрывается меню: «Моды», «Проверить моды», «Расположение папки», «Зарегистрироваться».
def open_game_folder():
    # Открываем папку лаунчера (%APPDATA%\.aetherium) в Проводнике
    os.makedirs(GAME_DIR, exist_ok=True)
    os.startfile(GAME_DIR)


settings_menu = tk.Menu(window, tearoff=0, font=("Segoe UI", 10), bg=TROUGH, fg=FG,
                        activebackground=ACCENT, activeforeground=WHITE)   # tearoff=0 — без лишней пунктирной строки
settings_menu.add_command(label="Настройки Minecraft", command=open_game_settings)
settings_menu.add_command(label="Моды", command=open_mods)
settings_menu.add_command(label="Проверить моды", command=check_mods)
settings_menu.add_command(label="Расположение папки", command=open_game_folder)
# Бета-режим: галочка в меню. Включаешь — под «Играть» появляется кнопка сборки StrongMine
beta_var = tk.BooleanVar(value=settings["beta"])
settings_menu.add_checkbutton(label="Бета-режим (StrongMine)", variable=beta_var, command=toggle_beta)
settings_menu.add_separator()   # тонкая черта — отделяет аккаунт от настроек игры
settings_menu.add_command(label="Зарегистрироваться", command=open_register)


def show_settings_menu():
    # Показываем меню прямо под кнопкой-шестерёнкой
    x = settings_button.winfo_rootx()
    y = settings_button.winfo_rooty() + settings_button.winfo_height()
    settings_menu.tk_popup(x, y)


settings_button = tk.Button(window, text="⚙", font=("Segoe UI Symbol", 14),
                            bg=BG, fg=FG, activebackground=TROUGH, activeforeground=FG,
                            relief="flat", bd=0, cursor="hand2", command=show_settings_menu)
# place — поставить в точное место: в правый верхний угол с отступом 8 точек
settings_button.place(relx=1.0, x=-8, y=8, anchor="ne")

# Полоска загрузки и текст под ней
style = ttk.Style()
style.theme_use("clam")   # тема, у которой можно менять цвета полоски
style.configure("Horizontal.TProgressbar", background=LIGHT_BLUE, troughcolor=TROUGH,
                bordercolor=BG, lightcolor=LIGHT_BLUE, darkcolor=LIGHT_BLUE)
# Выпадающие списки (окно «Настройки Minecraft») — светло-серые, как поля ввода
style.configure("TCombobox", fieldbackground=FIELD, background=FIELD, arrowcolor=BG)
style.map("TCombobox", fieldbackground=[("readonly", FIELD)], selectbackground=[("readonly", FIELD)],
          selectforeground=[("readonly", "black")])
progress_bar = ttk.Progressbar(window, length=360, mode="determinate")
progress_bar.pack()
status_label = tk.Label(window, text="Готов к запуску", font=("Segoe UI", 9), bg=BG, fg=MUTED)
status_label.pack(pady=5)

show_beta_button()   # в бета-режиме сразу видна кнопка StrongMine
# Пока проверяем обновления лаунчера — кнопки выключены
set_busy(True)
threading.Thread(target=check_launcher_update, daemon=True).start()
# Отдельно, чтобы не задерживать проверку обновлений — убираем старый .exe (с окончанием .old)
threading.Thread(target=updater.cleanup_old, daemon=True).start()
# Следим за сервером (раз в 30 секунд)
threading.Thread(target=watch_server, daemon=True).start()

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
