# mod_icons.py — картинки модов для окна «Моды».
# Картинку берём с Modrinth или из самого файла мода (.jar), уменьшаем до 32x32
# и показываем в таблице. Всё долгое делаем в фоне, чтобы окно не зависало.

import io
import os
import re
import json
import queue
import hashlib
import zipfile
import threading
import requests
import tkinter as tk
from PIL import Image   # Pillow: tkinter сам не умеет открывать webp и jpg

SIZE = 32                      # сторона картинки в таблице
MAX_BYTES = 5 * 1024 * 1024    # картинки больше 5 МБ не берём
MAX_SIDE = 4096                # и слишком огромные по размеру тоже
CACHE_DIR = os.path.join(os.environ["APPDATA"], ".aetherium", "launcher", "mod_icons")
HEADERS = {"User-Agent": "Aetherium-launcher/1.0"}


def make_icon(data):
    # Любая картинка (png, webp, jpg, gif) -> png 32x32 на прозрачном фоне
    with Image.open(io.BytesIO(data)) as image:
        if max(image.size) > MAX_SIDE:
            raise ValueError("Слишком большая картинка")
        small = image.convert("RGBA")
    small.thumbnail((SIZE, SIZE))
    icon = Image.new("RGBA", (SIZE, SIZE), (0, 0, 0, 0))
    icon.paste(small, ((SIZE - small.width) // 2, (SIZE - small.height) // 2))
    result = io.BytesIO()
    icon.save(result, "PNG")
    return result.getvalue()


def icon_from_url(url):
    # Картинка с сайта. Скачанную храним на диске, чтобы не качать каждый раз
    path = os.path.join(CACHE_DIR, hashlib.sha1(url.encode()).hexdigest() + ".png")
    if os.path.exists(path):
        with open(path, "rb") as f:
            return f.read()
    with requests.get(url, headers=HEADERS, timeout=15, stream=True) as response:
        response.raise_for_status()
        data = response.raw.read(MAX_BYTES + 1, decode_content=True)
    if len(data) > MAX_BYTES:
        raise ValueError("Слишком большой файл картинки")
    icon = make_icon(data)
    os.makedirs(CACHE_DIR, exist_ok=True)
    temp = path + "." + str(threading.get_ident())   # сначала во временный файл, потом переименовываем
    with open(temp, "wb") as f:
        f.write(icon)
    os.replace(temp, path)
    return icon


def find_icon_name(jar):
    # Имя картинки записано внутри мода: у NeoForge/Forge — logoFile, у Fabric — icon
    names = jar.namelist()
    for inner in ("META-INF/neoforge.mods.toml", "META-INF/mods.toml"):
        if inner in names:
            text = jar.read(inner).decode("utf-8", "replace")
            found = re.search(r'^\s*logoFile\s*=\s*["\']([^"\']+)["\']', text, re.MULTILINE)
            if found:
                return found.group(1).lstrip("/")
    if "fabric.mod.json" in names:
        info = json.loads(jar.read("fabric.mod.json").decode("utf-8", "replace"), strict=False)
        icon = info.get("icon")
        if isinstance(icon, dict) and icon:      # несколько размеров: {"16": "...", "128": "..."}
            icon = list(icon.values())[-1]
        if isinstance(icon, str):
            return icon.lstrip("/").removeprefix("./")
    return None


def icon_from_jar(jar_path):
    # Картинка из файла мода. Нет картинки — None
    with zipfile.ZipFile(jar_path) as jar:
        name = find_icon_name(jar)
        if name is None or name not in jar.namelist() or jar.getinfo(name).file_size > MAX_BYTES:
            return None
        data = jar.read(name)
    return make_icon(data)


class IconLoader:
    # Загружает картинки в фоне. Готовую картинку отдаёт в главном потоке: on_ready(ключ)
    WORKERS = 6

    def __init__(self, window, empty_color, on_ready):
        self.window = window
        self.on_ready = on_ready
        self.images = {}            # ключ -> картинка (ссылку надо хранить, иначе tkinter её сотрёт)
        self.asked = set()          # что уже просили загрузить
        self.jobs = queue.Queue()
        self.ready = queue.Queue()
        self.closed = False
        # Заглушка: простой квадрат, пока картинки нет
        self.empty = tk.PhotoImage(master=window, width=SIZE, height=SIZE)
        self.empty.put(empty_color, to=(4, 4, SIZE - 4, SIZE - 4))
        for _ in range(self.WORKERS):
            threading.Thread(target=self.worker, daemon=True).start()
        window.bind("<Destroy>", self.close, add="+")
        self.poll()

    def get(self, key, load):
        # Картинка по ключу. Если её ещё нет — отдаём заглушку и просим фон выполнить load()
        if key not in self.asked:
            self.asked.add(key)
            self.jobs.put((key, load))
        return self.images.get(key, self.empty)

    def worker(self):
        while True:
            job = self.jobs.get()
            if job is None or self.closed:
                return
            key, load = job
            try:
                icon = load()
            except Exception:
                icon = None   # не вышло — останется заглушка
            if icon:
                self.ready.put((key, icon))

    def poll(self):
        if self.closed:
            return
        while not self.ready.empty():
            key, icon = self.ready.get()
            try:
                self.images[key] = tk.PhotoImage(master=self.window, data=icon)
            except tk.TclError:
                continue
            self.on_ready(key)
        self.window.after(100, self.poll)

    def close(self, event):
        # Окно закрыли — останавливаем фоновую работу (<Destroy> приходит и от вложенных виджетов)
        if event.widget is self.window and not self.closed:
            self.closed = True
            for _ in range(self.WORKERS):
                self.jobs.put(None)
