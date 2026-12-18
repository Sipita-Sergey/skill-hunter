#!/usr/bin/env python3
"""Собирает из репозитория раздачу Хантера для установки без терминала.

dist/skill-hunter.zip — скилл целиком для раздела «Навыки» (Claude, ChatGPT): внутри одна папка
                        skill-hunter/ с SKILL.md сверху; в шапке SKILL.md только name и description
                        (загрузка навыков может отвергнуть незнакомые ей поля), VERSION внутри.
dist/skill-hunter.md  — Хантер одним файлом для проекта и для любой другой нейронки: SKILL.md и шаги
                        00–04 и 07 — то, что нужно ветке «только поиск». Шага 06 и справочника угроз
                        в нём нет: проверки кода без терминала всё равно нет, а дословные образцы
                        вредного кода в прикреплённом файле могут вызвать отказ нейронки работать.
                        Первая строка после заголовка — «Версия: X»: по ней шаг 00 знает свою версию.

Зачем: руками поддерживается только репозиторий. Раздача собирается из него заново при каждой
правке, поэтому расходиться с репозиторием ей не на чем.

Запуск: python3 tools/build-dist.py  (из корня репозитория; в Windows — python)
"""
import pathlib
import re
import sys
import zipfile

ROOT = pathlib.Path(__file__).resolve().parent.parent
DIST = ROOT / "dist"
NAME = "skill-hunter"
REPO = "https://github.com/Sipita-Sergey/skill-hunter"

# Что входит в скилл. Инструкции установки, README, сборка и проверки разработки в скилл не кладутся.
SKILL_FILES = ["SKILL.md", "AGENTS.md", "VERSION", "CHANGELOG.md", "LICENSE",
               "references/ugrozy-shablony.md", "tools/zabrat-opis.py", "tools/pesochnica-gate.py",
               # Журнал и сторож обновлений: в «Навыках» хуков нет, сторож там не встанет и ничего не делает;
               # скрипт журнала шаги зовут и там, где есть постоянный диск.
               "tools/zhurnal-obnovleniy.py", "tools/obnovlenie_obshchee.py", "tools/obnovlenie-gate.py",
               "tools/obnovlenie-zametil.py", "tools/postavit-storozh.py"]
STEPS_ALL = sorted(p.name for p in (ROOT / "steps").glob("*.md"))
# Ветка «только поиск»: шаги 00–04 и 07 (SKILL.md, «Три ветки среды»).
STEPS_SINGLE = ["00-proverit-versiyu-i-sredu.md", "01-ponyat-zadachu.md", "02-obojti-kuriruemye.md",
                "03-iskat-shiroko.md", "04-otobrat-finalistov.md", "07-sobrat-otvet.md"]

# Литеральные опасные последовательности (обратная кавычка после «!» и блок с «!»): в файле для
# браузерных нейронок их быть не должно — их место только в справочнике шага 06.
LITERALS = ("!" + "`", "`" * 3 + "!")

SINGLE_HEAD = """# Хантер — одним файлом (поиск без проверки кода)

Версия: {version}

> Этот файл — Хантер для нейронки, которая не выполняет команды: он ищет готовый скилл, плагин или
> MCP-сервер под задачу и сравнивает кандидатов. Код кандидатов он здесь не проверяет: шагов 05, 06,
> 08 и справочника угроз в этом файле нет. Поэтому работай веткой «только поиск» (шаги 00–04 и 07,
> ответ вида «б»): у каждого кандидата — «вердикта нет: код не прочитан», без SAFE, CAUTION и DANGER,
> и одна фраза, где проверку можно сделать (Claude Code, вкладка Code в приложении Claude Desktop,
> Codex). Так — даже если у тебя есть терминал: полная версия ставится по {repo}/blob/main/INSTALL-FOR-AI.md.
> Ссылки вида `steps/0N-….md` ниже означают раздел «Шаг 0N» в этом же файле; своя версия — строка
> «Версия:» выше.
>
> Автор — Сергей Сипита. Источник: {repo}

"""


def front_and_body(text):
    m = re.match(r"^---\n(.*?)\n---\n?(.*)$", text, re.S)
    if not m:
        sys.exit("SKILL.md без шапки --- … ---: собрать нельзя")
    return m.group(1), m.group(2)


def skill_md_for_upload():
    """SKILL.md для загрузки в «Навыки»: в шапке только name и description, тело — как в репозитории."""
    head, body = front_and_body((ROOT / "SKILL.md").read_text(encoding="utf-8"))
    keep, take = [], False
    for line in head.splitlines():
        key = line.split(":", 1)[0] if not line.startswith((" ", "\t")) else None
        if key is not None:
            take = key in ("name", "description")
        if take:
            keep.append(line)
    return "---\n" + "\n".join(keep) + "\n---\n" + body


def build_zip():
    missing = [rel for rel in SKILL_FILES + [f"steps/{s}" for s in STEPS_ALL] if not (ROOT / rel).is_file()]
    if missing:
        sys.exit("нет файлов для архива: " + ", ".join(missing))
    out = DIST / f"{NAME}.zip"
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for rel in SKILL_FILES + [f"steps/{s}" for s in STEPS_ALL]:
            if rel == "SKILL.md":
                z.writestr(f"{NAME}/SKILL.md", skill_md_for_upload())
            else:
                z.write(ROOT / rel, f"{NAME}/{rel}")
    return out


def build_single():
    version = (ROOT / "VERSION").read_text(encoding="utf-8").strip()
    _, body = front_and_body((ROOT / "SKILL.md").read_text(encoding="utf-8"))
    parts = [SINGLE_HEAD.format(version=version, repo=REPO).rstrip(), body.strip()]
    for name in STEPS_SINGLE:
        step = (ROOT / "steps" / name).read_text(encoding="utf-8").strip()
        step = re.sub(r"^# ", "## ", step, count=1)  # заголовок шага — раздел этого файла
        parts.append(f"---\n\n# Шаг {name[:2]} (steps/{name})\n\n{step}")
    text = "\n\n".join(parts) + "\n"
    bad = [lit for lit in LITERALS if lit in text]
    if bad:
        sys.exit("в файле одним файлом нашлась литеральная опасная последовательность — её место только в справочнике шага 06")
    out = DIST / f"{NAME}.md"
    out.write_text(text, encoding="utf-8")
    return out


if __name__ == "__main__":
    DIST.mkdir(exist_ok=True)
    for path in (build_zip(), build_single()):
        print(f"{path.relative_to(ROOT)}  {path.stat().st_size} байт")
