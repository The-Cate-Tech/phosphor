# Web lookups and other tools

What a model may look up, what is sent where, and the other Phosphor apps. Back to the [README](../README.md).

## Tools: web lookups and pictures

The **⚒ TOOLS** button (beside SPEAK) sets what the model may use. Each tool is **AUTO**, **ON** or **OFF**, and every one starts on AUTO:

| Tool | Source | AUTO offers it when | Used for |
|---|---|---|---|
| `web_search` | DuckDuckGo, or your own SearXNG (`/search`) | this computer is online | current events, anything that may have changed |
| `wikipedia` | English Wikipedia | online | background facts |
| `vatican_documents` | vatican.va, English pages only | online | encyclicals, exhortations and constitutions (John XXIII to Leo XIV), the Catechism, Vatican II, Canon Law: found from vatican.va's own lists, the search engine only for anything else |
| `read_page` | any public link | online | opening a result |
| `generate_image` | your own image server | an image server answers | drawing a picture when you ask for one |

"Online" is read from the kernel's routing table, so nothing is sent to find out. The top of the menu, **Use tools with this model**, switches them all off for the model in use (some small models get confused by tools): then nothing leaves the machine. `/tools` lists them with what each is doing right now; `/tools image on`, `/tools web off`, `/tools off` and `/tools auto` change them. Your choices are remembered.

**What they send, said before they're used.** The web tools are the one part of Phosphor that sends anything off your computer, so the first time they could be used, Phosphor shows what each one sends and to whom, and asks: **Keep them on** or **Turn them off**. The same notice comes up when you switch on a web tool you haven't been told about. In short: the search words the model writes go to DuckDuckGo (or your own SearXNG), a topic to Wikipedia, the document it opens to vatican.va (vatican.va never sees your question: its lists are matched on this computer), and a page the model picks sees your internet address. Every lookup is shown in the conversation as it happens.

### The other Phosphor apps (0.20.0)

**⚒ TOOLS → Phosphor apps on this PC** (or `/apps`) lists the installed Phosphor apps a model can use: today [Doctor](https://github.com/The-Cate-Tech/phosphor-doctor) (what's wrong with the PC), [Rewind](https://github.com/The-Cate-Tech/phosphor-rewind) (what updates changed, how the backup stands), [Disk](https://github.com/The-Cate-Tech/phosphor-disk) (how the drives are doing), [Shield](https://github.com/The-Cate-Tech/phosphor-shield) (how safe the PC is) and [Share](https://github.com/The-Cate-Tech/phosphor-share) (send files to your own devices).

An app is off until you do two things: link it here, after a warning that says what the model can read and what it can ask for, and allow it in the app itself (`phosphor-doctor link on`, or its settings). Then:

- **A model makes mistakes, so an app never acts on a model's word.** It shows you what it's about to do in its own window and does it only after your yes there. Read that window every time.
- **After a no, the model can't ask through that app again** in the same answer.
- **What an app answers is data**, cut to size and handed to the model marked as such. If the model runs on another computer, it's sent there with the conversation; Phosphor names that computer in the warning and won't offer an app linked for local models to a remote one.
- **Phone chats never get these tools.**

`/send` (and **SEND TO A DEVICE…** on CH6) opens Phosphor Share with a picture or file ready; you send it there. How it all works, and what is checked before a file is trusted: [docs/APPS.md](APPS.md).

### What is Phosphor connected to? `/net`

`/net` lists what Phosphor, every program it started (llama-server, the picture engine, Strata, the audio tools) and the engine it talks to (LM Studio's process) are connected to right now, and whether each connection stays on this computer, goes to your home network or Tailscale, or leaves for the internet. It reads this computer's own tables (`/proc`): nothing is sent, and no address is looked up.

`/net watch` samples every second and notes each new connection on CH2 and in `~/.local/share/phosphor/network-watch.csv`; `/net stop` sums it up. Load a model, start the watch, ask it things: a model file is weights, not a program, so the only ways it can reach the internet are its engine and Phosphor's tools, and both are watched. [docs/PRIVACY.md](PRIVACY.md) lists everything that can reach the network and how to check it down to the packet.

### Search on your own computer: SearXNG

`web_search` asks DuckDuckGo, which needs no account but limits how often one computer may search: a model that searches a lot gets refused for a while (Phosphor then pauses searching for two minutes rather than making it worse). The way around it that keeps everything private is a search engine of your own: [SearXNG](https://docs.searxng.org/) (AGPL-3.0) runs on your computer, asks Brave, Mojeek, Bing, Wikipedia and others, and merges what they find, so no single engine sees all your searches. It needs no account and no key. Phosphor only ever talks to it on `127.0.0.1`, and never starts, stops or installs it.

Set it up once: `scripts/setup-searxng.sh` does it (install.sh offers to run it), or by hand in a terminal (Podman is in Rocky, Fedora and RHEL, and `docker` works the same way):

```bash
mkdir -p ~/.config/searxng ~/.cache/searxng && printf 'use_default_settings: true\nserver:\n  secret_key: "%s"\n  limiter: false\nsearch:\n  formats: [html, json]\n' "$(openssl rand -hex 32)" > ~/.config/searxng/settings.yml && podman run -d --name searxng -p 127.0.0.1:8888:8080 -v ~/.config/searxng:/etc/searxng:Z -v ~/.cache/searxng:/var/cache/searxng:Z docker.io/searxng/searxng:latest
```

`formats: [html, json]` lets programs like Phosphor read its answers; `127.0.0.1:8888` keeps it reachable from this computer only. The next time Phosphor starts it notices SearXNG and says so once; `/search searxng` switches to it (or **⚒ TOOLS → Web search goes to**), `/search duckduckgo` goes back, and `/search` alone says which is in use. While SearXNG is chosen and not running, a search fails with "SearXNG isn't answering" instead of quietly going to DuckDuckGo: you chose to keep your searches here. After a reboot, `podman start searxng` starts it again.

**When a search fails: Phosphor Search (0.21.0).** `/search fallback on`, or **⚒ TOOLS → If a web search fails, ask Phosphor Search**, hands a search that failed to [Phosphor Search](https://github.com/The-Cate-Tech/phosphor-search), the suite's browser that keeps nothing: it asks Startpage, Brave Search, DuckDuckGo or Google, and the answer says that the usual search failed and which site answered. It is off until you switch it on, needs Phosphor Search installed and linked (**⚒ TOOLS**, then `phosphor-search link on` in a terminal), and is the one case where a search goes to a site you didn't pick, your own SearXNG included: with it off, a SearXNG that fails is replaced by nothing. After DuckDuckGo and Phosphor Search, Wikipedia's search is still the last resort. Chats from a phone never use it.

While a lookup runs, the WEB lamp lights and it says "Searching the web.", "Checking Wikipedia." and so on. **What leaves your machine:** only those queries, to DuckDuckGo (or, through your SearXNG, the engines it asks), Wikipedia and vatican.va, and every one is printed in the transcript (`WEB › …`). With the fallback switched on, the words of a search that failed also go to Phosphor Search on this PC, and through it to one of its four search sites.

Safety limits for the web tools:

- read-only GET requests
- 12-second timeouts and a size cap
- they refuse your own machine and home network, including through redirects (127.x, 192.168.x, 10.x and so on)
- results are trimmed hard, because the model re-reads the whole prompt every turn

Web pages can contain text aimed at manipulating AI. Since these tools can only read, the worst case is a misleading answer, so treat web answers like any web source. DuckDuckGo has no official API: Phosphor reads its plain HTML page, so DuckDuckGo may sometimes refuse automated requests. When it does, Phosphor answers from Wikipedia's search instead and tells the model so (since 0.17.0). Other engines (Mojeek, Brave, Qwant) forbid programs from searching them, so Phosphor doesn't. For searches that don't get refused, run SearXNG on your computer: `/search` explains. The Vatican tool doesn't need it: since 0.17.0 it finds documents in vatican.va's own lists (read once a week and kept on your computer), so a question about the faith usually never reaches a search engine; only what isn't on those lists is searched for, with `site:vatican.va`.

### Pictures

Phosphor doesn't draw pictures itself: it uses an image generator already running on your computer. It looks for **ComfyUI** (port 8188) and **Automatic1111 / Forge / SD.Next** started with `--api` (port 7860), and for any server with the OpenAI images API you list yourself (stable-diffusion.cpp's `sd-server`, LocalAI):

```toml
[images]
servers = ["comfyui http://127.0.0.1:8188", "a1111 http://127.0.0.1:7860",
           "openai http://127.0.0.1:7861"]
```

When one answers, the model can draw ("draw me a lighthouse at dusk"). `/image a lighthouse at dusk, oil painting` draws one directly: with a picture model in your own folder it uses CH6's engine (below) and shows the picture right in the chat, in both views (the Simple view's 🖼 button does the same); with none, it asks your image server. The picture appears on CH2 in half-block characters, is saved to `~/Pictures/Phosphor` with the prompt inside the PNG, and `/image` alone opens the last one. The prompt goes only to the server you listed, never through a proxy. HUSH stops a picture and tells the server to stop too.

ComfyUI needs a workflow. Without one of yours, Phosphor builds the standard text-to-image graph around the first checkpoint in ComfyUI's `models/checkpoints` (SD 1.5, SDXL, Pony, Illustrious...), sizing it for the model (1024 for SDXL-class, 512 for SD 1.5, fewer steps for turbo and lightning models). Flux, Qwen-Image and other GGUF image models need loaders that graph doesn't have: build the workflow in ComfyUI, save it with **Workflow > Export (API)**, and set `comfy_workflow` under `[images]`. Phosphor puts the prompt into the text node wired to the sampler (or wherever you typed `{{prompt}}`) and a fresh seed into every sampler.

On a laptop with one 8 GB card, a chat model and an image model compete for the same memory: ComfyUI may run slowly or fail with "out of memory" while a big chat model is loaded. A small chat model (or a bigger computer's, through `/remote`) leaves room.
