# mod_manager.py — менеджер модов своей сборки: вкладка «Установленные» и вкладка «Найти моды».
# Моды ищем и качаем с Modrinth (большой сайт модов; ключ не нужен).
# Обязательные зависимости мода (без которых он не работает) лаунчер ставит сам.
# Запрещённые моды (X-ray и т.п., список own_mods.get_banned) в поиске молча не показываем.

import os
import json
import hashlib
import threading
import requests
import tkinter as tk
from tkinter import ttk, messagebox

import own_mods
import mod_icons
from admin_panel import (run_in_background, setup_styles, make_button, make_table, size_text, StatusBar,
                         BG, PANEL, FG, MUTED, WHITE, FIELD, TROUGH, TROUGH_HOVER, DANGER, DANGER_HOVER,
                         ACCENT, LIGHT_BLUE)

MIN_RAM = 2   # меньше 2 ГБ Minecraft точно не запустится

API = "https://api.modrinth.com/v2"
HEADERS = {"User-Agent": "Aetherium-launcher/1.0"}   # Modrinth просит, чтобы программа себя называла
LOADER_IDS = {"NeoForge": "neoforge", "Fabric": "fabric", "Forge": "forge"}
MANIFEST = "aetherium_mods.json"   # в папке сборки: какой файл — какой мод с Modrinth


# ---------- Modrinth ----------

def api_get(path, params=None):
    response = requests.get(API + path, params=params, headers=HEADERS, timeout=30)
    response.raise_for_status()
    return response.json()


def search(query, minecraft, loader, banned):
    # Ищем моды под нашу версию Minecraft и загрузчик. Пустой запрос — самые популярные
    facets = [["project_type:mod"], ["versions:" + minecraft], ["categories:" + loader]]
    params = {"query": query, "facets": json.dumps(facets), "limit": 40,
              "index": "relevance" if query else "downloads"}
    hits = api_get("/search", params)["hits"]
    return [hit for hit in hits
            if not own_mods.is_banned(hit["slug"] + " " + hit["title"], {hit["slug"].lower()}, banned)]


def pick_version(project_id, minecraft, loader):
    # Самая свежая версия мода под наш Minecraft и загрузчик (стабильная, если есть)
    versions = api_get("/project/" + project_id + "/version",
                       {"loaders": json.dumps([loader]), "game_versions": json.dumps([minecraft])})
    if not versions:
        return None
    stable = [v for v in versions if v["version_type"] == "release"]
    return (stable or versions)[0]


# ---------- Папка сборки ----------

class PackMods:
    # Моды одной своей сборки: папка mods и список «файл — мод с Modrinth»

    def __init__(self, pack_dir, minecraft, loader):
        self.pack_dir = pack_dir
        self.mods_dir = os.path.join(pack_dir, "mods")
        self.minecraft = minecraft
        self.loader = LOADER_IDS.get(loader)
        os.makedirs(self.mods_dir, exist_ok=True)
        try:
            with open(os.path.join(pack_dir, MANIFEST), encoding="utf-8") as f:
                self.manifest = json.load(f)   # {project_id: {"file", "title"}}
        except (OSError, ValueError):
            self.manifest = {}
        self.icon_urls = {}                 # project_id -> адрес картинки ("" — картинки нет)
        self.urls_lock = threading.Lock()
        self.file_lock = threading.Lock()   # чтобы не переименовать мод, пока из него читают картинку

    def save_manifest(self):
        with open(os.path.join(self.pack_dir, MANIFEST), "w", encoding="utf-8") as f:
            json.dump(self.manifest, f, ensure_ascii=False, indent=1)

    def title_of(self, file_name):
        # Красивое название мода по имени файла (если ставили через лаунчер)
        base = file_name[:-len(".disabled")] if file_name.endswith(".disabled") else file_name
        for info in self.manifest.values():
            if info["file"] == base:
                return info["title"]
        return base

    def installed(self):
        # [(имя файла, включён ли, размер)] — выключенные моды лежат как .jar.disabled
        rows = []
        for name in sorted(os.listdir(self.mods_dir), key=str.lower):
            if name.endswith(".jar") or name.endswith(".jar.disabled"):
                size = os.path.getsize(os.path.join(self.mods_dir, name))
                rows.append((name, name.endswith(".jar"), size))
        return rows

    def toggle(self, file_name):
        # Включить/выключить мод: переименовываем .jar <-> .jar.disabled
        old = os.path.join(self.mods_dir, file_name)
        new = old[:-len(".disabled")] if file_name.endswith(".disabled") else old + ".disabled"
        with self.file_lock:
            os.replace(old, new)

    def remove(self, file_name):
        with self.file_lock:
            os.remove(os.path.join(self.mods_dir, file_name))
        base = file_name[:-len(".disabled")] if file_name.endswith(".disabled") else file_name
        for project_id, info in list(self.manifest.items()):
            if info["file"] == base:
                del self.manifest[project_id]
        self.save_manifest()

    def icon_url(self, project_id):
        # Адрес картинки мода. Спрашиваем Modrinth сразу про все установленные моды одним запросом
        with self.urls_lock:
            if project_id not in self.icon_urls:
                missing = [i for i in list(self.manifest) if i not in self.icon_urls]
                urls = dict.fromkeys(missing + [project_id], "")
                try:
                    for project in api_get("/projects", {"ids": json.dumps(missing)}):
                        urls[project["id"]] = project.get("icon_url") or ""
                except (requests.RequestException, ValueError):
                    pass   # нет интернета — возьмём картинки из файлов модов
                self.icon_urls.update(urls)
            return self.icon_urls[project_id]

    def load_icon(self, base):
        # Картинка установленного мода (base — имя файла без .disabled): с Modrinth, иначе из файла
        for project_id, info in list(self.manifest.items()):
            if info["file"] == base:
                url = self.icon_url(project_id)
                if url:
                    try:
                        return mod_icons.icon_from_url(url)
                    except Exception:
                        pass   # не скачалась — попробуем взять из файла
        with self.file_lock:
            path = os.path.join(self.mods_dir, base)
            return mod_icons.icon_from_jar(path if os.path.exists(path) else path + ".disabled")

    def install(self, project_id, title, say, done=None):
        # Ставим мод и (по цепочке) его обязательные зависимости. Возвращаем названия поставленных
        done = done if done is not None else []
        if project_id in self.manifest:
            return done   # уже стоит
        version = pick_version(project_id, self.minecraft, self.loader)
        if version is None:
            raise RuntimeError("У мода «" + title + "» нет версии для " + self.minecraft)
        file = next((f for f in version["files"] if f.get("primary")), version["files"][0])
        say("Скачиваю " + title + "...")
        response = requests.get(file["url"], headers=HEADERS, timeout=120)
        response.raise_for_status()
        if hashlib.sha1(response.content).hexdigest() != file["hashes"]["sha1"]:
            raise RuntimeError("Файл мода «" + title + "» скачался с ошибкой, попробуй ещё раз")
        with open(os.path.join(self.mods_dir, file["filename"]), "wb") as f:
            f.write(response.content)
        self.manifest[project_id] = {"file": file["filename"], "title": title}
        self.save_manifest()
        done.append(title)
        # Обязательные зависимости
        for dependency in version.get("dependencies", []):
            dep_id = dependency.get("project_id")
            if dependency.get("dependency_type") == "required" and dep_id and dep_id not in self.manifest:
                dep_title = api_get("/project/" + dep_id)["title"]
                self.install(dep_id, dep_title, say, done)
        return done


# ---------- Окно ----------

def add_icon_column(table):
    # Колонка «#0» — картинка слева от названия. Строки делаем выше, чтобы картинка поместилась
    style = ttk.Style()
    style.configure("Mods.Admin.Treeview", rowheight=40)
    style.layout("Mods.Admin.Treeview", style.layout("Admin.Treeview"))
    style.layout("Mods.Admin.Treeview.Item", [("Treeitem.image", {"sticky": ""})])   # только картинка
    # Отступ заголовка как у строк — чтобы заголовок стоял ровно над текстом
    style.configure("Mods.Admin.Treeview.Heading", padding=(3, 5))
    table.configure(style="Mods.Admin.Treeview", show="tree headings")
    table.column("#0", width=48, minwidth=48, stretch=False)


def base_name(file_name):
    return file_name[:-len(".disabled")] if file_name.endswith(".disabled") else file_name


def make_ram_row(parent, pack, max_ram, default_ram, on_change):
    # «Память: [ползунок] 6 ГБ» — сколько памяти дать игре в этой сборке.
    # Значение сразу пишем в сборку (pack["ram"]) и зовём on_change — лаунчер сохранит настройки.
    row = tk.Frame(parent, bg=BG)
    tk.Label(row, text="Память:", font=("Segoe UI", 10), bg=BG, fg=FG).pack(side="left")
    value_label = tk.Label(row, width=6, anchor="w", font=("Segoe UI", 10, "bold"), bg=BG, fg=FG)
    hint_label = tk.Label(row, text="", font=("Segoe UI", 8), bg=BG, fg="#f0a030")

    def moved(value):
        ram = int(float(value))
        value_label.config(text=str(ram) + " ГБ")
        # Если Windows останется меньше 2 ГБ — предупреждаем оранжевым
        low = max_ram - ram < 2
        value_label.config(fg="#f0a030" if low else FG)
        hint_label.config(text="Windows почти не останется памяти" if low else "")
        if pack.get("ram") != ram:
            pack["ram"] = ram
            on_change()

    scale = tk.Scale(row, from_=MIN_RAM, to=max_ram, resolution=1, orient="horizontal", length=150,
                     showvalue=False, bg=ACCENT, fg=FG, troughcolor=TROUGH, highlightthickness=0,
                     activebackground=LIGHT_BLUE, sliderrelief="flat")
    scale.set(min(max(pack.get("ram", default_ram), MIN_RAM), max_ram))
    scale.config(command=moved)   # после set — чтобы открытие окна не считалось изменением
    scale.pack(side="left", padx=(8, 0))
    value_label.pack(side="left", padx=(8, 0))
    hint_label.pack(side="left")
    value_label.config(text=str(scale.get()) + " ГБ")
    return row


def open_mod_manager(parent, pack, pack_dir, max_ram=16, default_ram=6, on_ram_change=lambda: None):
    # Окно «Моды — <название сборки>».
    # max_ram — сколько памяти в компьютере; default_ram — память, если в сборке её ещё не выбирали;
    # on_ram_change — вызываем, когда игрок подвинул ползунок памяти (лаунчер сохранит настройки)
    setup_styles()
    mods = PackMods(pack_dir, pack["minecraft"], pack["loader"])

    window = tk.Toplevel(parent)
    window.title("Моды — " + pack["name"])
    window.configure(bg=BG)
    window.geometry("760x520+{}+{}".format(parent.winfo_rootx() + 30, parent.winfo_rooty() + 20))
    window.minsize(640, 420)

    header = tk.Frame(window, bg=BG)
    header.pack(fill="x", padx=16, pady=(12, 0))
    tk.Label(header, text=pack["name"], font=("Segoe UI", 15, "bold"), bg=BG, fg=WHITE).pack(side="left")
    tk.Label(header, text="   Minecraft " + pack["minecraft"] + " · " + pack["loader"],
             font=("Segoe UI", 10), bg=BG, fg=MUTED).pack(side="left", pady=(4, 0))

    status = StatusBar(window)
    if mods.loader is None:
        tk.Label(window, text="Эта сборка без загрузчика модов — моды в неё поставить нельзя.",
                 font=("Segoe UI", 11), bg=BG, fg=MUTED).pack(pady=(40, 16))
        make_ram_row(window, pack, max_ram, default_ram, on_ram_change).pack()
        return

    notebook = ttk.Notebook(window, style="Admin.TNotebook")
    notebook.pack(fill="both", expand=True, padx=0, pady=(6, 0))
    installed_tab = tk.Frame(notebook, bg=BG)
    search_tab = tk.Frame(notebook, bg=BG)
    notebook.add(installed_tab, text="Установленные")
    notebook.add(search_tab, text="Найти моды")
    status.frame.pack(fill="x", padx=16, pady=(4, 10))

    def icon_ready(key):
        # Картинка загрузилась — ставим её в нужную строку
        kind, name = key
        if kind == "project":
            rows = [(results, name)]
        else:
            rows = [(table, name), (table, name + ".disabled")]
        for tree, row in rows:
            if tree.exists(row):
                tree.item(row, image=icons.images[key])

    icons = mod_icons.IconLoader(window, TROUGH, icon_ready)

    # --- Установленные ---
    bar = tk.Frame(installed_tab, bg=BG)
    bar.pack(fill="x", padx=16, pady=(10, 8))
    count_label = tk.Label(bar, text="", font=("Segoe UI", 10), bg=BG, fg=MUTED)
    count_label.pack(side="left")
    make_ram_row(bar, pack, max_ram, default_ram, on_ram_change).pack(side="right")
    table_frame, table = make_table(installed_tab, [("name", "Мод", 420, True), ("on", "Включён", 90, False),
                                                    ("size", "Размер", 90, False)])
    add_icon_column(table)
    table.heading("on", anchor="center")   # галочка — по центру, ровно под заголовком
    table.column("on", anchor="center")
    table_frame.pack(fill="both", expand=True, padx=16)
    table.tag_configure("off", foreground="#6f7f99")

    def show_installed():
        scroll = table.yview()[0]   # запоминаем прокрутку, чтобы список не прыгал наверх
        table.delete(*table.get_children())
        rows = mods.installed()
        for number, (name, enabled, size) in enumerate(rows):
            tags = ("odd",) if number % 2 else ()
            if not enabled:
                tags += ("off",)
            base = base_name(name)
            image = icons.get(("file", base), lambda base=base: mods.load_icon(base))
            table.insert("", "end", iid=name, image=image, values=(mods.title_of(name), "☑" if enabled else "☐",
                                                                   size_text(size)), tags=tags)
        on = sum(1 for row in rows if row[1])
        count_label.config(text="Модов: {} (включено {})".format(len(rows), on))
        table.yview_moveto(scroll)

    def chosen():
        names = list(table.selection())
        if not names:
            messagebox.showinfo("Моды", "Сначала выбери мод в списке", parent=window)
        return names

    def toggle_mods(names):
        try:
            for name in names:
                mods.toggle(name)
        except OSError:
            status.error("Не получилось: файл мода занят. Закрой игру и попробуй ещё раз")
        show_installed()

    def toggle():
        # Кнопка «Включить / выключить» — для всех выбранных модов
        toggle_mods(chosen())

    def click(event):
        # Щелчок по галочке (вторая колонка) включает или выключает мод
        name = table.identify_row(event.y)
        if name and table.identify_region(event.x, event.y) == "cell" and table.identify_column(event.x) == "#2":
            toggle_mods([name])
            return "break"   # щелчок обработан: выделение строк не меняем

    def remove(event=None):
        # Удаляем сразу, без вопроса
        names = chosen()
        if not names:
            return
        try:
            for name in names:
                mods.remove(name)
            status.done("Удалено: " + str(len(names)))
        except OSError:
            status.error("Не получилось удалить: файл мода занят. Закрой игру и попробуй ещё раз")
        show_installed()

    buttons = tk.Frame(installed_tab, bg=BG)
    buttons.pack(fill="x", padx=16, pady=8)
    make_button(buttons, "Включить / выключить", toggle).pack(side="left")
    make_button(buttons, "✕ Удалить", remove, DANGER, DANGER_HOVER).pack(side="left", padx=8)
    make_button(buttons, "Открыть папку", lambda: os.startfile(mods.mods_dir), TROUGH, TROUGH_HOVER).pack(side="right")
    table.bind("<Button-1>", click)
    table.bind("<Delete>", remove)

    # --- Найти моды ---
    search_bar = tk.Frame(search_tab, bg=BG)
    search_bar.pack(fill="x", padx=16, pady=(10, 8))
    query_var = tk.StringVar()
    query_entry = tk.Entry(search_bar, textvariable=query_var, font=("Segoe UI", 11), bg=FIELD, relief="flat",
                           width=36)
    query_entry.pack(side="left", ipady=4)
    results_frame, results = make_table(search_tab, [("title", "Мод", 200, False), ("desc", "Описание", 380, True),
                                                     ("downloads", "Скачиваний", 100, False)])
    add_icon_column(results)
    results_frame.pack(fill="both", expand=True, padx=16)
    results.tag_configure("have", foreground="#4cc35e")
    found = {}   # project_id -> название
    banned = {}

    def downloads_text(n):
        return "{:.1f} млн".format(n / 1e6) if n >= 1e6 else "{} тыс".format(n // 1000) if n >= 1000 else str(n)

    def do_search(event=None):
        query = query_var.get().strip()
        status.busy("Ищу моды...")

        def work():
            if not banned:
                banned.update(own_mods.get_banned())
            return search(query, pack["minecraft"], mods.loader, banned)

        def show(hits):
            results.delete(*results.get_children())
            found.clear()
            for number, hit in enumerate(hits):
                found[hit["project_id"]] = hit["title"]
                tags = ("odd",) if number % 2 else ()
                title = hit["title"]
                if hit["project_id"] in mods.manifest:
                    tags += ("have",)
                    title = "✓ " + title
                url = hit.get("icon_url")
                image = icons.get(("project", hit["project_id"]),
                                  lambda url=url: mod_icons.icon_from_url(url) if url else None)
                results.insert("", "end", iid=hit["project_id"], tags=tags, image=image,
                               values=(title, hit["description"], downloads_text(hit["downloads"])))
            status.done("Найдено: " + str(len(hits)) if hits else "Ничего не нашлось", bool(hits))

        run_in_background(window, work, show, lambda error: status.error("Не получилось: " + str(error)))

    def install(event=None):
        ids = [i for i in results.selection() if i not in mods.manifest]
        if not ids:
            messagebox.showinfo("Установить", "Выбери мод в списке (зелёные с ✓ уже стоят)", parent=window)
            return
        messages = []
        working = [True]   # пока True — раз в 0,2 с показываем, что сейчас скачивается
        status.busy("Ставлю моды...")

        def work():
            done = []
            for project_id in ids:
                mods.install(project_id, found[project_id], messages.append, done)
            return done

        def poll():
            if not working[0] or not window.winfo_exists():
                return
            if messages:
                status.label.config(text=messages[-1])
            window.after(200, poll)

        def finished(done):
            working[0] = False
            status.done("Установлено: " + ", ".join(done))
            show_installed()
            do_search()

        def failed(error):
            working[0] = False
            status.error(str(error))
            show_installed()

        run_in_background(window, work, finished, failed)
        poll()

    make_button(search_bar, "Найти", do_search).pack(side="left", padx=8)
    install_bar = tk.Frame(search_tab, bg=BG)
    install_bar.pack(fill="x", padx=16, pady=8)
    make_button(install_bar, "＋ Установить", install).pack(side="left")
    tk.Label(install_bar, text="Двойной клик по моду — тоже установить. Нужные ему моды поставятся сами.",
             font=("Segoe UI", 9), bg=BG, fg=MUTED).pack(side="left", padx=12)
    query_entry.bind("<Return>", do_search)
    results.bind("<Double-1>", install)

    show_installed()
    do_search()   # сразу показываем популярные моды
