# pack_share.py — поделиться своей сборкой и добавить чужую.
#   1) «Поделиться»: лаунчер узнаёт на Modrinth каждый мод сборки (по «отпечатку» файла),
#      записывает список в репозиторий аккаунтов (папка shared) и даёт короткий код.
#      Друг вводит код — у него появляется такая же сборка с теми же модами тех же версий.
#   2) Файл сборки с сайта: .mrpack (Modrinth) или .zip (CurseForge) — превращаем в свою сборку.
# Все функции ходят в интернет — вызывать только в фоне.

import os
import re
import json
import time
import secrets
import hashlib
import zipfile
import requests

import accounts
import own_mods
import mod_manager

CODE_LETTERS = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"   # без похожих: O/0, I/1
LOADER_NAMES = {"neoforge": "NeoForge", "fabric-loader": "Fabric", "forge": "Forge", "quilt-loader": "Quilt"}


def sha1_of(path):
    h = hashlib.sha1()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def download_checked(url, sha1, target):
    # Скачиваем файл и проверяем «отпечаток» — чтобы не поставить битый или подменённый мод
    response = requests.get(url, headers=mod_manager.HEADERS, timeout=120)
    response.raise_for_status()
    if sha1 and hashlib.sha1(response.content).hexdigest() != sha1:
        raise RuntimeError("скачался с ошибкой")
    os.makedirs(os.path.dirname(target), exist_ok=True)
    with open(target, "wb") as f:
        f.write(response.content)


def safe_path(pack_dir, rel_path):
    # Путь внутри папки сборки. Путь вида "../../Windows" из чужого файла не пускаем
    target = os.path.abspath(os.path.join(pack_dir, rel_path))
    if not target.startswith(os.path.abspath(pack_dir) + os.sep):
        return None
    return target


# ---------- 1) Поделиться по коду ----------

def make_share(pack, pack_dir, author, say):
    # Возвращаем (код, [моды, которые передать не получилось])
    mods_dir = os.path.join(pack_dir, "mods")
    files = [n for n in sorted(os.listdir(mods_dir)) if n.endswith((".jar", ".jar.disabled"))] \
        if os.path.isdir(mods_dir) else []
    say("Узнаю моды на Modrinth...")
    hashes = {sha1_of(os.path.join(mods_dir, name)): name for name in files}
    found = {}
    if hashes:
        response = requests.post(mod_manager.API + "/version_files", headers=mod_manager.HEADERS,
                                 json={"hashes": list(hashes), "algorithm": "sha1"}, timeout=60)
        response.raise_for_status()
        found = response.json()   # отпечаток -> версия мода на Modrinth
    titles = {}
    project_ids = sorted({version["project_id"] for version in found.values()})
    if project_ids:
        for project in mod_manager.api_get("/projects", {"ids": json.dumps(project_ids)}):
            titles[project["id"]] = project["title"]
    mods, missing = [], []
    for sha1, name in hashes.items():
        version = found.get(sha1)
        file = next((f for f in version["files"] if f["hashes"].get("sha1") == sha1), None) if version else None
        if file is None:
            missing.append(name)   # мода нет на Modrinth (поставлен вручную) — передать не можем
            continue
        mods.append({"file": file["filename"], "url": file["url"], "sha1": sha1,
                     "project_id": version["project_id"], "title": titles.get(version["project_id"], name),
                     "enabled": name.endswith(".jar")})
    share = {"name": pack["name"], "minecraft": pack["minecraft"], "loader": pack["loader"],
             "loader_version": pack.get("loader_version"), "author": author, "time": int(time.time()),
             "mods": mods}
    say("Сохраняю...")
    for attempt in range(5):
        code = "".join(secrets.choice(CODE_LETTERS) for _ in range(6))
        value, sha = accounts.read_repo_json("shared/" + code + ".json")
        if value is None:   # такого кода ещё нет
            accounts.write_repo_json("shared/" + code + ".json", share, "Общая сборка " + code + ": " + pack["name"])
            return code, missing
    raise RuntimeError("Не получилось придумать код, попробуй ещё раз")


def load_share(code):
    # Сборка по коду (или ошибка, если кода нет)
    code = re.sub(r"[^A-Za-z0-9]", "", code).upper()
    value, sha = accounts.read_repo_json("shared/" + code + ".json") if code else (None, None)
    if value is None:
        raise RuntimeError("Сборки с кодом «" + code + "» нет. Проверь код.")
    return value


def install_share(share, pack_dir, say):
    # Ставим моды общей сборки в папку pack_dir. Возвращаем [не скачавшиеся моды]
    banned = own_mods.get_banned()
    mods_dir = os.path.join(pack_dir, "mods")
    manifest = {}
    failed = []
    for number, mod in enumerate(share["mods"], start=1):
        name = os.path.basename(mod["file"])
        if own_mods.is_banned(name + " " + mod.get("title", ""), set(), banned):
            continue   # запрещённые моды молча не ставим
        say("Скачиваю {} ({} из {})...".format(mod.get("title", name), number, len(share["mods"])))
        target = os.path.join(mods_dir, name + ("" if mod.get("enabled", True) else ".disabled"))
        try:
            download_checked(mod["url"], mod.get("sha1"), target)
        except Exception:
            failed.append(mod.get("title", name))
            continue
        if mod.get("project_id"):
            manifest[mod["project_id"]] = {"file": name, "title": mod.get("title", name)}
    write_manifest(pack_dir, manifest)
    return failed


def write_manifest(pack_dir, manifest):
    # Тот же файл, что ведёт менеджер модов: по нему он показывает названия и картинки
    with open(os.path.join(pack_dir, mod_manager.MANIFEST), "w", encoding="utf-8") as f:
        json.dump(manifest, f, ensure_ascii=False, indent=1)


# ---------- 2) Файл сборки с сайта (.mrpack / .zip) ----------

def read_pack_file(path):
    # Что это за сборка: {"name", "minecraft", "loader", "loader_version", "kind"}
    with zipfile.ZipFile(path) as archive:
        names = archive.namelist()
        if "modrinth.index.json" in names:
            index = json.loads(archive.read("modrinth.index.json"))
            deps = index.get("dependencies", {})
            loader, loader_version = "Без модов", None
            for key, title in LOADER_NAMES.items():
                if key in deps:
                    loader, loader_version = title, deps[key]
            return {"kind": "mrpack", "name": index.get("name") or os.path.splitext(os.path.basename(path))[0],
                    "minecraft": deps.get("minecraft"), "loader": loader, "loader_version": loader_version}
        if "manifest.json" in names:
            manifest = json.loads(archive.read("manifest.json"))
            mc = manifest.get("minecraft", {})
            loader, loader_version = "Без модов", None
            for entry in mc.get("modLoaders", []):
                # id вида "neoforge-21.1.172", "forge-47.2.0", "fabric-0.15.11"
                kind, _, version = entry.get("id", "").partition("-")
                if entry.get("primary", True):
                    loader = {"neoforge": "NeoForge", "forge": "Forge", "fabric": "Fabric",
                              "quilt": "Quilt"}.get(kind, loader)
                    loader_version = version or None
            return {"kind": "curseforge", "name": manifest.get("name") or os.path.splitext(os.path.basename(path))[0],
                    "minecraft": mc.get("version"), "loader": loader, "loader_version": loader_version}
    raise RuntimeError("Это не файл сборки Modrinth (.mrpack) и не сборка CurseForge (.zip с manifest.json)")


def extract_overrides(archive, folder_names, pack_dir):
    # Настройки, текстурпаки и прочее из сборки («overrides») — копируем в папку сборки
    for member in archive.namelist():
        for folder in folder_names:
            prefix = folder.rstrip("/") + "/"
            if member.startswith(prefix) and not member.endswith("/"):
                target = safe_path(pack_dir, member[len(prefix):])
                if target:
                    os.makedirs(os.path.dirname(target), exist_ok=True)
                    with archive.open(member) as source, open(target, "wb") as out:
                        out.write(source.read())


def install_pack_file(path, info, pack, pack_dir, say):
    # Ставим моды и файлы из файла сборки. Возвращаем [что не получилось поставить]
    failed = []
    banned = own_mods.get_banned()
    with zipfile.ZipFile(path) as archive:
        if info["kind"] == "mrpack":
            index = json.loads(archive.read("modrinth.index.json"))
            files = [f for f in index.get("files", []) if f.get("env", {}).get("client") != "unsupported"]
            for number, file in enumerate(files, start=1):
                target = safe_path(pack_dir, file["path"])
                name = os.path.basename(file["path"])
                if target is None or own_mods.is_banned(name, set(), banned):
                    continue
                say("Скачиваю {} ({} из {})...".format(name, number, len(files)))
                for url in file.get("downloads", []):
                    try:
                        download_checked(url, file.get("hashes", {}).get("sha1"), target)
                        break
                    except Exception:
                        continue
                else:
                    failed.append(name)
            say("Копирую настройки сборки...")
            extract_overrides(archive, ["overrides", "client-overrides"], pack_dir)
        else:
            manifest = json.loads(archive.read("manifest.json"))
            say("Копирую настройки сборки...")
            extract_overrides(archive, [manifest.get("overrides", "overrides")], pack_dir)
            # Моды CurseForge без ключа CurseForge не скачать. Но почти все они есть и на Modrinth
            # под тем же коротким именем (slug) — берём его из списка modlist.html и ищем там
            slugs = []
            if "modlist.html" in archive.namelist():
                html = archive.read("modlist.html").decode("utf-8", "replace")
                slugs = re.findall(r"curseforge\.com/minecraft/mc-mods/([\w-]+)", html)
            mods = mod_manager.PackMods(pack_dir, info["minecraft"], info["loader"])
            total = max(len(slugs), len(manifest.get("files", [])))
            for number, slug in enumerate(slugs, start=1):
                say("Ищу на Modrinth {} ({} из {})...".format(slug, number, len(slugs)))
                try:
                    project = mod_manager.api_get("/project/" + slug)
                    if own_mods.is_banned(slug + " " + project["title"], {slug}, banned):
                        continue
                    mods.install(project["id"], project["title"], lambda text: None)
                except Exception:
                    failed.append(slug)
            failed += ["ещё {} мод(ов) без названия".format(total - len(slugs))] if total > len(slugs) else []
    return failed
