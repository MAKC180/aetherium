# game_options.py — настройки самой игры Minecraft (окно «Настройки Minecraft» в лаунчере).
#
# Minecraft хранит свои настройки в файле options.txt в папке игры, по одной на строчку:
#   fullscreen:true
#   lang:ru_ru
# Лаунчер читает и меняет нужные строчки, остальные оставляет как есть.
# Если игрок поменяет что-то прямо в игре, Minecraft сам запишет это в тот же файл,
# и окно лаунчера в следующий раз покажет новое значение.

import os
import ctypes

# Языки в окне настроек: название -> код, который понимает Minecraft
LANGUAGES = {"Русский": "ru_ru", "English": "en_us", "Українська": "uk_ua"}
DEFAULT_LANGUAGE = "ru_ru"   # язык для новых игроков

# Размеры окна игры (ширина, высота). «Автоматически» — подбираем под экран.
AUTO_SIZE = "Автоматически"
WINDOW_SIZES = [(1280, 720), (1600, 900), (1920, 1080), (2560, 1440)]


def options_path(game_dir):
    return os.path.join(game_dir, "options.txt")


def read_options(game_dir):
    # Читаем options.txt в словарь {"fullscreen": "true", "lang": "ru_ru", ...}
    options = {}
    try:
        with open(options_path(game_dir), "r", encoding="utf-8-sig") as f:   # utf-8-sig — понимает и файлы с «невидимой меткой» в начале
            for line in f:
                line = line.rstrip("\n")
                if ":" in line:
                    key, value = line.split(":", 1)   # делим только по первому двоеточию
                    options[key] = value
    except OSError:
        pass   # файла ещё нет (игру не запускали) — пустой словарь
    return options


def write_options(game_dir, changes):
    # Меняем в options.txt только указанные строчки, остальные строчки не трогаем
    path = options_path(game_dir)
    lines = []
    try:
        with open(path, "r", encoding="utf-8-sig") as f:
            lines = f.read().splitlines()
    except OSError:
        pass
    left = dict(changes)   # что ещё осталось записать
    for number, line in enumerate(lines):
        key = line.split(":", 1)[0]
        if key in left:
            lines[number] = key + ":" + left.pop(key)   # заменяем строчку на новую
    for key, value in left.items():
        lines.append(key + ":" + value)                 # таких строчек не было — добавляем в конец
    os.makedirs(game_dir, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")


def set_default_language(game_dir):
    # Новым игрокам сразу ставим русский. Если язык уже выбран (в игре или в лаунчере) — не трогаем.
    if "lang" not in read_options(game_dir):
        write_options(game_dir, {"lang": DEFAULT_LANGUAGE})


def screen_size():
    # Настоящее разрешение экрана в точках (например 1920×1080).
    # Спрашиваем у видеокарты, а не у окна: так верно и при масштабе Windows 125%/150%.
    user32 = ctypes.windll.user32
    gdi32 = ctypes.windll.gdi32
    screen = user32.GetDC(0)
    width = gdi32.GetDeviceCaps(screen, 118)    # 118 — ширина экрана в точках
    height = gdi32.GetDeviceCaps(screen, 117)   # 117 — высота экрана в точках
    user32.ReleaseDC(0, screen)
    return width, height


def size_choices():
    # Варианты для списка «Размер окна»: «Автоматически» и размеры, которые влезают в экран
    screen_width, screen_height = screen_size()
    choices = [AUTO_SIZE]
    for width, height in WINDOW_SIZES:
        if width <= screen_width and height <= screen_height:
            choices.append("{}×{}".format(width, height))
    return choices


def window_size(choice):
    # Превращаем выбор из списка в (ширина, высота).
    # «Автоматически» — 80% экрана: окно большое, но остаётся место для панели задач.
    if choice and choice != AUTO_SIZE and "×" in choice:
        width, height = choice.split("×")
        return int(width), int(height)
    screen_width, screen_height = screen_size()
    return int(screen_width * 0.8), int(screen_height * 0.8)
