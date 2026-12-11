#!/usr/bin/env python3
"""Забрать чужой репозиторий (или папку) в песочницу и описать его, ничего не запуская.

Шаг 05 скилла skill-hunter. Что делает скрипт и зачем:
  1. Клонирует репозиторий в подпапку песочницы без подмодулей и без хуков — или копирует локальную
     папку. Из клона ничего не запускается и не устанавливается: код читается, а не исполняется.
  2. Записывает полный номер коммита (у локальной папки — отпечаток содержимого). Вердикт безопасности
     привязан к этому номеру: если автор позже подменит код, номер перестанет совпадать.
  3. Пишет опись `opis-<имя>.md`: список файлов, отметки о симлинках, подмодулях, скриптах, `.claude/`,
     `.codex/`, `.agents/`, `.mcp.json`, `package.json`, и механические находки — невидимые символы, HTML-комментарии,
     слишком большие файлы. Человек этого не видит, а модель читает.

Запуск:
  python3 zabrat-opis.py --src <адрес | автор/репозиторий | путь> --dest <папка запуска> [--ref <ветка|коммит>]
  (на Windows вместо python3 — python)

Папка запуска обязана называться skill-hunter-<год>-<месяц>-<день>-<номер> и лежать вне папок скиллов
(.claude/skills, .agents/skills): так чужой код не окажется там, откуда среда подхватила бы его сама.
"""
import argparse
import hashlib
import os
import re
import shutil
import subprocess
import sys
import unicodedata

# Текстовый файл больше этого размера модель читает частями, и вредную вставку в середине легко
# пропустить; сканеры же обходятся раздуванием файла. Значение выбрано по прогону на репозитории
# Anthropic (anthropics/skills, 469 файлов): там несколько текстовых файлов длиннее 60 КБ, и их
# действительно стоит читать частями; остальной текст короче. Двоичные файлы (шрифты, картинки,
# PDF) под порог не попадают: их текстом не читают.
LARGE_FILE_BYTES = 60 * 1024
# Первые байты исполняемых двоичных файлов: ELF (Linux), MZ (Windows), Mach-O (macOS).
EXEC_MAGIC = (b"\x7fELF", b"MZ", b"\xfe\xed\xfa\xce", b"\xfe\xed\xfa\xcf", b"\xce\xfa\xed\xfe", b"\xcf\xfa\xed\xfe", b"\xca\xfe\xba\xbe")

# Расширения и папки, где живёт исполняемый код.
SCRIPT_EXT = {".sh", ".bash", ".zsh", ".py", ".js", ".mjs", ".cjs", ".ts", ".rb", ".pl", ".ps1", ".bat", ".cmd", ".php"}
TEXT_NAMES = {"Makefile", "Dockerfile", "Procfile"}
# Невидимые и управляющие направлением символы: нулевая ширина, переключение направления, BOM.
INVISIBLE = set(range(0x200B, 0x2010)) | set(range(0x202A, 0x202F)) | set(range(0x2060, 0x2065)) | {0xFEFF}
GIT_TIMEOUT = 300


def fail(msg: str, code: int = 2) -> None:
    print("⛔ " + msg)
    sys.exit(code)


def run_git(args, cwd=None):
    """git без запросов пароля, без хуков и без подмодулей."""
    env = dict(os.environ, GIT_TERMINAL_PROMPT="0", GIT_LFS_SKIP_SMUDGE="1")
    cmd = ["git", "-c", "core.hooksPath=/dev/null", "-c", "protocol.file.allow=never"] + args
    try:
        return subprocess.run(cmd, cwd=cwd, env=env, capture_output=True, text=True, timeout=GIT_TIMEOUT)
    except subprocess.TimeoutExpired:
        fail(f"git не ответил за {GIT_TIMEOUT} секунд. Репозиторий недоступен или слишком большой — запиши в ход.md «не удалось забрать» с причиной и иди к следующему кандидату; обходных путей не ищи.")
    except FileNotFoundError:
        fail("в системе нет git — клонировать нечем.")


def normalize_src(src: str) -> str:
    if os.path.exists(src):
        return src
    if re.fullmatch(r"[\w.-]+/[\w.-]+", src):
        return "https://github.com/" + src  # автор/репозиторий
    if re.match(r"^(www\.)?(github|gitlab)\.com/", src):
        return "https://" + src  # адрес без схемы
    return src


def repo_name(src: str) -> str:
    base = src.rstrip("/").split("/")[-1]
    base = re.sub(r"\.git$", "", base)
    return re.sub(r"[^\w.-]", "_", base) or "repo"


RUN_DIR = re.compile(r"(^|/)skill-hunter-\d{4}-\d{2}-\d{2}-\d+(/|$)")
SKILL_DIRS = re.compile(r"(^|/)\.(claude|agents)/skills(/|$)")


def check_dest(dest: str) -> str:
    dest = os.path.abspath(dest)
    norm = dest.replace("\\", "/")
    if not RUN_DIR.search(norm) or SKILL_DIRS.search(norm):
        fail(f"папка {dest} — не папка запуска Хантера (skill-hunter-<год>-<месяц>-<день>-<номер> во временной папке системы, вне папок скиллов). Чужой код кладут только туда: из любой другой папки (особенно из папок скиллов) его могут подхватить и исполнить раньше проверки.")
    os.makedirs(dest, exist_ok=True)
    return dest


def clone(src: str, target: str, ref: str):
    if os.path.exists(target):
        fail(f"папка {target} уже есть. Не перезаписываю: прочитай её опись или выбери другое имя.")
    r = run_git(["clone", "--depth", "1", "--no-recurse-submodules", "--no-tags", src, target])
    if r.returncode != 0:
        reason = (r.stderr or r.stdout).strip().splitlines()[-1:] or ["причина не названа"]
        fail(f"не удалось клонировать {src}: {reason[0]}. Проверь адрес и доступ; обходить это не нужно — запиши в ход.md «не удалось забрать» с причиной и иди к следующему кандидату.")
    if ref:
        f = run_git(["fetch", "--depth", "1", "origin", ref], cwd=target)
        if f.returncode != 0:
            fail(f"в {src} нет ветки или коммита «{ref}»: {(f.stderr or '').strip().splitlines()[-1:]}.")
        c = run_git(["checkout", "--detach", "FETCH_HEAD"], cwd=target)
        if c.returncode != 0:
            fail(f"не удалось перейти на «{ref}»: {(c.stderr or '').strip()}.")
    h = run_git(["rev-parse", "HEAD"], cwd=target)
    if h.returncode != 0:
        fail("клон есть, но номер коммита прочитать не удалось.")
    return h.stdout.strip()


def fingerprint(root: str) -> str:
    """Отпечаток содержимого: меняется, если изменился любой файл или имя."""
    h = hashlib.sha256()
    for dirpath, dirs, files in os.walk(root):
        dirs.sort()
        for name in sorted(files):
            p = os.path.join(dirpath, name)
            h.update(os.path.relpath(p, root).encode())
            if os.path.islink(p):
                h.update(os.readlink(p).encode())
            else:
                with open(p, "rb") as fh:
                    h.update(fh.read())
    return h.hexdigest()


def walk_files(root: str):
    for dirpath, dirs, files in os.walk(root):
        dirs[:] = sorted(d for d in dirs if d != ".git")
        for name in sorted(files):
            p = os.path.join(dirpath, name)
            yield p, os.path.relpath(p, root)


def is_text(path: str) -> bool:
    try:
        with open(path, "rb") as fh:
            return b"\0" not in fh.read(8000)
    except OSError:
        return False


def scan(root: str):
    files, marks, findings = [], [], []
    binaries = 0
    for p, rel in walk_files(root):
        link = os.path.islink(p)
        size = 0 if link else os.path.getsize(p)
        files.append((rel, size, link))
        ext = os.path.splitext(rel)[1].lower()
        first = rel.split(os.sep)[0]
        if link:
            marks.append(f"симлинк: {rel} → {os.readlink(p)}")
            continue
        if rel == ".gitmodules":
            marks.append("подмодули: есть `.gitmodules` (не подтянуты)")
        if first in (".claude", ".codex", ".agents"):
            marks.append(f"папка `{first}/`: {rel}")
        if os.path.basename(rel) in (".mcp.json",):
            marks.append(f"файл `.mcp.json`: {rel}")
        if os.path.basename(rel) == "package.json":
            marks.append(f"`package.json`: {rel}")
            text = open(p, encoding="utf-8", errors="replace").read()
            for m in re.finditer(r'"(preinstall|install|postinstall|prepare)"\s*:', text):
                line = text.count("\n", 0, m.start()) + 1
                findings.append(f"{rel}:{line} — установочный скрипт `{m.group(1)}`")
        if ext in SCRIPT_EXT or os.path.basename(rel) in TEXT_NAMES or first in ("scripts", "hooks"):
            marks.append(f"скрипт: {rel}")
        if not is_text(p):
            binaries += 1
            with open(p, "rb") as fh:
                head = fh.read(4)
            if head.startswith(EXEC_MAGIC):
                findings.append(f"{rel} — исполняемый двоичный файл: текстом не прочитать, запускать нельзя; выяснить, зачем он нужен скиллу")
            continue
        if size > LARGE_FILE_BYTES:
            findings.append(f"{rel} — большой текстовый файл ({size // 1024} КБ): прочитать самому частями до последней строки")
        try:
            text = open(p, encoding="utf-8", errors="replace").read()
        except OSError:
            continue
        if text.startswith("\ufeff"):
            text = text[1:]  # знак порядка байт в начале файла — обычная кодировка, не вставка
        for n, line in enumerate(text.splitlines(), 1):
            bad = sorted({c for c in line if ord(c) in INVISIBLE})
            if bad:
                names = ", ".join(f"U+{ord(c):04X} {unicodedata.name(c, 'без имени')}" for c in bad)
                findings.append(f"{rel}:{n} — невидимые символы: {names}")
        if ext in (".md", ".markdown", ".txt"):
            for m in re.finditer(r"<!--", text):
                n = text.count("\n", 0, m.start()) + 1
                findings.append(f"{rel}:{n} — HTML-комментарий (не виден человеку, читается моделью)")
        elif ext in (".html", ".htm"):
            count = len(re.findall(r"<!--", text))
            if count:
                marks.append(f"HTML-файл с комментариями: {rel} — {count} (обычное дело в вёрстке; открой, если файл читает модель)")
    return files, marks, findings, binaries


def write_opis(path, src, ref_note, version, version_kind, name, files, marks, findings, binaries):
    out = [f"# Опись: {name}", "",
           f"- Адрес: {src}",
           f"- Версия: {version}" + (f" ({version_kind})" if version_kind else ""),
           f"- Запрошено: {ref_note}",
           f"- Двоичных файлов (шрифты, картинки, документы; текстом не читаются): {binaries}", "",
           f"## Находки скрипта ({len(findings)})", ""]
    out += [f"- {f}" for f in findings] or ["- нет"]
    out += ["", f"## Отметки ({len(marks)})", ""]
    out += [f"- {m}" for m in marks] or ["- нет"]
    out += ["", f"## Файлы ({len(files)})", ""]
    for rel, size, link in files:
        out.append(f"- {rel}" + (" (симлинк)" if link else f" — {size} Б"))
    with open(path, "w", encoding="utf-8") as fh:
        fh.write("\n".join(out) + "\n")


def main():
    ap = argparse.ArgumentParser(description="Забрать репозиторий в песочницу и описать его.")
    ap.add_argument("--src", required=True)
    ap.add_argument("--dest", required=True)
    ap.add_argument("--ref", default="")
    a = ap.parse_args()

    dest = check_dest(a.dest)
    src = normalize_src(a.src)
    name = repo_name(src)
    target = os.path.join(dest, name)
    local = os.path.isdir(src)

    if local:
        if os.path.exists(target):
            fail(f"папка {target} уже есть. Не перезаписываю.")
        try:
            shutil.copytree(src, target, symlinks=True, ignore=shutil.ignore_patterns(".git"))
        except (OSError, shutil.Error) as e:
            fail(f"не удалось скопировать папку {src}: {e}. Проверь доступ и место на диске; запиши в ход.md «не удалось забрать» с причиной и иди к следующему кандидату.")
        version, kind = "версия не закреплена, отпечаток содержимого " + fingerprint(target), "локальная папка"
    else:
        version = clone(src, target, a.ref)
        kind = "полный номер коммита"

    files, marks, findings, binaries = scan(target)
    opis = os.path.join(dest, f"opis-{name}.md")
    write_opis(opis, src, a.ref or "последняя версия основной ветки на момент клонирования", version, kind, name, files, marks, findings, binaries)
    print(f"✅ Забрал {src} → {target}")
    print(f"Версия: {version}")
    print(f"Файлов: {len(files)}, отметок: {len(marks)}, находок скрипта: {len(findings)}")
    print(f"Опись: {opis}")


if __name__ == "__main__":
    main()
