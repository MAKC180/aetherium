# pack_admin.py — админы меняют сборки прямо из лаунчера: добавляют и удаляют моды,
# отмечают, какие моды игроки могут выключать.
#
# Нужен ключ администратора (файл admin_key.txt). Это ключ GitHub с правом менять
# только репозитории сборок (aetherium-pack и aetherium-epic). Внутри Aetherium.exe его НЕТ:
# админ один раз загружает файл через меню лаунчера, и он лежит только у него.
#
# Как меняется сборка (GitHub API, «Git Data»):
#   1) узнаём последний снимок (commit) и что в нём лежит;
#   2) новые моды отправляем: обычные — как файлы репозитория, большие (больше 25 МБ) —
#      в раздел Releases (обычным способом GitHub их не берёт);
#   3) одним новым снимком записываем изменения в папке mods и новый modpack.json.

import os
import copy
import json
import base64
import hashlib
import requests
from urllib.parse import urlencode, quote

BIG_FILE_MB = 25        # моды больше этого — в раздел Releases
BIG_TAG = "big-mods"    # тег раздела Releases для больших модов


class PackChangedError(RuntimeError):
    # Сборку только что изменил кто-то ещё — надо открыть заново
    pass


def call_api(token, repo, method, url, body=None, data=None):
    # Один запрос к GitHub. url — полный адрес или кусок после адреса репозитория ("/git/blobs")
    if url.startswith("/"):
        url = "https://api.github.com/repos/" + repo + url
    headers = {"Authorization": "Bearer " + token, "Accept": "application/vnd.github+json"}
    if data is not None:
        headers["Content-Type"] = "application/octet-stream"
    response = requests.request(method, url, headers=headers, json=body, data=data, timeout=900)
    if response.status_code in (401, 403):
        raise RuntimeError("GitHub не пускает (код " + str(response.status_code) + ").\n"
                           "Ключ администратора неверный или у него кончился срок.")
    if response.status_code == 422 and "/git/refs/heads/" in url:
        raise PackChangedError("Сборку только что изменил другой админ.\nЗакрой окно и открой снова.")
    if response.status_code >= 400:
        raise RuntimeError("GitHub ответил ошибкой " + str(response.status_code) + ":\n" + response.text[:300])
    if not response.content:
        return {}
    return response.json()


def check_key(token, repos):
    # Проверяем, что ключ может менять все нужные репозитории. Возвращаем список тех, где не может.
    # Пробуем безобидную запись: отправляем пустой «кусочек» (blob), который ни к чему не привязан
    # и ничего в сборке не меняет. Получилось — ключ может менять этот репозиторий.
    bad = []
    for repo in repos:
        try:
            call_api(token, repo, "POST", "/git/blobs", {"content": "", "encoding": "utf-8"})
        except RuntimeError:
            bad.append(repo)
    return bad


def sha1_of_file(path):
    # «Отпечаток» SHA-1 файла (такой же записан в modpack.json)
    h = hashlib.sha1()
    with open(path, "rb") as f:
        while True:
            chunk = f.read(1024 * 1024)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest()


def git_blob_sha(data):
    # «Отпечаток» файла так, как его считает GitHub
    return hashlib.sha1(b"blob " + str(len(data)).encode() + b"\0" + data).hexdigest()


class PackEditor:
    # Одна сборка: repo — репозиторий, folder — папка сборки в нём ("" или "strongmine/")

    def __init__(self, token, repo, folder, branch="main"):
        # branch — ветка репозитория (другая — только для проверок, игроки видят main)
        self.branch = branch
        self.token = token
        self.repo = repo
        self.folder = folder
        self.load()

    def api(self, method, url, body=None, data=None):
        return call_api(self.token, self.repo, method, url, body, data)

    def load(self):
        # Последний снимок сборки и её modpack.json
        self.commit = self.api("GET", "/git/ref/heads/" + self.branch)["object"]["sha"]
        self.tree = self.api("GET", "/git/commits/" + self.commit)["tree"]["sha"]
        items = self.api("GET", "/git/trees/" + self.tree + "?recursive=1")["tree"]
        self.on_github = {item["path"]: item["sha"] for item in items if item["type"] == "blob"}
        modpack_sha = self.on_github.get(self.folder + "modpack.json")
        if modpack_sha:
            blob = self.api("GET", "/git/blobs/" + modpack_sha)
            self.modpack = json.loads(base64.b64decode(blob["content"]).decode("utf-8"))
        else:
            # Сборку ещё ни разу не выкладывали — начинаем с пустой
            self.modpack = {"minecraft": "1.21.1", "neoforge": "21.1.265", "files": [], "optional": []}
        self.modpack.setdefault("optional", [])
        self.reset_pending()

    # ---------- Черновик: изменения копятся, пока админ не нажал «Сохранить» ----------

    def reset_pending(self):
        # «Отмена» — забыть все несохранённые изменения
        self.pending_add = {}         # "mods/имя.jar" -> путь к файлу на компьютере
        self.pending_remove = set()   # "mods/имя.jar" — удалить из сборки
        self.pending_optional = {}    # "mods/имя.jar" -> название («можно выключить») или None (обязательный)

    def pending_count(self):
        return len(self.pending_add) + len(self.pending_remove) + len(self.pending_optional)

    def in_pack(self, path):
        return any(f["path"] == path for f in self.modpack["files"])

    def stage_add(self, file_paths):
        for file_path in file_paths:
            path = "mods/" + os.path.basename(file_path)
            self.pending_add[path] = file_path
            self.pending_remove.discard(path)

    def stage_remove(self, paths):
        for path in paths:
            self.pending_add.pop(path, None)
            if self.in_pack(path):
                self.pending_remove.add(path)
            else:
                self.pending_optional.pop(path, None)   # новый мод передумали добавлять

    def stage_optional(self, path, title):
        self.pending_optional[path] = title

    def stage_folder(self, folder):
        # «Загрузить папку»: черновик = сборка станет точной копией папки
        to_add, to_remove, same = self.plan_folder(folder)
        self.reset_pending()
        self.stage_add(to_add)
        self.stage_remove(to_remove)
        return len(to_add), len(to_remove), same

    def undo(self, path):
        # Отменить изменение одного мода
        self.pending_add.pop(path, None)
        self.pending_remove.discard(path)
        self.pending_optional.pop(path, None)

    def view(self):
        # Список для таблицы — сборка вместе с черновиком.
        # change: None, "add" (новый), "replace" (заменит), "remove" (удалить), "optional" (изменён «можно выключить»)
        rows = {mod["path"]: dict(mod, change=None) for mod in self.mods()}
        for path, file_path in self.pending_add.items():
            old = rows.get(path)
            rows[path] = {"path": path, "name": path[len("mods/"):], "size": os.path.getsize(file_path),
                          "optional": old["optional"] if old else None, "change": "replace" if old else "add"}
        for path in self.pending_remove:
            if path in rows:
                rows[path]["change"] = "remove"
        for path, title in self.pending_optional.items():
            if path in rows:
                rows[path]["optional"] = title
                if rows[path]["change"] is None:
                    rows[path]["change"] = "optional"
        return list(rows.values())

    def apply_pending(self, say):
        # «Сохранить»: всё из черновика — одним снимком на GitHub
        added = len(self.pending_add)
        removed = len(self.pending_remove)
        message = "Админ-панель: +{} −{} ✎{}".format(added, removed, len(self.pending_optional))
        self.add_mods(list(self.pending_add.values()), say, remove_paths=sorted(self.pending_remove),
                      message=message, optional_changes=dict(self.pending_optional))

    # ---------- Что в сборке ----------

    def mods(self):
        # Список модов: [{"path", "name", "size", "optional"}], по алфавиту
        optional_names = {}
        for entry in self.modpack["optional"]:
            for path in entry["files"]:
                optional_names[path] = entry["name"]
        result = []
        for file in self.modpack["files"]:
            if file["path"].startswith("mods/"):
                result.append({"path": file["path"], "name": file["path"][len("mods/"):],
                               "size": file["size"], "optional": optional_names.get(file["path"])})
        return sorted(result, key=lambda mod: mod["name"].lower())

    # ---------- Изменения ----------

    def save(self, changes, message):
        # Записываем изменения (changes — файлы mods) и новый modpack.json одним снимком
        self.modpack["files"].sort(key=lambda file: file["path"])
        text = json.dumps(self.modpack, indent=2, ensure_ascii=False)
        changes = changes + [{"path": self.folder + "modpack.json", "mode": "100644", "type": "blob", "content": text}]
        new_tree = self.api("POST", "/git/trees", {"base_tree": self.tree, "tree": changes})
        commit = self.api("POST", "/git/commits",
                          {"message": message, "tree": new_tree["sha"], "parents": [self.commit]})
        # force=False: если кто-то успел изменить сборку раньше нас, GitHub откажет (ошибка 422)
        self.api("PATCH", "/git/refs/heads/" + self.branch, {"sha": commit["sha"], "force": False})
        self.load()   # перечитываем — теперь это наша новая версия

    def big_release(self):
        # Раздел Releases для больших модов (если нет — создаём)
        for release in self.api("GET", "/releases?per_page=100"):
            if release["tag_name"] == BIG_TAG:
                return release
        return self.api("POST", "/releases", {
            "tag_name": BIG_TAG, "target_commitish": "main", "name": "Большие моды",
            "body": "Моды больше " + str(BIG_FILE_MB) + " МБ. Их скачивает лаунчер Aetherium — не удалять."})

    def keep_on_error(self, work):
        # Выполняем work(). Если не вышло (например, оборвалась связь) — возвращаем список
        # сборки в памяти к тому, что на GitHub. Иначе полусделанные изменения остались бы
        # в памяти, и следующее «Сохранить» молча отправило бы их вместе с новыми.
        snapshot = copy.deepcopy(self.modpack)
        try:
            return work()
        except BaseException:
            self.modpack = snapshot
            raise

    def add_mods(self, file_paths, say, remove_paths=(), message=None, optional_changes=None):
        return self.keep_on_error(lambda: self.add_mods_work(file_paths, say, remove_paths, message,
                                                             optional_changes))

    def add_mods_work(self, file_paths, say, remove_paths=(), message=None, optional_changes=None):
        # Добавляем моды (.jar с компьютера админа). Мод с тем же именем файла заменяется.
        # remove_paths — какие моды заодно удалить (всё — одним снимком).
        changes = self.drop(remove_paths)
        release, assets = None, None
        for number, file_path in enumerate(file_paths, start=1):
            name = os.path.basename(file_path)
            say("Отправляю {} ({} из {})".format(name, number, len(file_paths)))
            with open(file_path, "rb") as f:
                data = f.read()
            path = "mods/" + name
            sha1 = hashlib.sha1(data).hexdigest()
            entry = {"path": path, "sha1": sha1, "size": len(data)}
            if len(data) > BIG_FILE_MB * 1024 * 1024:
                # Большой мод — в раздел Releases. Имя там — «отпечаток» sha1, чтобы не путались версии.
                if release is None:
                    release = self.big_release()
                    assets = {a["name"]: a for a in self.api("GET", "/releases/" + str(release["id"]) + "/assets?per_page=100")}
                asset_name = sha1 + ".jar"
                if asset_name not in assets:
                    upload_url = release["upload_url"].split("{")[0]
                    assets[asset_name] = self.api("POST", upload_url + "?" + urlencode(
                        {"name": asset_name, "label": name}), data=data)
                entry["url"] = assets[asset_name]["browser_download_url"]
                # Если раньше мод с таким именем лежал в репозитории — убираем его оттуда
                if self.folder + path in self.on_github:
                    changes.append({"path": self.folder + path, "mode": "100644", "type": "blob", "sha": None})
            else:
                blob = self.api("POST", "/git/blobs",
                                {"content": base64.b64encode(data).decode("ascii"), "encoding": "base64"})
                changes.append({"path": self.folder + path, "mode": "100644", "type": "blob", "sha": blob["sha"]})
            # В списке сборки: старую запись с тем же именем заменяем новой
            self.modpack["files"] = [f for f in self.modpack["files"] if f["path"] != path] + [entry]
        # «Можно выключить» / «обязательный» для модов (path -> название или None)
        for path, title in (optional_changes or {}).items():
            if any(f["path"] == path for f in self.modpack["files"]):
                self.set_optional_entry(path, title)
        say("Сохраняю на GitHub...")
        if message is None:
            message = "Добавлены моды: " + ", ".join(os.path.basename(p) for p in file_paths)
        self.save(changes, message[:500])

    def drop(self, paths):
        # Убираем моды из списка сборки (и из «можно выключить»).
        # Возвращаем изменения для репозитория: удалить эти файлы из папки mods.
        changes = []
        for path in paths:
            if self.folder + path in self.on_github:
                changes.append({"path": self.folder + path, "mode": "100644", "type": "blob", "sha": None})
        self.modpack["files"] = [f for f in self.modpack["files"] if f["path"] not in paths]
        for entry in self.modpack["optional"]:
            entry["files"] = [p for p in entry["files"] if p not in paths]
        self.modpack["optional"] = [e for e in self.modpack["optional"] if e["files"]]
        return changes

    def remove_mods(self, paths, say):
        # Удаляем моды из сборки (paths — "mods/имя.jar")
        say("Удаляю...")

        def work():
            changes = self.drop(paths)
            self.save(changes, ("Удалены моды: " + ", ".join(p[len("mods/"):] for p in paths))[:500])

        self.keep_on_error(work)

    # ---------- Вся папка модов ----------

    def download_all(self, target_dir, say):
        # «Выгрузить»: скачиваем все моды сборки в папку target_dir на компьютере
        os.makedirs(target_dir, exist_ok=True)
        files = [f for f in self.modpack["files"] if f["path"].startswith("mods/")]
        base = "https://raw.githubusercontent.com/" + self.repo + "/" + self.commit + "/" + self.folder
        for number, file in enumerate(files, start=1):
            name = file["path"][len("mods/"):]
            say("Скачиваю {} ({} из {})".format(name, number, len(files)))
            local = os.path.join(target_dir, name)
            if os.path.exists(local) and sha1_of_file(local) == file["sha1"]:
                continue   # такой файл уже лежит в папке
            url = file.get("url") or base + quote(file["path"])
            response = requests.get(url, timeout=300)
            response.raise_for_status()
            if hashlib.sha1(response.content).hexdigest() != file["sha1"]:
                raise RuntimeError("Файл скачался с ошибкой: " + name + "\nПопробуй ещё раз.")
            with open(local, "wb") as f:
                f.write(response.content)
        return len(files)

    def plan_folder(self, folder):
        # Что изменится, если сделать сборку точной копией папки folder.
        # Возвращаем (что добавить/заменить — пути к файлам на компьютере, что удалить — "mods/...", сколько без изменений)
        names = sorted(n for n in os.listdir(folder) if n.endswith(".jar"))   # .jar.disabled не берём
        in_pack = {f["path"]: f["sha1"] for f in self.modpack["files"] if f["path"].startswith("mods/")}
        to_add = []
        same = 0
        for name in names:
            if in_pack.get("mods/" + name) == sha1_of_file(os.path.join(folder, name)):
                same += 1
            else:
                to_add.append(os.path.join(folder, name))
        to_remove = [path for path in in_pack if path[len("mods/"):] not in names]
        return to_add, to_remove, same

    def upload_folder(self, folder, say):
        # «Загрузить»: сборка становится точной копией папки (новые и изменённые моды
        # отправляем, лишние удаляем) — одним снимком
        to_add, to_remove, same = self.plan_folder(folder)
        if not to_add and not to_remove:
            return 0, 0
        self.add_mods(to_add, say, remove_paths=to_remove,
                      message="Сборка заменена папкой модов: +{} −{}".format(len(to_add), len(to_remove)))
        return len(to_add), len(to_remove)

    def set_optional(self, path, title, say):
        # title — название в «Настройках Minecraft» (мод можно выключить); None — мод обязательный
        say("Сохраняю...")

        def work():
            self.set_optional_entry(path, title)
            name = path[len("mods/"):]
            self.save([], ("Можно выключить: " if title else "Обязательный: ") + name)

        self.keep_on_error(work)

    def set_optional_entry(self, path, title):
        # Меняем список «можно выключить» в modpack.json (без отправки на GitHub)
        for entry in self.modpack["optional"]:
            entry["files"] = [p for p in entry["files"] if p != path]
        self.modpack["optional"] = [e for e in self.modpack["optional"] if e["files"]]
        if title:
            self.modpack["optional"].append({"name": title, "files": [path]})
