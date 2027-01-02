# custom_packs.py — «Свои сборки»: игрок сам выбирает версию Minecraft и загрузчик модов.
# Сборки хранятся только на этом компьютере: список — в настройках лаунчера,
# файлы каждой сборки — в своей папке .aetherium\packs\personal\<имя>.
# Здесь: окно «Новая сборка» и окно «Управление сборками» (переименовать, сменить версию,
# загрузчик и память, открыть моды и папку, удалить).

import os
import re
import threading
import tkinter as tk
from tkinter import ttk, messagebox
import minecraft_launcher_lib as mll

import mod_manager   # ползунок памяти — такой же, как в окне «Моды»

LOADERS = ["NeoForge", "Fabric", "Forge", "Без модов"]   # чем запускать сборку


def pack_title(pack):
    # Как сборка видна в списке — просто её название
    return pack["name"]


def folder_name(name):
    # Имя папки из названия сборки: убираем символы, которые нельзя в имени файла.
    # Точки и пробелы по краям тоже убираем: папка ".." — это папка выше, её трогать нельзя
    return re.sub(r'[\\/:*?"<>|]', "_", name).strip(". ") or "pack"


def load_minecraft_versions():
    # Все выпущенные версии Minecraft (без снапшотов), от новых к старым. Нужен интернет
    return [v["id"] for v in mll.utils.get_version_list() if v["type"] == "release"]


def open_new_pack_dialog(parent, colors, existing_names, on_created):
    # Окно «Новая сборка»: название, версия Minecraft (выпадающий список), загрузчик.
    # on_created(pack) вызывается, когда нажали «Создать»
    bg, fg, muted, field, accent, white = (colors[k] for k in ("bg", "fg", "muted", "field", "accent", "white"))
    dialog = tk.Toplevel(parent)
    dialog.title("Новая сборка")
    dialog.configure(bg=bg)
    dialog.resizable(False, False)
    dialog.transient(parent)
    x = parent.winfo_rootx() + 40
    y = parent.winfo_rooty() + 60
    dialog.geometry("360x250+{}+{}".format(x, y))

    tk.Label(dialog, text="Новая сборка", font=("Segoe UI", 14, "bold"), bg=bg, fg=fg).pack(pady=(14, 10))

    def row(title):
        frame = tk.Frame(dialog, bg=bg)
        frame.pack(anchor="w", padx=24, pady=5)
        tk.Label(frame, text=title, width=11, anchor="w", font=("Segoe UI", 11), bg=bg, fg=fg).pack(side="left")
        return frame

    name_entry = tk.Entry(row("Название:"), width=22, font=("Segoe UI", 11), bg=field, relief="flat")
    name_entry.pack(side="left")
    name_entry.focus_set()

    version_var = tk.StringVar(value="Загружаю…")
    version_box = ttk.Combobox(row("Minecraft:"), textvariable=version_var, state="disabled", width=20,
                               font=("Segoe UI", 10))
    version_box.pack(side="left")

    loader_var = tk.StringVar(value=LOADERS[0])
    ttk.Combobox(row("Загрузчик:"), textvariable=loader_var, state="readonly", width=20,
                 values=LOADERS, font=("Segoe UI", 10)).pack(side="left")


    # Список версий Minecraft качаем в фоне, чтобы окно не зависало
    result = {}

    def load():
        try:
            result["versions"] = load_minecraft_versions()
        except Exception:
            result["versions"] = None

    def show_versions():
        if "versions" not in result:
            dialog.after(100, show_versions)   # ещё не скачалось — проверим чуть позже
            return
        versions = result["versions"]
        if not versions:
            version_var.set("Нет связи с Mojang")
            return
        version_box.config(values=versions, state="readonly")
        version_var.set("1.21.1" if "1.21.1" in versions else versions[0])

    threading.Thread(target=load, daemon=True).start()
    show_versions()

    def create():
        name = name_entry.get().strip()
        if not name:
            messagebox.showwarning("Новая сборка", "Напиши название сборки", parent=dialog)
            return
        if name.lower() in (n.lower() for n in existing_names):
            messagebox.showwarning("Новая сборка", "Сборка с таким названием уже есть", parent=dialog)
            return
        if folder_name(name).lower() in (folder_name(n).lower() for n in existing_names):
            messagebox.showwarning("Новая сборка", "Название слишком похоже на другую сборку", parent=dialog)
            return
        if str(version_box["state"]) != "readonly":
            messagebox.showwarning("Новая сборка", "Подожди, пока загрузится список версий", parent=dialog)
            return
        pack = {"name": name, "minecraft": version_var.get(), "loader": loader_var.get(),
                "folder": folder_name(name)}
        dialog.destroy()
        on_created(pack)

    buttons = tk.Frame(dialog, bg=bg)
    buttons.pack(pady=14)
    tk.Button(buttons, text="Отмена", font=("Segoe UI", 10), width=10, bg=colors["trough"], fg=fg,
              activebackground=accent, activeforeground=white, relief="flat",
              command=dialog.destroy).pack(side="left", padx=6)
    tk.Button(buttons, text="Создать", font=("Segoe UI", 10, "bold"), width=10, bg=accent, fg=white,
              activebackground=colors["light_blue"], activeforeground=white, relief="flat",
              command=create).pack(side="left", padx=6)
    dialog.bind("<Return>", lambda event: create())
    dialog.bind("<Escape>", lambda event: dialog.destroy())
    dialog.grab_set()


def open_manage_dialog(parent, colors, packs, max_ram, default_ram, actions, select=None):
    # Окно «Управление сборками»: слева список своих сборок, справа настройки выбранной.
    # packs — список сборок (тот же, что в настройках лаунчера: меняем его прямо здесь).
    # actions — что умеет лаунчер:
    #   "save"(pack)    — сохранить настройки и обновить выпадающий список;
    #   "delete"(pack)  — удалить сборку вместе с папкой;
    #   "mods"(pack)    — открыть окно «Моды»;
    #   "folder"(pack)  — открыть папку сборки;
    #   "has_mods"(pack) — есть ли в сборке моды (чтобы предупредить при смене версии);
    #   "create"()      — открыть окно «Новая сборка».
    bg, fg, muted, field, accent, white = (colors[k] for k in ("bg", "fg", "muted", "field", "accent", "white"))
    trough = colors["trough"]
    dialog = tk.Toplevel(parent)
    dialog.title("Управление сборками")
    dialog.configure(bg=bg)
    dialog.resizable(False, False)
    dialog.transient(parent)
    dialog.geometry("620x380+{}+{}".format(parent.winfo_rootx() + 36, parent.winfo_rooty() + 50))

    # --- Слева: список сборок и кнопка «Новая» ---
    left = tk.Frame(dialog, bg=bg)
    left.pack(side="left", fill="y", padx=(16, 8), pady=16)
    tk.Label(left, text="Мои сборки", font=("Segoe UI", 12, "bold"), bg=bg, fg=fg).pack(anchor="w")
    pack_list = tk.Listbox(left, width=22, height=10, font=("Segoe UI", 10), bg=field, fg="black",
                           selectbackground=accent, selectforeground=white, relief="flat",
                           activestyle="none", exportselection=False)
    pack_list.pack(pady=(6, 8))

    def new_pack():
        dialog.destroy()
        actions["create"]()

    def close_and(action):
        # Окно закрываем: дальше лаунчер сам спросит код или файл и покажет, как идёт скачивание
        def run():
            dialog.destroy()
            actions[action]()
        return run

    for text, command in (("＋ Новая сборка", new_pack), ("⇩ Добавить по коду", close_and("import_code")),
                          ("📂 Из файла (.mrpack, .zip)", close_and("import_file"))):
        tk.Button(left, text=text, font=("Segoe UI", 10), bg=trough, fg=fg, activebackground=accent,
                  activeforeground=white, relief="flat", anchor="w", padx=8,
                  command=command).pack(fill="x", pady=(0, 4))

    # --- Справа: настройки выбранной сборки ---
    right = tk.Frame(dialog, bg=bg)
    right.pack(side="left", fill="both", expand=True, padx=(8, 16), pady=16)
    empty_label = tk.Label(right, text="Своих сборок пока нет.\nНажми «＋ Новая сборка».",
                           font=("Segoe UI", 11), bg=bg, fg=muted)
    form = tk.Frame(right, bg=bg)

    def row(title):
        frame = tk.Frame(form, bg=bg)
        frame.pack(anchor="w", pady=5)
        tk.Label(frame, text=title, width=10, anchor="w", font=("Segoe UI", 11), bg=bg, fg=fg).pack(side="left")
        return frame

    name_var = tk.StringVar()
    tk.Entry(row("Название:"), textvariable=name_var, width=24, font=("Segoe UI", 11), bg=field,
             relief="flat").pack(side="left")
    version_var = tk.StringVar()
    version_box = ttk.Combobox(row("Minecraft:"), textvariable=version_var, state="readonly", width=22,
                               font=("Segoe UI", 10))
    version_box.pack(side="left")
    loader_var = tk.StringVar()
    ttk.Combobox(row("Загрузчик:"), textvariable=loader_var, state="readonly", width=22,
                 values=LOADERS, font=("Segoe UI", 10)).pack(side="left")
    ram_holder = tk.Frame(form, bg=bg)   # сюда ставим ползунок памяти выбранной сборки
    ram_holder.pack(anchor="w", pady=5)

    buttons = tk.Frame(form, bg=bg)
    buttons.pack(anchor="w", pady=(14, 0))
    small = tk.Frame(form, bg=bg)
    small.pack(anchor="w", pady=(8, 0))
    hint = tk.Label(form, text="", font=("Segoe UI", 9), bg=bg, fg=muted)
    hint.pack(anchor="w", pady=(8, 0))

    state = {"pack": None, "draft": {}}   # выбранная сборка и несохранённая память
    versions = {"list": None}

    def chosen():
        return state["pack"]

    def show(pack):
        # Рисуем настройки выбранной сборки
        state["pack"] = pack
        state["draft"] = {"ram": pack.get("ram", default_ram)}
        name_var.set(pack["name"])
        version_var.set(pack["minecraft"])
        loader_var.set(pack["loader"])
        version_box.config(values=versions["list"] or [pack["minecraft"]])
        for child in ram_holder.winfo_children():
            child.destroy()
        mod_manager.make_ram_row(ram_holder, state["draft"], max_ram, default_ram, lambda: None).pack(anchor="w")
        hint.config(text="")

    def refresh(select_pack=None):
        pack_list.delete(0, "end")
        for pack in packs:
            pack_list.insert("end", pack_title(pack))
        if not packs:
            form.pack_forget()
            empty_label.pack(pady=60)
            state["pack"] = None
            return
        empty_label.pack_forget()
        form.pack(fill="both", expand=True)
        index = packs.index(select_pack) if select_pack in packs else 0
        pack_list.selection_clear(0, "end")
        pack_list.selection_set(index)
        show(packs[index])

    def on_select(event):
        selection = pack_list.curselection()
        if selection and packs[selection[0]] is not state["pack"]:
            show(packs[selection[0]])

    pack_list.bind("<<ListboxSelect>>", on_select)

    def save():
        pack = chosen()
        if pack is None:
            return
        name = name_var.get().strip()
        others = [p["name"] for p in packs if p is not pack]
        if not name:
            messagebox.showwarning("Сборка", "Напиши название сборки", parent=dialog)
            return
        if name.lower() in (n.lower() for n in others):
            messagebox.showwarning("Сборка", "Сборка с таким названием уже есть", parent=dialog)
            return
        changed_game = version_var.get() != pack["minecraft"] or loader_var.get() != pack["loader"]
        if changed_game and actions["has_mods"](pack):
            if not messagebox.askyesno("Сборка", "В сборке уже стоят моды для Minecraft {} · {}.\n"
                                       "С другой версией или загрузчиком они, скорее всего, не заработают.\n\n"
                                       "Всё равно поменять?".format(pack["minecraft"], pack["loader"]),
                                       icon="warning", parent=dialog):
                return
        pack["name"] = name   # папка сборки остаётся прежней — переименовывается только название
        if changed_game:
            pack["minecraft"] = version_var.get()
            pack["loader"] = loader_var.get()
            pack.pop("loader_version", None)   # при следующем «Играть» выберем подходящую версию загрузчика
        pack["ram"] = state["draft"]["ram"]
        actions["save"](pack)
        refresh(pack)
        hint.config(text="Сохранено ✓", fg="#4cc35e")

    def delete():
        pack = chosen()
        if pack is None:
            return
        if not messagebox.askyesno("Удалить сборку", "Удалить сборку «" + pack["name"] + "»?\n\n"
                                   "Её моды, миры и настройки тоже удалятся.", icon="warning", parent=dialog):
            return
        actions["delete"](pack)
        refresh()

    def make(parent_frame, text, command, color, bold=False):
        return tk.Button(parent_frame, text=text, font=("Segoe UI", 10, "bold" if bold else "normal"),
                         bg=color, fg=white if color != trough else fg, activebackground=colors["light_blue"],
                         activeforeground=white, relief="flat", padx=12, command=command)

    make(buttons, "Сохранить", save, accent, bold=True).pack(side="left")
    def open_mods():
        # Окно «Моды» открываем вместо этого окна (два окна сразу мешали бы друг другу)
        pack = chosen()
        if pack:
            dialog.destroy()
            actions["mods"](pack)

    make(buttons, "Моды…", open_mods, trough).pack(side="left", padx=8)
    make(buttons, "Открыть папку", lambda: chosen() and actions["folder"](chosen()), trough).pack(side="left")
    def share():
        pack = chosen()
        if pack:
            dialog.destroy()
            actions["share"](pack)

    make(small, "🔗 Поделиться", share, trough).pack(side="left")
    make(small, "Удалить сборку", delete, "#c4473f").pack(side="left", padx=8)

    # Список версий Minecraft — в фоне (нужен интернет). Пока не загрузился — в списке только текущая
    def load():
        try:
            versions["list"] = load_minecraft_versions()
        except Exception:
            versions["list"] = None

    def versions_loaded():
        if thread.is_alive():
            dialog.after(200, versions_loaded)
        elif versions["list"] and dialog.winfo_exists():
            version_box.config(values=versions["list"])

    thread = threading.Thread(target=load, daemon=True)
    thread.start()
    versions_loaded()
    refresh(select)
    dialog.bind("<Escape>", lambda event: dialog.destroy())
    dialog.grab_set()
