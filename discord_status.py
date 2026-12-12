# discord_status.py — статус «Играет в Aetherium» в Discord, пока запущена игра.
# Лаунчер говорит программе Discord на этом же компьютере: «покажи такой-то статус».
# Если Discord не запущен — просто ничего не показываем, игре это не мешает.

import time
import asyncio
from pypresence import Presence   # готовая библиотека для статуса в Discord

# Номер нашего «приложения» на discord.com/developers (Application ID). Он не секретный.
CLIENT_ID = "1576472854952673381"


def show_playing(pack_name="TerraSouth Arkaim"):
    # Включаем статус. Возвращаем «подключение» — его нужно потом передать в hide().
    try:
        # Библиотеке нужен свой «цикл событий» (asyncio), потому что мы работаем не в главном потоке
        connection = Presence(CLIENT_ID, loop=asyncio.new_event_loop())
        connection.connect()
        connection.update(
            details=pack_name,                  # первая строчка под названием: какая сборка
            state="Minecraft 1.21.1",           # вторая строчка
            large_image="logo",                 # картинка, загруженная в Discord под именем logo
            large_text="Aetherium",             # подсказка при наведении на картинку
            start=int(time.time()),             # с этого момента Discord считает «играет 15 мин»
        )
        return connection
    except Exception:
        return None   # Discord не запущен или не ответил — статус не показываем


def hide(connection):
    # Игра закрыта — убираем статус
    if connection is None:
        return
    try:
        connection.clear()
        connection.close()
    except Exception:
        pass
