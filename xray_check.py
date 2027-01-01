# xray_check.py — прячем X-ray текстурпаки.
# X-ray текстурпак делает обычные блоки (камень, землю, гравий...) прозрачными — сквозь них видно руды.
# Перед запуском игры лаунчер заглядывает в каждый текстурпак сборки (zip-архив или папку):
#   1) прозрачные ли там текстуры этих блоков;
#   2) не подменены ли их модели на пустые или стеклянные;
#   3) нет ли запрещённого слова в названии пака (список banned_mods.json, "words").
# Найденный пак молча переносим в скрытую папку — в игре его просто нет в списке.

import os
import json
import zlib
import ctypes
import shutil
import struct
import zipfile

# Блоки, сквозь которые X-ray пак «показывает» руды
BLOCKS = ["stone", "deepslate", "dirt", "gravel", "andesite", "diorite", "granite", "tuff",
          "netherrack", "calcite", "cobblestone", "cobbled_deepslate", "sand", "sandstone",
          "grass_block", "basalt", "blackstone", "end_stone", "soul_sand", "soul_soil", "smooth_basalt"]
# Если модель блока ссылается на такие текстуры или модели — блок стал прозрачным.
# SEE_THROUGH_NAMES — имя целиком ("block/air"), SEE_THROUGH_PARTS — часть имени ("block/blue_glass")
SEE_THROUGH_NAMES = ["air", "light", "cave_air", "void_air"]
SEE_THROUGH_PARTS = ["glass", "barrier", "structure_void", "transparent", "invisible", "empty"]
HIDDEN_DIR = ".rp_cache"   # сюда прячем найденные паки (внутри папки игры сборки)


# ---------- Чтение картинки PNG ----------
# Нам нужна только прозрачность пикселей. Отдельную библиотеку для картинок не берём
# (она утяжелила бы лаунчер), а разбираем PNG сами — формат описан в стандарте PNG.

def paeth(a, b, c):
    # Один из способов «сжатия» строк в PNG — так его описывает стандарт
    p = a + b - c
    pa, pb, pc = abs(p - a), abs(p - b), abs(p - c)
    if pa <= pb and pa <= pc:
        return a
    return b if pb <= pc else c


def transparent_share(png):
    # Какая доля пикселей картинки (от 0 до 1) почти или полностью прозрачная.
    # Если картинку разобрать не удалось — возвращаем 0 (считаем, что всё в порядке).
    try:
        if png[:8] != b"\x89PNG\r\n\x1a\n":
            return 0
        pos, data, trns = 8, b"", None
        while pos < len(png):
            length, kind = struct.unpack(">I4s", png[pos:pos + 8])
            chunk = png[pos + 8:pos + 8 + length]
            if kind == b"IHDR":
                width, height, depth, color, _, _, interlace = struct.unpack(">IIBBBBB", chunk)
            elif kind == b"IDAT":
                data += chunk
            elif kind == b"tRNS":
                trns = chunk
            pos += 12 + length
        if interlace or depth not in (1, 2, 4, 8, 16):
            return 0
        channels = {0: 1, 2: 3, 3: 1, 4: 2, 6: 4}[color]
        if color in (0, 2) and trns is None:
            return 0   # в такой картинке вообще нет прозрачности
        raw = zlib.decompress(data)
        stride = (width * channels * depth + 7) // 8   # байт в одной строке
        bpp = max(1, channels * depth // 8)            # байт на пиксель (для «сжатия» строк)
        previous = bytearray(stride)
        transparent = 0
        pos = 0
        for y in range(height):
            kind = raw[pos]
            line = bytearray(raw[pos + 1:pos + 1 + stride])
            pos += 1 + stride
            # Восстанавливаем строку («фильтры» PNG 1–4)
            for i in range(stride):
                left = line[i - bpp] if i >= bpp else 0
                up = previous[i]
                up_left = previous[i - bpp] if i >= bpp else 0
                if kind == 1:
                    line[i] = (line[i] + left) & 255
                elif kind == 2:
                    line[i] = (line[i] + up) & 255
                elif kind == 3:
                    line[i] = (line[i] + (left + up) // 2) & 255
                elif kind == 4:
                    line[i] = (line[i] + paeth(left, up, up_left)) & 255
            previous = line
            # Считаем прозрачные пиксели в строке
            for x in range(width):
                if color == 6:      # цвет + прозрачность
                    alpha = line[x * 4 * (depth // 8) + 3 * (depth // 8)]
                elif color == 4:    # серый + прозрачность
                    alpha = line[x * 2 * (depth // 8) + (depth // 8)]
                elif color == 3:    # палитра: номер цвета, прозрачность цвета — в tRNS
                    bit = x * depth
                    index = (line[bit // 8] >> (8 - depth - bit % 8)) & ((1 << depth) - 1)
                    alpha = trns[index] if trns and index < len(trns) else 255
                else:               # без прозрачности, кроме одного «прозрачного» цвета из tRNS
                    size = channels * (depth // 8) if depth >= 8 else 1
                    pixel = bytes(line[x * size:(x + 1) * size])
                    key = trns if depth == 16 else bytes(trns[1::2])
                    alpha = 0 if pixel == key else 255
                if alpha < 200:
                    transparent += 1
        return transparent / (width * height)
    except Exception:
        return 0


# ---------- Проверка текстурпака ----------

def read_pack_file(pack_path, inner):
    # Файл inner (например "assets/minecraft/textures/block/stone.png") из пака: zip или папки.
    # Нет такого файла — None.
    try:
        if os.path.isdir(pack_path):
            with open(os.path.join(pack_path, *inner.split("/")), "rb") as f:
                return f.read()
        with zipfile.ZipFile(pack_path) as pack:
            return pack.read(inner)
    except (OSError, KeyError, zipfile.BadZipFile):
        return None


def strip_name(ref):
    # "minecraft:block/stone" -> "block/stone"
    return ref.split(":", 1)[-1]


def is_xray_pack(pack_path):
    for block in BLOCKS:
        # 1) Прозрачная текстура блока
        png = read_pack_file(pack_path, "assets/minecraft/textures/block/" + block + ".png")
        if png and transparent_share(png) > 0.2:
            return True
        # 2) Модель блока: пустая или указывает на стекло/воздух
        model_text = read_pack_file(pack_path, "assets/minecraft/models/block/" + block + ".json")
        if model_text:
            try:
                model = json.loads(model_text)
            except ValueError:
                model = {}
            if model.get("elements") == []:
                return True
            refs = [model.get("parent", "")] + list(model.get("textures", {}).values())
            for ref in refs:
                if not isinstance(ref, str):
                    continue
                name = strip_name(ref).lower()
                last = name.split("/")[-1]   # "block/blue_glass" -> "blue_glass"
                if last in SEE_THROUGH_NAMES or any(part in last for part in SEE_THROUGH_PARTS):
                    return True
                # Текстура из этого же пака — проверяем её прозрачность.
                # Кроме «overlay»: у травы боковая накладка прозрачная и в обычной игре.
                if name.startswith("block/") and "overlay" not in last:
                    other = read_pack_file(pack_path, "assets/minecraft/textures/" + name + ".png")
                    if other and transparent_share(other) > 0.2:
                        return True
        # 3) Состояния блока (blockstates) указывают на чужую модель
        state_text = read_pack_file(pack_path, "assets/minecraft/blockstates/" + block + ".json")
        if state_text:
            for model_name in find_models(state_text):
                if block not in strip_name(model_name).lower():
                    return True
    return False


def find_models(state_text):
    # Все "model": "..." из файла состояний блока
    found = []
    try:
        data = json.loads(state_text)
    except ValueError:
        return found

    def walk(value):
        if isinstance(value, dict):
            for key, inner in value.items():
                if key == "model" and isinstance(inner, str):
                    found.append(inner)
                else:
                    walk(inner)
        elif isinstance(value, list):
            for inner in value:
                walk(inner)

    walk(data)
    return found


RESULTS_FILE = ".aetherium_xray.json"   # в папке сборки: какие паки уже проверены и чистые
CHECK_VERSION = 1   # поменять, если поменяется сама проверка — тогда всё проверится заново


def pack_signature(path):
    # «Подпись» пака: если она та же, что в прошлый раз, — пак не менялся и проверять его снова
    # не нужно (проверка HD-пака 512×512 — около 4 секунд, 1024×1024 — около 15).
    # Для zip — размер и дата файла; для папки — размеры и даты тех файлов, которые мы проверяем.
    if not os.path.isdir(path):
        info = os.stat(path)
        return [CHECK_VERSION, info.st_size, info.st_mtime_ns]
    parts = [CHECK_VERSION]
    for block in BLOCKS:
        for inner in ("textures/block/" + block + ".png", "models/block/" + block + ".json",
                      "blockstates/" + block + ".json"):
            try:
                info = os.stat(os.path.join(path, "assets", "minecraft", *inner.split("/")))
                parts.append([inner, info.st_size, info.st_mtime_ns])
            except OSError:
                pass
    return parts


def hide_xray_packs(game_dir, banned):
    # Проверяем все текстурпаки сборки; X-ray паки молча переносим в скрытую папку.
    # Чистые паки запоминаем и в следующий раз не проверяем, пока пак не изменится.
    # Возвращаем, сколько паков спрятали.
    packs_dir = os.path.join(game_dir, "resourcepacks")
    if not os.path.isdir(packs_dir):
        return 0
    hidden_dir = os.path.join(game_dir, HIDDEN_DIR)
    words = [word.lower() for word in banned.get("words", [])]
    results_path = os.path.join(game_dir, RESULTS_FILE)
    try:
        with open(results_path, encoding="utf-8") as f:
            clean = json.load(f)   # имя пака -> подпись, когда он оказался чистым
    except (OSError, ValueError):
        clean = {}
    checked = {}
    hidden = 0
    for name in os.listdir(packs_dir):
        path = os.path.join(packs_dir, name)
        if not (os.path.isdir(path) or name.lower().endswith(".zip")):
            continue   # это не текстурпак
        if any(word in name.lower() for word in words):
            is_bad = True
        else:
            signature = pack_signature(path)
            if clean.get(name) == signature:
                is_bad = False   # этот пак уже проверяли, и он с тех пор не менялся
            else:
                is_bad = is_xray_pack(path)
            if not is_bad:
                checked[name] = signature
        if not is_bad:
            continue
        os.makedirs(hidden_dir, exist_ok=True)
        # Делаем папку скрытой (атрибут Windows «скрытый» = 2), чтобы её не было видно в Проводнике
        ctypes.windll.kernel32.SetFileAttributesW(hidden_dir, 2)
        target = os.path.join(hidden_dir, name)
        if os.path.isdir(target):
            shutil.rmtree(target)
        elif os.path.exists(target):
            os.remove(target)
        shutil.move(path, target)
        hidden += 1
    try:
        with open(results_path, "w", encoding="utf-8") as f:
            json.dump(checked, f)   # только паки, которые есть сейчас, — старые записи уходят сами
    except OSError:
        pass
    return hidden
