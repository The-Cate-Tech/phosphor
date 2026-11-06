"""Read-only web tools the model can call: DuckDuckGo, Wikipedia, Vatican documents
and "read this page".

Safety rules for anything fetched:
  * http/https only, GET only, size and time limits
  * never your own machine or home network (loopback, private, link-local
    addresses are refused, including after redirects)
  * results are trimmed hard: Strata reprocesses the whole prompt every turn
Web text can contain instructions aimed at the model. These tools only read, so
the worst a hostile page can do is mislead an answer. Treat answers from the web
like any web source.
"""

from __future__ import annotations

import ipaddress
import json
import re
import socket
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from html.parser import HTMLParser
from typing import Callable

from . import __version__

# Plain on purpose: no links and no names, so a search doesn't say who is asking.
USER_AGENT = f"Phosphor/{__version__} (local voice assistant)"
BROWSER_UA = ("Mozilla/5.0 (X11; Linux x86_64; rv:128.0) Gecko/20100101 Firefox/128.0")
MAX_BYTES = 1_500_000

DDG_HTML = "https://html.duckduckgo.com/html/"
DDG_LITE = "https://lite.duckduckgo.com/lite/"
WIKI_API = "https://en.wikipedia.org/w/api.php"
VATICAN_HOSTS = ("vatican.va",)
ALLOW_PRIVATE = False  # tests flip this to reach a local mock server


class ToolError(Exception):
    pass


# ------------------------------------------------------------------ fetching

def _check_host(url: str) -> None:
    parts = urllib.parse.urlsplit(url)
    if parts.scheme not in ("http", "https") or not parts.hostname:
        raise ToolError(f"only http(s) links can be read, not {url!r}")
    if ALLOW_PRIVATE:
        return
    try:
        infos = socket.getaddrinfo(parts.hostname, parts.port or 443)
    except socket.gaierror as exc:
        raise ToolError(f"cannot resolve {parts.hostname}") from exc
    for info in infos:
        ip = ipaddress.ip_address(info[4][0])
        if (ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved
                or ip.is_multicast or ip.is_unspecified):
            raise ToolError(f"refusing to fetch {parts.hostname}: it points at a "
                            "local or private address")


class _SafeRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        _check_host(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


_opener = urllib.request.build_opener(_SafeRedirect)


def fetch(url: str, data: dict | None = None, timeout: float = 12.0,
          browser: bool = False) -> tuple[str, str]:
    """GET (or form POST) a URL. Returns (final_url, decoded_text)."""
    _check_host(url)
    body = urllib.parse.urlencode(data).encode() if data else None
    req = urllib.request.Request(url, data=body, headers={
        "User-Agent": BROWSER_UA if browser else USER_AGENT,
        "Accept-Language": "en-US,en;q=0.8",
    })
    try:
        with _opener.open(req, timeout=timeout) as resp:
            raw = resp.read(MAX_BYTES + 1)[:MAX_BYTES]
            charset = resp.headers.get_content_charset()
            final = resp.geturl()
            status = resp.status
    except urllib.error.HTTPError as exc:
        raise ToolError(f"{urllib.parse.urlsplit(url).hostname} answered HTTP {exc.code}") from exc
    except (urllib.error.URLError, OSError) as exc:
        raise ToolError(f"could not reach {urllib.parse.urlsplit(url).hostname}: {exc}") from exc
    if status == 202:
        raise ToolError("the site refused an automated request (HTTP 202)")
    if not charset:
        m = re.search(rb'charset=["\']?([\w-]+)', raw[:4000], re.I)
        charset = m.group(1).decode("ascii", "ignore") if m else "utf-8"
    try:
        text = raw.decode(charset, "replace")
    except LookupError:
        text = raw.decode("utf-8", "replace")
    return final, text


# ------------------------------------------------------------------ HTML -> text

class _TextExtractor(HTMLParser):
    SKIP = {"script", "style", "noscript", "nav", "header", "footer", "form", "svg",
            "button", "select", "iframe", "aside"}
    BLOCK = {"p", "div", "br", "li", "h1", "h2", "h3", "h4", "h5", "h6", "tr",
             "section", "article", "blockquote", "td", "dd", "dt", "table", "center"}

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self.skip = 0
        self.title = ""
        self._in_title = False

    def handle_starttag(self, tag, attrs):
        if tag in self.SKIP:
            self.skip += 1
        elif tag in self.BLOCK:
            self.parts.append("\n")
        if tag == "title":
            self._in_title = True

    def handle_endtag(self, tag):
        if tag in self.SKIP and self.skip:
            self.skip -= 1
        elif tag in self.BLOCK:
            self.parts.append("\n")
        if tag == "title":
            self._in_title = False

    def handle_data(self, data):
        if self._in_title:
            self.title += data
        elif not self.skip:
            self.parts.append(data)


def html_to_text(html: str) -> tuple[str, str]:
    """Returns (title, readable text with one paragraph per line)."""
    p = _TextExtractor()
    try:
        p.feed(html)
        p.close()
    except Exception:  # malformed HTML: keep what was parsed
        pass
    text = "".join(p.parts)
    lines = [re.sub(r"\s+", " ", ln).strip() for ln in text.split("\n")]
    paras = [ln for ln in lines if len(ln) > 1]
    return re.sub(r"\s+", " ", p.title).strip(), "\n".join(paras)


_WORD = re.compile(r"[a-z0-9]{3,}")
_STOP = {"the", "and", "for", "what", "does", "about", "with", "this", "that", "from",
         "are", "was", "how", "why", "who", "when", "which", "church", "say", "says"}


def best_passages(text: str, query: str, limit: int = 2400, n: int = 4) -> str:
    """Pick the paragraphs that best match the query, kept in document order."""
    terms = {w for w in _WORD.findall(query.lower()) if w not in _STOP}
    paras = [p for p in text.split("\n") if len(p) > 60]
    if not paras:
        return text[:limit]
    if not terms:
        return _clip("\n".join(paras), limit)
    scored = []
    for i, para in enumerate(paras):
        low = para.lower()
        score = sum(low.count(t) for t in terms) + 2 * sum(1 for t in terms if t in low)
        if score:
            scored.append((score, i))
    if not scored:
        return _clip("\n".join(paras), limit)
    keep = sorted(i for _, i in sorted(scored, reverse=True)[:n])
    return _clip("\n…\n".join(paras[i] for i in keep), limit)


def _clip(text: str, limit: int) -> str:
    return text if len(text) <= limit else text[:limit].rsplit(" ", 1)[0] + " …"


# ------------------------------------------------------------------ DuckDuckGo

@dataclass
class Result:
    title: str
    url: str
    snippet: str = ""


class _DDGParser(HTMLParser):
    """Understands both html.duckduckgo.com and lite.duckduckgo.com result markup."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.results: list[Result] = []
        self._mode = None  # "title" | "snippet"
        self._buf = ""
        self._href = ""
        self._depth = 0

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        cls = a.get("class") or ""
        if self._mode:
            self._depth += 1
            return
        if tag == "a" and ("result__a" in cls or "result-link" in cls):
            self._mode, self._buf, self._href, self._depth = "title", "", a.get("href", ""), 0
        elif "result__snippet" in cls or "result-snippet" in cls:
            self._mode, self._buf, self._depth = "snippet", "", 0

    def handle_endtag(self, tag):
        if not self._mode:
            return
        if self._depth:
            self._depth -= 1
            return
        text = re.sub(r"\s+", " ", self._buf).strip()
        if self._mode == "title":
            url = _ddg_target(self._href)
            if url and "duckduckgo.com/y.js" not in url:
                self.results.append(Result(text, url))
        elif self.results and not self.results[-1].snippet:
            self.results[-1].snippet = text
        self._mode = None

    def handle_data(self, data):
        if self._mode:
            self._buf += data


def _ddg_target(href: str) -> str:
    if href.startswith("//"):
        href = "https:" + href
    parts = urllib.parse.urlsplit(href)
    if parts.netloc.endswith("duckduckgo.com") and parts.path.startswith("/l/"):
        target = urllib.parse.parse_qs(parts.query).get("uddg", [""])[0]
        return target
    return href if parts.scheme in ("http", "https") else ""


def parse_ddg(html: str) -> list[Result]:
    p = _DDGParser()
    p.feed(html)
    return p.results


def ddg_search(query: str, n: int = 6, timeout: float = 12.0) -> list[Result]:
    errors = []
    for endpoint in (DDG_HTML, DDG_LITE):
        try:
            _, html = fetch(endpoint, data={"q": query, "kl": "us-en"}, timeout=timeout,
                            browser=True)
        except ToolError as exc:
            errors.append(str(exc))
            continue
        results = parse_ddg(html)
        if results:
            return results[:n]
        if "anomaly" in html.lower() or "captcha" in html.lower():
            errors.append("DuckDuckGo asked for a captcha")
    if errors:
        raise ToolError("web search unavailable right now: " + "; ".join(errors))
    return []


def _format_results(results: list[Result], limit: int) -> str:
    if not results:
        return "No results."
    lines = []
    for i, r in enumerate(results, 1):
        lines.append(f"[{i}] {r.title}\n    {r.url}\n    {r.snippet}")
    return _clip("\n".join(lines), limit)


# ------------------------------------------------------------------ tools

def web_search(query: str, limit: int = 2500, timeout: float = 12.0) -> str:
    return _format_results(ddg_search(query, timeout=timeout), limit)


def wikipedia(topic: str, limit: int = 2500, timeout: float = 12.0) -> str:
    q = urllib.parse.urlencode({"action": "query", "list": "search", "srsearch": topic,
                                "srlimit": 3, "format": "json", "utf8": 1})
    _, raw = fetch(f"{WIKI_API}?{q}", timeout=timeout)
    hits = json.loads(raw).get("query", {}).get("search", [])
    if not hits:
        return f"Wikipedia has no article matching {topic!r}."
    title = hits[0]["title"]
    q = urllib.parse.urlencode({"action": "query", "prop": "extracts", "exintro": 1,
                                "explaintext": 1, "redirects": 1, "titles": title,
                                "format": "json", "utf8": 1})
    _, raw = fetch(f"{WIKI_API}?{q}", timeout=timeout)
    pages = json.loads(raw).get("query", {}).get("pages", {})
    extract = next(iter(pages.values()), {}).get("extract", "").strip()
    url = "https://en.wikipedia.org/wiki/" + urllib.parse.quote(title.replace(" ", "_"))
    others = ", ".join(h["title"] for h in hits[1:])
    out = f"Wikipedia: {title}\n{url}\n\n{extract}"
    if others:
        out += f"\n\n(Other matching articles: {others})"
    return _clip(out, limit)


_EN_URL = re.compile(r"/en/|_en\.htm|/ENG\d|/eng/|_ENG|lang=en", re.I)


def vatican_documents(query: str, limit: int = 2500, timeout: float = 12.0) -> str:
    def official(url: str) -> bool:
        host = urllib.parse.urlsplit(url).hostname or ""
        return any(host == h or host.endswith("." + h) for h in VATICAN_HOSTS)

    results = [r for r in ddg_search(f"site:vatican.va {query}", n=10, timeout=timeout)
               if official(r.url)]
    english = [r for r in results if _EN_URL.search(r.url)]
    picked = (english or results)[:5]
    if not picked:
        return f"No documents found on vatican.va for {query!r}."
    out = "Vatican documents (vatican.va):\n" + _format_results(picked, 1200)
    try:
        final, html = fetch(picked[0].url, timeout=timeout)
        title, text = html_to_text(html)
        out += (f"\n\nFrom [1] {title or picked[0].title}:\n"
                + best_passages(text, query, limit=max(600, limit - len(out) - 100)))
    except ToolError as exc:
        out += f"\n\n(Could not open [1]: {exc})"
    return _clip(out, limit)


def read_page(url: str, focus: str = "", limit: int = 2500, timeout: float = 12.0) -> str:
    final, html = fetch(url, timeout=timeout)
    title, text = html_to_text(html)
    body = best_passages(text, focus, limit=limit - 200) if focus else _clip(text, limit - 200)
    return f"{title or final}\n{final}\n\n{body}"


# ------------------------------------------------------------------ registry

@dataclass
class Tool:
    name: str
    description: str
    parameters: dict
    run: Callable[..., str]
    cue: str  # spoken while it runs

    def spec(self) -> dict:
        return {"type": "function", "function": {
            "name": self.name, "description": self.description,
            "parameters": self.parameters}}


def _params(**props: str) -> dict:
    required = [k for k in props if not k.endswith("_opt")]
    return {"type": "object",
            "properties": {k.removesuffix("_opt"): {"type": "string", "description": v}
                           for k, v in props.items()},
            "required": required}


BUILTIN = [
    Tool("web_search",
         "Search the web with DuckDuckGo. Use for current events, prices, recent "
         "releases, or anything that may have changed. Returns titles, links and snippets.",
         _params(query="what to search for"), web_search, "Searching the web."),
    Tool("wikipedia",
         "Look up a topic on English Wikipedia and return the article's introduction. "
         "Use for background facts about people, places, history, science.",
         _params(topic="article topic"), wikipedia, "Checking Wikipedia."),
    Tool("vatican_documents",
         "Search official Catholic Church documents in English on vatican.va: "
         "encyclicals, apostolic letters, the Catechism, council and dicastery documents. "
         "Returns matching documents and the most relevant passages from the best one.",
         _params(query="topic or document name, e.g. 'Laudato Si care for creation'"),
         vatican_documents, "Searching the Vatican archives."),
    Tool("read_page",
         "Read the text of a web page, usually a link from earlier search results.",
         _params(url="the full http(s) link", focus_opt="optional: what to look for on "
                 "the page, so only the relevant passages come back"),
         read_page, "Reading the page."),
]


class Toolbox:
    def __init__(self, cfg: dict, extra: list[Tool] | None = None) -> None:
        t = cfg.get("tools", {})
        self.limit = int(t.get("max_result_chars", 2500))
        self.timeout = float(t.get("timeout_s", 12))
        enabled = {"web_search": t.get("web_search", True),
                   "wikipedia": t.get("wikipedia", True),
                   "vatican_documents": t.get("vatican", True),
                   "read_page": t.get("read_page", True)}
        self.tools = {tool.name: tool for tool in BUILTIN if enabled.get(tool.name, True)}
        for tool in extra or []:
            self.tools[tool.name] = tool

    def specs(self) -> list[dict]:
        return [t.spec() for t in self.tools.values()]

    def cue(self, name: str) -> str:
        tool = self.tools.get(name)
        return tool.cue if tool else ""

    def call(self, name: str, arguments) -> str:
        tool = self.tools.get(name)
        if tool is None:
            return f"Error: there is no tool named {name!r}."
        if isinstance(arguments, str):
            try:
                arguments = json.loads(arguments) if arguments.strip() else {}
            except ValueError:
                return f"Error: the arguments for {name} were not valid JSON."
        if not isinstance(arguments, dict):
            return f"Error: the arguments for {name} must be an object."
        args = {k: str(v) for k, v in arguments.items()
                if k in tool.parameters.get("properties", {})}
        missing = [k for k in tool.parameters.get("required", []) if not args.get(k)]
        if missing:
            return f"Error: {name} needs {', '.join(missing)}."
        try:
            return tool.run(**args, limit=self.limit, timeout=self.timeout)
        except ToolError as exc:
            return f"Error: {exc}"
        except Exception as exc:  # a tool bug must not end the conversation
            return f"Error: {name} failed ({type(exc).__name__}: {exc})"
