# custom_packs.py — «Свои сборки»: игрок сам выбирает версию Minecraft и загрузчик модов.
# Сборки хранятся только на этом компьютере: список — в настройках лаунчера,
# файлы каждой сборки — в своей папке .aetherium\packs\personal\<имя>.
# ТЕСТОВАЯ ВЕРСИЯ: пока только список и создание сборки; запуск и менеджер модов — следующий шаг.

import os
import re
import threading
import tkinter as tk
from tkinter import ttk, messagebox
import minecraft_launcher_lib as mll

LOADERS = ["NeoForge", "Fabric", "Forge", "Без модов"]   # чем запускать сборку
NEW_PACK_ITEM = "＋ Создать сборку…"                      # последний пункт выпадающего списка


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
