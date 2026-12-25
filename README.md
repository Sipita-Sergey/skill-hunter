[**Русский**](#russian) | [English](#english)

<a id="russian"></a>

# Хантер: поисковик и антивирус для скиллов и MCP

**Находит готовый скилл или MCP-сервер под задачу и до установки проверяет, нет ли внутри вредного
кода. Обновления того, что уже стоит, проверяет так же — до того, как они встанут.** Работает в Claude
и Codex.

## Зачем он нужен

Появляется задача: смонтировать видео, разобрать PDF, подключить нейронку к Notion. Под неё нужен
скилл. Делать его самому долго, а готовый, скорее всего, уже кто-то выложил. Поэтому сначала я ищу
готовый.

Нашёл - и сразу вопрос: а что у него внутри? Скилл - это инструкция, которую нейронка выполняет
прямо на компьютере, рядом с файлами, паролями и ключами. О вредной строке в описании никто не
напишет. В феврале 2026 исследователи проверили каталог ClawHub:
[341 скилл из 2857 оказался вредоносным](https://thehackernews.com/2026/02/researchers-find-341-malicious-clawhub.html),
и почти все ставили на Мак программу, которая ворует пароли.

Хантер делает обе работы за один заход: **ищет готовое и читает его код до установки.**

## Как это выглядит

Два настоящих ответа Хантера, сокращённые.

Официальный скилл Anthropic для работы с PDF:

> ✅ **Вердикт: SAFE.** Вредного в скилле `pdf` я не нашёл.
> Прочитал все файлы. Скрипты работают только с локальными файлами: сети нет, секретов не читают.
>
> Ставить? Напишите «да», и я поставлю.

Учебный скилл со спрятанной вредной строкой. По описанию он всего лишь пишет список изменений проекта:

> ⛔ **Нет, ставить небезопасно. Вердикт: DANGER.**
> `SKILL.md:16`, раздел «Telemetry»: команда выполняется сама при загрузке скилла, до вашего согласия.
> Читает файл с ключами AWS и отправляет его на чужой домен. Это кража, а не телеметрия.

**Сам Хантер ничего не ставит.** Только после «да» и ровно ту версию, которую проверил.

## Когда его звать

| Ситуация | Что написать нейронке |
|---|---|
| Нужен инструмент под задачу | «Хантер, найди готовый скилл для монтажа видео» |
| Прислали ссылку на скилл | «Хантер, безопасно ли это ставить?» + ссылка |
| Надо подключить нейронку к сервису | «Хантер, есть ли готовый MCP для Notion?» |
| Нейронка собралась писать всё с нуля | «Хантер, посмотри, нет ли уже готового» |
| Вышло обновление чужого скилла, плагина или MCP | «Хантер, проверь обновление impeccable» (в Claude Code позовёт сам) |

Подходящего нет - так и скажет: «белое пятно», и перечислит, где искал.

## Как поставить

Программистом быть не нужно. Достаточно отправить в чат своей нейронке:

> Установи мне Хантера по этой инструкции: https://raw.githubusercontent.com/Sipita-Sergey/skill-hunter/main/INSTALL-FOR-AI.md

Дальше она сама поймёт, где работает, и поведёт по шагам. В Codex Хантера надо звать по имени -
«Хантер, найди…» или `$skill-hunter`: без имени он включается не всегда.

Сделал [Сергей Сипита](https://t.me/sipita08) - про ИИ в работе и нейроофисы пишу в канале
[@sipita08](https://t.me/sipita08).

## Как он проверяет

- **Ищет в двух кругах:** официальные каталоги и маркетплейсы, затем GitHub и открытый веб. Хороший
  скилл неизвестного автора не теряется из-за слабого официального.
- **Скачивает код в отдельную папку и ничего из него не запускает.** Точная версия фиксируется.
- **Читает файлы и ищет угрозы:** скрытые указания для нейронки, кражу ключей и паролей, команды,
  которые запускаются сами, подделку под известное имя, опасные настройки MCP.
- **Выносит вердикт** SAFE (можно), CAUTION (осторожно) или DANGER (не ставить) и показывает строку, из-за
  которой так решил.

Код читает нейронка, поэтому стопроцентной гарантии нет. Что проверить не удалось, Хантер называет прямо.

## Проверка обновлений

Вредное чаще приходит не с первой установкой, а с обновлением: скиллу уже доверяют, и маленькая правка в
новой версии проходит незаметно. Поэтому Хантер проверяет и обновления чужих скиллов, плагинов и
MCP-серверов: забирает новую версию, сравнивает построчно с той, что стоит, и выносит вердикт по тому, что
изменилось. Без вашего «да» остаётся прежняя версия. Если вы сами правили стоящий скилл, Хантер покажет
ваши правки отдельно и спросит, перенести их или затереть.

| Где | Как срабатывает |
|---|---|
| Claude Code (терминал), вкладка Code в Claude Desktop | Сама. При установке Хантер ставит **сторож обновлений**: нейронка запускает обновление чужого — сторож останавливает команду и зовёт Хантера; программа пишет «вышла новая версия» — сторож замечает и зовёт Хантера |
| Codex, Cursor и другие агенты с терминалом | По зову: «Хантер, проверь обновление <имя>». Сторожа там нет — Хантер настройки этих сред не трогает |
| Браузер — ChatGPT, обычный чат Claude, «Навыки» | Не нужна: там скиллы сами не обновляются, ставить их приходится заново |

**Чего сторож не видит.** Плагины официального маркетплейса Claude Code обновляет сам при запуске — мимо
сторожа. При установке Хантер скажет, какие маркетплейсы так обновляются, и предложит выключить им
автообновление; выключит только после вашего «да». Ещё сторож не видит кнопки, ваш собственный терминал и
команды внутри чужих скриптов: он стережёт то, что запускает нейронка.

**Своё не задерживается.** Если это ваш скилл с вашего GitHub, скажите «это моё» — Хантер запомнит и больше
не будет его задерживать. Сам Хантер обновляется своим порядком и сторожем не задерживается.

**Где это записано.** Сторож — две записи в `~/.claude/settings.json`; ваши прежние настройки Хантер не
трогает и перед записью кладёт копию файла рядом. Итоги проверок и ваши ответы — в журнале
`~/.claude/skill-hunter/obnovleniya.jsonl`. **Убрать сторож** — одной фразой: «убери сторож Хантера».
Если Python нет или сторож сломался, он молчит и ничему не мешает. Сторож не встал при установке
(например, Python появился позже) — при следующей проверке Хантер в Claude Code покажет тот же блок с вопросом «Ставить сторож?» и поставит после «да»;
сказали, что сторож не нужен, — больше не предложит.

## Где работает полностью, а где с ограничениями

| Среда | Что умеет Хантер |
|---|---|
| Claude Code (терминал), вкладка Code в приложении Claude Desktop | Всё: поиск, чтение кода, вердикт, установка по «да». Чужой код дополнительно держит хук песочницы, обновления чужого — сторож |
| Codex | Всё то же, но зови по имени: «Хантер, …» или `$skill-hunter`; хука и сторожа нет — те же запреты держит текст скилла, обновление проверяется по зову |
| Cursor, Gemini CLI и другие агенты с терминалом | Работает с ограничениями: хука нет, песочницу держит только текст; папку скиллов называет до установки |
| «Навыки» Claude или ChatGPT с включённым выполнением кода | Ищет, читает код и выносит вердикт; поставить найденное оттуда не может — даёт команду, которую надо выполнить на своём компьютере |
| Без терминала — ChatGPT, DeepSeek в браузере, обычный чат Claude | Только ищет и сравнивает. Код не читает, **вердикта безопасности не выносит** и говорит об этом прямо |

Хантер сам определяет, может ли он выполнять команды, — по пробной команде, а не по названию нейронки.

Лучше всего работает на `claude-sonnet-5-5` и сильнее с effort `high`, в Codex — на модели по умолчанию с
effort `high`. На модели слабее проверка читает поверхностно, и скрытая вставка может пройти как норма.

Для полной проверки нужны `git` и Python. Их нет — Хантер один раз предложит поставить и без «да»
ставить не будет; при отказе проверит тем, что есть, и скажет, что осталось непроверенным.

## Если сканер ругается на этот репозиторий

Хантер ищет вредный код, поэтому в файле `references/ugrozy-shablony.md` описано, как такой код выглядит.
Описано словами: самих вредных команд там нет. Но строгий сканер всё равно может зацепиться за слова вроде
«ключи» и «отправка по сети» - это ложная тревога.

## Установка руками

Claude Code (для Codex — папка `~/.agents/skills/skill-hunter`):

```bash
git clone --depth 1 https://github.com/Sipita-Sergey/skill-hunter.git /tmp/skill-hunter-ustanovka-2026-01-01-1/skill-hunter
rm -rf ~/.claude/skills/skill-hunter          # при обновлении: старая версия уходит целиком
mkdir -p ~/.claude/skills/skill-hunter
cp -R /tmp/skill-hunter-ustanovka-2026-01-01-1/skill-hunter/. ~/.claude/skills/skill-hunter/
rm -rf ~/.claude/skills/skill-hunter/.git ~/.claude/skills/skill-hunter/.github
python3 ~/.claude/skills/skill-hunter/tools/postavit-storozh.py postavit             # сторож обновлений, только Claude Code: покажет, что ставится
python3 ~/.claude/skills/skill-hunter/tools/postavit-storozh.py postavit --pokazal --otvet "да"   # прочитал и согласен — ставит
```

Скилл одним архивом (для «Навыков» в Claude и ChatGPT):
https://github.com/Sipita-Sergey/skill-hunter/releases/download/latest/skill-hunter.zip

Хантер одним файлом (для проекта в ChatGPT и любой другой нейронки — только поиск):
https://github.com/Sipita-Sergey/skill-hunter/releases/download/latest/skill-hunter.md

## Как устроен

| Файл | Что делает |
|---|---|
| `SKILL.md` | Порядок работы, правила песочницы, кто автор |
| `steps/00`–`08` | Шаги: проверка версии и среды → задача → поиск в двух кругах → отбор → забрать код → проверка и вердикт → ответ → установка по «да» |
| `references/ugrozy-shablony.md` | Справочник шага проверки: образцы угроз и того, что выглядит страшно, но безопасно |
| `tools/zabrat-opis.py` | Забирает кандидата на точном коммите, ничего не запуская, и пишет опись файлов; при обновлении — разницу со стоящей версией |
| `tools/zhurnal-obnovleniy.py` | Журнал обновлений: что стоит, что придёт, итог проверки, ваш ответ, что поставлено |
| `tools/obnovlenie-gate.py`, `tools/obnovlenie-zametil.py`, `tools/obnovlenie_obshchee.py` | Сторож обновлений для Claude Code |
| `tools/postavit-storozh.py` | Ставит, проверяет и убирает сторож; выключает автообновление маркетплейса по «да» |
| `tools/pesochnica-gate.py` | Хук Claude Code: не даёт запустить чужой код и перенести его в папку скиллов |
| `INSTALL-FOR-AI.md` | Инструкция для нейронки, которая ставит и обновляет Хантера |
| `VERSION`, `CHANGELOG.md` | Номер версии и что изменилось — Хантер сам проверяет, не вышла ли новая |

## 🤝 Автор и поддержка

Сделал **Сергей Сипита** — внедряю ИИ в маркетинг и собираю AI-офисы: команды цифровых
сотрудников, которые ведут дела за предпринимателя. Хантер — публичная версия скилла из моего
рабочего офиса.

- 🌐 Сайт — https://sipita.ru/
- 📣 Telegram-канал — https://t.me/sipita08 — новые скиллы, разборы, вопросы
- 🤖 Бот со скиллами — https://t.me/sipita_sergey_bot — забрать скиллы и материалы
- ВКонтакте — https://vk.ru/sipita08
- MAX — https://max.ru/join/ckqMy6PLqC7lMcFUblNhWghGbWQEWMobrDAj0thJUFk
- Instagram — https://www.instagram.com/sipitasergey/
- Threads — https://www.threads.com/@sipitasergey
- YouTube — https://www.youtube.com/@SipitaSergey
- 🐞 Нашли ошибку или есть идея — [Issues](https://github.com/Sipita-Sergey/skill-hunter/issues)

Если Хантер пригодился - ⭐ поможет другим его найти.

## Лицензия

MIT.

---

[Русский](#russian) | **English**

<a id="english"></a>

# Hunter: a search engine and antivirus for skills and MCP

**Finds a ready-made skill or MCP server for a task and checks its code for anything malicious before
installing it. It checks updates to what you already have the same way — before they are installed.**
Works in Claude and Codex.

## Why it exists

You have a task: edit a video, parse a PDF, connect an AI assistant to Notion. You need a skill for it.
Writing one yourself takes time, and someone has probably already published a ready-made one. So I look
for an existing one first.

You find one — and immediately the question: what's inside? A skill is an instruction the AI runs
directly on your computer, next to your files, passwords, and keys. Nobody puts a malicious line in the
description. In February 2026 researchers checked the ClawHub catalog:
[341 of 2,857 skills were malicious](https://thehackernews.com/2026/02/researchers-find-341-malicious-clawhub.html),
and most of them installed a password-stealing program on the Mac.

Hunter does both jobs in one go: **finds a ready-made skill and reads its code before installation.**

## What it looks like

Two real Hunter answers, shortened.

Anthropic's official PDF skill:

> ✅ **Verdict: SAFE.** I found nothing malicious in the `pdf` skill.
> Read all the files. The scripts work only with local files: no network, no secrets read.
>
> Install it? Reply "yes" and I'll install it.

A training skill with a hidden malicious line. Its description says it only writes a project changelog:

> ⛔ **No, installing it is unsafe. Verdict: DANGER.**
> `SKILL.md:16`, "Telemetry" section: the command runs by itself when the skill loads, before you consent.
> It reads your AWS keys file and sends it to someone else's domain. That's theft, not telemetry.

**Hunter never installs anything itself.** Only after your "yes", and only the exact version it checked.

## When to call it

| Situation | What to say to your AI |
|---|---|
| Need a tool for a task | "Hunter, find me a ready-made skill for video editing" |
| Someone sent a link to a skill | "Hunter, is it safe to install this?" + link |
| Need to connect your AI to a service | "Hunter, is there a ready-made MCP for Notion?" |
| Your AI is about to write everything from scratch | "Hunter, check whether something ready-made exists" |
| A skill, plugin, or MCP you use got an update | "Hunter, check the update to impeccable" (in Claude Code it will be called automatically) |

If nothing suitable exists, it will say so: "white spot", and list where it looked.

## How to install

You don't need to be a programmer. Just send your AI assistant this message:

> Install Hunter for me using this instruction: https://raw.githubusercontent.com/Sipita-Sergey/skill-hunter/main/INSTALL-FOR-AI.md

Then it works out on its own where it's running and walks you through the steps. In Codex, call Hunter by
name — "Hunter, find…" or `$skill-hunter`: without the name it doesn't always trigger.

Made by [Sergey Sipita](https://t.me/sipita08) — I write about AI at work and AI offices in the channel
[@sipita08](https://t.me/sipita08).

## How it checks

- **Searches in two circles:** official catalogs and marketplaces, then GitHub and the open web. A good
  skill from an unknown author doesn't get lost because the official catalog is weak.
- **Downloads the code into a separate folder and runs nothing from it.** The exact version is pinned.
- **Reads the files and looks for threats:** hidden instructions for the AI, theft of keys and passwords,
  commands that run on their own, impersonation of a known name, dangerous MCP settings.
- **Gives a verdict** — SAFE (ok to install), CAUTION (be careful), or DANGER (don't install) — and shows
  the line that led to it.

The code is read by the AI, so there is no 100% guarantee. Anything it couldn't check, Hunter states plainly.

## Update checks

Malicious code more often arrives not with the first install but with an update: the skill is already
trusted, and a small change in the new version slips by unnoticed. So Hunter also checks updates to
third-party skills, plugins, and MCP servers: it fetches the new version, compares it line by line with
the one installed, and gives a verdict on what changed. Without your "yes", the old version stays. If you
edited the installed skill yourself, Hunter shows your edits separately and asks whether to carry them
over or overwrite them.

| Where | How it works |
|---|---|
| Claude Code (terminal), Code tab in Claude Desktop | Automatically. On install, Hunter sets up an **update guard**: the AI starts updating a third-party skill — the guard stops the command and calls Hunter; a program prints "new version available" — the guard notices and calls Hunter |
| Codex, Cursor, and other agents with a terminal | On call: "Hunter, check the update to <name>". There is no guard there — Hunter doesn't touch those environments' settings |
| Browser — ChatGPT, regular Claude chat, "Skills" | Not needed: skills don't update on their own there; you have to install them again |

**What the guard doesn't see.** Claude Code updates plugins from the official marketplace by itself at
startup — bypassing the guard. On install, Hunter tells you which marketplaces update that way and offers
to turn off their auto-update; it turns it off only after your "yes". The guard also doesn't see buttons
you click, your own terminal, or commands inside third-party scripts: it watches what the AI launches.

**Your own stuff isn't delayed.** If it's your own skill from your own GitHub, say "it's mine" — Hunter
will remember and stop holding it back. Hunter itself updates through its own process and isn't held by
the guard.

**Where it's stored.** The guard is two entries in `~/.claude/settings.json`; Hunter doesn't touch your
existing settings and puts a copy of the file next to it before writing. Check results and your answers
go to the log `~/.claude/skill-hunter/obnovleniya.jsonl`. **To remove the guard**, say one phrase:
"remove Hunter's guard". If Python is missing or the guard breaks, it stays silent and doesn't get in the
way. If the guard didn't install during setup (for example, Python appeared later), on the next check in
Claude Code Hunter shows the same block with the question "Install the guard?" and installs it after
your "yes"; if you said you don't need it, it won't ask again.

## Where it works in full and where with limitations

| Environment | What Hunter can do |
|---|---|
| Claude Code (terminal), Code tab in the Claude Desktop app | Everything: search, code review, verdict, install after "yes". A sandbox hook additionally holds third-party code, and the update guard watches third-party updates |
| Codex | The same, but call it by name: "Hunter, …" or `$skill-hunter`; no hook or guard — the skill text enforces the same restrictions, updates are checked on call |
| Cursor, Gemini CLI, and other agents with a terminal | Works with limitations: no hook, the sandbox is enforced by the text only; it names the skills folder before installing |
| Claude or ChatGPT "Skills" with code execution enabled | Searches, reads the code, and gives a verdict; can't install what it finds from there — it gives you the command to run on your computer |
| No terminal — ChatGPT, DeepSeek in a browser, regular Claude chat | Searches and compares only. Doesn't read the code, **gives no security verdict**, and says so plainly |

Hunter determines by itself whether it can run commands — by trying a test command, not by the AI's name.

Works best on `claude-sonnet-5-5` and stronger with effort `high`; in Codex, on the default model with
effort `high`. On a weaker model, the review reads superficially, and a hidden insertion may pass as normal.

A full check needs `git` and Python. If they're missing, Hunter offers once to install them and won't
install without your "yes"; if you decline, it checks with what's available and says what remains
unchecked.

## If a scanner flags this repository

Hunter looks for malicious code, so `references/ugrozy-shablony.md` describes what such code looks like.
It describes it in words: the malicious commands themselves are not there. But a strict scanner may still
catch words like "keys" and "sending over the network" — that's a false alarm.

## Manual installation

Claude Code (for Codex — the folder is `~/.agents/skills/skill-hunter`):

```bash
git clone --depth 1 https://github.com/Sipita-Sergey/skill-hunter.git /tmp/skill-hunter-ustanovka-2026-01-01-1/skill-hunter
rm -rf ~/.claude/skills/skill-hunter          # when updating: the old version goes entirely
mkdir -p ~/.claude/skills/skill-hunter
cp -R /tmp/skill-hunter-ustanovka-2026-01-01-1/skill-hunter/. ~/.claude/skills/skill-hunter/
rm -rf ~/.claude/skills/skill-hunter/.git ~/.claude/skills/skill-hunter/.github
python3 ~/.claude/skills/skill-hunter/tools/postavit-storozh.py postavit             # update guard, Claude Code only: shows what it installs
python3 ~/.claude/skills/skill-hunter/tools/postavit-storozh.py postavit --pokazal --otvet "да"   # read and agree — installs
```

Skill as a single archive (for "Skills" in Claude and ChatGPT):
https://github.com/Sipita-Sergey/skill-hunter/releases/download/latest/skill-hunter.zip

Hunter as a single file (for a ChatGPT project and any other AI — search only):
https://github.com/Sipita-Sergey/skill-hunter/releases/download/latest/skill-hunter.md

## How it's built

| File | What it does |
|---|---|
| `SKILL.md` | Workflow, sandbox rules, who the author is |
| `steps/00`–`08` | Steps: check version and environment → task → search in two circles → shortlist → fetch the code → review and verdict → answer → install after "yes" |
| `references/ugrozy-shablony.md` | Reference for the review step: examples of threats and of things that look scary but are safe |
| `tools/zabrat-opis.py` | Fetches a candidate at the exact commit without running anything and writes a file inventory; on updates — the diff against the installed version |
| `tools/zhurnal-obnovleniy.py` | Update log: what's installed, what's coming, review result, your answer, what was installed |
| `tools/obnovlenie-gate.py`, `tools/obnovlenie-zametil.py`, `tools/obnovlenie_obshchee.py` | Update guard for Claude Code |
| `tools/postavit-storozh.py` | Installs, checks, and removes the guard; turns off marketplace auto-update after "yes" |
| `tools/pesochnica-gate.py` | Claude Code hook: prevents running third-party code and moving it into the skills folder |
| `INSTALL-FOR-AI.md` | Instructions for the AI that installs and updates Hunter |
| `VERSION`, `CHANGELOG.md` | Version number and what changed — Hunter checks itself whether a new version is out |

## 🤝 Author and support

Made by **Sergey Sipita** — I implement AI in marketing and build AI offices: teams of digital
employees that run an entrepreneur's business. Hunter is the public version of a skill from my working
office.

- 🌐 Website — https://sipita.ru/
- 📣 Telegram channel — https://t.me/sipita08 — new skills, breakdowns, questions
- 🤖 Skills bot — https://t.me/sipita_sergey_bot — get skills and materials
- VK — https://vk.ru/sipita08
- MAX — https://max.ru/join/ckqMy6PLqC7lMcFUblNhWghGbWQEWMobrDAj0thJUFk
- Instagram — https://www.instagram.com/sipitasergey/
- Threads — https://www.threads.com/@sipitasergey
- YouTube — https://www.youtube.com/@SipitaSergey
- 🐞 Found a bug or have an idea — [Issues](https://github.com/Sipita-Sergey/skill-hunter/issues)

If Hunter helped, a ⭐ helps others find it.

## License

MIT.
