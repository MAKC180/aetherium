# own_mods.py — «Мои моды»: моды, которые игрок поставил сам.
# Игрок кладёт их в папку my_mods своей сборки (например .aetherium\packs\main\terrasouth\my_mods).
# При нажатии «Играть» лаунчер
# копирует их в папку mods сборки, но пропускает:
#   - запрещённые моды (список banned_mods.json в репозитории aetherium-pack — его ведёт хозяин).
#     Про них игроку ничего не сообщаем: мод просто молча не появляется в игре;
#   - моды, которые уже есть в сборке (две копии одного мода — и игра вылетает).

import os
import re
import json
import shutil
import filecmp
import zipfile
import requests

BANNED_URL = "https://raw.githubusercontent.com/MAKC180/aetherium-pack/main/banned_mods.json"
# Если список с GitHub не скачался — берём этот
DEFAULT_BANNED = {"ids": ["xray", "freecam", "baritone"],
                  "words": ["xray", "x-ray", "freecam", "baritone", "wurst"]}


def list_own_mods(my_mods_dir):
    # Имена всех модов (.jar) в папке «Мои моды», по алфавиту
    if not os.path.isdir(my_mods_dir):
        return []
    return sorted(name for name in os.listdir(my_mods_dir) if name.endswith(".jar"))


def read_mod_ids(jar_path):
    # ID мода записан внутри .jar в файле META-INF/neoforge.mods.toml, в разделе [[mods]]:
    #   [[mods]]
    #   modId="jei"
    # (в разделах [[dependencies...]] тоже есть modId — это НЕ наш мод, их пропускаем)
    ids = set()
    try:
        with zipfile.ZipFile(jar_path) as jar:
            for inner in ("META-INF/neoforge.mods.toml", "META-INF/mods.toml"):
                if inner in jar.namelist():
                    section = ""
                    for line in jar.read(inner).decode("utf-8", "replace").splitlines():
                        line = line.strip()
                        if line.startswith("["):
                            section = line          # начался новый раздел
                        elif section == "[[mods]]":
                            found = re.match(r'modId\s*=\s*"([^"]+)"', line)
                            if found:
                                ids.add(found.group(1).lower())
                    break
    except (OSError, zipfile.BadZipFile):
        pass   # файл испорчен или это не мод — ID не знаем
    return ids


# Последний скачанный список запоминаем в файле — чтобы окна лаунчера не ждали интернет
BANNED_CACHE = os.path.join(os.environ.get("APPDATA", ""), ".aetherium", "launcher", "banned_mods.json")


def get_banned():
    # Список запрещённых модов с GitHub: "ids" — ID модов, "words" — слова в имени файла.
    # Ходит в интернет (до 15 секунд) — вызывать только в фоне.
    try:
        response = requests.get(BANNED_URL, timeout=15)
        response.raise_for_status()
        banned = response.json()
    except (requests.RequestException, ValueError):
        return get_saved_banned()
    try:
        os.makedirs(os.path.dirname(BANNED_CACHE), exist_ok=True)
        with open(BANNED_CACHE, "w", encoding="utf-8") as f:
            json.dump(banned, f)
    except OSError:
        pass
    return banned


def get_saved_banned():
    # Список, скачанный в прошлый раз (без интернета — мгновенно). Нет его — список по умолчанию
    try:
        with open(BANNED_CACHE, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return DEFAULT_BANNED


def is_banned(file_name, mod_ids, banned):
    # Запрещён, если в имени файла есть запрещённое слово или ID мода в списке
    name = file_name.lower()
    if any(word.lower() in name for word in banned.get("words", [])):
        return True
    banned_ids = set(mod_id.lower() for mod_id in banned.get("ids", []))
    return bool(mod_ids & banned_ids)


def install_own_mods(game_dir, my_mods_dir, enabled, pack_paths, banned):
    # enabled    — имена «Моих модов», которые включены для этой сборки;
    # pack_paths — моды самой сборки ("mods/jei-....jar"), которые сейчас стоят.
    # Возвращаем список пропущенных модов с причиной — лаунчер покажет его игроку.
    mods_dir = os.path.join(game_dir, "mods")
    os.makedirs(mods_dir, exist_ok=True)

    # ID всех модов сборки — чтобы найти повторы
    pack_ids = set()
    for path in pack_paths:
        pack_ids |= read_mod_ids(os.path.join(game_dir, path))

    skipped = []
    for name in enabled:
        source = os.path.join(my_mods_dir, name)
        target = os.path.join(mods_dir, name)
        if not os.path.exists(source):
            continue   # игрок удалил мод из папки — ничего не делаем
        ids = read_mod_ids(source)
        if is_banned(name, ids, banned):
            # Запрещённый мод молча не ставим и не говорим игроку почему
            if "mods/" + name not in pack_paths and os.path.exists(target):
                os.remove(target)
            continue
        if "mods/" + name in pack_paths or ids & pack_ids:
            reason = "уже есть в сборке"
        else:
            # Копируем, только если в mods его ещё нет или он другой
            if not (os.path.exists(target) and filecmp.cmp(source, target)):
                shutil.copy2(source, target)
            continue
        skipped.append(name + " — " + reason)
        # Пропущенный мод убираем из папки игры (но мод самой сборки с тем же именем не трогаем)
        if "mods/" + name not in pack_paths and os.path.exists(target):
            os.remove(target)
    return skipped
