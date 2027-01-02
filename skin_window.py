# skin_window.py — окно «Мой скин»: человечек спереди и сзади, история прошлых скинов,
# «Загрузить скин…», «Скачать скин», «Убрать скин». Вся работа с интернетом — в фоне.

import time
import tkinter as tk
from tkinter import filedialog, messagebox
from PIL import ImageTk

import skins
import accounts
from admin_panel import run_in_background, BG, PANEL, FG, MUTED, WHITE, ACCENT, ACCENT_HOVER, TROUGH, \
    TROUGH_HOVER, DANGER, DANGER_HOVER


def button(parent, text, command, color=TROUGH, hover=TROUGH_HOVER, bold=False):
    b = tk.Button(parent, text=text, font=("Segoe UI", 10, "bold" if bold else "normal"), bg=color, fg=WHITE,
                  activebackground=hover, activeforeground=WHITE, relief="flat", cursor="hand2", padx=12,
                  command=command)
    b.bind("<Enter>", lambda event: b.config(bg=hover) if str(b["state"]) == "normal" else None)
    b.bind("<Leave>", lambda event: b.config(bg=color))
    return b


def open_skin_window(parent, nick, get_password, game_dirs, cache_dir, on_changed):
    # nick — чей скин; get_password() — пароль из окна лаунчера (нужен, чтобы поменять скин);
    # game_dirs — папки наших сборок (туда кладём свой скин, чтобы видеть его сразу);
    # cache_dir — куда складывать скачанные картинки; on_changed() — скин поменялся (обновить голову)
    window = tk.Toplevel(parent)
    window.title("Мой скин — " + nick)
    window.configure(bg=BG)
    window.resizable(False, False)
    window.transient(parent)
    window.geometry("640x470+{}+{}".format(parent.winfo_rootx() + 16, parent.winfo_rooty() + 10))

    state = {"current": None, "history": [], "shown": None, "pending": None, "busy": False}
    images = []   # картинки нужно где-то держать, иначе tkinter их потеряет

    # --- Слева: человечек ---
    left = tk.Frame(window, bg=BG)
    left.pack(side="left", fill="y", padx=(20, 10), pady=16)
    title = tk.Label(left, text="Загружаю скин...", font=("Segoe UI", 12, "bold"), bg=BG, fg=FG)
    title.pack(anchor="w")
    figures = tk.Frame(left, bg=PANEL)
    figures.pack(pady=(8, 6))
    front_label = tk.Label(figures, bg=PANEL)
    front_label.pack(side="left", padx=14, pady=14)
    back_label = tk.Label(figures, bg=PANEL)
    back_label.pack(side="left", padx=14, pady=14)
    slim_var = tk.BooleanVar(value=False)
    slim_check = tk.Checkbutton(left, text="Тонкие руки", variable=slim_var, font=("Segoe UI", 9),
                                bg=BG, fg=FG, selectcolor=BG, activebackground=BG, activeforeground=FG,
                                command=lambda: draw(state["shown"]))
    slim_check.pack(anchor="w")
    info = tk.Label(left, text="", font=("Segoe UI", 9), bg=BG, fg=MUTED, justify="left", wraplength=300)
    info.pack(anchor="w", pady=(4, 0))

    buttons = tk.Frame(left, bg=BG)
    buttons.pack(anchor="w", pady=(10, 0))
    pending_buttons = tk.Frame(left, bg=BG)

    # --- Справа: история ---
    right = tk.Frame(window, bg=BG)
    right.pack(side="left", fill="both", expand=True, padx=(10, 20), pady=16)
    tk.Label(right, text="История скинов", font=("Segoe UI", 12, "bold"), bg=BG, fg=FG).pack(anchor="w")
    history_frame = tk.Frame(right, bg=BG)
    history_frame.pack(fill="both", expand=True, pady=(8, 0))

    def draw(data):
        # Рисуем человечка (data — картинка скина или None — обычный скин)
        state["shown"] = data
        if data is None:
            front_label.config(image="", text="Обычный скин\nMinecraft", font=("Segoe UI", 10), fg=MUTED,
                               width=16, height=14)
            back_label.config(image="", text="", width=1)
            return
        front = ImageTk.PhotoImage(skins.body_image(data, slim_var.get(), scale=7))
        back = ImageTk.PhotoImage(skins.body_image(data, slim_var.get(), back=True, scale=7))
        front_label.image, back_label.image = front, back   # держим картинки, иначе tkinter их потеряет
        front_label.config(image=front, text="", width=0, height=0)
        back_label.config(image=back, text="", width=0)

    def set_busy(busy, text=""):
        state["busy"] = busy
        for child in list(buttons.winfo_children()) + list(pending_buttons.winfo_children()):
            child.config(state="disabled" if busy else "normal")
        if text:
            info.config(text=text, fg=MUTED)

    def show_history():
        for child in history_frame.winfo_children():
            child.destroy()
        items = state["history"]
        if not items:
            tk.Label(history_frame, text="Пока пусто. Когда поменяешь скин,\nпрошлый появится здесь.",
                     font=("Segoe UI", 9), bg=BG, fg=MUTED, justify="left").pack(anchor="w")
            return
        for item in items:
            row = tk.Frame(history_frame, bg=PANEL)
            row.pack(fill="x", pady=2)
            head = tk.Label(row, bg=PANEL, width=4)
            head.pack(side="left", padx=6, pady=4)
            when = time.strftime("%d.%m.%Y %H:%M", time.localtime(item.get("time", 0)))
            tk.Label(row, text=when + ("  · тонкие руки" if item.get("slim") else ""), font=("Segoe UI", 9),
                     bg=PANEL, fg=FG).pack(side="left")
            button(row, "Поставить", lambda item=item: use_history(item)).pack(side="right", padx=6, pady=4)
            row.bind("<Button-1>", lambda event, item=item: preview_history(item))
            load_head(item, head)

    def load_head(item, label):
        def done(data):
            if data and label.winfo_exists():
                picture = ImageTk.PhotoImage(skins.head_image(data, 28))
                images.append(picture)
                label.config(image=picture, width=0)
        run_in_background(window, lambda: skins.load_picture(item["file"], cache_dir), done, lambda error: None)

    def preview_history(item):
        run_in_background(window, lambda: skins.load_picture(item["file"], cache_dir),
                          lambda data: (slim_var.set(bool(item.get("slim"))), draw(data)), lambda error: None)

    # --- Загрузка данных ---
    def load():
        entry = skins.skin_entry(nick)
        data = skins.load_picture(entry["file"], cache_dir) if entry else None
        return entry, data, skins.load_history(nick)

    def loaded(result):
        entry, data, history = result
        state["current"], state["history"] = (entry, data), history
        slim_var.set(bool(entry and entry.get("slim")))
        title.config(text="Твой скин" if data else "Скина пока нет")
        draw(data)
        show_history()
        set_busy(False)

    def load_failed(error):
        title.config(text="Скин не загрузился")
        info.config(text="Нет связи с сервером скинов: " + str(error)[:120], fg="#f0a030")
        draw(None)
        set_busy(False)

    # --- Поменять скин ---
    def apply(data, slim, done_text):
        # Ставим скин: у себя (в папки сборок) сразу, для всех — через GitHub
        password = get_password()
        if not password:
            messagebox.showwarning("Скин", "Впиши пароль в окне лаунчера — он нужен, чтобы поменять скин",
                                   parent=window)
            return
        set_busy(True, "Сохраняю скин...")

        def work():
            if accounts.check_login(nick, password) is None:
                raise RuntimeError("Неверный ник или пароль в окне лаунчера")
            if data:
                skins.save_local(data, slim, game_dirs)
            else:
                skins.remove_local(game_dirs)
            try:
                skins.publish(nick, data, slim)
                return True
            except PermissionError:
                return False   # у себя скин уже стоит, а отправить другим пока нельзя

        def finished(sent):
            state["pending"] = None
            pending_buttons.pack_forget()
            buttons.pack(anchor="w", pady=(10, 0))
            if sent:
                info.config(text=done_text + " Друзья увидят его в течение нескольких минут.", fg="#4cc35e")
            else:
                info.config(text=done_text + " Пока только у тебя: отправка скинов другим ещё не настроена.",
                            fg="#f0a030")
            on_changed()
            run_in_background(window, load, loaded, load_failed)

        def failed(error):
            set_busy(False)
            info.config(text=str(error), fg="#e2625a")

        run_in_background(window, work, finished, failed)

    def choose_file():
        path = filedialog.askopenfilename(parent=window, title="Картинка скина (PNG 64×64)",
                                          filetypes=[("Скин Minecraft", "*.png"), ("Все файлы", "*.*")])
        if not path:
            return
        with open(path, "rb") as f:
            data = f.read()
        problem = skins.check_skin(data)
        if problem:
            messagebox.showwarning("Скин", problem, parent=window)
            return
        state["pending"] = data
        slim_var.set(skins.guess_slim(data))
        draw(data)
        title.config(text="Новый скин")
        info.config(text="")
        buttons.pack_forget()
        pending_buttons.pack(anchor="w", pady=(10, 0))

    def confirm_pending():
        apply(state["pending"], slim_var.get(), "Скин поставлен.")

    def cancel_pending():
        state["pending"] = None
        pending_buttons.pack_forget()
        buttons.pack(anchor="w", pady=(10, 0))
        entry, data = state["current"] or (None, None)
        slim_var.set(bool(entry and entry.get("slim")))
        title.config(text="Твой скин" if data else "Скина пока нет")
        info.config(text="")
        draw(data)

    def use_history(item):
        def got(data):
            apply(data, bool(item.get("slim")), "Вернул прошлый скин.")
        run_in_background(window, lambda: skins.load_picture(item["file"], cache_dir), got,
                          lambda error: info.config(text="Картинка не скачалась: " + str(error), fg="#e2625a"))

    def download():
        data = state["shown"]
        if not data:
            messagebox.showinfo("Скин", "Скачивать нечего: у тебя обычный скин", parent=window)
            return
        path = filedialog.asksaveasfilename(parent=window, title="Сохранить скин", defaultextension=".png",
                                            initialfile=nick + "_skin.png", filetypes=[("Картинка PNG", "*.png")])
        if path:
            with open(path, "wb") as f:
                f.write(data)
            info.config(text="Сохранено: " + path, fg="#4cc35e")

    def remove():
        if state["current"] and state["current"][1] and messagebox.askyesno(
                "Убрать скин", "Убрать скин и вернуть обычный?\nОн останется в истории.", parent=window):
            apply(None, False, "Скин убран.")

    button(buttons, "Загрузить скин…", choose_file, ACCENT, ACCENT_HOVER, bold=True).pack(side="left")
    button(buttons, "Скачать", download).pack(side="left", padx=8)
    button(buttons, "Убрать", remove, DANGER, DANGER_HOVER).pack(side="left")
    button(pending_buttons, "✓ Поставить этот скин", confirm_pending, ACCENT, ACCENT_HOVER, bold=True).pack(side="left")
    button(pending_buttons, "Отмена", cancel_pending).pack(side="left", padx=8)

    draw(None)
    set_busy(True)
    run_in_background(window, load, loaded, load_failed)
    window.bind("<Escape>", lambda event: window.destroy())
    return window
