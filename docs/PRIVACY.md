# Privacy: what Phosphor sends, and how to check

Phosphor runs your models on your computer. This page lists everything in it that can
reach the network, when, and how to check that nothing else does.

## The model

A model file (`.gguf`) is weights: numbers, not a program. It can't open a connection.
A model reaches the network in exactly two ways, and Phosphor shows both:

1. **Its engine.** llama-server, Strata, LM Studio. llama-server as Phosphor runs it
   listens on this computer only (`127.0.0.1`) and fetches nothing. `/net` shows what
   the engine is connected to; `/net watch` notes it if that ever changes.
2. **The tools Phosphor offers it.** Listed below. Each lookup is shown in the
   conversation as it happens. TOOLS OFF (or `/web off`) means it has none.

## Everything that can reach the network

| What | Where to | When |
|---|---|---|
| Web search | DuckDuckGo (`html.duckduckgo.com`), or your own SearXNG; Wikipedia's search if DuckDuckGo refuses | the model searches (TOOLS on) |
| A web search that failed, with `/search fallback on` (off unless you switch it on) | nowhere from Phosphor Local AI itself: the search words are handed to Phosphor Search on this PC, which asks Startpage, Brave Search, DuckDuckGo or Google from your internet address and keeps nothing | the search engine you chose failed, Phosphor Search is linked, and the model runs where the link allows |
| Wikipedia | `en.wikipedia.org` | the model looks up a topic (TOOLS on) |
| Vatican documents | `www.vatican.va`: its document lists (kept a week on this computer) and the document opened; the search engine when nothing on the lists matches | the model asks for a Church document (TOOLS on) |
| Read web pages | the site of the link the model picks; never this computer, your home network or your tailnet (below) | the model opens a page (TOOLS on) |
| Model downloads | `huggingface.co` | `/get`, PICK FOR ME, picture models you choose |
| Voices and Whisper | `huggingface.co` | `/setup`, `/voice` downloads, the installer; Whisper (faster-whisper or whisper.cpp, whichever this copy has) fetches its model the first time you talk if Phosphor doesn't keep a copy (`/whisper` says which) |
| llama.cpp updates | `github.com`; `api.github.com` for the checksum of the release you asked for | `/llama update`, or the daily check if you switched it on (off by default) |
| The picture engine (stable-diffusion.cpp) | `github.com` | the first picture on CH6 asks whether to fetch it; only after your yes |
| Phosphor updates, the AppImage and copies from the repository | `github.com`: where `/releases/latest` points, then the release's AppImage, `SHA256SUMS` and signature | you click the version in the status bar's corner, or type `/update`. Never on its own |
| Phosphor updates, a Phosphor installed as a package (RPM) | nowhere, when this PC's software service (PackageKit) answers: it reads the lists it already has. Where it can't be asked, `dnf` fetches the indexes of the repositories this PC uses from their servers, as `dnf check-update` does. Never GitHub, and nothing is installed | the same click. Never on its own |
| Phosphor Link | listens on your Tailscale address only | while `/link` is on; it never connects out |
| SearXNG setup | the container registry Podman uses | `scripts/setup-searxng.sh`, when you run it |

Nothing else. No telemetry, no crash reports, no update checks you didn't ask for, no
account.

**In a distribution's own package** (Fedora's way, 0.21.0) the llama.cpp and picture
engine rows don't exist: programs come from the distribution, and Phosphor downloads none.

**The search fallback (0.21.0).** It is the one way a search reaches a site you didn't
choose under "Web search goes to", a SearXNG of your own included, so it is off until you
switch it on, and a notice says what is sent before it goes on. Each answer that came
that way says so and names the site. Chats from a phone never use it. What Phosphor Search
does with a search, and what it keeps (nothing), is in its own PRIVACY.md.

**Proxies (0.21.0).** What you type goes to the model's engine. When that engine is on this
computer, your home network or your tailnet, Phosphor connects to it directly, whatever
`http_proxy` says: a prompt is never handed to a proxy to deliver to your own machine.
Downloads and the web tools use the system's proxy when one is set, and a model at a
provider on the internet does too. A linked Phosphor app is started with the same proxy
settings (`https_proxy`, `all_proxy`, `no_proxy`), so a search handed to Phosphor Search
goes the way your other web traffic does. Before 0.21.0 an app started by Phosphor wasn't
told about the proxy, and Phosphor Search then connected directly.

**The web tools and your own machines (0.21.0).** A page the model reads can tell it to
open another address. Phosphor refuses addresses on this computer, your home network, and
tailnet or VPN ranges, and connects only to the address it checked, so a name that answers
"public" once and "127.0.0.1" the next time gets nowhere. Through a proxy, the proxy looks
names up itself; the check is then made on the name's address as this computer sees it.

## The other Phosphor apps (0.20.0)

Linking an app under ⚒ TOOLS adds no connection of its own: Phosphor Local AI starts the
app's program on this computer and reads its answer. Three things to know:

- **What an app answers becomes part of the conversation.** Doctor, Shield and Disk take
  names, addresses and serial numbers out of their answers first; Rewind lists packages and
  settings files; Share lists the nicknames of devices you trust. If the model runs on this
  computer, none of it leaves. If it runs on another computer, it is sent there with the
  conversation: the warning names that computer, and an app linked for models here isn't
  offered to a model there until you link it again.
- **Phosphor Share is the one app that sends something off the computer**, to a device you
  chose, after your yes in Share's own window. Local AI itself sends nothing; `/send` only
  opens Share with a file ready.
- **Which apps are linked** is kept in `~/.local/share/phosphor/apps.json`. Phone chats
  through Phosphor Link never get these tools.

An app's guide on CH7 is a file its package installed. Reading it sends nothing.

An update is checked before it replaces anything: its signature, made on the maintainer's
own computer with a key that never goes to GitHub, and its checksum. A stolen GitHub
account could upload a bad AppImage and a matching checksum, but not a signature. The old
AppImage is kept beside the new one as `Phosphor-x86_64.AppImage.old`.

## The notice before the web tools

The web tools are the only part that sends something while you talk. The first time
they could be used, Phosphor shows what each one sends and to whom, and asks: keep them
on, or turn them off. The same notice comes up when you switch on a web tool you
haven't been told about. Your answer is kept in `~/.local/share/phosphor/privacy.json`;
delete that file to see the notice again.

What it says, in short:

- **Web search**: the search words the model writes, with your internet address. The
  model writes them from your question, so they can carry parts of what you said.
- **Wikipedia**: the topic looked up, with your address.
- **Vatican documents**: only which document is opened. Your question is matched
  against vatican.va's lists on this computer.
- **Read web pages**: the site sees your address and a request naming Phosphor (or a
  browser, if the site refuses Phosphor). A page can hold text written to steer the
  model, so check an answer that rests on one.

To keep searches away from DuckDuckGo, run your own SearXNG (`/search`). To hide your
address, use a VPN or Tor.

## Checking: `/net`

`/net` lists what Phosphor, every program it started and the engine it talks to are
connected to right now, and where each connection goes: this computer, your home
network, Tailscale, or the internet. It reads this computer's own tables (`/proc/net/*`
and each program's open files): nothing is sent, and no address is turned into a name,
since that would mean asking a DNS server.

`/net watch` samples every second and notes each new connection on CH2 and in
`~/.local/share/phosphor/network-watch.csv`. `/net stop` sums up the session.

To check a model: load it, `/net watch`, ask it a dozen things with TOOLS OFF, `/net
stop`. Nothing should leave the computer. With TOOLS on, the only connections out should
be Phosphor's own (marked "Phosphor (a web tool or a download)"), matching the lookups
shown in the conversation.

**Its limit:** a connection shorter than about a second can fall between two samples.
For proof down to every packet, log new outgoing connections in the firewall. This logs
every program of your user, not only Phosphor's, so close what you don't need first.
Terminal:

```bash
sudo nft add table inet phosphor_watch
sudo nft add chain inet phosphor_watch out '{ type filter hook output priority 0; }'
sudo nft add rule inet phosphor_watch out meta skuid "$(id -u)" ct state new log prefix '"phosphor-watch: "'
```

Watch the log while you use Phosphor (Terminal):

```bash
journalctl -kf | grep phosphor-watch
```

and remove the rule when you're done (Terminal):

```bash
sudo nft delete table inet phosphor_watch
```

## What Phosphor keeps on your computer

Chats you save, benchmarks, settings and the model lists stay under
`~/.local/share/phosphor` and `~/Documents/Phosphor`. Text you copy for a bug report
(`/copy`, `/bug`) has your home folder, user name and computer name taken out first.
