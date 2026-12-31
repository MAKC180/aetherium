# radmin_embed.py — встраиваем плашку Radmin VPN (кнопка ON, имя, IP, «В сети») в окно лаунчера.
# Как это работает: настоящее окно Radmin «пересаживается» внутрь маленькой рамки лаунчера
# и сдвигается так, что в рамке видна только плашка. Кнопки в ней — настоящие кнопки Radmin.

import os
import ctypes
import ctypes.wintypes as wintypes
import subprocess

user32 = ctypes.windll.user32

# Где обычно стоит Radmin VPN
RADMIN_EXE = r"C:\Program Files (x86)\Radmin VPN\RvRvpnGui.exe"

# Где в окне Radmin лежит плашка (при масштабе экрана 100%): x, y, ширина, высота
PLATE_X, PLATE_Y, PLATE_W, PLATE_H = 11, 61, 253, 104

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
SW_SHOW = 5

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

    def attach(self):
        # Пересаживаем окно Radmin в рамку. Возвращает True, если получилось
        container = self.frame.winfo_id()
        hwnd = find_radmin_window(container)
        if not hwnd:
            return False
        if hwnd != self.hwnd:
            # Новое окно (первый раз или Radmin перезапустили) — запоминаем, каким оно было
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
        # Сдвигаем окно Radmin так, чтобы в рамке была видна только плашка
        width, height = self.old_rect[2], self.old_rect[3]
        user32.SetWindowPos(self.hwnd, 0, -PLATE_X, -PLATE_Y, width, height,
                            SWP_NOZORDER | SWP_FRAMECHANGED | SWP_SHOWWINDOW)

    def is_attached(self):
        # Окно Radmin всё ещё у нас и на своём месте?
        if not self.hwnd or not user32.IsWindow(self.hwnd):
            return False
        return user32.GetParent(self.hwnd) == self.frame.winfo_id()

    def keep(self):
        # Вызываем раз в полсекунды: если Radmin сдвинул себя или открылся заново — возвращаем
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
            if (point.x, point.y) != (-PLATE_X, -PLATE_Y):
                self.place()
            return True
        return self.attach()

    def release(self, x=None, y=None):
        # Отдаём окно Radmin обратно обычным окном (лаунчер закрывается или нажали «Открыть Radmin»).
        # x, y — куда поставить окно на экране; если не сказали — туда, где оно было раньше
        if self.detached or not self.hwnd or not user32.IsWindow(self.hwnd):
            return
        user32.SetParent(self.hwnd, None)
        user32.SetWindowLongW(self.hwnd, GWL_STYLE, self.old_style)
        old_x, old_y, width, height = self.old_rect
        if x is None:
            x, y = old_x, old_y
        user32.SetWindowPos(self.hwnd, 0, x, y, width, height, SWP_NOZORDER | SWP_FRAMECHANGED | SWP_SHOWWINDOW)
        user32.SetForegroundWindow(self.hwnd)
        self.hwnd = None

    def open_separately(self, x, y):
        # Кнопка «Открыть Radmin»: показываем окно Radmin целиком в точке x, y экрана
        hwnd = self.hwnd
        self.release(x, y)
        self.hwnd = hwnd        # помним окно, чтобы заметить, когда его закроют
        self.detached = True

    def bring_back(self):
        # Вернуть Radmin в плашку сразу (не дожидаясь, пока его закроют)
        if self.detached:
            self.detached = False
            self.hwnd = None
            self.attach()
