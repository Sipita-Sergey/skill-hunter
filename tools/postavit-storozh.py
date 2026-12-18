#!/usr/bin/env python3
"""Сторож обновлений Хантера в настройках Claude Code: поставить, убрать, проверить; автообновление плагинов.

Зачем скрипт, а не правка руками: ~/.claude/settings.json — общий файл настроек человека, в нём его
разрешения и чужие хуки. Скрипт читает его как JSON, меняет только записи Хантера, перед записью кладёт
рядом копию (settings.json.bak-skill-hunter-<время>) и пишет целиком новый файл — оборванной записи не будет.
Файл не читается как JSON — скрипт ничего не меняет и говорит об этом.

Две записи Хантера (у каждой в конце команды метка «# skill-hunter-storozh»):
  PreToolUse  Bash|Edit|Write|MultiEdit → tools/obnovlenie-gate.py     останавливает обновление чужого без проверки
  PostToolUse Bash                      → tools/obnovlenie-zametil.py  замечает «вышло обновление» в выводе
Команда хука устойчива: нет файла сторожа (Хантер удалён) или нет Python — проходит молча, код выхода 0.

Команды (на Windows вместо python3 — python):
  python3 postavit-storozh.py postavit [--settings ФАЙЛ]   ничего не пишет: печатает блок «Следующим шагом ставлю
                                                           сторож…» с вопросом «Ставить?» — агент показывает его
                                                           человеку и ждёт ответа
  python3 postavit-storozh.py postavit --pokazal --otvet "<ответ человека>"   после его «да» — поставить (без первого вызова
                                                           отказывается); повтор дублей не создаёт,
                                                           прежние записи Хантера заменяются новыми путями
  python3 postavit-storozh.py ubrat [--settings ФАЙЛ]      убрать обе записи Хантера, остальное не трогать
  python3 postavit-storozh.py proverit [--settings ФАЙЛ]   стоит ли и куда ведёт
  python3 postavit-storozh.py avtoobnovlenie [--vyklyuchit | --vklyuchit] [--settings ФАЙЛ]
      без флага — показать маркетплейсы, которые Claude Code обновляет сам; --vyklyuchit — выключить им
      автообновление (только по «да» человека); --vklyuchit — вернуть то, что выключал Хантер.

Как выключается автообновление (документация Claude Code, https://code.claude.com/docs/en/plugins/loading.md,
раздел «When auto-update runs», прочитано 18.12.2026): у маркетплейса первым действует поле `autoUpdate` его
записи в `extraKnownMarketplaces` файла настроек. Скрипт пишет туда запись с тем же источником, что у
маркетплейса уже стоит (из ~/.claude/plugins/known_marketplaces.json), и `autoUpdate: false` — источник не
меняется, поэтому Claude Code маркетплейс не перекачивает. Самообновление Claude Code это не трогает
(его выключает переменная DISABLE_AUTOUPDATER — и плагины заодно, — её скрипт не ставит).
"""
import argparse
import datetime
import json
import os
import re
import shlex
import sys

TUT = os.path.dirname(os.path.abspath(__file__))
DOM = os.path.expanduser("~")
METKA = "# skill-hunter-storozh"
SOBYTIYA = {"PreToolUse": ("Bash|Edit|Write|MultiEdit", "obnovlenie-gate.py"), "PostToolUse": ("Bash", "obnovlenie-zametil.py")}
# Файлы, без которых сторож работать не может: два хука, общая часть, журнал, сам скрипт установки.
FAILY_STOROZHA = ("obnovlenie-gate.py", "obnovlenie-zametil.py", "obnovlenie_obshchee.py", "zhurnal-obnovleniy.py", "postavit-storozh.py")
# Автообновление по умолчанию включено у официальных маркетплейсов Anthropic, кроме этих двух.
NE_OBNOVLYAYUTSYA = {"knowledge-work-plugins", "first-party-plugins"}


def stop(t):
    print("⛔ " + t)
    sys.exit(2)


def chitat(put):
    if not os.path.exists(put):
        return {}
    try:
        with open(put, encoding="utf-8") as f:
            d = json.load(f)
    except ValueError as e:
        stop(f"{put} не читается как JSON ({e}). Ничего не меняю: сначала нужно починить сам файл.")
    except OSError as e:
        stop(f"{put} не открывается: {e}")
    if not isinstance(d, dict):
        stop(f"{put}: внутри не набор настроек. Ничего не меняю.")
    return d


def zapisat(put, d):
    """Копия прежнего файла рядом, затем новый файл целиком."""
    os.makedirs(os.path.dirname(put) or ".", exist_ok=True)
    if os.path.exists(put):
        kopiya, n = f"{put}.bak-skill-hunter-{datetime.datetime.now():%Y%m%d-%H%M%S}", 1
        while os.path.exists(kopiya):  # прежняя копия той же секунды не затирается
            n += 1
            kopiya = f"{put}.bak-skill-hunter-{datetime.datetime.now():%Y%m%d-%H%M%S}-{n}"
        with open(put, "rb") as a, open(kopiya, "wb") as b:
            b.write(a.read())
        print(f"копия прежних настроек: {kopiya}")
    vremennyy = put + ".skill-hunter-tmp"
    with open(vremennyy, "w", encoding="utf-8") as f:
        json.dump(d, f, ensure_ascii=False, indent=2)
        f.write("\n")
    os.replace(vremennyy, put)


def komanda(fail):
    put = os.path.join(TUT, fail).replace("\\", "/")
    return (f"f={shlex.quote(put)}; if [ -f \"$f\" ]; then p=$(command -v python3 || command -v python); "
            f"[ -n \"$p\" ] && \"$p\" \"$f\"; fi; true {METKA}")


def nashi(h):
    return isinstance(h, dict) and METKA in str(h.get("command") or "")


def ubrat_iz(d):
    """Убрать записи Хантера; пустые группы и события, оставшиеся после них, — тоже. Сколько убрано."""
    hooks, ubrano = d.get("hooks"), 0
    if not isinstance(hooks, dict):
        return 0
    for sob in list(hooks):
        gruppy = hooks[sob]
        if not isinstance(gruppy, list):
            continue
        novye = []
        for g in gruppy:
            if isinstance(g, dict) and isinstance(g.get("hooks"), list):
                ost = [h for h in g["hooks"] if not nashi(h)]
                ubrano += len(g["hooks"]) - len(ost)
                if ost or not g["hooks"]:
                    novye.append({**g, "hooks": ost})
                continue
            novye.append(g)
        if novye:
            hooks[sob] = novye
        else:
            del hooks[sob]
    if not hooks:
        del d["hooks"]
    return ubrano


BLOK = """> **Следующим шагом ставлю сторож обновлений.**
>
> Что он делает: когда я (агент) запускаю обновление чужого скилла, плагина или MCP-сервера, сторож
> останавливает команду, пока Хантер не проверил новую версию и ты не сказал «да». Ещё он замечает в
> выводе программ сообщение «вышло обновление» и зовёт Хантера.
>
> Чего не делает: не задерживает самого Хантера и то, что ты назовёшь своим («это моё»); не видит
> автообновление Claude Code, кнопки и твой собственный терминал. Если Python нет или сторож сломался —
> он молчит и ничему не мешает.
>
> Куда пишется: две записи в `{put}`; твои прежние настройки не трогаются, перед
> записью рядом кладётся копия файла. Убрать — одной фразой: «убери сторож Хантера».{avto}
>
> **Ставить сторож?** (да / нет)"""

AVTO = """
>
> Плагины {rynki} Claude Code обновляет сам при запуске — мимо сторожа.
> Могу выключить им автообновление: тогда их обновления пойдут через проверку Хантера — ответь отдельно,
> выключать ли (да / нет)."""


def sami_obnovlyayutsya(put):
    d = chitat(put)
    extra = d.get("extraKnownMarketplaces") if isinstance(d.get("extraKnownMarketplaces"), dict) else {}
    out = []
    for imya, (_, vkl, _) in rynki().items():
        if isinstance(extra.get(imya), dict) and "autoUpdate" in extra[imya]:
            vkl = bool(extra[imya]["autoUpdate"])
        if vkl:
            out.append(imya)
    return out


def s_storozhem(put, d):
    """Копия настроек со сторожем: прежние записи Хантера убраны, две новые добавлены."""
    d = json.loads(json.dumps(d))
    ubrat_iz(d)
    hooks = d.setdefault("hooks", {})
    if not isinstance(hooks, dict):
        stop(f"в {put} поле hooks — не набор событий. Ничего не меняю.")
    for fail in FAILY_STOROZHA:
        if not os.path.isfile(os.path.join(TUT, fail)):
            stop(f"рядом нет {fail}: скилл встал не целиком. Сторож не ставлю.")
    for sob, (matcher, fail) in SOBYTIYA.items():
        hooks.setdefault(sob, []).append({"matcher": matcher, "hooks": [{"type": "command", "command": komanda(fail)}]})
    return d


PROSHLO_MAKS = datetime.timedelta(hours=24)  # блок, показанный раньше, — устарел: человек мог его уже не помнить


def metka_pokaza():
    return os.path.join(DOM, ".claude", "skill-hunter", "blok-storozha-pokazan")


def otkaz_zapisan():
    """Отказ от сторожа спрашиваем у скрипта журнала: путь к журналу держит он (Р23), второй копии пути здесь нет.
    Ответ — слова отказа или None."""
    import subprocess
    r = subprocess.run([sys.executable, "-I", os.path.join(TUT, "zhurnal-obnovleniy.py"), "storozh-otkaz"],
                       capture_output=True, text=True)
    t = (r.stdout or "").strip()
    if r.returncode == 0 and t.startswith("отказ от сторожа записан"):
        return {"slova": t.split(":", 1)[1].split(". Сторож не предлагай")[0].strip() if ":" in t else ""}
    return None


def postavit(put, pokazal=False, otvet=""):
    """Без --pokazal ничего не пишет, а печатает блок для человека: ставить втихую нельзя — человек видит,
    что ставится, до записи (решение владельца Р22). Текст блока живёт здесь, чтобы он был один."""
    d = chitat(put)
    novoe = s_storozhem(put, d)
    if json.dumps(novoe, sort_keys=True) == json.dumps(d, sort_keys=True):
        print(f"✅ сторож обновлений уже стоит в {put} — ничего не менял")
        return
    metka = metka_pokaza()
    otkaz = otkaz_zapisan()
    if otkaz:
        if pokazal:
            stop(f"в журнале записан отказ от сторожа ({otkaz.get('slova', '')}). Не ставлю. Человек передумал — "
                 "сначала zhurnal-obnovleniy.py storozh-otkaz --snyat, потом снова postavit (блок).")
        print(f"отказ от сторожа записан: {otkaz.get('slova', '')}. Сторож не предлагай, блок не показывай.")
        return
    if not pokazal:
        r = sami_obnovlyayutsya(put)
        avto = AVTO.format(rynki=", ".join(f"`{i}`" for i in r)) if r else ""
        os.makedirs(os.path.dirname(metka), exist_ok=True)
        with open(metka, "w", encoding="utf-8") as f:
            f.write(datetime.datetime.now().isoformat(timespec="seconds"))
        print("⏸ СТОРОЖ ЕЩЁ НЕ ПОСТАВЛЕН, файл настроек не тронут.")
        print("Покажи пользователю блок ниже своим сообщением (обращение можно подстроить, смысл — нет) и ЗАКОНЧИ ход:")
        print("жди его ответа на этот блок. Даже если «да» дано заранее — всё равно покажи и жди: человек должен увидеть,")
        print("что ставится, до записи. Ответ «да» / «ок» / «ставь» — postavit --pokazal --otvet \"<его ответ дословно>\";")
        print("«нет» — ничего не ставь и запиши")
        print("отказ: zhurnal-obnovleniy.py storozh-otkaz --slova \"<его слова>\".")
        print()
        print(BLOK.format(put=put, avto=avto))
        return
    if not otvet.strip():
        stop("нет ответа человека: --otvet \"<его ответ на блок дословно>\". Сторож ставится только после ответа на блок. Ничего не меняю.")
    svezh = False
    if os.path.exists(metka):
        try:
            with open(metka, encoding="utf-8") as f:
                svezh = datetime.datetime.now() - datetime.datetime.fromisoformat(f.read().strip()) < PROSHLO_MAKS
        except ValueError:
            svezh = False
    if not svezh:
        stop("блок сторожа ещё не показан или показан давно: сначала postavit без --pokazal, покажи блок человеку и дождись его ответа. Ничего не меняю.")
    zapisat(put, novoe)
    os.remove(metka)
    print(f"✅ сторож обновлений поставлен в {put} по ответу «{otvet.strip()}»: две записи Хантера (перед командой и после команды), прежние записи не тронуты")


def ubrat(put):
    if os.path.exists(metka_pokaza()):
        os.remove(metka_pokaza())
    d = chitat(put)
    n = ubrat_iz(d)
    if not n:
        print(f"записей Хантера в {put} нет — ничего не менял")
        return
    zapisat(put, d)
    print(f"✅ убрано записей Хантера: {n}; остальные настройки не тронуты")


def proverit(put):
    d = chitat(put)
    est = [(sob, h.get("command")) for sob, gr in (d.get("hooks") or {}).items() if isinstance(gr, list)
           for g in gr if isinstance(g, dict) for h in g.get("hooks") or [] if nashi(h)]
    if not est:
        print(f"сторож обновлений не стоит ({put})")
    elif {s for s, _ in est} != set(SOBYTIYA):
        print(f"сторож обновлений стоит не целиком ({put}): нет записи для " + ", ".join(sorted(set(SOBYTIYA) - {s for s, _ in est})) + " — переставь: postavit")
    for fail in FAILY_STOROZHA:
        if not os.path.isfile(os.path.join(TUT, fail)):
            print(f"в папке скилла нет {fail}: сторож без него не работает или молчит — переустанови Хантера")
    for sob, k in est:
        m = re.search(r"f='?([^';]+)'?;", k or "")
        fail = m.group(1) if m else "?"
        print(f"{sob}: {fail} — {'на месте' if os.path.isfile(fail) else 'файла нет: запись пройдёт молча, переставь сторож'}")


def rynki():
    """Маркетплейсы с автообновлением: имя → (источник, включено ли сейчас, откуда это видно)."""
    known = chitat(os.path.join(DOM, ".claude", "plugins", "known_marketplaces.json"))
    out = {}
    for imya, z in known.items():
        if not isinstance(z, dict):
            continue
        src = z.get("source") or {}
        if "autoUpdate" in z:
            vkl, pochemu = bool(z["autoUpdate"]), "переключатель в /plugin"
        else:
            ofic = imya == "claude-plugins-official" or str(src.get("repo", "")).lower().startswith("anthropics/")
            vkl, pochemu = ofic and imya not in NE_OBNOVLYAYUTSYA, "по умолчанию"
        out[imya] = (src, vkl, pochemu)
    return out


def avtoobnovlenie(put, rezhim):
    d = chitat(put)
    extra = d.get("extraKnownMarketplaces") if isinstance(d.get("extraKnownMarketplaces"), dict) else {}
    zametka = os.path.join(DOM, ".claude", "skill-hunter", "avtoobnovlenie-vyklyuchal.json")
    sdelal = chitat(zametka) if os.path.exists(zametka) else {}
    spisok = {}
    for imya, (src, vkl, pochemu) in rynki().items():
        if isinstance(extra.get(imya), dict) and "autoUpdate" in extra[imya]:
            vkl, pochemu = bool(extra[imya]["autoUpdate"]), "запись в настройках"
        spisok[imya] = (src, vkl, pochemu)
    if not rezhim:
        vkl = [f"{i} ({p})" for i, (_, v, p) in spisok.items() if v]
        print("Сами обновляются при запуске Claude Code: " + (", ".join(vkl) if vkl else "никто"))
        print("Маркетплейсы, добавленные из claude.ai, здесь не видны: их переключатель — /plugin → Marketplaces.")
        return
    if rezhim == "vyklyuchit":
        tseli = [i for i, (_, v, _) in spisok.items() if v]
        if not tseli:
            print("выключать нечего: ни один маркетплейс не обновляется сам")
            return
        for i in tseli:
            if isinstance(extra.get(i), dict):
                extra[i]["autoUpdate"] = False
                sdelal[i] = "pole"
            else:
                if not spisok[i][0]:
                    print(f"у {i} не виден источник — выключи его сам: /plugin → Marketplaces")
                    continue
                extra[i] = {"source": spisok[i][0], "autoUpdate": False}
                sdelal[i] = "zapis"
        d["extraKnownMarketplaces"] = extra
        zapisat(put, d)
        os.makedirs(os.path.dirname(zametka), exist_ok=True)
        with open(zametka, "w", encoding="utf-8") as f:
            json.dump(sdelal, f, ensure_ascii=False, indent=2)
        print(f"✅ автообновление выключено: {', '.join(sdelal)}. Обновления этих плагинов теперь идут командой — через сторож и проверку.")
        return
    if not sdelal:
        print("Хантер автообновление не выключал — возвращать нечего")
        return
    for i, kak in sdelal.items():
        if kak == "zapis":
            extra.pop(i, None)
        elif isinstance(extra.get(i), dict):
            extra[i].pop("autoUpdate", None)
    if extra:
        d["extraKnownMarketplaces"] = extra
    else:
        d.pop("extraKnownMarketplaces", None)
    zapisat(put, d)
    os.remove(zametka)
    print(f"✅ автообновление возвращено: {', '.join(sdelal)}")


def main():
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    a.add_argument("komanda", choices=("postavit", "ubrat", "proverit", "avtoobnovlenie"))
    a.add_argument("--settings", default=os.path.join(DOM, ".claude", "settings.json"))
    a.add_argument("--pokazal", action="store_true", help="postavit: блок уже показан человеку — ставить")
    a.add_argument("--otvet", default="", help="postavit --pokazal: ответ человека на блок дословно")
    g = a.add_mutually_exclusive_group()
    g.add_argument("--vyklyuchit", action="store_true")
    g.add_argument("--vklyuchit", action="store_true")
    x = a.parse_args()
    if x.komanda == "avtoobnovlenie":
        return avtoobnovlenie(x.settings, "vyklyuchit" if x.vyklyuchit else "vklyuchit" if x.vklyuchit else "")
    if x.komanda == "postavit":
        return postavit(x.settings, x.pokazal, x.otvet)
    {"ubrat": ubrat, "proverit": proverit}[x.komanda](x.settings)


if __name__ == "__main__":
    main()
