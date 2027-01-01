# radmin_embed.py — встраиваем плашку Radmin VPN (кнопка ON, имя, IP, «В сети») в окно лаунчера.
# Как это работает: настоящее окно Radmin «пересаживается» внутрь маленькой рамки лаунчера
# и сдвигается так, что в рамке видна только плашка. Кнопки в ней — настоящие кнопки Radmin.

import os
import ctypes
import ctypes.wintypes as wintypes
import subprocess
import time

user32 = ctypes.windll.user32

# Где обычно стоит Radmin VPN
RADMIN_EXE = r"C:\Program Files (x86)\Radmin VPN\RvRvpnGui.exe"

# Где в окне Radmin лежит плашка (при масштабе экрана 100%): x, y, ширина, высота
PLATE_X, PLATE_Y, PLATE_W, PLATE_H = 11, 61, 253, 104

# Обычный размер окна Radmin. Плашка стоит на месте только при таком размере:
# если окно Radmin растянуть или сжать, плашка тоже меняется и в рамке видно лишнее.
# Поэтому внутри лаунчера всегда ставим окну этот размер (при закрытии вернём прежний).
RADMIN_W, RADMIN_H = 275, 426

# Константы Windows для стиля окна
GWL_STYLE = -16
WS_CHILD = 0x40000000
WS_POPUP = 0x80000000
WS_CAPTION = 0x00C00000
WS_THICKFRAME = 0x00040000
WS_SYSMENU = 0x00080000
WS_MINIMIZEBOX = 0x00020000
WS_MAXIMIZEBOX = 0x00010000
SWP_NOZORDER = 0x0004
SWP_FRAMECHANGED = 0x0020
SWP_SHOWWINDOW = 0x0040
SWP_NOACTIVATE = 0x0010
SW_SHOW = 5
SW_RESTORE = 9   # развернуть свёрнутое окно (или вернуть из «во весь экран»)
WM_SYSCOMMAND = 0x0112   # команда окну, как от его кнопок в углу
SC_MINIMIZE = 0xF020     # «свернуть»

EnumWindowsProc = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
user32.GetWindowLongW.restype = ctypes.c_long
user32.SetWindowLongW.restype = ctypes.c_long
user32.SetParent.restype = wintypes.HWND
user32.SetParent.argtypes = [wintypes.HWND, wintypes.HWND]
user32.GetParent.restype = wintypes.HWND


def is_installed():
    return os.path.exists(RADMIN_EXE)


def start_radmin():
    # Запускаем Radmin VPN (если он уже запущен, он просто покажет своё окно)
    subprocess.Popen([RADMIN_EXE])


def window_text(hwnd):
    buffer = ctypes.create_unicode_buffer(256)
    user32.GetWindowTextW(hwnd, buffer, 256)
    return buffer.value


def window_class(hwnd):
    buffer = ctypes.create_unicode_buffer(256)
    user32.GetClassNameW(hwnd, buffer, 256)
    return buffer.value


def find_radmin_window(parent=None):
    # Ищем главное окно Radmin VPN: заголовок «Radmin VPN», класс окна Qt ...QWindowIcon.
    # parent — если окно уже пересажено к нам, ищем среди «детей» рамки
    found = []

    def check(hwnd, lparam):
        if window_text(hwnd) == "Radmin VPN" and window_class(hwnd).endswith("QWindowIcon"):
            found.append(hwnd)
        return True

    callback = EnumWindowsProc(check)
    if parent:
        user32.EnumChildWindows(parent, callback, 0)
    if not found:
        user32.EnumWindows(callback, 0)
    return found[0] if found else None


class RadminPlate:
    # Держит окно Radmin внутри рамки frame (tkinter Frame размером с плашку)

    def __init__(self, frame):
        self.frame = frame
        self.hwnd = None        # окно Radmin, которое сейчас у нас
        self.old_style = None   # каким был стиль окна — чтобы вернуть при закрытии
        self.old_rect = None    # где окно было на экране
        self.detached = False   # True — Radmin открыт отдельным окном (кнопка «Открыть Radmin»)
        self.last_start = 0     # когда последний раз просили Radmin открыть окно (не чаще раза в 5 с)
        self.start_tries = 0    # сколько раз подряд просили и не дождались окна
        self.gave_up = False    # True — 3 раза не вышло: больше сами Radmin не запускаем
        self.paused = False     # True — идёт игра: Radmin отдан обратно и живёт у часов

    def attach(self):
        # Пересаживаем окно Radmin в рамку. Возвращает True, если получилось
        container = self.frame.winfo_id()
        hwnd = find_radmin_window(container)
        if not hwnd or (not user32.IsWindowVisible(hwnd) and user32.GetParent(hwnd) != container):
            # Radmin не запущен или спрятан у часов. Показывать спрятанное окно самим нельзя:
            # Radmin «не знает», что его показали, и ничего не рисует — остаётся пустой серый
            # прямоугольник. Поэтому просим сам Radmin открыть окно (запускаем его ещё раз) и ждём.
            # Не больше 3 раз: если окно так и не нашлось (например, Radmin на другом языке),
            # не дёргаем Radmin каждые 5 секунд, пока открыт лаунчер.
            if not self.gave_up and time.time() - self.last_start > 5:
                if self.start_tries >= 3:
                    self.gave_up = True
                else:
                    self.start_tries += 1
                    self.last_start = time.time()
                    start_radmin()
            return False
        self.start_tries = 0
        self.gave_up = False
        if hwnd != self.hwnd:
            # Новое окно (первый раз или Radmin перезапустили) — запоминаем, каким оно было.
            # Свёрнутое окно сначала разворачиваем: иначе Windows отдаёт крошечный размер
            # 160x28, и плашка оставалась пустой, пока Radmin не развернут руками
            if user32.IsIconic(hwnd) or user32.IsZoomed(hwnd):
                user32.ShowWindow(hwnd, SW_RESTORE)
            self.hwnd = hwnd
            self.old_style = user32.GetWindowLongW(hwnd, GWL_STYLE)
            rect = wintypes.RECT()
            user32.GetWindowRect(hwnd, ctypes.byref(rect))
            self.old_rect = (rect.left, rect.top, rect.right - rect.left, rect.bottom - rect.top)
        # Убираем рамку и заголовок, делаем окно «дочерним»
        style = (self.old_style & 0xFFFFFFFF) & ~(WS_POPUP | WS_CAPTION | WS_THICKFRAME | WS_SYSMENU |
                                                  WS_MINIMIZEBOX | WS_MAXIMIZEBOX)
        style |= WS_CHILD
        if style >= 0x80000000:
            style -= 0x100000000   # Windows хранит стиль как число со знаком
        user32.SetWindowLongW(hwnd, GWL_STYLE, style)
        user32.SetParent(hwnd, container)
        self.place()
        user32.ShowWindow(hwnd, SW_SHOW)
        return True

    def place(self):
        # Ставим окну Radmin обычный размер и сдвигаем так, чтобы в рамке была видна только плашка
        user32.SetWindowPos(self.hwnd, 0, -PLATE_X, -PLATE_Y, RADMIN_W, RADMIN_H,
                            SWP_NOZORDER | SWP_FRAMECHANGED | SWP_SHOWWINDOW)

    def is_attached(self):
        # Окно Radmin всё ещё у нас и на своём месте?
        if not self.hwnd or not user32.IsWindow(self.hwnd):
            return False
        return user32.GetParent(self.hwnd) == self.frame.winfo_id()

    def keep(self):
        # Вызываем раз в полсекунды: если Radmin сдвинул себя или открылся заново — возвращаем
        if self.paused:
            return True   # идёт игра — Radmin не трогаем
        if self.detached:
            # Radmin открыт отдельно: не трогаем, пока его окно видно.
            # Закрыли крестиком (Radmin прячется к часам) — забираем обратно в плашку.
            if self.hwnd and user32.IsWindow(self.hwnd) and user32.IsWindowVisible(self.hwnd):
                return True
            self.detached = False
            self.hwnd = None
        if self.is_attached():
            rect = wintypes.RECT()
            user32.GetWindowRect(self.hwnd, ctypes.byref(rect))
            point = wintypes.POINT(rect.left, rect.top)
            user32.ScreenToClient(self.frame.winfo_id(), ctypes.byref(point))
            size = (rect.right - rect.left, rect.bottom - rect.top)
            if (point.x, point.y) != (-PLATE_X, -PLATE_Y) or size != (RADMIN_W, RADMIN_H):
                self.place()
            return True
        return self.attach()

    def release(self, x=None, y=None, activate=True):
        # Отдаём окно Radmin обратно обычным окном (лаунчер закрывается или нажали «Открыть Radmin»).
        # x, y — куда поставить окно на экране; если не сказали — туда, где оно было раньше.
        # activate=False — не выводить окно на передний план (его сразу свернут)
        if self.detached or not self.hwnd or not user32.IsWindow(self.hwnd):
            return
        user32.SetParent(self.hwnd, None)
        user32.SetWindowLongW(self.hwnd, GWL_STYLE, self.old_style)
        old_x, old_y, width, height = self.old_rect
        if x is None:
            x, y = old_x, old_y
        flags = SWP_NOZORDER | SWP_FRAMECHANGED | SWP_SHOWWINDOW
        if not activate:
            flags |= SWP_NOACTIVATE
        user32.SetWindowPos(self.hwnd, 0, x, y, width, height, flags)
        if activate:
            user32.SetForegroundWindow(self.hwnd)
        self.hwnd = None

    def open_separately(self, x, y):
        # Кнопка «Открыть Radmin»: показываем окно Radmin целиком в точке x, y экрана
        hwnd = self.hwnd
        self.release(x, y)
        self.hwnd = hwnd        # помним окно, чтобы заметить, когда его закроют
        self.detached = True

    def park(self):
        # Игра запускается, лаунчер прячется. Встроенный Radmin спрятался бы вместе с ним,
        # и открыть его значком у часов было бы нельзя. Поэтому отдаём окно Radmin обратно
        # и сворачиваем его на панель задач — так, как будто нажали его кнопку «свернуть».
        # Окно остаётся живым: его можно открыть с панели задач или значком у часов,
        # а после игры лаунчер сразу заберёт его обратно в плашку. Сеть не отключается.
        self.paused = True
        hwnd = self.hwnd
        if not self.detached and hwnd and user32.IsWindow(hwnd):
            self.release(activate=False)
            user32.PostMessageW(hwnd, WM_SYSCOMMAND, SC_MINIMIZE, 0)

    def unpark(self):
        # Игра закрыта, лаунчер снова виден — забираем Radmin в плашку (при следующем keep)
        self.paused = False
        self.detached = False
        self.hwnd = None
        self.start_tries = 0
        self.gave_up = False

    def bring_back(self):
        # Вернуть Radmin в плашку сразу (не дожидаясь, пока его закроют)
        if self.detached:
            self.detached = False
            self.hwnd = None
            self.attach()
