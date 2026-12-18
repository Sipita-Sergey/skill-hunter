"""Общая часть сторожей обновлений и журнала: что стоит, чьё это, какая версия придёт, что решил человек.

Зачем отдельный файл. Сторож команды (obnovlenie-gate.py), сторож сообщений (obnovlenie-zametil.py) и
журнал (zhurnal-obnovleniy.py) должны одинаково понимать «та же вещь», «та же версия» и «своё». Копия
правила в каждом из них разошлась бы при первой правке.

Вещь — это пара (вид, имя):
  plugin-cc  <плагин>@<маркетплейс>   плагин Claude Code
  mcp        <имя сервера>            MCP-сервер из .mcp.json проекта или ~/.claude.json
  skill      <имя папки>              чужой скилл

Настройки. Без файла nastroyki_ofisa.py рядом (в раздаче его нет) код ведёт себя как общая версия скилла:
журнал — ~/.claude/skill-hunter/obnovleniya.jsonl (на Windows — от папки пользователя), «своё» — только
сам skill-hunter и вещи, которые человек назвал своими. Файл настроек рядом добавляет свои места, свои
виды вещей и свой перечень «своего»; что он может задать — имена с _n(...) ниже.

Файл ничего не ставит и не меняет: только читает. Пишет одно — строку журнала (dopisat).
"""
import datetime
import glob
import importlib.util
import json
import os
import re
import subprocess

TUT = os.path.dirname(os.path.abspath(__file__))


def zagruzit_nastroyki(papka=TUT):
    """Файл настроек рядом с кодом — только из этой папки, не с пути поиска модулей: чужой одноимённый файл
    в текущей папке не подменит правила сторожа."""
    put = os.path.join(papka, "nastroyki_ofisa.py")
    if not os.path.isfile(put):
        return None
    spec = importlib.util.spec_from_file_location("nastroyki_ofisa", put)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


N = zagruzit_nastroyki()


def _n(imya, inache):
    return getattr(N, imya, inache) if N is not None else inache


DOM = os.path.expanduser("~")
PAPKA = os.path.join(DOM, ".claude", "skill-hunter")
ZHURNAL = os.environ.get("OBNOVLENIE_ZHURNAL") or _n("ZHURNAL", os.path.join(PAPKA, "obnovleniya.jsonl"))
SOSTOYANIE = os.environ.get("OBNOVLENIE_SOSTOYANIE") or _n("SOSTOYANIE", os.path.join(PAPKA, "storozh"))
CC = os.environ.get("OBNOVLENIE_CC") or os.path.join(DOM, ".claude")

# Как называть себя и того, кто решает, — в именительном, родительном, творительном и дательном.
IMYA = _n("IMYA", {"im": "Хантер", "rod": "Хантера", "tvor": "Хантером"})
KTO = _n("KTO", {"im": "человек", "rod": "человека", "dat": "человеку"})

VIDY = ("plugin-cc", "mcp", "skill") + tuple(_n("DOP_VIDY", ()))
UROVNI = ("SAFE", "CAUTION", "DANGER")
NE_VERSIYA = {"", "не закреплена", "неизвестна"}

# Постоянно своё. Общая версия знает только себя: обновление самого Хантера идёт его шагом 00.
# Остальное своё человек называет словами «это моё» (запись svoe в журнале).
SVOI_SKILLY = set(_n("SVOI_SKILLY", {"skill-hunter"}))
SVOI_MCP = set(_n("SVOI_MCP", set()))
# Чужие MCP, у которых в конфиге стоит путь к установленной программе, а не пакет: пакет → (сервер, реестр).
MCP_VNE_KONFIGA = dict(_n("MCP_VNE_KONFIGA", {}))
# «Это моё» действует только в разговоре, где сказано (True), или навсегда после подтверждения сторожем (False).
SVOE_TOLKO_V_RAZGOVORE = bool(_n("SVOE_TOLKO_V_RAZGOVORE", False))

PROEKT_IZ_HUKA = ""  # папку разговора сторож узнаёт из входа хука и кладёт сюда


def proekt():
    """Папка проекта, где идёт работа: её .mcp.json и .claude/skills."""
    return os.environ.get("CLAUDE_PROJECT_DIR") or PROEKT_IZ_HUKA or os.getcwd()


def korni():
    """Корни проектов: git pull в них обновляет сам проект, а не скилл внутри него."""
    return [proekt()] + list(_n("KORNI_DOP", []))


def mcp_faily():
    return tuple(_n("MCP_FAILY", None) or (os.path.join(proekt(), ".mcp.json"), os.path.join(DOM, ".claude.json")))


def papki_skillov():
    f = _n("papki_skillov", None)
    if f:
        return f()
    p = proekt()
    return [os.path.join(DOM, ".claude", "skills"), os.path.join(p, ".claude", "skills"),
            os.path.join(DOM, ".agents", "skills"), os.path.join(p, ".agents", "skills")]


def svoy_adres(adres):
    """Источник плагина — свой репозиторий (перечень своих задаёт файл настроек)."""
    r = _n("SVOI_REPO", None)
    return bool(r and r.search((adres or "") + "/"))


def svoy_skill(imya):
    """Своё — сам Хантер или то, что признаёт своим файл настроек. Не определили — чужое."""
    f = _n("svoy_skill", None)
    return imya in SVOI_SKILLY or bool(f and f(imya))


def seychas() -> str:
    return datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


def chitat_json(path, pusto=None):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {} if pusto is None else pusto


def paket(name: str) -> str:
    """Имя пакета PyPI пишут через «-», «_» и «.»: для сравнения — одна форма. У npm «_» и «.» значимы, но
    перепутать чужой npm-пакет с другим так нельзя: сравнение идёт с пакетами стоящих серверов."""
    return re.sub(r"[-_.]+", "-", name).lower()


# ---------- журнал ----------

def zapisi(path=None):
    """Строки журнала по порядку. Битая строка пропускается: она не должна ни ломать сторожа, ни разрешать."""
    out = []
    try:
        with open(path or ZHURNAL, encoding="utf-8") as f:
            for line in f:
                try:
                    r = json.loads(line)
                except ValueError:
                    continue
                if isinstance(r, dict):
                    out.append(r)
    except OSError:
        pass
    return out


def pro(recs, vid, imya, tip=None, versiya=None):
    return [r for r in recs if r.get("vid") == vid and r.get("imya") == imya
            and (tip is None or r.get("tip") == tip) and (versiya is None or versiya in (r.get("versiya"), r.get("kommit")))]


def dopisat(rec, path=None):
    path = path or ZHURNAL
    rec = {"kogda": seychas(), **rec}
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "a", encoding="utf-8") as f:
        f.write(json.dumps(rec, ensure_ascii=False) + "\n")
    return rec


# ---------- слова человека ----------

SLUZHEBNOE = ("<task-notification", "Stop hook feedback", "[Request interrupted", "<command-name>", "<local-command", "Caveat:",
              "This session is being continued") + tuple(_n("SLUZHEBNOE_DOP", ()))


def razgovor(path):
    """Сообщения разговора: список (время, 'человек' | 'агент', текст).

    Человек — только то, что он написал сам. Отброшены результаты инструментов, уведомления, вставки оболочки
    и краткий пересказ после сжатия: в пересказе стоят слова агента, и поддельное «да» прошло бы через него.
    """
    out = []
    with open(path, encoding="utf-8") as f:
        for line in f:
            try:
                e = json.loads(line)
            except ValueError:
                continue
            if e.get("isSidechain") or e.get("isMeta") or e.get("isCompactSummary"):
                continue
            ts, tip = e.get("timestamp") or "", e.get("type")
            if tip == "attachment":
                a = e.get("attachment") or {}
                if a.get("type") != "queued_command" or a.get("commandMode") != "prompt" or a.get("origin"):
                    continue
                kto, c = "человек", a.get("prompt")
            elif tip == "user":
                if (e.get("origin") or {}).get("kind") not in (None, "human"):
                    continue
                kto, c = "человек", (e.get("message") or {}).get("content")
            elif tip == "assistant":
                kto, c = "агент", (e.get("message") or {}).get("content")
            else:
                continue
            if isinstance(c, list):
                if any(isinstance(x, dict) and x.get("type") == "tool_result" for x in c):
                    continue
                c = "\n".join(x.get("text", "") for x in c if isinstance(x, dict) and x.get("type") == "text")
            if not isinstance(c, str):
                continue
            t = re.sub(r"<system-reminder>.*?</system-reminder>", " ", c, flags=re.S).strip()
            if t and not (kto == "человек" and t.startswith(SLUZHEBNOE)):
                out.append((ts, kto, t))
    return out


def _norm(s):
    return re.sub(r"\s+", " ", s.replace("ё", "е").replace("Ё", "Е")).strip().lower()


OTRITSANIE = re.compile(r"\b(не|нет|нельзя|отмена|стоп|погоди|подожди)\b")


def slova_v(tekst, slova):
    """Стоят ли слова в сообщении целиком, а не куском другого слова («да» внутри «когда»)."""
    s = _norm(slova).strip(" .,!«»\"'")
    return bool(s) and bool(re.search(r"(?<!\w)" + re.escape(s) + r"(?!\w)", _norm(tekst)))


def soglasie(razg, slova, posle):
    """Времена сообщений человека позже `posle`, где дословно стоят эти слова и в той же строке нет отказа.

    Грабли: первое сообщение разговора, который создал другой разговор или автоматика, ничем не отличается
    от слов человека. Ответ на вопрос первым сообщением не бывает, поэтому согласие засчитывается только
    после слов агента; на «это моё» (posle пусто) это не распространяется.
    """
    out, agent = [], not posle
    for ts, kto, t in razg:
        agent = agent or kto == "агент"
        if kto != "человек" or ts <= posle or not agent:
            continue
        if any(slova_v(s, slova) and not OTRITSANIE.search(_norm(s)) for s in t.splitlines()):
            out.append(ts)
    return out


# ---------- что стоит и что придёт ----------

def zapusk(args, sek):
    try:
        r = subprocess.run(args, capture_output=True, text=True, timeout=sek)
        return r.stdout if r.returncode == 0 else ""
    except (OSError, subprocess.SubprocessError):
        return ""


def plaginy_cc():
    """Стоящие плагины Claude Code: ключ <плагин>@<маркетплейс> → коммит, источник, подпапка, что лежит в копии маркетплейса.

    Грабли: `claude plugin update` сам в источник не ходит и ставит то, что лежит в локальной копии
    маркетплейса; обновляет копию `claude plugin marketplace update`, стоящих плагинов она не трогает.
    У маркетплейса Anthropic копия без .git, коммит — в файле `.gcs-sha`.
    """
    stoit = chitat_json(os.path.join(CC, "plugins/installed_plugins.json")).get("plugins") or {}
    rynki = chitat_json(os.path.join(CC, "plugins/known_marketplaces.json"))
    out = {}
    for key, recs in stoit.items():
        imya, _, rynok = key.partition("@")
        r = (recs or [{}])[0]
        m = rynki.get(rynok) or {}
        src = m.get("source") or {}
        loc = m.get("installLocation") or os.path.join(CC, "plugins/marketplaces", rynok)
        adres = "https://github.com/" + src["repo"] if src.get("repo") else src.get("url") or src.get("path") or ""
        opis = next((p for p in chitat_json(os.path.join(loc, ".claude-plugin/marketplace.json")).get("plugins") or []
                     if p.get("name") == imya), {})
        s = opis.get("source")
        podpapka, versiya = "", ""
        if isinstance(s, str):
            podpapka = s.removeprefix("./").strip("/")
            versiya = zapusk(["git", "-C", loc, "rev-parse", "HEAD"], 5).strip() if os.path.isdir(os.path.join(loc, ".git")) else ""
            if not versiya:
                try:
                    with open(os.path.join(loc, ".gcs-sha"), encoding="utf-8") as f:
                        versiya = f.read().strip()
                except OSError:
                    pass
        elif isinstance(s, dict):  # плагин лежит в другом репозитории, маркетплейс только ссылается
            adres = s.get("url") or ("https://github.com/" + s["repo"] if s.get("repo") else adres)
            podpapka, versiya = s.get("path") or "", s.get("sha") or ""
        out[key] = {"stoit": r.get("gitCommitSha") or r.get("version") or "неизвестна", "nomer": r.get("version") or "",
                    "adres": adres, "podpapka": podpapka, "pridet": versiya}
    return out


def klyuch_cc(slovo, stoyat=None):
    stoyat = plaginy_cc() if stoyat is None else stoyat
    if slovo in stoyat:
        return slovo
    po_imeni = [k for k in stoyat if k.partition("@")[0] == slovo]
    return po_imeni[0] if len(po_imeni) == 1 else ""


def skilly():
    out = {}
    for p in papki_skillov():
        for d in glob.glob(os.path.join(p, "*", "SKILL.md")):
            out.setdefault(os.path.basename(os.path.dirname(d)), os.path.dirname(d))
    return out


# ---------- MCP ----------

def _pkg_ver(spec):
    """«@scope/name@1.2.3», «name==1.2.3», «name[extra]>=1» → (пакет, точная версия или '')."""
    m = re.match(r"^(@?[^@=<>~!\[\s]+)(?:\[[^\]]*\])?(?:(==|@)([^\s]+))?", spec)
    if not m:
        return spec, ""
    v = (m.group(3) or "").removeprefix("v")
    return m.group(1), v if re.fullmatch(r"\d+(\.\d+)+([-+.]?[\w.]+)*", v) else ""


ZAPUSK_PAKETA = {"npx", "bunx", "pnpx", "uvx"}


def spec_servera(s):
    """Чем запускается сервер: {'tip': 'paket', 'paket', 'versiya'} | {'tip': 'adres'} | {'tip': 'fail', 'put'}."""
    if s.get("url"):
        return {"tip": "adres", "put": s["url"]}
    prog = os.path.basename(str(s.get("command") or ""))
    args = [str(a) for a in s.get("args") or []]
    if prog in ZAPUSK_PAKETA or (prog == "uv" and args[:2] == ["tool", "run"]):
        args = args[2:] if prog == "uv" else args
        for flag in ("--from", "--package", "-p"):
            if flag in args[:-1]:
                spec = args[args.index(flag) + 1]
                break
        else:
            spec = next((a for a in args if not a.startswith("-")), "")
        p, v = _pkg_ver(spec)
        reestr = "pypi" if prog in ("uvx", "uv") else "npm"
        if any(a.partition("=")[0] in ("--registry", "--index-url", "--extra-index-url", "--index", "--default-index") for a in args):
            reestr = "другой реестр"
        return {"tip": "paket", "paket": p, "versiya": v, "reestr": reestr}
    return {"tip": "fail", "put": " ".join([str(s.get("command") or "")] + args[:1])}


def istochnik_spec(sp):
    return f"{sp['reestr']}:{sp['paket']}" if sp.get("tip") == "paket" else str(sp.get("put") or "команда без пакета")


def norm_ist(s):
    """Источник пакета для сравнения: реестр и имя. npm:x и pypi:x — разные программы."""
    reestr, _, p = str(s or "").strip().partition(":")
    return reestr.lower() + ":" + paket(p)


def servery(conf):
    out = dict(conf.get("mcpServers") or {})
    for pr in (conf.get("projects") or {}).values():
        if isinstance(pr, dict):
            out.update(pr.get("mcpServers") or {})
    return {k: v for k, v in out.items() if isinstance(v, dict)}


def vse_servery():
    out = {}
    for f in mcp_faily():
        out.update(servery(chitat_json(f)))
    return out


def paket_servera(slovo):
    """Пакет из команды установки → имя стоящего чужого MCP-сервера ('' — такого пакета среди стоящих нет)."""
    p = paket(_pkg_ver(slovo)[0])
    for k, (server, _) in MCP_VNE_KONFIGA.items():
        if paket(k) == p:
            return server
    for imya, s in vse_servery().items():
        sp = spec_servera(s)
        if sp["tip"] == "paket" and paket(sp["paket"]) == p and imya not in SVOI_MCP:
            return imya
    return ""


def paket_imya(imya):
    """Сервер → (пакет, реестр); ('', '') — сервер не из пакета."""
    sp = spec_servera(vse_servery().get(imya) or {})
    if sp["tip"] == "paket":
        return sp["paket"], sp["reestr"]
    return next(((k, r) for k, (v, r) in MCP_VNE_KONFIGA.items() if v == imya), ("", ""))


def stoit_mcp(imya):
    """Стоящая версия MCP-сервера: из конфига, а если там путь — из папки установленной программы."""
    s = vse_servery().get(imya)
    if not s:
        return "неизвестна"
    sp = spec_servera(s)
    if sp["tip"] == "adres":
        return "не закреплена"
    if sp["tip"] == "paket":
        return sp["versiya"] or "не закреплена"
    p = paket_imya(imya)[0]
    for koren in (".npm-global/lib/node_modules", ".local/lib/node_modules"):
        v = chitat_json(os.path.join(DOM, koren, p, "package.json")).get("version") if p else ""
        if v:
            return v
    for shablon in _n("PAPKI_PROGRAMM_PYTHON", []):  # где лежат окружения установленных программ
        for d in glob.glob(os.path.join(DOM, shablon.format(imya=imya))):
            m = re.match(r"(.+)-([^-]+)\.dist-info$", os.path.basename(d))
            if m and paket(m.group(1)) == paket(p):
                return m.group(2)
    return "неизвестна"


# ---------- разрешение ----------

MOE = re.compile(r"\b(мо[йяеёи]|мо[её]го|сво[йяеёи])\b")


def svoe_so_slov(vid, imya, razg, sessiya):
    """Человек сказал «это моё»: запись `svoe` есть и его слова действительно стоят в его сообщении.

    Слова сверяются в том разговоре, где сказаны. Если «моё» действует не только в нём (общая версия),
    сторож, сверив слова, дописывает запись с пометкой «подтверждено» — дальше она действует всегда.
    """
    recs = pro(zapisi(), vid, imya, "svoe")
    if not SVOE_TOLKO_V_RAZGOVORE and any(r.get("podtverzhdeno") for r in recs):
        return True
    for r in recs:
        sl = r.get("slova") or ""
        if r.get("razgovor") == sessiya and MOE.search(_norm(sl)) and soglasie(razg, sl, ""):
            if not SVOE_TOLKO_V_RAZGOVORE:
                dopisat({"tip": "svoe", "vid": vid, "imya": imya, "slova": sl, "razgovor": sessiya, "podtverzhdeno": True})
            return True
    return False


def svoe_navsegda(vid, imya):
    """Подтверждённое «это моё» без сверки слов — для сторожа сообщений, у которого слова не сверить."""
    return not SVOE_TOLKO_V_RAZGOVORE and any(r.get("podtverzhdeno") for r in pro(zapisi(), vid, imya, "svoe"))


def razreshenie(vid, imya, versiya, razg, ist=""):
    """Можно ли поставить эту версию этой вещи. Возвращает '' — можно, иначе причину отказа.

    ist — откуда встанет пакет MCP (реестр:имя): под проверенным номером может прийти другая программа.
    """
    recs = pro(zapisi(), vid, imya)
    if ist:
        chuzhie = [r for r in recs if r.get("tip") == "itog" and norm_ist(r.get("istochnik")) != norm_ist(ist)]
        recs = [r for r in recs if r.get("tip") == "otvet" or norm_ist(r.get("istochnik")) == norm_ist(ist)]
        if chuzhie and not any(r.get("tip") == "itog" for r in recs):
            return f"проверен {chuzhie[-1].get('istochnik')}, а встанет {ist}: это другая программа."
    itogi = [r for r in recs if r.get("tip") == "itog"]
    if not itogi:
        return f"эта вещь не проверена {IMYA['tvor']}: в журнале обновлений нет итога."
    if versiya in NE_VERSIYA:
        return "не видно, какая именно версия встанет: назови точную."
    opasna = any(r.get("uroven") == "DANGER" for r in itogi if r.get("versiya") == versiya)
    if not opasna and any(r.get("stoyala") == versiya for r in recs if r.get("tip") == "propusk"):
        return ""  # возврат: эту версию сторож сам видел стоящей, когда пропускал обновление
    svoi = [r for r in itogi if r.get("versiya") == versiya]
    if not svoi:
        return f"проверена версия {itogi[-1].get('versiya')}, а встанет {versiya}: это другой код."
    itog = svoi[-1]
    otvety = [r for r in recs if r.get("tip") == "otvet" and r.get("versiya") == versiya and r.get("kogda", "") > itog.get("kogda", "")]
    if not otvety:
        return (f"итог проверки есть, а ответа {KTO['rod']} в журнале нет: покажи {KTO['dat']} ответ {IMYA['rod']} "
                "и дождись решения.")
    if otvety[-1].get("reshenie") != "да":
        return f"{KTO['im']} от этой версии отказался: «{otvety[-1].get('slova', '')}»."
    vremena = sorted({t for r in otvety if r.get("reshenie") == "да" for t in soglasie(razg, r.get("slova") or "", itog.get("kogda", ""))})
    if not vremena:
        return (f"слов «{otvety[-1].get('slova', '')}» нет в сообщениях {KTO['rod']} этого разговора, написанных после "
                "итога проверки, либо в той же строке стоит «не», «нет» или «погоди». Решение записывается его словами дословно; "
                "прежнее «да» из другого разговора не годится — спроси.")
    if itog.get("uroven") == "DANGER":
        stroka = itog.get("nahodka") or ""
        pokazano = [t for t, kto, tekst in razg if kto == "агент" and stroka and stroka in tekst and t > itog.get("kogda", "")]
        if not any(a < p < b for p in pokazano for a in vremena for b in vremena):
            return (f"вердикт DANGER. Нужно второе подтверждение: после его первого «да» покажи строку находки "
                    f"«{stroka}», скажи, что она делает, спроси ещё раз и запиши ответ.")
    return ""
