# admin_panel.py — «Админ-панель» лаунчера: одно окно с двумя вкладками.
#   «Моды сборок» — таблица модов выбранной сборки, поиск, добавить/удалить,
#                   «можно выключить», выгрузить/загрузить всю папку модов;
#   «Игроки»      — таблица аккаунтов, поиск, создать, админ ★, сбросить пароль, удалить.
# Открывается только у админа (галочка ★ в списке игроков) с ключом администратора (admin_key.txt).

import re
import threading
import tkinter as tk
from tkinter import ttk, messagebox, filedialog

import accounts
import pack_admin

# Цвета — как у лаунчера
BG = "#0f1e3a"          # фон окна
PANEL = "#16284a"       # фон таблиц и панелей
ROW_ALT = "#132445"     # каждая вторая строка таблицы — чуть темнее
FG = "#d6dde8"
WHITE = "#ffffff"
MUTED = "#93a6c2"
ACCENT = "#3b82d6"
ACCENT_HOVER = "#5596e0"
DANGER = "#c4473f"      # красная кнопка «Удалить»
DANGER_HOVER = "#d9605a"
GOLD = "#f0b429"        # звезда админа
TROUGH = "#1f3560"
TROUGH_HOVER = "#2a4677"
LIGHT_BLUE = "#7cc4f5"
FIELD = "#e3e9f2"

NICK_RULE = r"[A-Za-z0-9_]{3,16}"


def run_in_background(dialog, work, on_done, on_error):
    # Долгую работу (GitHub) делаем в фоне, чтобы окно не зависало.
    # Результат забираем в главном потоке (только там можно менять окна tkinter).
    result = {}

    def worker():
        try:
            result["value"] = work()
        except Exception as error:
            result["error"] = error

    thread = threading.Thread(target=worker, daemon=True)
    thread.start()

    def wait():
        if not dialog.winfo_exists():
            return   # окно уже закрыли — показывать результат некуда
        if thread.is_alive():
            dialog.after(100, wait)
        elif "error" in result:
            on_error(result["error"])
        else:
            on_done(result.get("value"))

    wait()


# ---------- Оформление ----------

def setup_styles():
    # Тёмные таблицы, вкладки и полоска загрузки в цветах лаунчера
    style = ttk.Style()
    style.theme_use("clam")
    style.configure("Admin.Treeview", background=PANEL, fieldbackground=PANEL, foreground=FG,
                    rowheight=26, borderwidth=0, font=("Segoe UI", 10))
    style.map("Admin.Treeview", background=[("selected", ACCENT)], foreground=[("selected", WHITE)])
    style.configure("Admin.Treeview.Heading", background=TROUGH, foreground=FG, relief="flat",
                    font=("Segoe UI", 10, "bold"), padding=(8, 5))
    style.map("Admin.Treeview.Heading", background=[("active", TROUGH_HOVER)])
    style.layout("Admin.Treeview", [("Treeview.treearea", {"sticky": "nswe"})])   # без рамки
    style.configure("Admin.TNotebook", background=BG, borderwidth=0, tabmargins=(16, 8, 16, 0))
    style.configure("Admin.TNotebook.Tab", background=TROUGH, foreground=MUTED, padding=(18, 8),
                    font=("Segoe UI", 11, "bold"), borderwidth=0)
    style.map("Admin.TNotebook.Tab", background=[("selected", ACCENT)], foreground=[("selected", WHITE)])
    style.configure("Admin.Horizontal.TProgressbar", background=LIGHT_BLUE, troughcolor=TROUGH,
                    bordercolor=BG, lightcolor=LIGHT_BLUE, darkcolor=LIGHT_BLUE)
    style.configure("Admin.Vertical.TScrollbar", background=TROUGH, troughcolor=PANEL,
                    bordercolor=PANEL, arrowcolor=FG, relief="flat")
    style.configure("TCombobox", fieldbackground=FIELD, background=FIELD, arrowcolor=BG)
    # foreground — текст всегда чёрный (тема clam делает его белым, пока список в фокусе)
    style.map("TCombobox", fieldbackground=[("readonly", FIELD)], selectbackground=[("readonly", FIELD)],
              selectforeground=[("readonly", "black")], foreground=[("readonly", "black")])


def make_button(parent, text, command, color=ACCENT, hover=ACCENT_HOVER):
    # Плоская кнопка, которая светлеет при наведении мыши
    button = tk.Button(parent, text=text, command=command, font=("Segoe UI", 10, "bold"),
                       bg=color, fg=WHITE, activebackground=hover, activeforeground=WHITE,
                       disabledforeground="#7d8ba3", relief="flat", bd=0, padx=14, pady=6, cursor="hand2")
    button.bind("<Enter>", lambda event: button.config(bg=hover) if str(button["state"]) == "normal" else None)
    button.bind("<Leave>", lambda event: button.config(bg=color))
    return button


def make_search(parent, on_change):
    # Поле поиска со значком. on_change(текст) вызывается при каждом изменении.
    frame = tk.Frame(parent, bg=FIELD)
    tk.Label(frame, text="🔍", bg=FIELD, fg="#4a5a75", font=("Segoe UI", 10)).pack(side="left", padx=(8, 2))
    var = tk.StringVar()
    entry = tk.Entry(frame, textvariable=var, width=26, font=("Segoe UI", 10), bg=FIELD, relief="flat")
    entry.pack(side="left", ipady=5, padx=(0, 8))
    var.trace_add("write", lambda *args: on_change(var.get().strip().lower()))
    frame.var = var   # держим переменную, иначе Python её удалит и поиск перестанет работать
    return frame


def make_table(parent, columns):
    # Таблица со своей полосой прокрутки. columns: [(ключ, заголовок, ширина, растягивать)]
    frame = tk.Frame(parent, bg=PANEL)
    tree = ttk.Treeview(frame, columns=[c[0] for c in columns], show="headings", style="Admin.Treeview",
                        selectmode="extended")
    for key, title, width, stretch in columns:
        tree.heading(key, text=title, anchor="w")
        tree.column(key, width=width, stretch=stretch, anchor="w")
    tree.tag_configure("odd", background=ROW_ALT)
    tree.tag_configure("admin", foreground=GOLD)
    scroll = ttk.Scrollbar(frame, orient="vertical", command=tree.yview, style="Admin.Vertical.TScrollbar")
    tree.configure(yscrollcommand=scroll.set)
    tree.pack(side="left", fill="both", expand=True)
    scroll.pack(side="right", fill="y")
    return frame, tree


def size_text(size):
    # 1536000 -> "1.5 МБ"
    megabytes = size / 1024 / 1024
    if megabytes >= 1024:
        return "{:.2f} ГБ".format(megabytes / 1024)
    return "{:.1f} МБ".format(megabytes)


class StatusBar:
    # Строка внизу: полоска «работаю...» и текст
    def __init__(self, parent):
        self.frame = tk.Frame(parent, bg=BG)
        self.bar = ttk.Progressbar(self.frame, length=140, mode="indeterminate", style="Admin.Horizontal.TProgressbar")
        self.label = tk.Label(self.frame, text="", font=("Segoe UI", 9), bg=BG, fg=MUTED, anchor="w")
        self.label.pack(side="left", fill="x", expand=True)

    def busy(self, text):
        self.label.config(text=text, fg=MUTED)
        self.bar.pack(side="right")
        self.bar.start(12)

    def done(self, text, good=True):
        self.bar.stop()
        self.bar.pack_forget()
        self.label.config(text=text, fg="#4cc35e" if good else MUTED)

    def error(self, text):
        self.bar.stop()
        self.bar.pack_forget()
        self.label.config(text=text, fg="#f0a030")


def small_dialog(parent, title, fields, button_text):
    # Маленькое окно с полями. fields: [(подпись, скрыть_символы, начальный_текст)].
    # Возвращает список введённых строк или None (закрыли окно).
    dialog = tk.Toplevel(parent)
    dialog.title(title)
    dialog.configure(bg=BG)
    dialog.resizable(False, False)
    dialog.transient(parent)
    tk.Label(dialog, text=title, font=("Segoe UI", 13, "bold"), bg=BG, fg=FG).pack(pady=(14, 8), padx=24)
    entries = []
    for label, hidden, initial in fields:
        tk.Label(dialog, text=label, font=("Segoe UI", 9), bg=BG, fg=MUTED, anchor="w").pack(fill="x", padx=24)
        entry = tk.Entry(dialog, width=34, font=("Segoe UI", 11), bg=FIELD, relief="flat", show="•" if hidden else "")
        entry.insert(0, initial)
        entry.pack(padx=24, pady=(2, 8), ipady=4)
        entries.append(entry)
    result = {}

    def ok(event=None):
        result["values"] = [e.get().strip() for e in entries]
        dialog.destroy()

    buttons = tk.Frame(dialog, bg=BG)
    buttons.pack(pady=(6, 16))
    make_button(buttons, "Отмена", dialog.destroy, TROUGH, TROUGH_HOVER).pack(side="left", padx=4)
    make_button(buttons, button_text, ok).pack(side="left", padx=4)
    dialog.bind("<Return>", ok)
    dialog.bind("<Escape>", lambda event: dialog.destroy())
    entries[0].focus()
    dialog.grab_set()
    parent.wait_window(dialog)
    return result.get("values")


# ---------- Окно ----------

def open_admin_panel(parent, my_nick, token, packs):
    # packs — сборки лаунчера: [{"name", "repo", "folder", ...}]
    setup_styles()
    window = tk.Toplevel(parent)
    window.title("Aetherium — админ-панель")
    window.configure(bg=BG)
    window.geometry("880x600")
    window.minsize(760, 480)

    header = tk.Frame(window, bg=BG)
    header.pack(fill="x", padx=20, pady=(14, 0))
    tk.Label(header, text="Админ-панель", font=("Segoe UI", 18, "bold"), bg=BG, fg=WHITE).pack(side="left")
    tk.Label(header, text="★ " + my_nick, font=("Segoe UI", 11, "bold"), bg=BG, fg=GOLD).pack(side="right")

    tabs = ttk.Notebook(window, style="Admin.TNotebook")
    tabs.pack(fill="both", expand=True, padx=12, pady=(6, 12))
    mods_tab = tk.Frame(tabs, bg=BG)
    players_tab = tk.Frame(tabs, bg=BG)
    tabs.add(mods_tab, text="  Моды сборок  ")
    tabs.add(players_tab, text="  Игроки  ")
    has_pending = build_mods_tab(mods_tab, token, packs)
    build_players_tab(players_tab, my_nick)

    def on_close():
        # Закрывают окно, а в сборке есть несохранённые изменения — спрашиваем
        if has_pending() and not messagebox.askyesno(
                "Несохранённые изменения", "Есть несохранённые изменения в модах.\n"
                "Закрыть админ-панель без сохранения?", icon="warning", parent=window):
            return
        window.destroy()

    window.protocol("WM_DELETE_WINDOW", on_close)
    return window


# ---------- Вкладка «Моды сборок» ----------

# Как показывать изменения из черновика в столбце «Изменение»
CHANGE_TEXT = {"add": "＋ добавится", "replace": "↻ заменится", "remove": "✕ удалится", "optional": "✎ изменён"}


def build_mods_tab(tab, token, packs):
    # Изменения копятся в черновике (видны в таблице цветом) и уходят на GitHub
    # только по кнопке «Сохранить». «Отмена» — забыть их.
    # Возвращаем функцию «есть ли несохранённые изменения» — её спрашивают при закрытии окна.
    state = {"editor": None, "rows": [], "busy": False, "filter": "", "sort": ("name", False),
             "message": None, "pack": 0}
    names = [pack["name"] for pack in packs]

    # Верхняя строка: сборка, поиск, сколько модов
    top = tk.Frame(tab, bg=BG)
    top.pack(fill="x", padx=12, pady=(12, 8))
    tk.Label(top, text="Сборка", font=("Segoe UI", 10, "bold"), bg=BG, fg=FG).pack(side="left", padx=(0, 8))
    pack_var = tk.StringVar(value=names[0])
    box = ttk.Combobox(top, textvariable=pack_var, state="readonly", width=22, values=names, font=("Segoe UI", 10))
    box.pack(side="left", ipady=3)
    search = make_search(top, lambda text: (state.update(filter=text), show_rows()))
    search.pack(side="left", padx=12)
    count_label = tk.Label(top, text="", font=("Segoe UI", 9), bg=BG, fg=MUTED)
    count_label.pack(side="right")

    # Таблица модов
    table_frame, tree = make_table(tab, [("name", "Мод", 380, True), ("size", "Размер", 85, False),
                                         ("optional", "Игроки могут выключить", 230, True),
                                         ("change", "Изменение", 120, False)])
    tree.tag_configure("add", foreground="#5fd47a")
    tree.tag_configure("replace", foreground="#7cc4f5")
    tree.tag_configure("remove", foreground="#f07068")
    tree.tag_configure("optional", foreground=GOLD)
    table_frame.pack(fill="both", expand=True, padx=12)

    # Кнопки: слева — изменения, справа — папка целиком
    bar = tk.Frame(tab, bg=BG)
    bar.pack(fill="x", padx=12, pady=(10, 4))
    # Нижняя строка: что в черновике + «Отмена» и «Сохранить»
    bottom = tk.Frame(tab, bg=PANEL)
    bottom.pack(fill="x", padx=12, pady=(6, 4))
    pending_label = tk.Label(bottom, text="", font=("Segoe UI", 10), bg=PANEL, fg=MUTED, anchor="w")
    pending_label.pack(side="left", padx=12, pady=8)
    status = StatusBar(tab)
    status.frame.pack(fill="x", padx=14, pady=(4, 2))

    def say(text):
        # Сообщение из фоновой работы: кладём текст, poll() покажет его из главного потока
        state["message"] = text

    def poll():
        if not tab.winfo_exists():
            return   # админ-панель закрыли — больше не проверяем
        if state.get("message"):
            status.label.config(text=state["message"], fg=MUTED)
            state["message"] = None
        tab.after(200, poll)

    def pending():
        return state["editor"].pending_count() if state["editor"] else 0

    def show_rows():
        # Заполняем таблицу (сборка + черновик, с учётом поиска и сортировки)
        tree.delete(*tree.get_children())
        key, reverse = state["sort"]
        rows = [r for r in state["rows"] if state["filter"] in r["name"].lower()
                or state["filter"] in (r["optional"] or "").lower()]
        if key == "size":
            rows.sort(key=lambda r: r["size"], reverse=reverse)
        elif key == "optional":
            rows.sort(key=lambda r: (r["optional"] is None, (r["optional"] or "").lower()), reverse=reverse)
        elif key == "change":
            rows.sort(key=lambda r: (r["change"] is None, r["change"] or ""), reverse=reverse)
        else:
            rows.sort(key=lambda r: r["name"].lower(), reverse=reverse)
        for number, row in enumerate(rows):
            tags = ["odd"] if number % 2 else []
            if row["change"]:
                tags.append(row["change"])
            tree.insert("", "end", iid=row["path"], tags=tags,
                        values=(row["name"], size_text(row["size"]),
                                "✓  " + row["optional"] if row["optional"] else "",
                                CHANGE_TEXT.get(row["change"], "")))
        live = [r for r in state["rows"] if r["change"] != "remove"]
        text = "Модов: {} · {}".format(len(live), size_text(sum(r["size"] for r in live)))
        if state["filter"]:
            text = "Найдено: {} из {}".format(len(rows), len(state["rows"]))
        count_label.config(text=text)
        # Что в черновике
        count = pending()
        if count:
            editor = state["editor"]
            parts = []
            if editor.pending_add:
                parts.append("＋ {}".format(len(editor.pending_add)))
            if editor.pending_remove:
                parts.append("✕ {}".format(len(editor.pending_remove)))
            if editor.pending_optional:
                parts.append("✎ {}".format(len(editor.pending_optional)))
            pending_label.config(text="Не сохранено:  " + "   ".join(parts), fg=GOLD)
        else:
            pending_label.config(text="Изменений нет", fg=MUTED)
        save_button.config(state="normal" if count and not state["busy"] else "disabled")
        cancel_button.config(state="normal" if count and not state["busy"] else "disabled")

    def refresh():
        state["rows"] = state["editor"].view() if state["editor"] else []
        show_rows()

    def sort_by(key):
        # Щелчок по заголовку столбца — сортировка (второй щелчок — в обратную сторону)
        old_key, reverse = state["sort"]
        state["sort"] = (key, not reverse if key == old_key else False)
        show_rows()

    for key in ("name", "size", "optional", "change"):
        tree.heading(key, command=lambda k=key: sort_by(k))

    buttons = []

    def set_busy(text):
        state["busy"] = True
        for button in buttons + [save_button, cancel_button]:
            button.config(state="disabled")
        box.config(state="disabled")
        status.busy(text)

    def set_free():
        state["busy"] = False
        for button in buttons:
            button.config(state="normal")
        box.config(state="readonly")

    def finished(text):
        set_free()
        refresh()
        status.done(text)

    def failed(error):
        set_free()
        refresh()
        status.error("Ошибка")
        messagebox.showerror("Моды сборок", str(error), parent=tab)

    def save_failed(error):
        # «Сохранить» не прошло: сборка на GitHub прежняя, черновик не тронут
        failed(RuntimeError(str(error) + "\n\nСборка на GitHub не изменилась. Несохранённые изменения "
                                         "остались — можно нажать «Сохранить» ещё раз."))

    def load_pack():
        pack = packs[state["pack"]]
        state["editor"] = None
        refresh()
        set_busy("Загружаю «" + pack["name"] + "»...")

        def done(editor):
            state["editor"] = editor
            finished("Сборка «" + pack["name"] + "» загружена")

        run_in_background(tab, lambda: pack_admin.PackEditor(token, pack["repo"], pack["folder"]), done, failed)

    def on_pack_change(event=None):
        new = names.index(pack_var.get())
        if new == state["pack"]:
            return
        if pending() and not messagebox.askyesno(
                "Несохранённые изменения", "В сборке «{}» есть несохранённые изменения.\n"
                "Отменить их и перейти к другой сборке?".format(names[state["pack"]]), icon="warning", parent=tab):
            pack_var.set(names[state["pack"]])   # остаёмся на прежней сборке
            return
        state["pack"] = new
        load_pack()

    def selected():
        return [r for r in state["rows"] if r["path"] in tree.selection()]

    def ready():
        return not state["busy"] and state["editor"] is not None

    # ----- изменения в черновик (на GitHub пока ничего не уходит) -----

    def add():
        if not ready():
            return
        files = filedialog.askopenfilenames(title="Выбери моды (.jar)", parent=tab,
                                            filetypes=[("Моды Minecraft", "*.jar")])
        if files:
            state["editor"].stage_add(list(files))
            refresh()
            status.done("Добавлено в черновик: {}. Нажми «Сохранить», чтобы отправить".format(len(files)))

    def remove(event=None):
        if not ready():
            return
        rows = selected()
        if not rows:
            status.done("Сначала выдели моды в таблице", good=False)
            return
        state["editor"].stage_remove([r["path"] for r in rows])
        refresh()
        status.done("Отмечено к удалению: {}. Нажми «Сохранить», чтобы удалить".format(len(rows)))

    def toggle_optional(event=None):
        if not ready():
            return
        rows = selected()
        if len(rows) != 1:
            status.done("Выдели в таблице один мод", good=False)
            return
        row = rows[0]
        if row["change"] == "remove":
            status.done("Этот мод отмечен к удалению", good=False)
            return
        if row["optional"]:
            state["editor"].stage_optional(row["path"], None)   # станет обязательным
        else:
            values = small_dialog(tab, "Можно выключить",
                                  [("Как мод будет называться в «Настройках Minecraft»:", False, row["name"])],
                                  "Готово")
            if not values or not values[0]:
                return
            state["editor"].stage_optional(row["path"], values[0])
        refresh()

    def undo_selected():
        if not ready():
            return
        for row in selected():
            state["editor"].undo(row["path"])
        refresh()

    def upload_folder():
        if not ready():
            return
        folder = filedialog.askdirectory(title="Папка с модами для сборки", parent=tab)
        if not folder:
            return
        set_busy("Сравниваю папку со сборкой...")

        def staged(counts):
            added, removed, same = counts
            finished("Черновик = копия папки: ＋{} ✕{}, без изменений {}. Проверь и нажми «Сохранить»".format(
                added, removed, same) if added or removed else "Папка и сборка уже одинаковые — менять нечего")

        run_in_background(tab, lambda: state["editor"].stage_folder(folder), staged, failed)

    def download_folder():
        if not ready():
            return
        target = filedialog.askdirectory(title="Куда сохранить моды сборки?", parent=tab)
        if not target:
            return
        set_busy("Скачиваю...")
        run_in_background(tab, lambda: state["editor"].download_all(target, say),
                          lambda count: finished("Моды ({}) сохранены в {}".format(count, target)), failed)

    # ----- «Сохранить» и «Отмена» -----

    def save():
        if not ready() or not pending():
            return
        editor = state["editor"]
        text = "Сохранить изменения в сборке «{}»?\n\n".format(pack_var.get())
        if editor.pending_add:
            text += "＋ добавить или заменить: {}\n".format(len(editor.pending_add))
        if editor.pending_remove:
            text += "✕ удалить: {}\n".format(len(editor.pending_remove))
            text += "".join("      •  " + p[len("mods/"):] + "\n" for p in sorted(editor.pending_remove)[:10])
            text += "      ...\n" if len(editor.pending_remove) > 10 else ""
        if editor.pending_optional:
            text += "✎ «можно выключить»: {}\n".format(len(editor.pending_optional))
        text += "\nИгроки получат изменения при следующем нажатии «Играть»."
        if not messagebox.askyesno("Сохранить", text, parent=tab):
            return
        set_busy("Сохраняю...")
        run_in_background(tab, lambda: editor.apply_pending(say), lambda r: finished("Сохранено на GitHub ✓"), save_failed)

    def cancel():
        if not ready() or not pending():
            return
        if messagebox.askyesno("Отмена", "Отменить все несохранённые изменения?", parent=tab):
            state["editor"].reset_pending()
            refresh()
            status.done("Изменения отменены", good=False)

    left = tk.Frame(bar, bg=BG)
    left.pack(side="left")
    right = tk.Frame(bar, bg=BG)
    right.pack(side="right")
    for parent, text, command, color, hover in [
            (left, "＋  Добавить моды", add, ACCENT, ACCENT_HOVER),
            (left, "⇄  Можно выключить", toggle_optional, TROUGH, TROUGH_HOVER),
            (left, "✕  Удалить", remove, DANGER, DANGER_HOVER),
            (right, "↓  Выгрузить папку", download_folder, TROUGH, TROUGH_HOVER),
            (right, "↑  Загрузить папку", upload_folder, TROUGH, TROUGH_HOVER)]:
        button = make_button(parent, text, command, color, hover)
        button.pack(side="left", padx=(0, 8) if parent is left else (8, 0))
        buttons.append(button)
    save_button = make_button(bottom, "✓  Сохранить", save, "#2f9e6e", "#41b884")
    save_button.pack(side="right", padx=(6, 10), pady=6)
    cancel_button = make_button(bottom, "Отмена", cancel, TROUGH, TROUGH_HOVER)
    cancel_button.pack(side="right", pady=6)

    # Правая кнопка мыши — меню; Delete — удалить
    menu = tk.Menu(tab, tearoff=0, bg=TROUGH, fg=FG, activebackground=ACCENT, activeforeground=WHITE,
                   font=("Segoe UI", 10))
    menu.add_command(label="Можно выключить / обязательный", command=toggle_optional)
    menu.add_command(label="Отменить изменение", command=undo_selected)
    menu.add_separator()
    menu.add_command(label="Удалить", command=remove)

    def popup(event):
        row = tree.identify_row(event.y)
        if row:
            if row not in tree.selection():
                tree.selection_set(row)
            menu.tk_popup(event.x_root, event.y_root)

    tree.bind("<Button-3>", popup)
    tree.bind("<Delete>", remove)
    tk.Label(tab, text="Подсказки: изменения видны цветом и уходят игрокам только после «Сохранить» · "
                       "щелчок по заголовку — сортировка · Ctrl/Shift — выделить несколько · правая кнопка мыши — меню",
             font=("Segoe UI", 8), bg=BG, fg=MUTED).pack(anchor="w", padx=14, pady=(0, 6))
    box.bind("<<ComboboxSelected>>", on_pack_change)
    poll()
    load_pack()
    return lambda: pending() > 0


# ---------- Вкладка «Игроки» ----------

def build_players_tab(tab, my_nick):
    state = {"players": [], "filter": "", "busy": False}

    top = tk.Frame(tab, bg=BG)
    top.pack(fill="x", padx=12, pady=(12, 8))
    search = make_search(top, lambda text: (state.update(filter=text), show_players()))
    search.pack(side="left")
    count_label = tk.Label(top, text="", font=("Segoe UI", 9), bg=BG, fg=MUTED)
    count_label.pack(side="right")

    table_frame, tree = make_table(tab, [("nick", "Ник", 380, True), ("role", "Роль", 200, True)])
    tree.configure(selectmode="browse")
    table_frame.pack(fill="both", expand=True, padx=12)
    bar = tk.Frame(tab, bg=BG)
    bar.pack(fill="x", padx=12, pady=(10, 4))
    status = StatusBar(tab)
    status.frame.pack(fill="x", padx=14, pady=(4, 10))
    buttons = []

    def show_players():
        tree.delete(*tree.get_children())
        players = [p for p in state["players"] if state["filter"] in p["nick"].lower()]
        for number, player in enumerate(players):
            tags = ["odd"] if number % 2 else []
            if player["admin"]:
                tags.append("admin")
            role = "★  Админ" if player["admin"] else "Игрок"
            if player["nick"].lower() == my_nick.lower():
                role += "  (это ты)"
            tree.insert("", "end", iid=player["nick"], tags=tags, values=(player["nick"], role))
        admins = sum(1 for p in state["players"] if p["admin"])
        count_label.config(text="Игроков: {} · админов: {}".format(len(state["players"]), admins))

    def set_busy(text):
        state["busy"] = True
        for button in buttons:
            button.config(state="disabled")
        status.busy(text)

    def set_free():
        state["busy"] = False
        for button in buttons:
            button.config(state="normal")

    def failed(error):
        set_free()
        status.error("Ошибка")
        messagebox.showerror("Игроки", str(error), parent=tab)

    def reload(text="Список загружен"):
        set_busy("Загружаю игроков...")

        def done(players):
            set_free()
            state["players"] = players
            show_players()
            status.done(text)

        run_in_background(tab, accounts.list_players, done, failed)

    def do(work, text):
        set_busy("Сохраняю...")
        run_in_background(tab, work, lambda r: reload(text), failed)

    def chosen():
        selection = tree.selection()
        if state["busy"]:
            return None
        if not selection:
            status.done("Сначала выдели игрока в таблице", good=False)
            return None
        return next(p for p in state["players"] if p["nick"] == selection[0])

    def create():
        if state["busy"]:
            return
        values = small_dialog(tab, "Новый аккаунт", [("Ник (латиница, цифры и _, 3–16 символов):", False, ""),
                                                     ("Пароль (хотя бы 4 символа):", True, "")], "Создать")
        if not values:
            return
        nick, password = values
        if not re.fullmatch(NICK_RULE, nick):
            messagebox.showwarning("Ник", "Ник должен быть 3–16 символов:\nлатинские буквы, цифры и _", parent=tab)
            return
        if len(password) < 4:
            messagebox.showwarning("Пароль", "Пароль должен быть хотя бы 4 символа", parent=tab)
            return
        do(lambda: accounts.register(nick, password), "Аккаунт " + nick + " создан")

    def toggle_admin(event=None):
        player = chosen()
        if player is None:
            return
        if player["admin"] and accounts.is_owner(player["nick"]):
            return   # у хозяина админа не снимаем — молча ничего не делаем
        if player["admin"] and player["nick"].lower() == my_nick.lower():
            status.done("Снять админа с самого себя нельзя", good=False)
            return
        make_admin = not player["admin"]
        question = ("Сделать {} админом?\nАдмину ещё понадобится файл с ключом администратора."
                    if make_admin else "Снять админа с {}?").format(player["nick"])
        if messagebox.askyesno("Админ", question, parent=tab):
            do(lambda: accounts.set_admin(player["nick"], make_admin),
               player["nick"] + (" теперь админ ★" if make_admin else " больше не админ"))

    def reset_password():
        player = chosen()
        if player is None:
            return
        if accounts.is_owner(player["nick"]) and not accounts.is_owner(my_nick):
            return   # пароль хозяина меняет только он сам — молча ничего не делаем
        values = small_dialog(tab, "Новый пароль", [("Новый пароль для " + player["nick"] + ":", True, "")], "Сохранить")
        if not values:
            return
        if len(values[0]) < 4:
            messagebox.showwarning("Пароль", "Пароль должен быть хотя бы 4 символа", parent=tab)
            return
        do(lambda: accounts.set_password(player["nick"], values[0], by_nick=my_nick),
           "Пароль " + player["nick"] + " изменён")

    def remove(event=None):
        player = chosen()
        if player is None:
            return
        if accounts.is_owner(player["nick"]):
            return   # аккаунт хозяина не удаляем — молча ничего не делаем
        if player["nick"].lower() == my_nick.lower():
            status.done("Удалить самого себя нельзя", good=False)
            return
        if messagebox.askyesno("Удалить аккаунт", "Удалить аккаунт {}?\nВойти под ним больше не получится.".format(
                player["nick"]), icon="warning", parent=tab):
            do(lambda: accounts.remove_player(player["nick"]), player["nick"] + " удалён")

    for text, command, color, hover in [("＋  Создать", create, ACCENT, ACCENT_HOVER),
                                        ("★  Админ", toggle_admin, TROUGH, TROUGH_HOVER),
                                        ("Сбросить пароль", reset_password, TROUGH, TROUGH_HOVER),
                                        ("✕  Удалить", remove, DANGER, DANGER_HOVER)]:
        button = make_button(bar, text, command, color, hover)
        button.pack(side="left", padx=(0, 8))
        buttons.append(button)

    def announcement():
        # «Объявление»: строка, которую все увидят в лаунчере (например «Сегодня в 20:00 играем в EPIC»).
        # Сначала в фоне узнаём текущее объявление, потом даём его поправить. Пустое — убрать.
        if state["busy"]:
            return
        set_busy("Загружаю объявление...")

        def loaded(current):
            set_free()
            status.done("")
            old = current["text"] if current else ""
            values = small_dialog(tab, "Объявление для всех",
                                  [("Текст (пусто — убрать объявление):", False, old)], "Сохранить")
            if values is None or values[0].strip() == old.strip():
                return
            text = values[0]
            do(lambda: accounts.set_announcement(text, my_nick),
               "Объявление сохранено — игроки увидят его в лаунчере" if text.strip() else "Объявление убрано")

        run_in_background(tab, accounts.get_announcement, loaded, failed)

    announce_button = make_button(bar, "📢  Объявление", announcement, TROUGH, TROUGH_HOVER)
    announce_button.pack(side="right")
    buttons.append(announce_button)

    menu = tk.Menu(tab, tearoff=0, bg=TROUGH, fg=FG, activebackground=ACCENT, activeforeground=WHITE,
                   font=("Segoe UI", 10))
    menu.add_command(label="Админ ★ / снять", command=toggle_admin)
    menu.add_command(label="Сбросить пароль", command=reset_password)
    menu.add_separator()
    menu.add_command(label="Удалить", command=remove)

    def popup(event):
        row = tree.identify_row(event.y)
        if row:
            tree.selection_set(row)
            menu.tk_popup(event.x_root, event.y_root)

    tree.bind("<Button-3>", popup)
    tree.bind("<Delete>", remove)
    reload()
