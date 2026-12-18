#!/usr/bin/env python3
"""Сторож обновлений (PreToolUse: Bash, Write|Edit): обновление чужого не встаёт без проверки skill-hunter и «да» человека.

Зачем. Скилл сам подсказывает «вышло обновление, выполни …», плагин обновляется одной командой — и новый
чужой код оказывается у человека непрочитанным. Фразу «сначала проверь» агент забудет, сторож — нет.

Что останавливает: команды, которые ставят новую версию уже стоящего чужого скилла, плагина или MCP-сервера, —
claude plugin update / install, npx <пакет> update, npx skills update, npm и uv для чужих MCP, git pull внутри
чужого скилла, смену версии в .mcp.json и ~/.claude.json. Файл настроек рядом (nastroyki_ofisa.py) может
добавить свои программы и виды вещей.
Что пропускает: просмотр, своё, встроенное, упоминание команды в тексте. `claude plugin marketplace update` стоящие
плагины не меняет (проверено прогоном 16.12.2026) — пропускается.

Когда пропускает чужое: в журнале обновлений есть итог проверки этой версии, а слова человека стоят в его
сообщении этого разговора, написанном позже итога. DANGER — со вторым подтверждением. Чужой скилл своей
командой не обновляется никогда: его ставит skill-hunter свежим клоном на проверенном коммите.

Граница: сторож сверяет, что слова и вердикт есть; верно ли агент их понял и честно ли проверил — не знает.
Команду внутри чужого скрипта, кнопки и терминал человека, автообновление самого Claude Code он не видит.

Сбой. Команда похожа на обновление, а разобрать её не удалось — останавливает с причиной. Остальные не трогает;
сам сторож упал — команда проходит.
"""
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import obnovlenie_obshchee as o  # noqa: E402

# Чем похожа на обновление команда, которую не удалось разобрать. Перечень тот же, что и у разбора ниже.
POHOZHE = re.compile(
    r"plugins?\s+(update|upgrade|install|i)\b|\b(npx|bunx|pnpx|uvx)\b[^\n;|&]*\b(update|upgrade)\b|\bskills\s+update\b"
    r"|\b(npm|pnpm|yarn|bun|uv|pipx?|pip3)\b[^\n;|&]*\b(i|install|add|update|upgrade|up|sync)\b"
    r"|\brea(\.mjs)?\s+(--)?update\b|\bclaude\s+mcp\s+add|\bgit\b[^\n;|&]*\b(pull|merge|rebase)\b")
OBNOVIT = {"update", "upgrade", "self-update", "selfupdate", "up", "upd"}
OBOLOCHKI = {"bash", "sh", "zsh", "dash"}
# Программы, с которых начинается обновление: их сторож ищет и внутри чужой команды (sudo -u …, ssh …).
ZAPUSKAYUT = OBOLOCHKI | set(o._n("ZAPUSKAYUT_DOP", ())) | {"claude", "$CLAUDE_CODE_EXECPATH", "npx", "bunx", "pnpx", "uvx", "pipx", "npm", "pnpm",
                          "yarn", "bun", "uv", "pip", "pip3", "rea", "git", "eval", "ssh"}
UPOMINAYUT = {"echo", "printf", "grep", "egrep", "fgrep", "rg", "ag", "which", "type", "man", "whereis", "apt", "apt-get", "brew", "sed", "awk", "ls", "cat"}
# Эти программы исполняют строку, которую им дали одним словом.
STROKOY = {"ssh", "su", "runuser", "tmux", "screen", "script", "watch", "parallel", "flock"}
METKA = re.compile(r"<<-?\s*(['\"]?)([\w.-]+)\1")
SLOVA_PERED = {"if", "then", "do", "else", "elif", "while", "until", "!", "{", "time", "nohup", "command", "exec", "sudo", "builtin"}


KUDA = "\0>"  # пометка файла, куда перенаправлен вывод


class NeRazobral(Exception):
    pass


# ---------- разбор командной строки ----------

def komandy(cmd, glub=0):
    """Список простых команд (списки слов). Текст в кавычках остаётся одним словом, поэтому упоминание команды в
    сообщении командой не считается; $(…) и `…` исполняются даже в двойных кавычках и разбираются отдельно.
    Куда перенаправлен вывод, остаётся словом с пометкой KUDA: аргументом команды оно не является."""
    if glub > 6:
        raise NeRazobral("слишком глубокая вложенность")
    out, slova, sl, est, kuda = [], [], [], False, False
    heredoc, prostye, potok = [], [], 0  # prostye — (команда, номер конвейера): текст из << может уйти и следующей команде за «|»
    i, n, kav = 0, len(cmd), ""

    def slovo():
        nonlocal sl, est, kuda
        if est:
            slova.append((KUDA if kuda else "") + "".join(sl))
            kuda = False
        sl, est = [], False

    def konets(kanal=False):
        nonlocal slova, potok
        slovo()
        if slova:
            out.append(slova)
            prostye.append((slova, potok))
        slova = []
        potok += 0 if kanal else 1

    def telo_heredoc(j, metka):
        """Текст heredoc, который начинается с места j, и место сразу за его меткой."""
        m = re.compile(r"^\t*" + re.escape(metka) + r"[ \t]*$", re.M).search(cmd, j)
        return (cmd[j:m.start()], m.end()) if m else (cmd[j:], n)

    def skobka(j):
        """Конец $( … ) с учётом вложенных скобок, кавычек, комментариев и heredoc: апостроф в их тексте кавычкой не считается."""
        g, k, metki = 1, "", []
        while j < n:
            c = cmd[j]
            if c == "\\" and k != "'":
                j += 2
                continue
            if k != "'" and cmd.startswith("$(", j) and not cmd.startswith("$((", j):
                j = skobka(j + 2) + 1
                continue
            if k:
                k = "" if c == k else k
            elif c in "'\"":
                k = c
            elif c == "#" and cmd[j - 1] in " \t\n;(":
                while j < n and cmd[j] != "\n":
                    j += 1
                continue
            elif cmd.startswith("<<<", j):
                j += 3
                continue
            elif c == "<" and METKA.match(cmd, j):
                m = METKA.match(cmd, j)
                metki.append(m.group(2))
                j = m.end()
                continue
            elif c == "\n" and metki:
                j += 1
                for metka in metki:
                    j = telo_heredoc(j, metka)[1]
                metki = []
                continue
            elif c == "(":
                g += 1
            elif c == ")":
                g -= 1
                if not g:
                    return j
            j += 1
        raise NeRazobral("не закрыта скобка $(")

    while i < n:
        c = cmd[i]
        if kav == "'":
            if c == "'":
                kav = ""
            else:
                sl.append(c)
            i += 1
            continue
        if c == "\\":
            if i + 1 < n and cmd[i + 1] != "\n":
                sl.append(cmd[i + 1])
                est = True
            i += 2
            continue
        if cmd.startswith("$(", i) and not cmd.startswith("$((", i):
            j = skobka(i + 2)
            out += komandy(cmd[i + 2:j], glub + 1)
            sl.append("$(…)")
            est, i = True, j + 1
            continue
        if c == "`":
            j = i + 1
            while j < n and cmd[j] != "`":
                j += 2 if cmd[j] == "\\" else 1
            if j >= n:
                raise NeRazobral("не закрыта обратная кавычка")
            out += komandy(cmd[i + 1:j], glub + 1)
            sl.append("$(…)")
            est, i = True, j + 1
            continue
        if kav == '"':
            if c == '"':
                kav = ""
            else:
                sl.append(c)
            i += 1
            continue
        if c in "'\"":
            kav, est = c, True
        elif c == "#" and not est:
            while i < n and cmd[i] != "\n":
                i += 1
            continue
        elif cmd.startswith("<<", i) and not cmd.startswith("<<<", i):
            m = METKA.match(cmd, i)
            if m:
                slovo()
                heredoc.append((m.group(2), bool(m.group(1)), len(prostye), potok))
                i = m.end()
                continue
            sl.append(c)
            est = True
        elif c == "\n":
            konets()
            i += 1
            for metka, v_kavychkah, ot, p in heredoc:
                telo, dal = telo_heredoc(i, metka)
                if any(ispolnyaet_vvod(ochistit(w)) for w, q in prostye[ot:] if q == p):
                    out += komandy(telo, glub + 1)  # тело уходит оболочке — это команды
                elif not v_kavychkah:
                    for x in re.findall(r"\$\(([^()]*)\)|`([^`]*)`", telo):
                        out += komandy(x[0] or x[1], glub + 1)
                i = dal
            heredoc = []
            continue
        elif c in ";|&(){}" and not (c in "{}" and est):
            if c == "&" and cmd[i + 1:i + 2] == ">":
                i += 1
                continue  # &> — перенаправление, а не конец команды
            if c in "{}" and cmd[i + 1:i + 2] not in (" ", "\n", "", ";"):
                sl.append(c)
                est = True
            else:
                konets(c == "|" and "||" not in cmd[max(i - 1, 0):i + 2] or c == "&" and cmd[i - 1:i] == "|")
        elif c in " \t":
            slovo()
        elif c in "<>":
            if est and "".join(sl).isdigit():
                sl, est = [], False  # номер потока в «2>»
            slovo()
            i += re.match(r"[<>]+[&|]?", cmd[i:]).end()
            kuda = True
            continue
        else:
            sl.append(c)
            est = True
        i += 1
    if kav:
        raise NeRazobral("не закрыта кавычка")
    konets()
    return out


SSH_SO_ZNACHENIEM = {"-p", "-i", "-l", "-o", "-F", "-J", "-L", "-R", "-D"}


def ispolnyaet_vvod(w):
    """Исполнит ли программа то, что ей подали на вход: оболочка (в том числе за sudo и ssh) или голый `ssh <хост>`."""
    w = [x for x in w if not x.startswith(KUDA)]
    if not w or os.path.basename(w[0]) in UPOMINAYUT:
        return False
    slova = [y for x in w[:8] for y in (x.split() if os.path.basename(w[0]) in STROKOY else [x])]
    if any(os.path.basename(x) in OBOLOCHKI for x in slova):
        return True
    return os.path.basename(w[0]) == "ssh" and len([x for j, x in enumerate(w[1:]) if not x.startswith("-") and w[j] not in SSH_SO_ZNACHENIEM]) == 1


def iz_xargs(w):
    """Слова после xargs: имена он подставит сам, поэтому на их месте ставится живое слово «$xargs»."""
    metka = ""
    while w and w[0].startswith("-"):
        f, w = w[0], w[1:]
        if f == "-I":
            metka, w = (w or [""])[0], w[1:]
        elif f.startswith("-I"):
            metka = f[2:]
        elif f.startswith(("-i", "--replace")):
            metka = f.partition("=")[2] or (f[2:] if f.startswith("-i") else "") or "{}"
        elif f in ("-a", "-d", "-E", "-L", "-n", "-P", "-s"):
            w = w[1:]
    if not w:
        return []
    return [x.replace(metka, "$xargs") for x in w] if metka else w + ["$xargs"]


def ochistit(w):
    """Снять то, что стоит перед самой программой: VAR=…, sudo, timeout 5, env, xargs, слова оболочки."""
    w = list(w)
    while w:
        b = os.path.basename(w[0])
        if re.fullmatch(r"[A-Za-z_]\w*\+?=.*", w[0], re.S) or b in SLOVA_PERED:
            w = w[1:]
            while b in ("sudo", "exec", "command") and w and w[0].startswith("-"):
                w = w[1:]
        elif b == "xargs":
            w = iz_xargs(w[1:])
        elif b in ("env", "timeout", "nice", "ionice", "stdbuf", "setsid"):
            w = w[1:]
            while w and (w[0].startswith("-") or re.fullmatch(r"[\d.]+[smhd]?", w[0]) or re.fullmatch(r"\w+=.*", w[0])):
                w = w[1:]
        else:
            break
    return w


def bez_flagov(w):
    return [x for x in w if not x.startswith("-")]


def zhivoe(slovo):
    return "$" in slovo or "*" in slovo  # значение узнает только оболочка


# ---------- что обновляет команда: список (вид, имя, версия, пояснение[, источник]) ----------
# Вид «kopiya» — не обновление, а смена локальной копии маркетплейса: сама по себе она безвредна, а в одной строке с
# `claude plugin update` меняет то, что встанет, уже после сверки.

def obnovleniya(w, cwd, stoyat):
    """Что ставит одна простая команда. Пустой список — это не обновление чужого."""
    w = [x for x in ochistit(w) if not x.startswith(KUDA)]
    if not w or "--help" in w or "-h" in w[1:]:
        return []
    prog = os.path.basename(w[0])
    a = w[1:]
    svoi = o._n("obnovleniya_programmy", None)  # программы, которые знает только файл настроек
    if svoi:
        r = svoi(prog, a)
        if r is not None:
            return r
    if prog in ("claude", "$CLAUDE_CODE_EXECPATH"):
        return iz_claude(a, stoyat)
    if prog in ("npx", "bunx", "pnpx", "uvx", "pipx") or (prog, a[:1]) in (("npm", ["exec"]), ("pnpm", ["dlx"]), ("yarn", ["dlx"])):
        return iz_npx(prog, a[1:] if prog in ("npm", "pnpm", "yarn") else a)
    if prog in ("npm", "pnpm", "yarn", "bun"):
        return iz_npm(prog, a)
    if prog in ("uv", "pip", "pip3") or re.fullmatch(r"python[\d.]*", prog) and a[:2] == ["-m", "pip"]:
        return iz_pip(prog, a[2:] if prog.startswith("python") else a)
    if prog in ("rea", "rea.mjs") or any(x.endswith("rea-agents/scripts/rea.mjs") for x in w[:3]):
        ost = a if prog.startswith("rea") else a[a.index(next(x for x in a if x.endswith("rea.mjs"))) + 1:]
        if "update" in ost[:1] or "--update" in ost:
            return [("mcp", "rea", "", "своя команда rea берёт последнюю версию")]
        return []
    if prog == "git":
        return iz_git(a, cwd)
    # своя команда обновления скилла: запуск файла из папки скиллов со словом update
    if not OBNOVIT & set(w[1:4]):
        return []
    for x in w[:2]:
        put = os.path.join(cwd, os.path.expanduser(x))
        for imya, papka in stoyat["skilly"]().items():
            if os.path.normpath(put).startswith(papka + "/") and OBNOVIT & set(bez_flagov(w[w.index(x) + 1:])[:2]):
                return [] if o.svoy_skill(imya) else [("skill", imya, "", "своя команда скилла")]
    return []


def iz_claude(a, stoyat):
    if a[:1] in (["plugin"], ["plugins"]) and a[1:2] and a[1] in ("update", "install", "i"):
        out = []
        for x in bez_flagov(a[2:]):
            if x in ("user", "project", "local", "managed"):
                continue
            k = x if zhivoe(x) else o.klyuch_cc(x, stoyat["cc"]())
            if k:
                out.append(("plugin-cc", k, "", ""))
            elif a[1] == "update":
                out.append(("plugin-cc", x, "", "среди стоящих не нашёл"))
        return out
    if a[:1] in (["plugin"], ["plugins"]) and a[1:2] == ["marketplace"] and a[2:3] and a[2] in ("update", "add", "remove", "rm"):
        return [("kopiya", "", "", "")]
    if a[:2] in (["mcp", "add"], ["mcp", "add-json"]):
        for imya, s in o.vse_servery().items():
            if imya in a[2:] and imya not in o.SVOI_MCP and o.spec_servera(s)["tip"] != "adres":
                return [("mcp", imya, *novyy_server(a[2:], imya))]
    return []


def novyy_server(a, imya):
    """Что подключает `claude mcp add`: (версия, пояснение, источник)."""
    hvost = a[a.index("--") + 1:] if "--" in a else a[a.index(imya) + 1:]
    try:
        s = json.loads(hvost[0]) if hvost and hvost[0].startswith("{") else {"command": (hvost or [""])[0], "args": hvost[1:]}
        sp = o.spec_servera(s)
    except (ValueError, AttributeError):
        sp = {}
    return sp.get("versiya", ""), "повторное подключение стоящего сервера", o.istochnik_spec(sp)


def iz_npx(prog, a):
    paket_, ost = "", []
    for j, x in enumerate(a):
        if x in ("--from", "--package", "-p") and j + 1 < len(a):
            paket_, ost = a[j + 1], a[j + 2:]
            break
        if not x.startswith("-"):
            paket_, ost = x, a[j + 1:]
            break
    if prog == "pipx" and paket_ in ("upgrade", "install", "run", "upgrade-all"):
        return iz_pip("pip", a)
    golyy = o._pkg_ver(paket_)[0]
    korotko = golyy.rsplit("/", 1)[-1]
    slova = bez_flagov(ost)
    st = o.skilly()
    if korotko == "skills" and slova[:1]:
        if slova[0] in OBNOVIT:
            return [("skill", next((x for x in slova[1:] if x in st), "*"), "", "ставит новые версии чужих скиллов без проверки")]
        if slova[0] in ("add", "install", "i"):
            return [("skill", x.rsplit("/", 1)[-1], "", "поверх стоящего скилла") for x in ost
                    if x.rsplit("/", 1)[-1] in st and not o.svoy_skill(x.rsplit("/", 1)[-1])]
        return []
    server = o.paket_servera(paket_)
    if server and (OBNOVIT & set(slova[:2])):
        return [("mcp", server, "", "своя команда обновления")]
    if OBNOVIT & set(slova[:2]) or (korotko in st and slova[:1] and slova[0] in ("install", "add", "init")):
        if korotko in st:
            return [] if o.svoy_skill(korotko) else [("skill", korotko, "", "своя команда обновления")]
        for imya, papka in st.items():  # имя пакета не совпало с папкой: команда может быть названа в самом скилле
            try:
                with open(os.path.join(papka, "SKILL.md"), encoding="utf-8") as f:
                    if re.search(r"npx\s+(-\S+\s+)*" + re.escape(golyy) + r"\b", f.read()) and not o.svoy_skill(imya):
                        return [("skill", imya, "", "своя команда обновления")]
            except OSError:
                continue
        if zhivoe(paket_):
            raise NeRazobral("имя пакета подставляет оболочка")
    return []


def iz_npm(prog, a):
    globalno = any(x in ("-g", "--global", "global") or x.startswith(("--prefix", "--location=global")) for x in a)
    sl = [x for x in bez_flagov(a) if x != "global"]
    if not sl or sl[0] not in ("install", "i", "add", "update", "upgrade", "up"):
        return []
    if not globalno:
        return []
    out = [o_pakete(x, "npm", a) for x in sl[1:] if o.paket_servera(x) or zhivoe(o._pkg_ver(x)[0])]
    if len(sl) == 1 and sl[0] in ("update", "upgrade", "up"):
        out.append(("mcp", "*", "", "без имени обновляет всё глобальное, в том числе чужие MCP"))
    return out


CHUZHOY_REESTR = ("--registry", "--index-url", "--extra-index-url", "--index", "--default-index", "--find-links", "-i")


def o_pakete(x, reestr, a):
    """Запись о пакете из команды установки. Другой реестр — другая программа под тем же именем и номером."""
    golyy, versiya = o._pkg_ver(x)
    if any(f.partition("=")[0] in CHUZHOY_REESTR for f in a):
        reestr = "другой реестр"
    return "mcp", o.paket_servera(x) or x, versiya, "", f"{reestr}:{golyy}"


def iz_pip(prog, a):
    sl = bez_flagov(a)
    if prog == "uv" and sl[:2] == ["tool", "run"]:
        return iz_npx("uvx", a[2:])
    glagol = [x for x in sl if x in ("install", "upgrade", "add", "sync", "upgrade-all")]
    if not glagol:
        return []
    if "--all" in a or "upgrade-all" in sl:
        return [("mcp", "*", "", "обновляет все установленные программы разом")]
    return [o_pakete(x, "pypi", a) for x in sl if o.paket_servera(x) or x == "$xargs"]


def iz_git(a, cwd):
    gde, ost = cwd, list(a)
    while ost and ost[0].startswith("-"):
        if ost[0] == "-C" and len(ost) > 1:
            gde, ost = os.path.join(gde, os.path.expanduser(ost[1])), ost[2:]
        else:
            ost = ost[1:]
    sdvig = ost[:1] and (ost[0] in ("pull", "merge", "rebase") or ost[0] in ("checkout", "switch", "reset") and len(ost) > 1 and "--" not in ost)
    if not sdvig:
        return []
    gde = os.path.realpath(gde)
    if (gde + "/").startswith(os.path.realpath(os.path.join(o.CC, "plugins/marketplaces")) + "/"):
        return [("kopiya", "", "", "")]
    for imya, papka in o.skilly().items():
        dom = os.path.realpath(papka)
        proekt = any(gde == os.path.realpath(k) or (os.path.realpath(k) + "/").startswith(gde + "/") for k in o.korni())
        if (dom + "/").startswith(gde + "/") and os.path.isdir(os.path.join(gde, ".git")) and not proekt and not o.svoy_skill(imya):
            return [("skill", imya, "", "git-копия чужого скилла")]
    return []


# ---------- решение ----------

VSYO = "всё разом"


def reshit(chto_vstanet, kopiya, razg, sessiya, stoyat):
    """'' — пропустить; иначе (что обновляется, причина). kopiya — та же строка меняет копию маркетплейса."""
    vid, imya, versiya, poyasn, *ist = chto_vstanet
    ist = ist[0] if ist else ""
    stoyal_ist = ""
    if zhivoe(imya):
        if imya == "*":
            return VSYO, f"{poyasn}. Обновляй по одному: каждой вещи нужен свой вердикт."
        return imya, "имя подставляет оболочка, и не видно, что именно обновится: назови вещь прямо."
    chto = f"{vid} {imya}"
    if o.svoe_so_slov(vid, imya, razg(), sessiya):
        return ""
    if vid == "plugin-cc":
        d = stoyat["cc"]().get(imya) or {}
        if o.svoy_adres(d.get("adres", "")):
            return ""
        if kopiya:
            return chto, ("в этой же строке меняется локальная копия маркетплейса, и встанет не то, что сверено. Раздели: сначала копия, "
                          "потом `versii`, и только потом команда обновления.")
        versiya, stoyala = d.get("pridet", ""), d.get("stoit", "неизвестна")
    elif vid == "mcp":
        if imya in o.SVOI_MCP:
            return ""
        stoyala = o.stoit_mcp(imya)
        p, r = o.paket_imya(imya)
        stoyal_ist = f"{r}:{p}" if p else ""
        if ist and stoyal_ist and o.norm_ist(ist) != o.norm_ist(stoyal_ist):
            poyasn = f"стоит {stoyal_ist}, а команда ставит {ist} — это другая программа"
    elif vid == "skill":
        return chto, f"{poyasn}. {SKILL_OTKAZ}"
    else:  # вид вещи, который знает только файл настроек
        r = o.N.podgotovit(vid, imya, versiya)
        if r[0] == "svoe":
            return ""
        if r[0] == "otkaz":
            return chto, r[1]
        versiya, stoyala = r[1], r[2]
    prichina = o.razreshenie(vid, imya, versiya, razg(), ist)
    if not prichina:
        if stoyala not in (versiya, *o.NE_VERSIYA):  # та же версия «прежней» не становится: иначе она открылась бы навсегда
            o.dopisat({"tip": "propusk", "vid": vid, "imya": imya, "versiya": versiya, "stoyala": stoyala, "razgovor": sessiya,
                      **({"istochnik": stoyal_ist} if stoyal_ist else {})})
        return ""
    return chto, (poyasn + ": " if poyasn else "") + prichina


def konfig(inp, tool):
    """Правка .mcp.json или ~/.claude.json: какие чужие серверы сменили версию."""
    put = os.path.realpath(os.path.expanduser(inp.get("file_path") or ""))
    if put not in {os.path.realpath(f) for f in o.mcp_faily()} and os.path.basename(put) != ".mcp.json":
        return []
    try:
        with open(put, encoding="utf-8") as f:
            bylo = f.read()
    except OSError:
        return []
    if tool == "Write":
        stanet = inp.get("content") or ""
    else:
        stanet = bylo
        for e in inp.get("edits") or [inp]:
            stanet = stanet.replace(e.get("old_string") or "\0", e.get("new_string") or "", -1 if e.get("replace_all") else 1)
    try:
        s1, s2 = o.servery(json.loads(bylo)), o.servery(json.loads(stanet))
    except ValueError:
        if re.search(r"@\d+\.\d+|==\d+\.\d+|@latest", json.dumps(inp, ensure_ascii=False)):
            raise NeRazobral("после правки конфиг не читается как JSON, а версия пакета в ней есть") from None
        return []
    out = []
    for imya, s in s2.items():
        if imya not in s1 or imya in o.SVOI_MCP:
            continue
        a, b = o.spec_servera(s1[imya]), o.spec_servera(s)
        if a != b and b["tip"] != "adres":
            out.append(("mcp", imya, b.get("versiya", ""), "смена версии или команды запуска в конфиге", o.istochnik_spec(b)))
    return out


KONFIG = re.compile(r"(^|/)(\.mcp|\.claude)\.json$")


def pishet_konfig(w, cmd):
    """Команда перезаписывает конфиг MCP, и в ней назван пакет с версией."""
    prog, arg = os.path.basename(w[0]), [x for x in w[1:] if not x.startswith(KUDA)]
    cel = [x[len(KUDA):] for x in w if x.startswith(KUDA)]
    if prog in ("mv", "cp", "install", "sponge") and arg:
        cel.append(arg[-1])
    elif prog == "tee" or prog == "sed" and any(x.startswith(("-i", "--in-place")) for x in arg):
        cel += arg
    return any(KONFIG.search(x) for x in cel) and re.search(r"@\d+\.\d+|==\d+\.\d+|@latest", cmd)


def iz_bash(cmd, cwd, stoyat):
    out, gde = [], cwd
    for w in komandy(cmd):
        cw = ochistit(w)
        if not cw:
            continue
        prog = os.path.basename(cw[0])
        if pishet_konfig(cw, cmd):
            raise NeRazobral("меняет версию в конфиге MCP из терминала, и не видно, чью. Правь конфиг инструментом Edit", True)
        if prog == "cd" and len(cw) > 1 and not zhivoe(cw[1]):
            gde = os.path.normpath(os.path.join(gde, os.path.expanduser(cw[1])))
            continue
        out += iz_slov(cw, gde, stoyat)
    return out


def iz_slov(w, gde, stoyat):
    """Обновления в одной простой команде: сама команда, строка для оболочки внутри неё и команда, которую она запускает."""
    w = [x for x in ochistit(w) if not x.startswith(KUDA)]
    if not w:
        return []
    prog = os.path.basename(w[0])
    if prog in OBOLOCHKI:
        j = next((k for k, x in enumerate(w[1:], 1) if re.fullmatch(r"-[a-z]*c[a-z]*", x)), 0)
        if j and j + 1 < len(w):
            return iz_bash(w[j + 1], gde, stoyat)
    elif prog == "eval":
        return iz_bash(" ".join(w[1:]), gde, stoyat)
    out = obnovleniya(w, gde, stoyat)
    if out or prog in UPOMINAYUT:
        return out
    terminal = o._n("TERMINAL_SLOVO", "")  # «<программа> terminal run '…'» исполняет строку на другой машине
    if prog in STROKOY or terminal and w[1:2] == [terminal]:
        for x in w[1:]:
            if " " in x.strip():
                out += iz_bash(x, gde, stoyat)
    for j in range(1, len(w)):  # sudo -u кто-то claude …, ssh хост claude …, find … -exec npx …: команда внутри команды
        if not out and os.path.basename(w[j]) in ZAPUSKAYUT:
            out = iz_slov(w[j:], gde, stoyat)
    return out


def odin_raz(sessiya, klyuch):
    """True — в этом разговоре про это ещё не говорили."""
    put = os.path.join(o.SOSTOYANIE, re.sub(r"[^\w-]", "_", sessiya or "bez-nomera") + ".json")
    d = o.chitat_json(put)
    if klyuch in d:
        return False
    d[klyuch] = o.seychas()
    try:
        os.makedirs(o.SOSTOYANIE, exist_ok=True)
        with open(put, "w", encoding="utf-8") as f:
            json.dump(d, f, ensure_ascii=False)
    except OSError:
        pass
    return True


def vyklyuchatel():
    """Пропал выключатель фонового обновления, который держит файл настроек ('' — следить не за чем)."""
    f = o._n("vyklyuchatel", None)
    return f() if f else ""


def otvet(reshenie=None, prichina="", dobavka=""):
    h = {"hookEventName": "PreToolUse"}
    if reshenie:
        h.update(permissionDecision=reshenie, permissionDecisionReason=prichina)
    if dobavka:
        h["additionalContext"] = dobavka
    print(json.dumps({"hookSpecificOutput": h}, ensure_ascii=False))


HVOST = o._n("HVOST", {
    "": "после «да» команда пройдёт.",
    "skill": "после «да» skill-hunter сам поставит проверенный коммит свежим клоном, саму команду не повторяй.",
    "vmeste": "после «да» скилл ставит skill-hunter свежим клоном, остальное обновляй отдельной командой.",
    "po-odnoy": "после «да» обновляй одну названную вещь отдельной командой, эту не повторяй.",
})
SKILL_OTKAZ = o._n("SKILL_OTKAZ", "Чужой скилл обновляет skill-hunter сам: свежим клоном на проверенном коммите, после вердикта и «да»; "
                                  "своя команда скилла поставила бы непрочитанный код.")
# Строка про «это моё» (вещь — скилл, плагин, сервер). Пустая в файле настроек — строки нет.
STROKA_MOE = o._n("STROKA_MOE", " Скажи {kto_dat} дословно: «если это твой {chto} — скажи «это моё», и я больше не буду его задерживать».")
SLOVO_VESHCHI = {"skill": "скилл", "plugin-cc": "плагин", "mcp": "сервер"}


def kakoy_hvost(otkazy):
    """Чужой скилл своей командой не встаёт и после «да», а «всё разом» и неразобранное не пройдут никогда."""
    vidy = [vid for _, _, vid in otkazy]
    if "skill" in vidy:
        return "skill" if set(vidy) == {"skill"} else "vmeste"
    return "po-odnoy" if "" in vidy or any(c == VSYO for c, _, _ in otkazy) else ""


def kak_zapustit(chto, hvost="", vid=""):
    """Следующий шаг для того, кого остановили."""
    dop = o._n("kak_zapustit_dop", lambda: "")()
    moe = STROKA_MOE.format(kto_dat=o.KTO["dat"], chto=SLOVO_VESHCHI.get(vid, "скилл")) if STROKA_MOE and vid else ""
    return (f"Дальше: запусти skill-hunter, вход «есть обновление»: {chto}. Он проверит новую версию, покажет ответ {o.KTO['dat']} и "
            "запишет итог и решение в журнал обновлений; " + HVOST[hvost] + moe + dop)


def main():
    try:
        d = json.load(sys.stdin)
    except ValueError:
        return
    inp, tool = d.get("tool_input") or {}, d.get("tool_name") or "Bash"
    cmd = inp.get("command") or ""
    sessiya = d.get("session_id") or ""
    o.PROEKT_IZ_HUKA = d.get("cwd") or ""
    kesh = {}

    def odnazhdy(k, f):
        def g():
            if k not in kesh:
                kesh[k] = f()
            return kesh[k]
        return g

    stoyat = {"cc": odnazhdy("cc", o.plaginy_cc), "skilly": odnazhdy("sk", o.skilly)}

    def razg():
        if "razg" not in kesh:
            try:
                kesh["razg"] = o.razgovor(d.get("transcript_path") or "")
            except OSError:
                kesh["razg"] = []
        return kesh["razg"]

    net = vyklyuchatel()
    predupr = ""
    if net and odin_raz(sessiya, "avtoobnovlenie"):
        predupr = (f"Сторож обновлений: {net}. Claude Code может сам обновить чужие плагины в фоне, мимо проверки. "
                   f"Скажи об этом {o.KTO['dat']} одной строкой.")
    otkazy = []
    try:
        spisok = konfig(inp, tool) if tool in ("Write", "Edit", "MultiEdit") else iz_bash(cmd, o.proekt() if not d.get("cwd") else d["cwd"], stoyat)
        kopiya = any(x[0] == "kopiya" for x in spisok)
        for x in dict.fromkeys(x for x in spisok if x[0] != "kopiya"):
            r = reshit(x, kopiya, razg, sessiya, stoyat)
            if r:
                otkazy.append((*r, x[0]))
    except NeRazobral as e:
        if tool != "Bash" or len(e.args) > 1 or POHOZHE.search(cmd):
            otkazy.append(("<назови, что обновляется>", f"команда похожа на обновление чужого, а разобрать её не удалось: {e.args[0]}.", ""))
    except Exception as e:  # сбой сторожа не должен ни ломать чужие команды, ни открывать обновление
        if POHOZHE.search(cmd) or tool != "Bash" and "mcp" in json.dumps(inp):
            otkazy.append(("<назови, что обновляется>", f"сторож не смог проверить команду ({type(e).__name__}: {e}).", ""))
    if otkazy:
        tekst = "⛔ Обновление чужого остановлено.\n" + "\n".join(f"— {c}: {p}" for c, p, _ in otkazy)
        vid1 = next((v for _, _, v in otkazy if v), "")
        otvet("deny", tekst + "\n" + kak_zapustit(", ".join(c for c, _, _ in otkazy), kakoy_hvost(otkazy), vid1) + ("\n" + predupr if predupr else ""))
    elif predupr:
        otvet(dobavka=predupr)


if __name__ == "__main__":
    main()
