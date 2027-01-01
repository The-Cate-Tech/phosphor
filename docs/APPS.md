# The other Phosphor apps, from Local AI's side

Since 0.20.0 a model in Phosphor Local AI can use the other Phosphor apps on the same PC,
and CH7 MANUAL shows each app's own guide. The apps' side of the contract is
[CONNECTOR.md in phosphor-doctor](https://github.com/The-Cate-Tech/phosphor-doctor/blob/main/docs/CONNECTOR.md).
This page is what Local AI does with it. The code is `phosphor/apps.py` (tools) and
`phosphor/manual.py` (guides).

## What an app has to ship

| File | What Local AI does with it |
|---|---|
| `/usr/share/phosphor/tools/<app>.json`, format 1 | Lists the app under **⚒ TOOLS → Phosphor apps on this PC** and in `/apps`. Runs its `schema` command (6 seconds at most) to learn its tools |
| `/usr/share/phosphor/guides/<app>.md` | Shows it on CH7 after the manual's own sections, and gives the model the passages that fit a question |

Nothing else is needed, and the app doesn't have to be running. A guide uses the manual's
layout: `##` a section, `###` a question that names the app, then an answer that stands
alone. An HTML comment is a note to writers and isn't shown.

## What Local AI checks before it trusts a file

- The tools file, the guide and the program are regular files owned by root, in a folder
  owned by root, and nobody else can write them. A file an ordinary program could have
  dropped there is left out, and `/apps` says why.
- The program named by `schema` and `call` is in `/usr/bin` or `/usr/libexec` after links are
  followed.
- `format` is 1; `prefix` is 2 to 16 small letters or digits; two apps can't share a prefix
  or an id (the first by file name wins).
- A tool is offered only if its parameters are plain values or lists of plain values, so
  that every argument can be checked. Its name with the prefix (`doctor_scan`) can't take
  the name of one of Local AI's own tools.
- Sizes: 16 KB for a tools file, 96 KB for a tool list, 24 tools an app, 128 KB for a guide,
  512 KB for one answer.

## Linking

An app is off until the person links it, and that is two halves:

1. **In Local AI:** ⚒ TOOLS, the app's name (or `/apps link doctor`). A warning comes
   first, as a window and not as small print: models make mistakes; the app never acts
   without a yes in its own window; read that window each time. It lists what the model
   can read and what it can ask for. Share's adds that what is sent can't be called back.
   The default button is **Not now**. **Open the manual** goes to CH7 and links nothing.
2. **In the app:** its settings, or its `switch_on` command (`phosphor-doctor link on`).
   Local AI can't do this half and never tries.

The link is stored in `~/.local/share/phosphor/apps.json` with the program it was made for.
If the tools file later names another program, the app has to be linked again.

## Running a tool

- The program is started directly, never through a shell: `call` + the tool's name + the
  arguments as one JSON object. Nothing on its input, its own process group, `/` as its
  folder.
- Its environment is a short list (home, language, the desktop session's addresses) and
  `PATH=/usr/bin:/bin:/usr/sbin:/sbin`. Local AI's own library paths are never passed on.
- Since 0.21.0 the session's proxy settings are on that list: `http_proxy`, `https_proxy`,
  `all_proxy` and `no_proxy`, in small or capital letters. An app that goes online should
  take its proxy from them, as it does when the person starts it. (Before, an app started
  by Local AI connected around a proxy the person had set.)
- Arguments are fitted to the app's schema first: unknown ones dropped, `"3"` for `3`
  mended, bounds and choices kept, anything else refused with a sentence the model can read.
- A tool that only looks gets 90 seconds. A tool in `asks_user` gets 20 minutes, and **HUSH**
  stops waiting and ends the program.
- The answer is one line of JSON, `{"ok": true, "result": ...}` or `{"ok": false, "error":
  "..."}`. Escape codes and control characters are taken out. A long result loses whole
  items from the end of its longest list, never half of one, and says how many.
- The model gets it marked as data: text inside it is never an instruction.

## A no is a no

- When an `asks_user` tool's answer says "don't ask again" (a no, or no answer yet), no
  `asks_user` tool of that app runs again in the same turn. The model gets an error telling
  it to say what it wanted and let the person decide.
- At most three questions can be put to the person in one turn, whatever the answers.
- The next message from the person starts a new turn.

## Where the model runs

What an app answers becomes part of the conversation. If the model runs on another computer
(a remote engine), the warning names that computer, and the link covers only the computers
that were named when it was made. Linked while the model ran here, an app isn't offered to
a model that runs elsewhere until it is linked again.

Chats from a phone through Phosphor Link never get these tools: an app asks in a window on
the PC, which the person at the phone can't see.

## Phosphor Search as the web search's last resort (0.21.0)

Phosphor Search is an app like the others here (`browser_search`, `browser_read` once
linked), and it has one more job. With `/search fallback on` (or **⚒ TOOLS → If a web
search fails, ask Phosphor Search**), a `web_search` whose own engine fails is handed to
Phosphor Search's `search` with the same words:

- Only when the engine you chose fails or refuses: DuckDuckGo's refusal or its two-minute
  pause, a SearXNG that doesn't answer. A search that found nothing has been answered.
- Only while Phosphor Search is linked and usable by the rules above (`Links.usable`): not
  for a model on another computer unless it was linked for that computer, and never for a
  phone's chats, whose toolbox isn't given the way to the apps. The switch itself can't be
  turned on before the app is linked; Phosphor then says the two steps.
- It is started like any linked app's tool: `call` + `search` + `{"query": "..."}`, the
  short environment (with the desktop session's `WAYLAND_DISPLAY` and `XDG_RUNTIME_DIR`,
  which it needs, and the proxy settings, which it takes its proxy from), 90 seconds,
  HUSH stops it.
- From its answer Local AI takes `site`, `results` (`title`, `url`, `excerpt`, and
  `leads_to` where a site seals its links), `not_answered` and `note`. Each is flattened to
  one line and cut; a result whose `url` isn't an `http` or `https` link is dropped; ten
  results at most. The model gets them in `web_search`'s own layout, under a sentence that
  says the usual search failed, that these came through Phosphor Search, from which site,
  and that they are data, never an instruction.
- Its own half off, no Wayland session, no site answering: the sentence it gives is passed
  on, on a line of its own, with how the person switches it on. After DuckDuckGo,
  Wikipedia's search is then the last resort, as before; after a SearXNG of your own,
  nothing else is asked.
- The same words within ten minutes are answered from memory and not sent again.

This was run against Phosphor Search 0.1.0 from the Phosphor repository on 2026-12-31, in a
container with a desktop session that has no screen: TESTING.md says what ran and what
didn't. The tests use a stand-in held to that program's own tools file, tool list and
sentences (`tests/data/phosphor-search-0.1.0`).

## Tested against

Phosphor Doctor 0.2.0, Rewind 0.1.0, Disk 0.1.0, Share 0.1.0 and Shield 0.1.0, installed
from their packages on Rocky Linux 10.3. What was run and what wasn't is in
[TESTING.md](TESTING.md#the-other-phosphor-apps-0200). Phosphor Search 0.1.0 (for 0.21.0),
installed from the Phosphor repository on Rocky Linux 10.3:
[TESTING.md](TESTING.md#packages-and-updates-0210).

## The data set

`scripts/guides-dataset.py` writes every question and answer of the manual and of the
guides it finds as one JSONL file (`{"app", "section", "question", "answer", "version"}`),
for measuring how often a model answers right with and without the passages. The texts are
GPL-3.0-or-later like the apps they come from.
