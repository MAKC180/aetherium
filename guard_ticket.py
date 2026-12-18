# guard_ticket.py — «пропуск» на сервер для мода Aetherium Guard.
# Лаунчер выдаёт его игре после проверки ника и пароля. Сервер с модом Aetherium Guard
# проверяет пропуск и пускает только тех, у кого он правильный, — то есть игравших через лаунчер.
#
# Пропуск: "ник|время|подпись". Подпись — HMAC-SHA256 от "ник|время" секретным ключом
# (файл guard_secret.txt; такой же ключ лежит на сервере в config/aetherium_guard_secret.txt).

import os
import sys
import hmac
import time
import hashlib

SECRET_FILE_NAME = "guard_secret.txt"


def read_secret():
    # В Aetherium.exe ключ лежит во временной папке программы (sys._MEIPASS),
    # а при запуске launcher.py — рядом с кодом. Нет файла — None.
    folder = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
    try:
        with open(os.path.join(folder, SECRET_FILE_NAME), "r", encoding="utf-8") as f:
            return f.read().strip() or None
    except OSError:
        return None


def make_ticket(nickname):
    # Пропуск для ника. Если ключа нет — пустая строка (на сервер с охранником тогда не пустят).
    secret = read_secret()
    if secret is None:
        return ""
    message = nickname + "|" + str(int(time.time()))
    signature = hmac.new(secret.encode("utf-8"), message.encode("utf-8"), hashlib.sha256).hexdigest()
    return message + "|" + signature
