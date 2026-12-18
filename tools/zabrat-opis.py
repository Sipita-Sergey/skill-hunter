#!/usr/bin/env python3
"""Забрать чужой репозиторий (или папку, или пакет) в песочницу и описать его, ничего не запуская.

Шаг 05 скилла skill-hunter. Что делает скрипт и зачем:
  1. Клонирует репозиторий в подпапку песочницы без подмодулей и без хуков — или копирует локальную
     папку. Из клона ничего не запускается и не устанавливается: код читается, а не исполняется.
  2. Записывает полный номер коммита (у локальной папки — отпечаток содержимого). Вердикт безопасности
     привязан к этому номеру: если автор позже подменит код, номер перестанет совпадать.
  3. Пишет опись `opis-<имя>.md`: список файлов, отметки о симлинках, подмодулях, скриптах, `.claude/`,
     `.codex/`, `.agents/`, `.mcp.json`, `package.json`, и механические находки — невидимые символы,
     HTML-комментарии, слишком большие файлы. Человек этого не видит, а модель читает.
  4. При обновлении забирает ещё и стоящую версию и пишет в опись «Разницу»: новые, изменённые и удалённые
     файлы, права, адреса, зависимости, скрипты установки — по коду, а не по описанию изменений. Построчно —
     в `raznitsa-<имя>.diff`. Стоящую достать не удалось — «сравнить не с чем, проверяется вся версия».
     С --pravki сравнивает ещё стоящую у человека папку с проверенным коммитом: что человек поправил сам.
  5. Пакет npm или PyPI забирает опубликованным архивом, без установки и без запуска его скриптов.

Запуск (на Windows вместо python3 — python):
  python3 zabrat-opis.py --src <адрес | автор/репозиторий | путь | npm:пакет@версия | pypi:пакет==версия>
      --dest <папка запуска> [--ref <ветка|коммит>] [--podpapka <папка плагина или скилла в репозитории>]
      [--stoyala <коммит | номер версии | путь к стоящей папке | неизвестна>] [--pravki <стоящая папка у человека>]

Папка запуска обязана называться skill-hunter-<год>-<месяц>-<день>-<номер> и лежать вне папок скиллов
(.claude/skills, .agents/skills): так чужой код не окажется там, откуда среда подхватила бы его сама.
"""
import argparse
import difflib
import hashlib
import importlib.util
import os
import re
import shutil
import subprocess
import sys
import tarfile
import unicodedata
import zipfile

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


def nastroyki():
    """Файл настроек рядом (в раздаче его нет): своя песочница и свой вид адресов."""
    put = os.path.join(os.path.dirname(os.path.abspath(__file__)), "nastroyki_ofisa.py")
    if not os.path.isfile(put):
        return None
    spec = importlib.util.spec_from_file_location("nastroyki_ofisa", put)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


N = nastroyki()


def normalize_src(src: str) -> str:
    if os.path.exists(src):
        return src
    if N is not None and hasattr(N, "norm_adres"):
        src = N.norm_adres(src)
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
    if N is not None and hasattr(N, "PESOCHNICA"):
        if not N.PESOCHNICA[0].match(norm):
            fail(N.PESOCHNICA[1].format(dest=dest))
    elif not RUN_DIR.search(norm) or SKILL_DIRS.search(norm):
        fail(f"папка {dest} — не папка запуска Хантера (skill-hunter-<год>-<месяц>-<день>-<номер> во временной папке системы, вне папок скиллов). Чужой код кладут только туда: из любой другой папки (особенно из папок скиллов) его могут подхватить и исполнить раньше проверки.")
    os.makedirs(dest, exist_ok=True)
    return dest


class NeDostal(Exception):
    """Версию получить не удалось: причина — словами."""


PAKET = re.compile(r"^(npm|pypi):(@?[^@=]+)(?:(?:@|==)(.+))?$")


def arhiv(src: str, target: str) -> str:
    """Скачивает опубликованный архив пакета и распаковывает. Ничего не устанавливает и не запускает."""
    reestr, imya, versiya = PAKET.match(src).groups()
    if not versiya:
        raise NeDostal(f"у пакета {imya} не названа версия: укажи точную, а не «последнюю»")
    sklad = target + "__arhiv"
    os.makedirs(sklad, exist_ok=True)
    if reestr == "npm":
        cmd = [shutil.which("npm") or "npm", "pack", "--ignore-scripts", "--silent", "--pack-destination", sklad, f"{imya}@{versiya}"]
    else:
        # только готовые колёса: сборка из исходников запустила бы чужой setup.py
        pip = shutil.which("pip") or shutil.which("pip3")
        cmd = ([pip] if pip else [sys.executable, "-m", "pip"]) + ["download", "--no-deps", "--only-binary=:all:", "--disable-pip-version-check", "-q", "-d", sklad, f"{imya}=={versiya}"]
    try:
        r = subprocess.run(cmd, cwd=sklad, capture_output=True, text=True, timeout=GIT_TIMEOUT)
    except (OSError, subprocess.TimeoutExpired) as e:
        raise NeDostal(f"архив {imya} {versiya} не скачался: {e}") from None
    faily = [os.path.join(sklad, f) for f in os.listdir(sklad)]
    if r.returncode != 0 or len(faily) != 1:
        shutil.rmtree(sklad, ignore_errors=True)
        raise NeDostal(f"архив {imya} {versiya} не скачался: {((r.stderr or r.stdout).strip().splitlines() or ['причина не названа'])[-1]}")
    try:
        if faily[0].endswith((".whl", ".zip")):
            with zipfile.ZipFile(faily[0]) as z:
                z.extractall(target)  # zipfile сам отбрасывает «..» и абсолютные пути
        else:
            with tarfile.open(faily[0]) as t:
                t.extractall(target, filter="data")  # отказ на путях наружу, ссылках наружу и устройствах
    except (tarfile.TarError, zipfile.BadZipFile, OSError) as e:
        raise NeDostal(f"архив {imya} {versiya} не распаковался: {e}") from None
    shutil.rmtree(sklad)
    return versiya


def dostat_stoyashchuyu(src, stoyala, target):
    """Стоящая версия рядом с новой. Возвращает папку или бросает NeDostal."""
    if not stoyala or stoyala in ("неизвестна", "не закреплена"):
        raise NeDostal("стоящая версия не записана")
    if os.path.isdir(stoyala):
        shutil.copytree(stoyala, target, symlinks=True, ignore=shutil.ignore_patterns(".git", "__pycache__"))
    elif PAKET.match(src):
        reestr, imya, _ = PAKET.match(src).groups()
        arhiv(f"{reestr}:{imya}@{stoyala}", target)
    elif os.path.isdir(src):
        raise NeDostal(f"источник — локальная папка, а стоящая версия «{stoyala}» — не путь к папке")
    else:
        for args, cwd in ((["init", "-q", target], None), (["fetch", "-q", "--depth", "1", src, stoyala], target),
                          (["checkout", "-q", "--detach", "FETCH_HEAD"], target)):
            r = run_git(args, cwd)
            if r.returncode != 0:
                raise NeDostal(f"версии {stoyala} в источнике нет: {((r.stderr or '').strip().splitlines() or ['причина не названа'])[-1]}")
    return target


ADRES = re.compile(r"(?:https?|wss?|ftp|ssh|git)://[^\s\"'`<>)\]}|\\]+|\b\d{1,3}(?:\.\d{1,3}){3}(?::\d+)?\b")
ZAVISIMOSTI = {"package.json", "requirements.txt", "pyproject.toml", "setup.py", "setup.cfg", "METADATA", "Cargo.toml", "go.mod", "Gemfile"}


def prochest(p):
    try:
        if os.path.islink(p) or not is_text(p):
            return None
        with open(p, encoding="utf-8", errors="replace") as f:
            return f.read().splitlines()
    except OSError:
        return None


def raznitsa(staraya, novaya, diff_path):
    """Что пришло с обновлением — по содержимому файлов. Список строк для описи; построчный дифф — в файл."""
    a, b = dict((rel, p) for p, rel in walk_files(staraya)), dict((rel, p) for p, rel in walk_files(novaya))
    bezvers = lambda rel: re.sub(r"-\d[\w.]*\.dist-info/", ".dist-info/", rel)  # у PyPI номер версии стоит в имени папки
    a, b = {bezvers(k): v for k, v in a.items()}, {bezvers(k): v for k, v in b.items()}

    def sled(p):
        if os.path.islink(p):
            return "→ " + os.readlink(p)
        with open(p, "rb") as f:
            return hashlib.sha256(f.read()).hexdigest()

    novye, udal = sorted(set(b) - set(a)), sorted(set(a) - set(b))
    izm = [k for k in sorted(set(a) & set(b)) if sled(a[k]) != sled(b[k])]
    prava = [f"{k}: {oct(os.lstat(a[k]).st_mode & 0o777)[2:]} → {oct(os.lstat(b[k]).st_mode & 0o777)[2:]}" for k in sorted(set(a) & set(b))
             if (os.lstat(a[k]).st_mode ^ os.lstat(b[k]).st_mode) & 0o111]
    adresa, zavis, ustan, razr, dv = [], [], [], [], []
    bylo_adresov = {x for p in a.values() for s in prochest(p) or [] for x in ADRES.findall(s)}
    with open(diff_path, "w", encoding="utf-8") as out:
        for k in sorted(novye + izm + udal):
            s1, s2 = prochest(a[k]) if k in a else [], prochest(b[k]) if k in b else []
            if s1 is None or s2 is None:
                dv.append(k + (" — новый" if k not in a else " — удалён" if k not in b else " — изменён"))
                out.write(f"=== {k}: не текст, построчно не сравнить\n")
                continue
            out.write("\n".join(difflib.unified_diff(s1, s2, "стояла/" + k, "новая/" + k, lineterm="")) + "\n")
            staroe = set(s1)
            for n, s in enumerate(s2, 1):
                if s in staroe:
                    continue
                adresa += [f"{k}:{n} — {x}" for x in ADRES.findall(s) if x not in bylo_adresov]
                if os.path.basename(k) in ZAVISIMOSTI:
                    zavis.append(f"{k}:{n} — {s.strip()[:160]}")
                if re.search(r'"(preinstall|install|postinstall|prepare)"\s*:', s):
                    ustan.append(f"{k}:{n} — {s.strip()[:160]}")
                if re.search(r"allowed-tools|permissions|\"hooks\"|^hooks:|PreToolUse|PostToolUse|SessionStart|mcpServers", s):
                    razr.append(f"{k}:{n} — {s.strip()[:160]}")
    for k in novye + izm:
        if k.split("/")[0] in ("hooks", ".claude") or os.path.basename(k) in (".mcp.json", "hooks.json", "settings.json"):
            razr.append(f"{k} — файл хуков или настроек: {'новый' if k in novye else 'изменён'}")

    def blok(nazv, sp):
        return [f"- **{nazv} ({len(sp)}):**" + ("" if sp else " нет")] + [f"  - {x}" for x in sp]
    return (blok("новые файлы", novye) + blok("изменённые файлы", izm) + blok("удалённые файлы", udal) + blok("право на запуск изменилось", prava)
            + blok("новые адреса", adresa) + blok("изменённые строки зависимостей", zavis) + blok("скрипты установки", ustan)
            + blok("разрешения, хуки, MCP", razr) + blok("двоичные — построчно не сравнить", dv)), len(novye) + len(izm) + len(udal) + len(prava)


def pravki_cheloveka(proverennaya, stoit, stoyala, diff_path):
    """Что человек поправил сам: стоящая у него папка против проверенной стоящей версии (Р24)."""
    if not os.path.isdir(stoit):
        return ["## Правки человека в стоящей папке", "", f"- Папки {stoit} нет: сравнить не с чем.", ""]
    if os.path.isdir(stoyala):
        return ["## Правки человека в стоящей папке", "",
                "- Стоящая версия взята из самой папки, а не из журнала: отделить правки человека от пришедших нельзя.", ""]
    stroki, n = raznitsa(proverennaya, stoit, diff_path)
    return (["## Правки человека в стоящей папке", "", f"- Стоящая папка: {stoit}", f"- Проверенная версия: {stoyala}",
             f"- Отличий: {n}" + (f", построчно — {diff_path}" if n else " — человек ничего не правил")]
            + stroki + [""])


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


def write_opis(path, src, ref_note, version, version_kind, name, files, marks, findings, binaries, razn=()):
    out = [f"# Опись: {name}", "",
           f"- Адрес: {src}",
           f"- Версия: {version}" + (f" ({version_kind})" if version_kind else ""),
           f"- Запрошено: {ref_note}",
           f"- Двоичных файлов (шрифты, картинки, документы; текстом не читаются): {binaries}", ""]
    out += list(razn)
    out += [f"## Находки скрипта ({len(findings)})", ""]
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
    ap.add_argument("--podpapka", default="", help="папка плагина внутри репозитория: опись и разница — только по ней")
    ap.add_argument("--stoyala", default=None, help="обновление: стоящая версия — коммит, номер, путь или «неизвестна»")
    ap.add_argument("--pravki", default="", help="обновление: стоящая у человека папка — сравнить с проверенной стоящей версией")
    a = ap.parse_args()

    dest = check_dest(a.dest)
    src = normalize_src(a.src)
    pak = PAKET.match(src)
    name = repo_name(pak.group(2)) if pak else repo_name(src)
    if a.podpapka:
        a.podpapka = os.path.normpath(a.podpapka)
        if a.podpapka.startswith(("..", "/")):
            fail("подпапка называется путём внутри репозитория, без «..».")
        name += "-" + re.sub(r"[^\w.-]", "_", a.podpapka)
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
    elif pak:
        if os.path.exists(target):
            fail(f"папка {target} уже есть. Не перезаписываю.")
        try:
            version, kind = arhiv(src, target), f"номер выпуска в реестре {pak.group(1)}, прочитан сам опубликованный архив"
        except NeDostal as e:
            fail(f"{e}. Запиши в ход.md «не удалось забрать» с причиной и иди к следующему кандидату; обходных путей не ищи.")
    else:
        version = clone(src, target, a.ref)
        kind = "полный номер коммита"

    koren = os.path.join(target, a.podpapka) if a.podpapka else target
    if not os.path.isdir(koren):
        fail(f"в этой версии нет папки {a.podpapka}: проверь подпапку плагина.")
    files, marks, findings, binaries = scan(koren)
    razn, skolko = [], ""
    if a.stoyala is not None:
        razn = ["## Разница: стоящая версия → новая", "", f"- Стоит: {a.stoyala}", f"- Придёт: {version}"]
        try:
            st = dostat_stoyashchuyu(src, a.stoyala, target + "__stoyala")
            st = os.path.join(st, a.podpapka) if a.podpapka and not os.path.isdir(a.stoyala) else st
            if not os.path.isdir(st):
                raise NeDostal(f"в стоящей версии нет папки {a.podpapka}")
            diff = os.path.join(dest, f"raznitsa-{name}.diff")
            stroki, n = raznitsa(st, koren, diff)
            razn += [f"- Построчно: {diff}"] + stroki + [""]
            skolko = f"Разница: изменений {n}, построчно — {diff}"
            if a.pravki:
                razn += pravki_cheloveka(st, a.pravki, a.stoyala, os.path.join(dest, f"pravki-{name}.diff"))
        except NeDostal as e:
            shutil.rmtree(target + "__stoyala", ignore_errors=True)
            skolko = f"Разница: сравнить не с чем, проверяется вся версия ({e})"
            razn += [f"- {skolko.removeprefix('Разница: ')}", ""]
            if a.pravki:
                razn += ["## Правки человека в стоящей папке", "",
                         "- Отделить правки человека от пришедших нельзя: стоящей версии нет в журнале или её не достать.", ""]
    opis = os.path.join(dest, f"opis-{name}.md")
    write_opis(opis, src, a.ref or "последняя версия основной ветки на момент клонирования", version, kind, name, files, marks, findings, binaries, razn)
    print(f"✅ Забрал {src} → {target}")
    print(f"Версия: {version}")
    print(f"Файлов: {len(files)}, отметок: {len(marks)}, находок скрипта: {len(findings)}")
    if skolko:
        print(skolko)
    print(f"Опись: {opis}")


if __name__ == "__main__":
    main()
