# server_list.py — сами добавляем наш сервер в список «Сетевая игра» в Minecraft.
# Minecraft хранит этот список в файле servers.dat в папке игры.
# Формат файла — NBT (особый формат Minecraft). Он простой, поэтому читаем и пишем его сами,
# без больших библиотек (готовая библиотека nbtlib увеличила бы лаунчер на 10 МБ).

import os
import struct   # перевод чисел в байты и обратно

# Как устроен NBT: каждое значение — это «тег» с номером типа.
# Числа: 1 — байт, 2 — короткое, 3 — целое, 4 — длинное, 5 — дробное, 6 — двойное дробное
NUMBER_FORMATS = {1: ">b", 2: ">h", 3: ">i", 4: ">q", 5: ">f", 6: ">d"}
# Массивы чисел: 7 — байтов, 11 — целых, 12 — длинных
ARRAY_FORMATS = {7: ">b", 11: ">i", 12: ">q"}
END, STRING, LIST, COMPOUND = 0, 8, 9, 10   # 0 — конец «папки», 8 — текст, 9 — список, 10 — «папка»


# ---------- Чтение ----------

class Reader:
    # Читает байты по порядку, как курсор в тексте
    def __init__(self, data):
        self.data = data
        self.position = 0

    def take(self, count):
        piece = self.data[self.position:self.position + count]
        self.position += count
        return piece

    def number(self, fmt):
        return struct.unpack(fmt, self.take(struct.calcsize(fmt)))[0]

    def text(self):
        length = self.number(">H")
        return self.take(length).decode("utf-8")

    def value(self, tag_type):
        # Читаем одно значение. Для «папки» и списка храним и тип, чтобы потом записать так же.
        if tag_type in NUMBER_FORMATS:
            return self.number(NUMBER_FORMATS[tag_type])
        if tag_type in ARRAY_FORMATS:
            count = self.number(">i")
            return [self.number(ARRAY_FORMATS[tag_type]) for _ in range(count)]
        if tag_type == STRING:
            return self.text()
        if tag_type == LIST:
            item_type = self.number(">b")
            count = self.number(">i")
            return (item_type, [self.value(item_type) for _ in range(count)])
        if tag_type == COMPOUND:
            # «Папка»: пары (название -> (тип, значение)), до тега END
            folder = {}
            while True:
                child_type = self.number(">b")
                if child_type == END:
                    return folder
                name = self.text()
                folder[name] = (child_type, self.value(child_type))
        raise ValueError("Неизвестный тип в servers.dat: " + str(tag_type))


# ---------- Запись ----------

def write_text(out, text):
    raw = text.encode("utf-8")
    out.append(struct.pack(">H", len(raw)) + raw)


def write_value(out, tag_type, value):
    if tag_type in NUMBER_FORMATS:
        out.append(struct.pack(NUMBER_FORMATS[tag_type], value))
    elif tag_type in ARRAY_FORMATS:
        out.append(struct.pack(">i", len(value)))
        for number in value:
            out.append(struct.pack(ARRAY_FORMATS[tag_type], number))
    elif tag_type == STRING:
        write_text(out, value)
    elif tag_type == LIST:
        item_type, items = value
        out.append(struct.pack(">bi", item_type, len(items)))
        for item in items:
            write_value(out, item_type, item)
    elif tag_type == COMPOUND:
        for name, (child_type, child_value) in value.items():
            out.append(struct.pack(">b", child_type))
            write_text(out, name)
            write_value(out, child_type, child_value)
        out.append(struct.pack(">b", END))


# ---------- Файл servers.dat ----------

def load(path):
    # Весь файл — одна «папка» без названия, внутри список "servers"
    if not os.path.exists(path):
        return {}
    with open(path, "rb") as f:
        reader = Reader(f.read())
    if reader.number(">b") != COMPOUND:
        raise ValueError("servers.dat испорчен")
    reader.text()   # название корня (пустое)
    return reader.value(COMPOUND)


def save(path, root):
    out = [struct.pack(">b", COMPOUND)]
    write_text(out, "")
    write_value(out, COMPOUND, root)
    # Пишем сначала во временный файл, потом подменяем — чтобы при сбое не испортить список
    temp_path = path + ".tmp"
    with open(temp_path, "wb") as f:
        f.write(b"".join(out))
    os.replace(temp_path, path)


def add_server(game_dir, server):
    # server — словарь из сборки: {"name": "Сервер Minecraft", "address": "26.1.82.220:25565"}
    # Возвращает True, если список изменился.
    path = os.path.join(game_dir, "servers.dat")
    name = server["name"]
    address = server["address"]

    root = load(path)
    # root["servers"] = (LIST, (тип элементов, [элементы])); если списка нет — пустой
    item_type, servers = root.get("servers", (LIST, (COMPOUND, [])))[1]
    # servers — список «папок»; в каждой: "name" -> (STRING, "..."), "ip" -> (STRING, "...") и т.д.

    # 1) Наш сервер уже есть с таким адресом? Тогда проверяем только название:
    #    если оно другое (например, в сборке переименовали сервер) — меняем, остальное не трогаем.
    for entry in servers:
        if entry.get("ip", (STRING, ""))[1] == address:
            if entry.get("name", (STRING, ""))[1] == name:
                return False                       # всё уже как надо
            entry["name"] = (STRING, name)
            save(path, root)
            return True

    # 2) Есть сервер с нашим названием, но со старым адресом — меняем адрес
    #    (так у всех обновится адрес, если он поменяется в сборке)
    changed = False
    for entry in servers:
        if entry.get("name", (STRING, ""))[1] == name:
            entry["ip"] = (STRING, address)
            changed = True
            break

    # 3) Сервера нет — добавляем первым в списке. Остальные серверы игрока остаются как были.
    if not changed:
        servers.insert(0, {
            "name": (STRING, name),
            "ip": (STRING, address),
            "hidden": (1, 0),           # 0 — показывать в списке
            "acceptTextures": (1, 0),   # как у сервера, добавленного руками
        })

    root["servers"] = (LIST, (COMPOUND, servers))   # список «папок»
    save(path, root)
    return True
