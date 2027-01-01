# crash_check.py — почему закрылась игра.
# Когда Minecraft закрывается с ошибкой, лаунчер читает лог игры и отчёт о вылете
# (папка crash-reports) и ищет знакомые причины. От причины зависит, что советовать:
#   "memory_low"  — игре не хватило памяти (прибавить в «Настройках Minecraft»);
#   "memory_high" — Windows не дала столько памяти, сколько выставлено (убавить);
#   "mod"         — виноват мод: показываем, какой, если игра это написала;
#   "files"       — испорчены файлы игры (недокачались) — переустановить;
#   "java"        — упала сама Java (часто драйвер видеокарты);
#   "unknown"     — причину не узнали.

import os
import glob

# Какие слова в логе что означают (ищем без учёта больших и маленьких букв)
SIGNS = [
    ("memory_high", ["could not reserve enough space", "insufficient memory for the java runtime",
                     "there is insufficient memory"]),
    ("memory_low", ["java.lang.outofmemoryerror"]),
    ("files", ["java.util.zip.zipexception", "invalid loc header", "invalid or corrupt jarfile",
               "zip end header not found", "could not find or load main class",
               "java.lang.noclassdeffounderror: net/minecraft", "classnotfoundexception: net.neoforged",
               "error: could not open"]),
    ("mod", ["missing or unsupported mandatory dependencies", "mod loading has failed",
             "modloadingexception", "found duplicate mods", "duplicate mods", "mixin apply failed",
             "mixinapplyerror", "suspected mod", "failed to load correctly", "requires mod",
             "incompatible mod set"]),
]

TAIL_BYTES = 400 * 1024   # читаем конец лога: причина почти всегда в последних строчках


def read_tail(path):
    try:
        with open(path, "rb") as f:
            f.seek(0, os.SEEK_END)
            size = f.tell()
            f.seek(max(0, size - TAIL_BYTES))
            return f.read().decode("utf-8", "replace")
    except OSError:
        return ""


def newest_file(pattern, started):
    # Самый свежий файл по шаблону, появившийся после запуска игры (или None)
    files = [path for path in glob.glob(pattern) if os.path.getmtime(path) >= started - 5]
    return max(files, key=os.path.getmtime) if files else None


def mod_details(text):
    # Строчки, где игра пишет, какой мод виноват (не больше 8 штук)
    lines = []
    keep_next = 0
    for line in text.splitlines():
        low = line.lower()
        if ("suspected mod" in low or "mod id:" in low or "requires" in low or "duplicate" in low
                or "description:" in low or "is missing" in low or "mod file:" in low):
            keep_next = 3 if "suspected mod" in low else 0
            lines.append(line.strip())
        elif keep_next and line.strip():
            lines.append(line.strip())
            keep_next -= 1
        if len(lines) >= 8:
            break
    # Убираем повторы, порядок сохраняем
    return list(dict.fromkeys(line[:160] for line in lines if line))


def analyze(game_dir, log_path, started):
    # Возвращаем {"kind": ..., "details": [строчки для игрока], "report": файл, который стоит открыть}
    crash_report = newest_file(os.path.join(game_dir, "crash-reports", "crash-*.txt"), started)
    java_crash = newest_file(os.path.join(game_dir, "hs_err_pid*.log"), started)
    report_text = read_tail(crash_report) if crash_report else ""
    text = report_text + "\n" + read_tail(log_path)
    low = text.lower()
    for kind, words in SIGNS:
        if any(word in low for word in words):
            details = mod_details(report_text or text) if kind == "mod" else []
            return {"kind": kind, "details": details, "report": crash_report or log_path}
    if java_crash:
        return {"kind": "java", "details": [], "report": java_crash}
    return {"kind": "unknown", "details": mod_details(report_text) if report_text else [],
            "report": crash_report or log_path}
