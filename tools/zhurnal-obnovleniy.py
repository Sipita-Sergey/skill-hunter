#!/usr/bin/env python3
"""Журнал обновлений чужого: что стоит и что придёт, итог проверки, решение человека, что поставлено.

Где лежит журнал, знает сам скрипт (без файла настроек — ~/.claude/skill-hunter/obnovleniya.jsonl, на Windows —
от папки пользователя): шаги его не называют. По журналу сторож obnovlenie-gate.py решает, пропускать ли
команду обновления, а шаг 05 видит, что эта версия уже проверена, и знает, какая версия стоит. Время ставит
скрипт: сторож сравнивает его со временем сообщений человека, и «да», сказанное до итога, обновление не откроет.

Команды (вид: plugin-cc | mcp | skill; имя: drawio@drawio, context7, pdf-tools):
  versii ВИД ИМЯ        что стоит, откуда, какая версия придёт (ничего не меняет)
  naiti  ВИД ИМЯ [--versiya V]      что уже записано про эту вещь
  itog   ВИД ИМЯ --istochnik АДРЕС --stoyala V --versiya V --uroven SAFE|CAUTION|DANGER
         [--nahodka "файл:строка"] [--prishlo "что пришло"] [--papka ПАПКА_ЗАПУСКА] [--kommit КОММИТ]
  otvet  ВИД ИМЯ --versiya V --reshenie да|нет --slova "слова человека дословно"
  svoe   ВИД ИМЯ --slova "слова человека дословно"    человек сказал, что вещь его
  ustanovka ВИД ИМЯ --mesto ПАПКА --istochnik АДРЕС --versiya V --uroven УРОВЕНЬ [--kommit КОММИТ]
         что поставлено или обновлено: по этой записи следующее обновление знает стоящую версию
  storozh-otkaz [--slova "слова человека дословно" | --snyat]
         без флагов — показать, отказался ли человек от сторожа обновлений (тогда Хантер сторож не предлагает);
         --slova — записать отказ; --snyat — записать, что человек передумал и сторож снова можно ставить
Запуск: python3 zhurnal-obnovleniy.py … (на Windows — python).
"""
import argparse
import json
import os
import re
import sys
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import obnovlenie_obshchee as o  # noqa: E402


def stop(t):
    print("⛔ " + t)
    sys.exit(2)


def novaya_paketa(p, reestr):
    """Последняя версия пакета в его реестре. Только чтение карточки, ничего не ставится."""
    if reestr == "npm":
        return o.zapusk(["npm", "view", p, "version"], 30).strip() or "неизвестна"
    try:
        with urllib.request.urlopen(f"https://pypi.org/pypi/{p}/json", timeout=20) as r:
            return json.load(r)["info"]["version"]
    except Exception:
        return "неизвестна"


def versii(vid, imya):
    svoi = o._n("versii", None)  # виды вещей и места, которые знает только файл настроек
    if svoi and svoi(vid, imya):
        return
    if vid == "plugin-cc":
        st = o.plaginy_cc()
        k = o.klyuch_cc(imya, st)
        if not k:
            stop(f"плагина {imya} среди стоящих нет: {', '.join(st)}")
        d = st[k]
        print(f"вещь: plugin-cc {k}\nисточник: {d['adres']}\nподпапка: {d['podpapka'] or '— (весь репозиторий)'}\nстоит: {d['stoit']}"
              f"\nпридёт: {d['pridet'] or 'неизвестна'}\nОткуда «придёт»: локальная копия маркетплейса. Свежую версию в неё приносит "
              f"`claude plugin marketplace update {k.partition('@')[2]}` — стоящий плагин она не меняет.")
    elif vid == "mcp":
        s = o.vse_servery().get(imya)
        if not s:
            stop(f"сервера {imya} нет ни в .mcp.json, ни в ~/.claude.json")
        sp = o.spec_servera(s)
        if sp["tip"] == "adres":
            from urllib.parse import urlsplit
            u = urlsplit(sp["put"])  # в адресе бывает ключ: печатается только имя сервера
            print(f"вещь: mcp {imya}\nисточник: {u.scheme}://{u.hostname} (удалённый)\nстоит: не закреплена\nпридёт: не закреплена")
            return
        p, reestr = o.paket_imya(imya)
        nov = novaya_paketa(p, reestr) if p else "неизвестна"
        print(f"вещь: mcp {imya}\nисточник: {reestr}:{p or '—'}\nстоит: {o.stoit_mcp(imya)}\nпридёт: {nov}")
    else:
        put = o.skilly().get(imya) or ""
        zap = o.pro(o.zapisi(), "skill", imya, "ustanovka")
        zap = zap[-1] if zap else {}
        git = put and os.path.isdir(os.path.join(put, ".git"))
        ist = zap.get("istochnik") or (git and o.zapusk(["git", "-C", put, "remote", "get-url", "origin"], 5).strip()) or "неизвестен"
        v, otkuda = zap.get("kommit") or zap.get("versiya") or "", "запись установки в журнале"
        if not v and git:
            v, otkuda = o.zapusk(["git", "-C", put, "rev-parse", "HEAD"], 5).strip(), "коммит git в папке скилла"
        if not v and put:
            with open(os.path.join(put, "SKILL.md"), encoding="utf-8") as f:
                m = re.search(r"^version:\s*[\"']?([\w.+-]+)", f.read(4000), re.M)
                v, otkuda = (m.group(1), "поле version в SKILL.md") if m else ("", "")
        print(f"вещь: skill {imya}\nпапка: {put or 'не найдена'}\nисточник: {ist}\nстоит: {v or 'неизвестна'}"
              + (f" ({otkuda})" if v else "")
              + ("" if zap else f"\nстоящая версия {o.IMYA['tvor']} не проверялась: записи установки в журнале нет")
              + "\nпридёт: назови сам — из сообщения скилла или `git ls-remote <источник>`"
              f"\nчьё: {'своё' if o.svoy_skill(imya) else 'чужое или не определено'}")


def storozh_otkaz(slova, snyat):
    """Отказ от сторожа — запись без вещи: сторож стоит на всём, а не на одной вещи."""
    zap = [r for r in o.zapisi() if r.get("tip") in ("storozh-otkaz", "storozh-otkaz-snyat")]
    if slova or snyat:
        o.dopisat({"tip": "storozh-otkaz-snyat", "slova": snyat} if snyat else {"tip": "storozh-otkaz", "slova": slova})
        print("✅ Записано в журнал обновлений: " + ("сторож снова можно предлагать" if snyat else "человек от сторожа отказался, больше не предлагаю"))
        return
    if zap and zap[-1].get("tip") == "storozh-otkaz":
        print(f"отказ от сторожа записан ({zap[-1].get('kogda', '')[:10]}): {zap[-1].get('slova', '')}. Сторож не предлагай.")
    else:
        print("отказа от сторожа в журнале нет")


def main():
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = a.add_subparsers(dest="k", required=True)
    pk = sub.add_parser("storozh-otkaz")
    g = pk.add_mutually_exclusive_group()
    g.add_argument("--slova", default="")
    g.add_argument("--snyat", nargs="?", const="передумал", default="")
    for k in ("versii", "naiti", "itog", "otvet", "svoe", "ustanovka"):
        p = sub.add_parser(k)
        p.add_argument("vid", choices=o.VIDY)
        p.add_argument("imya")
        if k != "versii":
            p.add_argument("--versiya", default="", required=k in ("itog", "otvet", "ustanovka"))
        if k == "ustanovka":
            p.add_argument("--mesto", required=True)
            p.add_argument("--istochnik", required=True)
            p.add_argument("--uroven", required=True, choices=o.UROVNI)
            p.add_argument("--kommit", default="")
        if k == "itog":
            p.add_argument("--istochnik", required=True)
            p.add_argument("--stoyala", required=True)
            p.add_argument("--uroven", required=True, choices=o.UROVNI)
            p.add_argument("--nahodka", default="")
            p.add_argument("--prishlo", default="")
            p.add_argument("--papka", default="")
            p.add_argument("--kommit", default="")
        if k in ("otvet", "svoe"):
            p.add_argument("--slova", required=True)
        if k == "otvet":
            p.add_argument("--reshenie", required=True, choices=("да", "нет"))
    x = a.parse_args()
    if x.k == "storozh-otkaz":
        return storozh_otkaz(x.slova, x.snyat)
    if x.k == "versii":
        return versii(x.vid, x.imya)
    if x.vid == "plugin-cc" and "@" not in x.imya:
        x.imya = o.klyuch_cc(x.imya) or stop(f"назови плагин полностью: {x.imya}@<маркетплейс>")
    if x.k == "naiti":
        r = o.pro(o.zapisi(), x.vid, x.imya, versiya=x.versiya or None)
        if not r:
            print(f"В журнале про это ничего нет: проверка нужна. Стоящая версия {o.IMYA['tvor']} не проверялась.")
        for e in r:
            print(" · ".join(f"{k}: {v}" for k, v in e.items() if v and k not in ("vid", "imya")))
        if r and x.versiya in ("не закреплена", "неизвестна"):
            print("Версия не закреплена: прежний итог проверку не заменяет, проверяй заново.")
        return None
    if x.k == "itog":
        if x.vid.startswith("plugin") and not re.fullmatch(r"[0-9a-f]{40}", x.versiya):
            stop("версия плагина — полный номер коммита, сорок знаков: сторож сверяет её с тем, что встанет. Смотри `versii`.")
        if x.vid == "skill" and not re.fullmatch(r"[0-9a-f]{40}", x.kommit):
            stop("у скилла нужны оба: --versiya — номер выпуска, как его называет сам скилл (номера нет — тот же коммит), и --kommit — полный "
                 "коммит, сорок знаков. По номеру запись находят, по коммиту ставится ровно проверенный код.")
        if x.vid == "mcp" and x.versiya not in o.NE_VERSIYA and not re.match(r"(npm|pypi):\S+$", x.istochnik):
            stop("источник пакета MCP — так, как его печатает `versii`: npm:<пакет> или pypi:<пакет>. Под тем же именем в другом реестре — другая программа.")
        if x.uroven == "DANGER" and not re.search(r"\S+:\d+", x.nahodka):
            stop(f"у DANGER нужна находка: --nahodka \"файл:строка\" — её показывают {o.KTO['dat']} перед вторым вопросом.")
        rec = {"tip": "itog", "vid": x.vid, "imya": x.imya, "istochnik": x.istochnik, "stoyala": x.stoyala, "versiya": x.versiya,
               "uroven": x.uroven, "nahodka": x.nahodka, "prishlo": x.prishlo, "papka": x.papka,
               **({"kommit": x.kommit} if x.kommit else {})}
    elif x.k == "otvet":
        if not o.pro(o.zapisi(), x.vid, x.imya, "itog", x.versiya):
            stop(f"итога проверки на эту вещь и версию в журнале нет: сначала `itog`, потом ответ {o.KTO['rod']}.")
        rec = {"tip": "otvet", "vid": x.vid, "imya": x.imya, "versiya": x.versiya, "reshenie": x.reshenie, "slova": x.slova}
    elif x.k == "ustanovka":
        if x.vid != "mcp" and not re.fullmatch(r"[0-9a-f]{40}", x.kommit or x.versiya):
            stop("у скилла и плагина нужен полный номер коммита, сорок знаков (--kommit или --versiya): по нему следующее обновление "
                 "сравнит стоящую папку с проверенным кодом.")
        rec = {"tip": "ustanovka", "vid": x.vid, "imya": x.imya, "mesto": x.mesto, "istochnik": x.istochnik, "versiya": x.versiya,
               "uroven": x.uroven, **({"kommit": x.kommit} if x.kommit else {})}
    else:
        sess = os.environ.get("CLAUDE_CODE_SESSION_ID") or ""
        if not sess and o.SVOE_TOLKO_V_RAZGOVORE:
            stop("не вижу номер разговора: запись «моё» действует только в нём")
        if not sess:
            print("Номера разговора нет (не Claude Code): здесь сторожа нет, запись читают шаги 01 и 05.")
        rec = {"tip": "svoe", "vid": x.vid, "imya": x.imya, "slova": x.slova, "razgovor": sess}
    o.dopisat(rec)
    print(f"✅ Записано в журнал обновлений: {x.k} · {x.vid} {x.imya} {x.versiya}")
    return None


if __name__ == "__main__":
    main()
