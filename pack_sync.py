# pack_sync.py — шаг 3: приводим папку игры в точное соответствие со сборкой на GitHub.

import os
import json
import time
import hashlib
import threading
import urllib.parse
import requests   # библиотека для скачивания из интернета
import accounts   # отсюда берём запрос к GitHub с ключом
from concurrent.futures import ThreadPoolExecutor, wait, FIRST_COMPLETED   # скачивание по нескольку файлов сразу

REPO = "MAKC180/aetherium-pack"   # репозиторий сборки на GitHub
DOWNLOAD_THREADS = 6              # сколько файлов качать одновременно
SLOW_SPEED = 500 * 1024           # медленнее этого (байт в секунду) — пробуем новое соединение
SLOW_AFTER = 5                    # но не раньше, чем через столько секунд
MAX_RECONNECTS = 6                # и не больше стольких раз на файл (если интернет и правда медленный)


def sha1_of_file(path):
    # Тот же «отпечаток», что считает build_modpack.py
    h = hashlib.sha1()
    with open(path, "rb") as f:
        while True:
            chunk = f.read(1024 * 1024)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest()


def get_latest_commit(repo=REPO):
    # Спрашиваем у GitHub номер самого свежего «снимка» (commit) ветки main.
    # Этот ответ GitHub не кэширует надолго, поэтому номер всегда свежий.
    url = "https://api.github.com/repos/" + repo + "/commits/main"
    response = accounts.api_get(url, {"Accept": "application/vnd.github.sha"}, 30)
    response.raise_for_status()
    return response.text.strip()


def get_modpack(folder="", repo=REPO):
    # folder — где в репозитории лежит сборка: "" — основная (TerraSouth Arkaim),
    # "strongmine/" — бета-сборка StrongMine (своя папка со своим modpack.json и модами).
    # repo — в каком репозитории: у EPIC MINI GAMES свой (MAKC180/aetherium-epic),
    # его обновляет друг своей программой.
    # 1) Узнаём номер свежего снимка.
    #    Если GitHub не ответил (например, лимит запросов) — берём ветку main напрямую.
    #    Она может отставать на несколько минут после обновления сборки, но игра запустится.
    try:
        commit = get_latest_commit(repo)
    except requests.RequestException:
        commit = "main"
    # 2) Все файлы берём именно из этого снимка — они никогда не меняются,
    #    поэтому старые копии из кэша GitHub нам не помешают
    base_url = "https://raw.githubusercontent.com/" + repo + "/" + commit + "/" + folder
    response = requests.get(base_url + "modpack.json", timeout=30)
    if response.status_code == 404:
        # Сборку ещё ни разу не выкладывали (так будет у EPIC MINI GAMES до первого обновления)
        raise RuntimeError("Эту сборку ещё не выложили на GitHub.\nПопробуй позже.")
    response.raise_for_status()   # если GitHub ответил ошибкой — остановиться
    modpack = response.json()
    modpack["base_url"] = base_url   # запоминаем, откуда качать файлы
    return modpack


def do_nothing(*args):
    # Пустая функция — если нам не передали, кому сообщать о прогрессе
    pass


def download_file(base_url, rel_path, local_path, url=None, on_bytes=do_nothing):
    # quote() заменяет пробелы и спецсимволы в имени файла на %20 и т.п., чтобы ссылка работала.
    # url — своя ссылка у больших модов EPIC MINI GAMES (они лежат в разделе Releases)
    # on_bytes — сообщаем, сколько байт только что пришло: по этому считается оставшееся время
    if url is None:
        url = base_url + urllib.parse.quote(rel_path)
    os.makedirs(os.path.dirname(local_path), exist_ok=True)
    done = 0         # сколько байт файла уже на диске
    reconnects = 0
    with open(local_path, "wb") as f:
        while True:
            # identity — без сжатия, иначе нельзя продолжить файл с нужного байта
            headers = {"Accept-Encoding": "identity"}
            if done:
                headers["Range"] = "bytes={}-".format(done)   # «дай с этого места»
            # stream=True — получаем файл кусками, а не весь разом в конце
            with requests.get(url, headers=headers, stream=True, timeout=(15, 30)) as response:
                response.raise_for_status()
                if done and response.status_code != 206:
                    # сервер не стал продолжать и отдаёт файл сначала
                    f.seek(0)
                    f.truncate()
                    on_bytes(-done)
                    done = 0
                    reconnects = MAX_RECONNECTS   # и больше не переподключаемся
                length = int(response.headers.get("content-length") or 0)
                got = 0
                started = time.monotonic()
                for chunk in response.iter_content(64 * 1024):
                    on_bytes(len(chunk))   # сначала сообщаем: если скачивание остановлено, тут выйдем
                    f.write(chunk)
                    done += len(chunk)
                    got += len(chunk)
                    # У части игроков GitHub отдаёт некоторые соединения в сотню раз медленнее
                    # остальных. Такое бросаем и открываем новое — с того же места.
                    spent = time.monotonic() - started
                    if (reconnects < MAX_RECONNECTS and spent >= SLOW_AFTER
                            and got < SLOW_SPEED * spent
                            and length - got > SLOW_SPEED * SLOW_AFTER):
                        break   # осталось ещё много, а идёт еле-еле
                else:
                    return      # файл скачан до конца
            reconnects += 1


def time_text(seconds):
    # 45 -> "45 с", 200 -> "4 мин", 4000 -> "1 ч 7 мин". Всегда с округлением вверх.
    if seconds < 55:
        return "{} с".format(max(5, int(seconds / 5 + 1) * 5))
    minutes = int(seconds / 60 + 0.99)
    if minutes < 60:
        return "{} мин".format(minutes)
    return "{} ч {} мин".format(minutes // 60, minutes % 60)


def get_disabled_files(modpack, disabled_names):
    # disabled_names — названия модов, с которых игрок снял галочку в окне «Моды».
    # Возвращаем пути их файлов: ["mods/jei-....jar", ...]
    disabled_files = set()
    for entry in modpack.get("optional", []):
        if entry["name"] in disabled_names:
            disabled_files.update(entry["files"])
    return disabled_files


HASHES_FILE = ".aetherium_sha1.json"   # в папке сборки: запомненные «отпечатки» файлов


class Stopped(Exception):
    # Скачивание остановлено, потому что другой файл уже не скачался
    pass


class HashCache:
    # Считать «отпечаток» (sha1) каждого мода при каждом «Играть» — долго: это чтение
    # сотен мегабайт с диска. Поэтому запоминаем: файл такого размера и с такой датой
    # изменения имеет такой отпечаток. Если размер и дата те же — файл не трогали,
    # и отпечаток берём из памяти. Файл изменился (или его заменили) — считаем заново.

    def __init__(self, game_dir):
        self.path = os.path.join(game_dir, HASHES_FILE)
        try:
            with open(self.path, encoding="utf-8") as f:
                self.data = json.load(f)   # {"mods/jei.jar": [размер, дата, отпечаток]}
        except (OSError, ValueError):
            self.data = {}

    def sha1(self, game_dir, rel_path, full_check=False):
        # Отпечаток файла. full_check=True — всегда считаем заново (кнопка «Проверить моды»)
        local_path = os.path.join(game_dir, rel_path)
        info = os.stat(local_path)
        saved = self.data.get(rel_path)
        if not full_check and saved and saved[0] == info.st_size and saved[1] == info.st_mtime_ns:
            return saved[2]
        value = sha1_of_file(local_path)
        self.data[rel_path] = [info.st_size, info.st_mtime_ns, value]
        return value

    def save(self):
        try:
            data = dict(self.data)   # копия: помощники-скачиватели могут ещё дописывать
            with open(self.path, "w", encoding="utf-8") as f:
                json.dump(data, f)
        except Exception:
            pass   # не записалось — в следующий раз просто посчитаем заново


def sync_pack(game_dir, modpack, callback, disabled_files=(), keep=(), full_check=False):
    # callback — словарь функций, как у minecraft_launcher_lib:
    #   "setStatus"   — сообщить текст («Скачиваю ...»)
    #   "setMax"      — сколько всего шагов (для полоски загрузки)
    #   "setProgress" — сколько шагов уже сделано
    # disabled_files — моды, которые игрок выключил: их не качаем, а если есть — удаляем
    # keep — имена файлов «Моих модов» игрока: их в папке mods не трогаем
    # full_check — пересчитать отпечатки всех файлов, а не брать запомненные
    status = callback.get("setStatus", do_nothing)
    set_max = callback.get("setMax", do_nothing)
    set_progress = callback.get("setProgress", do_nothing)

    files = [file for file in modpack["files"] if file["path"] not in disabled_files]
    set_max(len(files))
    status("Проверяю моды")
    hashes = HashCache(game_dir)
    try:
        return sync_files(game_dir, modpack, files, hashes, full_check, keep, status, set_max, set_progress)
    finally:
        hashes.save()


def sync_files(game_dir, modpack, files, hashes, full_check, keep, status, set_max, set_progress):
    # 1) Находим файлы, которых нет или которые изменились
    to_download = []
    for number, file in enumerate(files, start=1):
        set_progress(number)
        local_path = os.path.join(game_dir, file["path"])
        if os.path.exists(local_path) and hashes.sha1(game_dir, file["path"], full_check) == file["sha1"]:
            continue   # файл уже такой, как нужно — пропускаем
        to_download.append(file)

    # 2) Скачиваем их по нескольку сразу (DOWNLOAD_THREADS штук одновременно).
    #    Пока один мод качается, остальные не ждут — так в несколько раз быстрее.
    received = [0]             # сколько байт уже пришло по всем файлам вместе
    lock = threading.Lock()    # чтобы помощники не меняли это число одновременно

    def add_bytes(count):
        with lock:
            received[0] += count

    stop = threading.Event()   # поднимаем, если какой-то файл не скачался: остальным пора бросать

    def download_one(file):
        local_path = os.path.join(game_dir, file["path"])
        # До 3 попыток: иногда интернет или GitHub отдают файл с ошибкой
        for attempt in range(3):
            got = [0]   # сколько пришло за эту попытку

            def on_bytes(count):
                if stop.is_set():
                    raise Stopped()   # другой файл уже не скачался — не тратим время
                got[0] += count
                add_bytes(count)

            try:
                download_file(modpack["base_url"], file["path"], local_path, file.get("url"), on_bytes)
                if hashes.sha1(game_dir, file["path"], True) == file["sha1"]:
                    return file   # файл правильный — готово
            except requests.RequestException:
                pass              # ошибка сети — просто пробуем ещё раз
            add_bytes(-got[0])    # попытка не удалась — эти байты не в счёт
        # сюда попадаем, только если все 3 попытки не удались
        raise RuntimeError("Не удалось скачать файл: " + file["path"])

    if to_download:
        # Полоска и время считаются по мегабайтам: файлы очень разные по размеру
        total = sum(file.get("size", 0) for file in to_download) or 1
        set_max(total)
        status(f"Скачиваю моды: 0 из {len(to_download)}")
        # pool — «бригада» из нескольких помощников, каждый качает свой файл
        pool = ThreadPoolExecutor(max_workers=DOWNLOAD_THREADS)
        try:
            waiting = {pool.submit(download_one, file) for file in to_download}
            done = 0
            started = time.monotonic()
            history = [(started, 0)]   # (когда, сколько байт было) за последние 15 секунд
            while waiting:
                # ждём, пока что-то скачается, но не дольше секунды — потом обновляем надпись
                finished, waiting = wait(waiting, timeout=1, return_when=FIRST_COMPLETED)
                for job in finished:
                    job.result()   # если файл не скачался — здесь появится ошибка
                    done += 1
                now = time.monotonic()
                got = min(received[0], total)
                history.append((now, got))
                while len(history) > 2 and now - history[1][0] >= 15:
                    history.pop(0)
                speed = (got - history[0][1]) / max(now - history[0][0], 0.001)
                text = f"Скачиваю моды: {done} из {len(to_download)}"
                text += f" · {got // 1048576} из {total // 1048576} МБ"
                if now - started >= 3 and waiting:
                    if speed > 0:
                        text += " · осталось ~" + time_text((total - got) / speed)
                    else:
                        text += " · жду сеть"
                set_progress(got)
                status(text)
        except BaseException:
            # Какой-то файл не скачался: говорим остальным помощникам бросать работу
            # и сразу показываем ошибку игроку (не ждём, пока докачается всё остальное)
            stop.set()
            pool.shutdown(wait=False, cancel_futures=True)
            raise
        pool.shutdown(wait=True)

    # 3) Удаляем из mods моды, которых больше нет в сборке
    #    (папку config не чистим: моды сами создают там свои файлы).
    #    Папки внутри mods не трогаем: некоторые моды хранят там свои файлы.
    needed = set(file["path"] for file in files)
    mods_dir = os.path.join(game_dir, "mods")
    removed = 0
    if os.path.isdir(mods_dir):
        for name in os.listdir(mods_dir):
            if os.path.isdir(os.path.join(mods_dir, name)):
                continue
            if "mods/" + name not in needed and name not in keep:
                status("Удаляю лишний мод " + name)
                os.remove(os.path.join(mods_dir, name))
                removed += 1

    status("Сборка актуальна")
    # Сообщаем, сколько файлов скачали и сколько модов удалили (для кнопки «Проверить моды»)
    return len(to_download), removed
