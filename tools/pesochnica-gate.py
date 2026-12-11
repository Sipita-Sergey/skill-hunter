#!/usr/bin/env python3
"""Хук PreToolUse(Bash) скилла skill-hunter для Claude Code: чужой код из папки запуска только читается.

Зачем. Клон чужого репозитория лежит в папке запуска skill-hunter-<год>-<месяц>-<день>-<номер> во временной
папке системы и должен быть прочитан, а не запущен: в нём могут быть хуки, установочные скрипты и команды,
которые сработают при запуске или установке. Фраза «ничего не запускай» в тексте модель выполнит почти
всегда, а хук — всегда. В Codex и других средах хука нет: там те же запреты держит текст SKILL.md.

Что запрещает (и называет причину в отказе):
  1. Запуск файла из папки запуска: интерпретатором (python, node, bash, sh, ruby, perl, php, deno, bun…)
     или напрямую по пути, а также source / «.».
  2. Установку и запуск пакетов: npm/pnpm/yarn install, ci, add; pip install; npx, uvx, pipx run —
     когда команда относится к папке запуска (путь или рабочая папка внутри неё).
  3. Перенос файлов из папки запуска в папки скиллов (.claude/skills, .agents/skills): cp, mv, rsync, ln,
     install, а также клонирование прямо в такую папку (git clone). Установка идёт свежим клоном на
     проверенном коммите во временную папку установки skill-hunter-ustanovka-…, а не копией из папки запуска.
  4. Ключи разрешённых команд, которыми можно запустить программу: `rg --pre` (запускает команду на
     каждом файле), `git clone --upload-pack` и `git --exec`, `git -c` / `--config` (git выполнит
     команду из настройки, например core.fsmonitor или core.sshCommand).

Чего НЕ запрещает. Собственный скрипт скилла `zabrat-opis.py`, которому папка запуска передана как аргумент
--dest: он лежит в папке скилла и клон не запускает. Перенос из временной папки установки
(skill-hunter-ustanovka-…) в папку скиллов — это установка по «да» (шаг 08) и самообновление (шаг 00);
что «да» получено, хук знать не может — это держит текст шагов.

Хук запускается командой python3: где её нет, хук молчит, и песочницу держит только текст SKILL.md.
Вход — JSON хука на stdin. Отказ — JSON с permissionDecision=deny; иначе молчит и выходит с 0.
Мягкая деградация: битый вход или неожиданный вид команды — пропустить (exit 0), а не сломать работу.
"""
import json
import re
import shlex
import sys

SANDBOX = re.compile(r"skill-hunter-\d{4}-\d{2}-\d{2}-\d+")
INTERPRETERS = {
    "python", "python2", "python3", "node", "nodejs", "deno", "bun", "bash", "sh", "zsh", "dash", "ksh",
    "ruby", "perl", "php", "lua", "pwsh", "powershell", "osascript", "java", "go",
}
PKG_RUNNERS = {"npx", "uvx", "pipx", "bunx", "pnpx"}
PKG_MANAGERS = {"npm", "pnpm", "yarn", "pip", "pip3", "uv", "poetry", "bun", "composer", "gem", "cargo"}
INSTALL_VERBS = {"install", "i", "ci", "add", "run", "exec", "sync", "update", "rebuild", "build", "test", "start"}
COPIERS = {"cp", "mv", "rsync", "ln", "install", "tee", "dd"}
# Ключи git, после которых git запускает постороннюю программу.
GIT_EXEC_FLAGS = ("--upload-pack", "--receive-pack", "--exec", "--config", "--config-env", "--ext-diff", "--textconv",
                  "--template")
# git -C разрешён только в клоны маркетплейсов Anthropic (шаг 02) и только командами, которые не запускают программ из настроек:
# в чужом клоне вложенный «голый» репозиторий мог бы запустить программу по своей настройке (fsmonitor и подобное).
GIT_C_PATH = re.compile(r"skill-hunter-\d{4}-\d{2}-\d{2}-\d+[/\\\\]marketplaces[/\\\\][^/\\\\\s]+[/\\\\]?$")
GIT_C_SUBCOMMANDS = {"sparse-checkout", "rev-parse", "log", "ls-tree", "cat-file"}
SKILL_DIRS = (".claude/skills", ".agents/skills", ".claude\\skills", ".agents\\skills")


def deny(reason: str) -> None:
    print(json.dumps({"hookSpecificOutput": {
        "hookEventName": "PreToolUse",
        "permissionDecision": "deny",
        "permissionDecisionReason": reason,
    }}, ensure_ascii=False))
    sys.exit(0)


def segments(cmd: str):
    """Грубо делит команду на простые команды по ; && || | и переводам строки."""
    for part in re.split(r"\n|;|&&|\|\||\||`|\$\(|\)", cmd):
        part = part.strip()
        if part:
            yield part


def tokens(seg: str):
    try:
        toks = shlex.split(seg, posix=True)
    except ValueError:
        toks = seg.split()
    while toks and re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*=.*", toks[0]):  # VAR=value перед командой
        toks = toks[1:]
    return toks


ABS_PATH = re.compile(r"^([A-Za-z]:)?[/\\]")


def is_abs(path: str) -> bool:
    return bool(ABS_PATH.match(path))


def in_sandbox(text: str) -> bool:
    return bool(SANDBOX.search(text))


def first_script_arg(toks):
    """Первый аргумент интерпретатора, который не флаг: сам запускаемый файл (или код после -c)."""
    skip_next = False
    for t in toks[1:]:
        if skip_next:
            skip_next = False
            continue
        if t in ("-c", "-e", "-m", "-p", "-r"):
            return t + " …"  # код передан строкой: запуск произвольного кода
        if t.startswith("-"):
            continue
        return t
    return ""


def main():
    try:
        data = json.load(sys.stdin)
    except Exception:
        sys.exit(0)
    cmd = (data.get("tool_input") or {}).get("command", "")
    cwd = data.get("cwd", "") or ""
    if not cmd:
        sys.exit(0)

    cwd_in_box = in_sandbox(cwd)
    cd_into_box = False

    for seg in segments(cmd):
        toks = tokens(seg)
        if not toks:
            continue
        prog = re.split(r"[/\\]", toks[0])[-1].lower()
        if prog.endswith(".exe"):
            prog = prog[:-4]
        rest = " ".join(toks[1:])
        raw = seg  # сырой текст: shlex съедает обратные косые черты путей Windows

        if prog == "cd" and len(toks) > 1 and in_sandbox(toks[1]):
            cd_into_box = True
            continue
        here = cwd_in_box or cd_into_box

        # 1. Запуск файла из песочницы.
        if prog in ("source", ".") and len(toks) > 1 and in_sandbox(toks[1]):
            deny("Запрет песочницы: файл из папки запуска skill-hunter-… нельзя подключать командой source — чужой код только читается. Прочитай его инструментом Read.")
        if in_sandbox(toks[0]) or in_sandbox(raw.split(None, 1)[0]):
            deny("Запрет песочницы: файл из папки запуска skill-hunter-… нельзя запускать — чужой код только читается. Прочитай его инструментом Read и вынеси вердикт по тексту.")
        if (toks[0].startswith("./") or toks[0].startswith("../")) and here:
            deny("Запрет песочницы: нельзя запускать файл из папки запуска skill-hunter-… — чужой код только читается.")
        if prog in INTERPRETERS or re.fullmatch(r"python[\d.]*", prog):
            arg = first_script_arg(toks)
            if arg.endswith("…") and in_sandbox(rest):
                deny("Запрет песочницы: код, переданный интерпретатору строкой, обращается к папке запуска skill-hunter-… — чужой код только читается инструментом Read.")
            if arg and (in_sandbox(arg) or (here and not is_abs(arg) and not arg.startswith("-"))):
                deny("Запрет песочницы: интерпретатор не должен запускать файл из папки запуска skill-hunter-… — чужой код только читается. Прочитай файл инструментом Read; запускать его до установки и до «да» человека нельзя.")

        # 2. Установка и запуск пакетов в песочнице.
        if prog in PKG_RUNNERS and (here or in_sandbox(rest)):
            deny("Запрет песочницы: npx, uvx и подобное скачивают и запускают чужой код. Сначала вердикт и «да» человека; установка — только шагом 08 после «да».")
        if prog in PKG_MANAGERS and len(toks) > 1 and toks[1] in INSTALL_VERBS and (here or in_sandbox(rest)):
            deny("Запрет песочницы: установка и сборка пакетов исполняют чужие установочные скрипты. Клон только читается; установка — шагом 08 после «да» человека.")
        if prog in PKG_MANAGERS and "install" in toks[1:3] and (here or in_sandbox(rest)):
            deny("Запрет песочницы: установка пакетов из песочницы запрещена; установка — шагом 08 после «да» человека.")

        # 4. Ключи разрешённых команд, запускающие программы.
        if prog == "rg" and any(t == "--pre" or t.startswith("--pre=") for t in toks[1:]):
            deny("Запрет песочницы: ключ rg --pre запускает программу на каждом файле клона — чужой код только читается. Ищи без него.")
        if prog == "git":
            # -c до подкоманды — настройка git (может запустить программу); после неё у switch, commit и др. это
            # обычный ключ (git switch -c ветка). У clone и после подкоманды -c — та же настройка.
            sub_i = 1
            while sub_i < len(toks) and toks[sub_i].startswith("-"):
                sub_i += 2 if toks[sub_i] in ("-C", "-c", "--git-dir", "--work-tree", "--namespace") else 1
            sub = toks[sub_i] if sub_i < len(toks) else ""
            for n, t in enumerate(toks[1:], 1):
                is_cfg = t.startswith("-c") and (n < sub_i or sub in ("clone", ""))
                if is_cfg or t.startswith("--config") or t.startswith(GIT_EXEC_FLAGS) or (t.startswith("-u") and "clone" in toks):
                    deny("Запрет песочницы: этот ключ git запускает программу по настройке или адресу из чужого репозитория. Читай клон командами без -c, --config, --upload-pack и --exec.")
            if "-C" in toks[1:-1]:
                i = toks.index("-C", 1)
                c_path = toks[i + 1]
                c_sub = next((t for t in toks[i + 2:] if not t.startswith("-")), "")
                if in_sandbox(c_path) and not (GIT_C_PATH.search(c_path) and c_sub in GIT_C_SUBCOMMANDS):
                    deny("Запрет песочницы: git -C разрешён только в клоны маркетплейсов (marketplaces/<имя>) и только командами sparse-checkout, rev-parse, log, ls-tree, cat-file. Клон кандидата читай инструментами Read, Grep и командой rg: git в нём может запустить программу по настройке из чужого репозитория.")
            if "clone" in toks and any(d in raw for d in SKILL_DIRS):
                deny("Запрет песочницы: клонировать чужой репозиторий прямо в папку скиллов нельзя — Claude подхватит скилл сразу. Клон кладётся во временную папку вне папок скиллов, переход на коммит и сверка — потом перенос (шаг 08).")

        # 3. Перенос из песочницы в папки скиллов.
        if prog in COPIERS and in_sandbox(raw) and any(d in raw for d in SKILL_DIRS):
            deny("Запрет песочницы: чужой скилл не копируют из папки запуска skill-hunter-… в папки скиллов. Ставится свежий клон на проверенном коммите после «да» (шаг 08), а не копия из папки запуска.")

    sys.exit(0)


if __name__ == "__main__":
    main()
