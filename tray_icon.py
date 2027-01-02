# tray_icon.py — значок лаунчера у часов, пока идёт игра (как у Discord).
# Окно лаунчера прячется, а у часов появляется лиса. Клик по ней — показать лаунчер.
# Значок работает в своём потоке, поэтому окно лаунчера он не трогает сам —
# только зовёт on_show (лаунчер кладёт сообщение в свой «почтовый ящик»).

try:
    import pystray                 # библиотека для значка у часов
    from PIL import Image
except ImportError:                # нет библиотеки — просто обходимся без значка
    pystray = None


class TrayIcon:
    def __init__(self, picture_path, on_show):
        self.picture_path = picture_path
        self.on_show = on_show
        self.icon = None

    def show(self, tooltip):
        # Показать значок у часов (tooltip — надпись при наведении мыши)
        if pystray is None or self.icon is not None:
            return
        try:
            image = Image.open(self.picture_path)
            menu = pystray.Menu(pystray.MenuItem("Показать лаунчер", lambda icon, item: self.on_show(),
                                                 default=True))   # default — по обычному клику
            self.icon = pystray.Icon("Aetherium", image, tooltip, menu)
            self.icon.run_detached()
        except Exception:
            self.icon = None   # значок не получился — не страшно, игра всё равно идёт

    def hide(self):
        if self.icon is not None:
            try:
                self.icon.stop()
            except Exception:
                pass
            self.icon = None
