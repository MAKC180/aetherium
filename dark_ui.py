# dark_ui.py — тёмное оформление окон лаунчера:
#   1) тёмная шапка окна (полоса с названием и кнопками — □ ×) — Windows 10/11 умеют красить её сами;
#   2) свои тёмные окна сообщений вместо белых системных (messagebox);
#   3) полоска загрузки с процентами прямо на ней.

import ctypes
import tkinter as tk
from tkinter import messagebox, simpledialog

# Цвета — как в лаунчере
BG = "#0f1e3a"
PANEL = "#16284a"
FG = "#d6dde8"
MUTED = "#93a6c2"
WHITE = "#ffffff"
ACCENT = "#3b82d6"
ACCENT_HOVER = "#5596e0"
TROUGH = "#1f3560"
TROUGH_HOVER = "#2a4677"
FIELD = "#e3e9f2"
ICONS = {"info": ("ℹ", "#7cc4f5"), "warning": ("⚠", "#f0a030"), "error": ("✖", "#e2625a"),
         "question": ("?", "#7cc4f5")}

# ---------- 1) Тёмная шапка окна ----------

DWMWA_USE_IMMERSIVE_DARK_MODE = 20   # тёмная шапка (Windows 10 2004+ и 11)
DWMWA_CAPTION_COLOR = 35             # свой цвет шапки (только Windows 11)
DWMWA_TEXT_COLOR = 36                # цвет названия в шапке (только Windows 11)


def colorref(hex_color):
    # "#0f1e3a" -> число в порядке, который ждёт Windows (синий, зелёный, красный)
    r, g, b = int(hex_color[1:3], 16), int(hex_color[3:5], 16), int(hex_color[5:7], 16)
    return r | (g << 8) | (b << 16)


def dark_title_bar(window):
    # Красим шапку окна window (tk.Tk или tk.Toplevel). На старой Windows просто ничего не будет
    try:
        window.update_idletasks()
        hwnd = ctypes.windll.user32.GetParent(window.winfo_id())   # настоящее окно Windows вокруг tkinter
        dwm = ctypes.windll.dwmapi
        for attribute, value in ((DWMWA_USE_IMMERSIVE_DARK_MODE, 1), (DWMWA_CAPTION_COLOR, colorref(BG)),
                                 (DWMWA_TEXT_COLOR, colorref(FG))):
            number = ctypes.c_int(value)
            dwm.DwmSetWindowAttribute(hwnd, attribute, ctypes.byref(number), ctypes.sizeof(number))
    except Exception:
        pass


def enable_dark_title_bars(root):
    # Главное окно и все окна, которые откроются потом (Моды, Настройки, Админ-панель...)
    dark_title_bar(root)
    root.bind_class("Toplevel", "<Map>", lambda event: dark_title_bar(event.widget)
                    if isinstance(event.widget, tk.Toplevel) else None, add="+")


# ---------- Буфер обмена ----------

def copy_to_clipboard(widget, text):
    # Кладём текст в буфер обмена Windows «по-настоящему».
    # Если класть через tkinter, Windows берёт текст у лаунчера только в момент вставки —
    # и после перезапуска лаунчера вставлять было нечего. Поэтому пишем напрямую.
    try:
        user32, kernel32 = ctypes.windll.user32, ctypes.windll.kernel32
        kernel32.GlobalAlloc.restype = ctypes.c_void_p
        kernel32.GlobalLock.restype = ctypes.c_void_p
        kernel32.GlobalLock.argtypes = [ctypes.c_void_p]
        kernel32.GlobalUnlock.argtypes = [ctypes.c_void_p]
        user32.SetClipboardData.argtypes = [ctypes.c_uint, ctypes.c_void_p]
        data = (text + "\0").encode("utf-16-le")
        handle = kernel32.GlobalAlloc(0x0002, len(data))   # GMEM_MOVEABLE
        pointer = kernel32.GlobalLock(handle)
        ctypes.memmove(pointer, data, len(data))
        kernel32.GlobalUnlock(handle)
        if not user32.OpenClipboard(None):
            raise OSError("буфер обмена занят")
        try:
            user32.EmptyClipboard()
            user32.SetClipboardData(13, handle)   # 13 = CF_UNICODETEXT — текст
        finally:
            user32.CloseClipboard()
    except Exception:
        widget.clipboard_clear()   # не вышло — хотя бы по-старому
        widget.clipboard_append(text)
        widget.update()


# ---------- Ctrl+V и правый клик в полях ввода ----------
# tkinter узнаёт Ctrl+V по букве «v». При русской раскладке вместо неё приходит «м» —
# и вставка не работала. Поэтому смотрим на саму клавишу (её номер одинаков в любой раскладке).

KEY_ACTIONS = {86: "<<Paste>>", 67: "<<Copy>>", 88: "<<Cut>>", 65: "select_all"}   # V, C, X, A


def on_control_key(event):
    action = KEY_ACTIONS.get(event.keycode)
    if action is None or event.keysym.lower() in ("v", "c", "x", "a"):
        return None   # английская раскладка — tkinter справится сам
    if action == "select_all":
        try:
            event.widget.select_range(0, "end")
            event.widget.icursor("end")
        except (tk.TclError, AttributeError):
            pass
    else:
        event.widget.event_generate(action)
    return "break"


def show_edit_menu(event):
    # Правый клик по полю: Вырезать / Копировать / Вставить / Выделить всё
    widget = event.widget
    widget.focus_set()
    menu = tk.Menu(widget, tearoff=0, bg=TROUGH, fg=FG, activebackground=ACCENT, activeforeground=WHITE,
                   font=("Segoe UI", 10))
    menu.add_command(label="Вырезать", command=lambda: widget.event_generate("<<Cut>>"))
    menu.add_command(label="Копировать", command=lambda: widget.event_generate("<<Copy>>"))
    menu.add_command(label="Вставить", command=lambda: widget.event_generate("<<Paste>>"))
    menu.add_separator()
    menu.add_command(label="Выделить всё", command=lambda: (widget.select_range(0, "end"), widget.icursor("end")))
    menu.tk_popup(event.x_root, event.y_root)


def enable_edit_shortcuts(root):
    for widget_class in ("Entry", "TEntry"):
        root.bind_class(widget_class, "<Control-KeyPress>", on_control_key, add="+")
        root.bind_class(widget_class, "<Button-3>", show_edit_menu, add="+")


# ---------- 2) Тёмные окна сообщений ----------

def make_button(parent, text, command, primary=False):
    color, hover = (ACCENT, ACCENT_HOVER) if primary else (TROUGH, TROUGH_HOVER)
    button = tk.Button(parent, text=text, font=("Segoe UI", 10, "bold" if primary else "normal"), width=11,
                       bg=color, fg=WHITE, activebackground=hover, activeforeground=WHITE, relief="flat",
                       cursor="hand2", command=command)
    button.bind("<Enter>", lambda event: button.config(bg=hover))
    button.bind("<Leave>", lambda event: button.config(bg=color))
    return button


def pick_parent(parent):
    # Над каким окном показать сообщение: над переданным или над главным окном лаунчера
    parent = parent or tk._default_root
    return parent


def message_window(title, text, kind, buttons, parent=None, copy_button=False, entry=None):
    # Рисуем окно и ждём, пока игрок нажмёт кнопку.
    # buttons — [(надпись, что вернуть, главная ли)]; Enter — главная кнопка, Esc — последняя.
    # entry — {"show": "•"} — добавить поле ввода (для вопроса с ответом-текстом).
    parent = pick_parent(parent)
    dialog = tk.Toplevel(parent)
    dialog.title(title)
    dialog.configure(bg=BG)
    dialog.resizable(False, False)
    if parent is not None and parent.winfo_viewable():
        dialog.transient(parent)
    result = {"value": buttons[-1][1]}   # закрыли крестиком — как последняя кнопка («Нет», «Отмена»)

    body = tk.Frame(dialog, bg=BG)
    body.pack(fill="both", expand=True, padx=20, pady=(18, 8))
    symbol, color = ICONS.get(kind, ICONS["info"])
    tk.Label(body, text=symbol, font=("Segoe UI Symbol", 22, "bold"), bg=BG, fg=color).pack(side="left", anchor="n",
                                                                                           padx=(0, 14))
    text_frame = tk.Frame(body, bg=BG)
    text_frame.pack(side="left", fill="both", expand=True)
    tk.Label(text_frame, text=text, font=("Segoe UI", 10), bg=BG, fg=FG, justify="left", anchor="w",
             wraplength=460).pack(anchor="w")
    field = None
    if entry is not None:
        field = tk.Entry(text_frame, font=("Segoe UI", 11), show=entry.get("show", ""), bg=FIELD, relief="flat",
                         width=28)
        field.pack(anchor="w", pady=(10, 0), ipady=3)

    bar = tk.Frame(dialog, bg=BG)
    bar.pack(fill="x", padx=20, pady=(8, 16))

    def finish(value):
        if field is not None:
            value = field.get() if value else None
        result["value"] = value
        dialog.destroy()

    if copy_button:
        def copy_text():
            copy_to_clipboard(dialog, title + "\n\n" + text)
            copy.config(text="Скопировано ✓")

        copy = tk.Button(bar, text="Скопировать текст", font=("Segoe UI", 9), bg=BG, fg=MUTED,
                         activebackground=BG, activeforeground=WHITE, relief="flat", cursor="hand2",
                         bd=0, command=copy_text)
        copy.pack(side="left")
    main_value = None
    for label, value, primary in reversed(buttons):
        make_button(bar, label, lambda value=value: finish(value), primary).pack(side="right", padx=(8, 0))
        if primary:
            main_value = value
    if main_value is None:
        main_value = buttons[0][1]
    dialog.bind("<Return>", lambda event: finish(main_value))
    dialog.bind("<Escape>", lambda event: finish(buttons[-1][1]))
    dialog.protocol("WM_DELETE_WINDOW", lambda: finish(buttons[-1][1]))

    # По центру над окном-хозяином (или по центру экрана, если оно спрятано)
    dialog.update_idletasks()
    width, height = dialog.winfo_reqwidth(), dialog.winfo_reqheight()
    if parent is not None and parent.winfo_viewable():
        x = parent.winfo_rootx() + (parent.winfo_width() - width) // 2
        y = parent.winfo_rooty() + (parent.winfo_height() - height) // 3
    else:
        x = (dialog.winfo_screenwidth() - width) // 2
        y = (dialog.winfo_screenheight() - height) // 3
    dialog.geometry("+{}+{}".format(max(x, 0), max(y, 0)))
    dark_title_bar(dialog)
    dialog.lift()
    dialog.focus_force()
    if field is not None:
        field.focus_set()
    try:
        dialog.grab_set()
    except tk.TclError:
        pass
    dialog.wait_window()
    return result["value"]


# Те же имена и порядок аргументов, что у tkinter.messagebox — чтобы заменить их везде сразу

def showinfo(title=None, message=None, **options):
    message_window(title, message, "info", [("OK", "ok", True)], options.get("parent"))
    return "ok"


def showwarning(title=None, message=None, **options):
    message_window(title, message, "warning", [("OK", "ok", True)], options.get("parent"))
    return "ok"


def showerror(title=None, message=None, **options):
    message_window(title, message, "error", [("OK", "ok", True)], options.get("parent"), copy_button=True)
    return "ok"


def askyesno(title=None, message=None, **options):
    kind = options.get("icon", "question")
    return message_window(title, message, kind, [("Да", True, True), ("Нет", False, False)],
                          options.get("parent"), copy_button=(kind in ("warning", "error")))


def askokcancel(title=None, message=None, **options):
    return message_window(title, message, options.get("icon", "question"),
                          [("OK", True, True), ("Отмена", False, False)], options.get("parent"))


def askstring(title, prompt, **options):
    # Как simpledialog.askstring: вернуть текст или None, если нажали «Отмена»
    return message_window(title, prompt, "question", [("OK", True, True), ("Отмена", False, False)],
                          options.get("parent"), entry={"show": options.get("show", "")})


def install_dark_messages():
    # Подменяем белые системные окна сообщений нашими — во всех частях лаунчера сразу
    for name in ("showinfo", "showwarning", "showerror", "askyesno", "askokcancel"):
        setattr(messagebox, name, globals()[name])
    simpledialog.askstring = askstring


# ---------- 3) Полоска загрузки с процентами ----------

class PercentBar:
    # Полоска как ttk.Progressbar (config(maximum=...), bar["value"] = ...), но с процентами посередине
    def __init__(self, parent, bg=TROUGH, fill=ACCENT, text_color=WHITE):
        self.canvas = tk.Canvas(parent, bg=bg, highlightthickness=0, bd=0)
        self.fill_color = fill
        self.maximum = 1
        self.value = 0
        self.bar = self.canvas.create_rectangle(0, 0, 0, 0, fill=fill, width=0)
        self.text = self.canvas.create_text(0, 0, text="", fill=text_color, font=("Segoe UI", 8, "bold"))
        self.canvas.bind("<Configure>", lambda event: self.redraw())

    def place(self, **options):
        self.canvas.place(**options)

    def config(self, maximum=None, **options):
        if maximum is not None:
            self.maximum = max(maximum, 1)
        self.redraw()

    configure = config

    def __setitem__(self, key, value):
        if key == "value":
            self.value = value
            self.redraw()

    def __getitem__(self, key):
        return self.value if key == "value" else self.maximum

    def redraw(self):
        width, height = self.canvas.winfo_width(), self.canvas.winfo_height()
        share = min(max(self.value / self.maximum, 0), 1)
        self.canvas.coords(self.bar, 0, 0, int(width * share), height)
        # Проценты показываем, только пока что-то идёт (0 % — полоска пустая и без надписи)
        self.canvas.itemconfig(self.text, text="{} %".format(int(share * 100)) if self.value > 0 else "")
        self.canvas.coords(self.text, width // 2, height // 2)
