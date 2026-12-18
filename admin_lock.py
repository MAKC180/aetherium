# admin_lock.py — пароль администратора для «Моих модов».
# Свои моды работают только на компьютере, где один раз ввели пароль администратора.
#
# Самого пароля здесь нет. Есть только «соль» и «проверка»:
#   ключ     = PBKDF2(пароль, соль)  — медленный «отпечаток» пароля;
#   проверка = SHA-256(ключ).
# После правильного пароля лаунчер записывает КЛЮЧ в свои настройки. По проверке ключ
# не узнать, поэтому вписать в настройки «я администратор» без пароля не получится.

import hashlib

ADMIN_SALT = "5b845939062fd484c54bb13b8d63575c"
ADMIN_CHECK = "fdb5b9263583c121352079a0b73c34661b3feb2b211373111a95a241f1643719"


def key_from_password(password):
    # Ключ из пароля (тот же способ, что у паролей аккаунтов)
    return hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"),
                               bytes.fromhex(ADMIN_SALT), 200_000).hex()


def is_admin_key(key):
    # Правильный ли ключ (тот, что получается из пароля администратора)
    return isinstance(key, str) and hashlib.sha256(key.encode("utf-8")).hexdigest() == ADMIN_CHECK


def try_password(password):
    # Пароль верный — возвращаем ключ (его сохранят в настройках), неверный — None
    key = key_from_password(password)
    return key if is_admin_key(key) else None
