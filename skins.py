# skins.py — скины игроков в лаунчере (вместе с модом Aetherium Skins).
# Где лежат скины: открытый репозиторий MAKC180/aetherium-skins
#   skins.json — {"ник маленькими буквами": {"file": "<sha256>", "slim": true/false, "history": [...]}}
#   skins/<sha256>.png — сами картинки 64×64 (имя файла — «отпечаток» картинки).
# Мод читает только "file" и "slim"; "history" — для окна «Мой скин» в лаунчере (прошлые скины).
# Ещё лаунчер кладёт свой скин в папку каждой сборки (aetherium_skins/my_skin.png) —
# так ты видишь себя в новом скине сразу, даже если отправить его на GitHub не вышло.

import io
import os
import json
import time
import base64
import hashlib
import requests
from PIL import Image

import accounts

REPO = "MAKC180/aetherium-skins"
RAW = "https://raw.githubusercontent.com/" + REPO + "/"
API = "https://api.github.com/repos/" + REPO + "/contents/"
MAX_SKIN = 64 * 1024     # больше 64 КБ скин быть не может (так же проверяет мод)
HISTORY_SIZE = 10        # сколько прошлых скинов помнить


# ---------- Скачивание ----------

def latest_commit():
    # Номер свежего снимка репозитория: файлы по нему не застревают в кэше GitHub
    try:
        response = accounts.api_get("https://api.github.com/repos/" + REPO + "/commits/main",
                                    {"Accept": "application/vnd.github.sha"}, 15)
        if response.status_code == 200:
            return response.text.strip()
    except requests.RequestException:
        pass
    return "main"


def load_index():
    # Весь список скинов {ник: запись}. Нет репозитория или связи — пустой список
    response = requests.get(RAW + latest_commit() + "/skins.json", timeout=20)
    if response.status_code == 404:
        return {}
    response.raise_for_status()
    return response.json()


def skin_entry(nick):
    return load_index().get(nick.lower())


def load_picture(file, cache_dir):
    # Картинка скина: из папки cache_dir, если уже скачивали, иначе с GitHub (с проверкой отпечатка)
    path = os.path.join(cache_dir, file + ".png")
    if os.path.exists(path):
        with open(path, "rb") as f:
            data = f.read()
        if hashlib.sha256(data).hexdigest() == file:
            return data
    response = requests.get(RAW + "main/skins/" + file + ".png", timeout=20)
    response.raise_for_status()
    data = response.content
    if hashlib.sha256(data).hexdigest() != file:
        raise RuntimeError("скачалась не та картинка")
    os.makedirs(cache_dir, exist_ok=True)
    with open(path, "wb") as f:
        f.write(data)
    return data


# ---------- Проверка и картинки ----------

def check_skin(data):
    # Подходит ли файл как скин: PNG 64×64 и не больше 64 КБ. Возвращаем текст ошибки или None
    if len(data) > MAX_SKIN:
        return "Файл слишком большой (больше 64 КБ). Скин — это маленькая картинка 64×64."
    try:
        image = Image.open(io.BytesIO(data))
        image.load()
    except Exception:
        return "Это не картинка PNG."
    if image.format != "PNG":
        return "Скин должен быть в формате PNG."
    if image.size != (64, 64):
        return "Скин должен быть 64×64 точки (сейчас {}×{}).".format(*image.size)
    return None


def guess_slim(data):
    # Тонкие руки (как у Алекс): у таких скинов пустой столбик справа от руки
    image = Image.open(io.BytesIO(data)).convert("RGBA")
    return all(image.getpixel((54, y))[3] == 0 for y in range(20, 32))


def head_image(data, size):
    # Голова скина (лицо + шапка поверх), увеличенная до size×size без размытия
    image = Image.open(io.BytesIO(data)).convert("RGBA")
    head = image.crop((8, 8, 16, 16))
    head.alpha_composite(image.crop((40, 8, 48, 16)))
    return head.resize((size, size), Image.NEAREST)


def body_image(data, slim, back=False, scale=8):
    # Весь человечек спереди или сзади (плоский), как в игре: 16×32 точки, увеличенные в scale раз
    skin = Image.open(io.BytesIO(data)).convert("RGBA")
    arm = 3 if slim else 4
    figure = Image.new("RGBA", (16, 32), (0, 0, 0, 0))

    def put(box, overlay_box, x, y):
        part = skin.crop(box)
        if overlay_box:
            part.alpha_composite(skin.crop(overlay_box))
        figure.alpha_composite(part, (x, y))

    if not back:
        put((8, 8, 16, 16), (40, 8, 48, 16), 4, 0)                                   # голова
        put((20, 20, 28, 32), (20, 36, 28, 48), 4, 8)                                # тело
        put((44, 20, 44 + arm, 32), (44, 36, 44 + arm, 48), 4 - arm, 8)              # правая рука
        put((36, 52, 36 + arm, 64), (52, 52, 52 + arm, 64), 12, 8)                   # левая рука
        put((4, 20, 8, 32), (4, 36, 8, 48), 4, 20)                                   # правая нога
        put((20, 52, 24, 64), (4, 52, 8, 64), 8, 20)                                 # левая нога
    else:
        put((24, 8, 32, 16), (56, 8, 64, 16), 4, 0)
        put((32, 20, 40, 32), (32, 36, 40, 48), 4, 8)
        put((44 + arm + 4, 20, 44 + 2 * arm + 4, 32), (44 + arm + 4, 36, 44 + 2 * arm + 4, 48), 12, 8)
        put((36 + arm + 4, 52, 36 + 2 * arm + 4, 64), (52 + arm + 4, 52, 52 + 2 * arm + 4, 64), 4 - arm, 8)
        put((12, 20, 16, 32), (12, 36, 16, 48), 8, 20)
        put((28, 52, 32, 64), (12, 52, 16, 64), 4, 20)
    return figure.resize((16 * scale, 32 * scale), Image.NEAREST)


# ---------- Сам мод скинов ----------
# Мод лаунчер кладёт в каждую сборку сам. Где его брать, написано в mod.json репозитория скинов:
#   {"file": "aetherium_skins-1.0.0.jar", "url": "...", "sha1": "..."}
# Новая версия мода — поменять mod.json, лаунчеры у всех обновят мод при следующем «Играть».

MOD_PREFIX = "aetherium_skins-"   # так начинается имя файла мода (старые версии по нему убираем)


def mod_file(cache_dir):
    # Путь к файлу мода на этом компьютере (скачиваем, если его ещё нет или вышла новая версия).
    # Нет интернета — берём скачанный раньше. Совсем нет — None
    info_path = os.path.join(cache_dir, "mod.json")
    os.makedirs(cache_dir, exist_ok=True)
    try:
        response = requests.get(RAW + latest_commit() + "/mod.json", timeout=20)
        response.raise_for_status()
        info = response.json()
        with open(info_path, "w", encoding="utf-8") as f:
            json.dump(info, f)
    except Exception:
        try:
            with open(info_path, encoding="utf-8") as f:
                info = json.load(f)
        except (OSError, ValueError):
            return None
    name = os.path.basename(info["file"])
    path = os.path.join(cache_dir, name)
    if os.path.exists(path):
        with open(path, "rb") as f:
            if hashlib.sha1(f.read()).hexdigest() == info["sha1"]:
                return path
    try:
        response = requests.get(info["url"], timeout=60)
        response.raise_for_status()
    except requests.RequestException:
        return None
    if hashlib.sha1(response.content).hexdigest() != info["sha1"]:
        return None   # скачалось что-то не то — лучше без мода, чем с битым
    os.makedirs(cache_dir, exist_ok=True)
    with open(path, "wb") as f:
        f.write(response.content)
    return path


def put_mod(mods_dir, jar_path):
    # Кладём мод в папку mods (и убираем его старые версии). Возвращаем имя файла
    name = os.path.basename(jar_path)
    os.makedirs(mods_dir, exist_ok=True)
    for old in os.listdir(mods_dir):
        if old.startswith(MOD_PREFIX) and old != name and old.endswith(".jar"):
            os.remove(os.path.join(mods_dir, old))
    target = os.path.join(mods_dir, name)
    if not os.path.exists(target) or os.path.getsize(target) != os.path.getsize(jar_path):
        with open(jar_path, "rb") as source, open(target, "wb") as out:
            out.write(source.read())
    return name


# ---------- Свой скин в папках сборок (виден себе сразу) ----------

def save_local(data, slim, game_dirs):
    # Кладём скин в aetherium_skins каждой сборки. Мод берёт my_skin.png (обычные руки)
    # или my_skin_slim.png (тонкие) — второй файл убираем, чтобы не спорили
    for game_dir in game_dirs:
        folder = os.path.join(game_dir, "aetherium_skins")
        os.makedirs(folder, exist_ok=True)
        keep, drop = ("my_skin_slim.png", "my_skin.png") if slim else ("my_skin.png", "my_skin_slim.png")
        with open(os.path.join(folder, keep), "wb") as f:
            f.write(data)
        if os.path.exists(os.path.join(folder, drop)):
            os.remove(os.path.join(folder, drop))


def remove_local(game_dirs):
    for game_dir in game_dirs:
        for name in ("my_skin.png", "my_skin_slim.png"):
            path = os.path.join(game_dir, "aetherium_skins", name)
            if os.path.exists(path):
                os.remove(path)


# ---------- Отправка на GitHub (видно всем) ----------

def github_file(path):
    # (sha файла, текст) или (None, None), если файла ещё нет
    response = requests.get(API + path, headers=accounts.github_headers(), timeout=30)
    if response.status_code == 404:
        return None, None
    response.raise_for_status()
    data = response.json()
    return data["sha"], base64.b64decode(data["content"]).decode("utf-8")


def put_github_file(path, raw_bytes, message, sha=None):
    body = {"message": message, "content": base64.b64encode(raw_bytes).decode("ascii")}
    if sha:
        body["sha"] = sha
    return requests.put(API + path, headers=accounts.github_headers(), json=body, timeout=60)


def check_answer(answer):
    if answer.status_code in (401, 403, 404):
        raise PermissionError("Отправка скинов на сервер скинов пока не настроена.")
    if answer.status_code not in (200, 201, 409, 422):
        raise RuntimeError("GitHub не принял скин (код {})".format(answer.status_code))
    return answer.status_code in (200, 201)


def change_json(path, change, message):
    # Скачать JSON-файл -> изменить (change) -> сохранить. Если кто-то успел раньше — ещё раз
    for attempt in range(3):
        sha, text = github_file(path)
        value = json.loads(text) if text else {}
        change(value)
        data = json.dumps(value, ensure_ascii=False, indent=1, sort_keys=True).encode("utf-8")
        if check_answer(put_github_file(path, data, message, sha)):
            return
    raise RuntimeError("Не получилось сохранить скин, попробуй ещё раз")


def load_history(nick):
    # Прошлые скины игрока: [{"file", "slim", "time"}], новые сверху
    response = requests.get(RAW + latest_commit() + "/history.json", timeout=20)
    if response.status_code == 404:
        return []
    response.raise_for_status()
    return response.json().get(nick.lower(), [])


def publish(nick, data, slim):
    # Ставим скин игроку nick для всех. data=None — убрать скин (будет обычный).
    #   skins/<отпечаток>.png — картинка; skins.json — текущий скин (его читает мод);
    #   history.json — прошлые скины (для окна «Мой скин»). В skins.json только то, что понимает мод
    file = hashlib.sha256(data).hexdigest() if data else None
    if data:
        sha, _ = github_file("skins/" + file + ".png")
        if sha is None:   # такой картинки ещё нет — загружаем
            check_answer(put_github_file("skins/" + file + ".png", data, "Скин " + nick))
    old = {}

    def set_current(index):
        old.update(index.get(nick.lower()) or {})
        if data:
            index[nick.lower()] = {"file": file, "slim": bool(slim), "time": int(time.time())}
        else:
            index.pop(nick.lower(), None)

    change_json("skins.json", set_current, ("Скин " if data else "Убран скин ") + nick)

    def add_history(history):
        items = [h for h in history.get(nick.lower(), []) if h.get("file") not in (file, old.get("file"))]
        if old.get("file") and old.get("file") != file:
            items.insert(0, {"file": old["file"], "slim": old.get("slim", False),
                             "time": old.get("time", int(time.time()))})
        history[nick.lower()] = items[:HISTORY_SIZE]

    if old.get("file") and old.get("file") != file:
        change_json("history.json", add_history, "История скинов " + nick)
