# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Dennis Godowsky
import json
import time

import pytest

from phosphor import config, tools
from phosphor.engine import IDLE, Callbacks, VoiceEngine
from phosphor.llm import StrataClient
from phosphor.textproc import TOOL_SEP, TagSplitter

import mock_strata
import mock_web
from test_core import FakePlayer, FakeRecorder, FakeSTT, FakeTTS, Reg, _wait


@pytest.fixture
def web(monkeypatch):
    srv, base = mock_web.serve()
    monkeypatch.setattr(tools, "ALLOW_PRIVATE", True)
    monkeypatch.setattr(tools, "DDG_HTML", f"{base}/ddg/html/")
    monkeypatch.setattr(tools, "DDG_LITE", f"{base}/ddg/lite/")
    monkeypatch.setattr(tools, "WIKI_API", f"{base}/wiki/api.php")
    monkeypatch.setattr(tools, "VATICAN_HOSTS", ("127.0.0.1",))
    # vatican.va's own lists are a stand-in too (empty: the search finds the documents).
    # Without this the tests that read a document read the real site when it could be
    # reached, and failed when it couldn't.
    monkeypatch.setattr(tools, "vatican_index", lambda timeout=12.0: [])
    yield base
    srv.shutdown()


# ------------------------------------------------------------------ parsing

def test_parse_ddg_html_decodes_redirects_and_skips_ads():
    html = mock_web.DDG_HTML.format(u1="https%3A%2F%2Fwww.vatican.va%2Fx_en.html",
                                    u2="https%3A%2F%2Fa.org", u3="https%3A%2F%2Fb.org")
    res = tools.parse_ddg(html)
    assert [r.url for r in res] == ["https://www.vatican.va/x_en.html", "https://a.org",
                                    "https://b.org"]
    assert res[0].title == "Laudato si' (24 May 2015) | Francis"
    assert res[0].snippet.startswith("Encyclical letter Laudato si'")


def test_parse_ddg_lite():
    res = tools.parse_ddg(mock_web.DDG_LITE)
    assert [(r.title, r.url, r.snippet) for r in res] == [
        ("Example A", "https://example.org/a", "Snippet for A."),
        ("Example B", "https://example.org/b", "Snippet for B.")]


def test_html_to_text_drops_scripts_and_nav():
    title, text = tools.html_to_text(mock_web.VATICAN_DOC)
    assert title.startswith("Laudato si")
    assert "tracking" not in text and "Home | Archive" not in text and "Copyright" not in text
    assert "common home is like a sister" in text


def test_best_passages_finds_relevant_paragraph():
    _, text = tools.html_to_text(mock_web.VATICAN_DOC)
    out = tools.best_passages(text, "care for creation nature", n=1)
    assert out.startswith("139.")


def test_tag_splitter_routes_tool_calls():
    sp = TagSplitter()
    text = 'Let me check.<tool_call>{"name": "x"}</tool_call>Done.'
    out = []
    for i in range(0, len(text), 4):
        out += sp.feed(text[i:i + 4])
    out += sp.flush()
    joined = {}
    for kind, t in out:
        joined[kind] = joined.get(kind, "") + t
    assert joined == {"answer": "Let me check.Done.", "tool": '{"name": "x"}' + TOOL_SEP}


# ------------------------------------------------------------------ safety

@pytest.mark.parametrize("url", ["http://127.0.0.1:8081/v1/models", "http://localhost/",
                                 "http://192.168.1.1/", "http://10.0.0.5/x",
                                 "http://169.254.169.254/latest/meta-data",
                                 "file:///etc/passwd", "ftp://example.com/x"])
def test_fetch_refuses_local_and_non_http(url):
    with pytest.raises(tools.ToolError):
        tools.fetch(url)


def test_redirect_to_home_network_is_refused(web, monkeypatch):
    # the first hop is allowed (test server), the redirect target is checked for real
    real = tools._check_host

    def check(url):
        if "192.168." in url:
            monkeypatch.setattr(tools, "ALLOW_PRIVATE", False)
        return real(url)
    monkeypatch.setattr(tools, "_check_host", check)
    with pytest.raises(tools.ToolError):
        tools.fetch(f"{web}/redirect-home")


# ------------------------------------------------------------------ tools against mocks

def test_web_search(web):
    out = tools.web_search("laudato si")
    assert "[1] Laudato si'" in out and "vatican/content/francesco/en" in out


def test_web_search_reports_block(web, monkeypatch):
    with pytest.raises(tools.ToolError, match="being refused"):
        tools.ddg_search("blocked query")
    # asking again while refused never reaches DuckDuckGo: that only stretches the block
    asked = []
    monkeypatch.setattr(tools, "_ddg_once", lambda *a, **k: asked.append(a) or ([], []))
    with pytest.raises(tools.ToolError, match="paused for"):
        tools.ddg_search("another query")
    assert asked == []


def test_web_search_falls_back_to_lite(web, monkeypatch):
    monkeypatch.setattr(tools, "DDG_HTML", web + "/missing/")
    assert [r.title for r in tools.ddg_search("anything")] == ["Example A", "Example B"]


def test_wikipedia(web):
    out = tools.wikipedia("mixture of experts")
    assert out.startswith("Wikipedia: Mixture of experts")
    assert "en.wikipedia.org/wiki/Mixture_of_experts" in out
    assert "Ensemble learning" in out


def test_vatican_prefers_english_and_reads_windows_1252(web):
    out = tools.vatican_documents("Laudato si care for creation")
    lines = out.splitlines()
    assert "/en/" in lines[2]  # English document listed first
    assert "/es/" not in out  # Spanish one dropped when English exists
    assert "news.example.com" not in out  # off-site results dropped
    assert "’" in out or "Praise be to you" in out or "139." in out
    assert "�" not in out  # smart quotes decoded, no replacement chars


def test_vatican_search_is_site_restricted(web):
    tools.vatican_documents("divine mercy")
    posts = [q for path, q in mock_web.Handler.hits if path.startswith("/ddg/")]
    assert posts and posts[-1].startswith("site:vatican.va ")


def test_toolbox_validates_arguments():
    box = tools.Toolbox(config.load(config.CONFIG_DIR / "nope.toml"))
    assert {t["function"]["name"] for t in box.specs()} == {
        "web_search", "wikipedia", "vatican_documents", "read_page"}
    assert box.call("nope", {}).startswith("Error: there is no tool")
    assert box.call("web_search", "{not json").startswith("Error")
    assert box.call("web_search", {}).startswith("Error: web_search needs query")
    assert "Searching" in box.cue("web_search")


def test_toolbox_respects_config_switches():
    cfg = config.load(config.CONFIG_DIR / "nope.toml")
    cfg["tools"]["vatican"] = False
    cfg["tools"]["read_page"] = False
    box = tools.Toolbox(cfg)
    assert set(box.tools) == {"web_search", "wikipedia"}


# ------------------------------------------------------------------ client + engine

@pytest.mark.parametrize("style", ["tool", "tooltext"])
def test_client_yields_tool_calls(style):
    srv, _, url = mock_strata.serve(style)
    try:
        events = list(StrataClient(url).stream_chat(
            [{"role": "user", "content": "q"}], tools=[{"type": "function"}],
            reasoning_effort="low"))
        calls = [p for k, p in events if k == "tool_call"]
        assert len(calls) == 1 and calls[0]["name"] == "web_search"
        args = calls[0]["arguments"]
        assert (args if isinstance(args, dict) else __import__("json").loads(args)) == {
            "query": "meaning of life"}
        answer = "".join(p for k, p in events if k == "answer")
        assert answer == "Let me check. " and "<tool_call>" not in answer
    finally:
        srv.shutdown()


class FakeToolbox:
    def __init__(self):
        self.tools = {"web_search": object()}
        self.calls = []

    def specs(self):
        return [{"type": "function", "function": {"name": "web_search"}}]

    def cue(self, name):
        return "Searching the web."

    def call(self, name, args, cancel=None):
        self.calls.append((name, args))
        return "[1] The answer is 42\n    https://example.org"


def _engine(url, tts, toolbox):
    cfg = config.load(config.CONFIG_DIR / "nope.toml")
    cfg["strata"]["url"] = url
    log = []
    cb = Callbacks(
        state=lambda s: log.append(("state", s)),
        thought=lambda t: log.append(("thought", t)),
        answer=lambda t: log.append(("answer", t)),
        tool_call=lambda n, a: log.append(("tool_call", n, a)),
        tool_result=lambda n, r: log.append(("tool_result", n)),
        turn_done=lambda s: log.append(("done",)),
        info=lambda m: log.append(("info", m)),
        error=lambda m: log.append(("error", m)),
    )
    eng = VoiceEngine(cfg, Reg(FakeSTT(), tts), cb, recorder_factory=FakeRecorder,
                      player=FakePlayer(), toolbox=toolbox)
    eng.tts = tts
    return eng, log


@pytest.mark.parametrize("style", ["tool", "tooltext"])
def test_engine_runs_tool_and_speaks_only_answers(style):
    srv, handler, url = mock_strata.serve(style)
    tts, box = FakeTTS(), FakeToolbox()
    eng, log = _engine(url, tts, box)
    try:
        eng.send_text("what is the meaning of life?")
        assert _wait(lambda: ("done",) in log)
        assert _wait(lambda: eng.state == IDLE)
        assert box.calls == [("web_search", {"query": "meaning of life"})]
        assert ("state", "searching") in log
        # second request carried the tool result back to the model
        second = handler.requests[-1]["messages"]
        assert second[-1]["role"] == "tool" and "42" in second[-1]["content"]
        assert second[-2]["tool_calls"][0]["function"]["name"] == "web_search"
        assert handler.requests[0]["reasoning_effort"] == "none"
        # thoughts shown but never spoken
        assert any(e[0] == "thought" for e in log)
        assert all(not thought for _, thought in tts.spoken)
        spoken = " ".join(t for t, _ in tts.spoken)
        assert spoken.startswith("Let me check.") and "Searching the web." in spoken
        assert spoken.endswith(mock_strata.TOOL_ANSWER)
        # history keeps the plain exchange, not the tool plumbing
        assert [m["role"] for m in eng.history] == ["user", "assistant"]
        assert eng.history[1]["content"] == "Let me check. " .strip() + " " + mock_strata.TOOL_ANSWER
    finally:
        eng.shutdown()
        srv.shutdown()


def test_engine_falls_back_when_server_rejects_tools():
    srv, handler, url = mock_strata.serve("notools")
    tts = FakeTTS()
    eng, log = _engine(url, tts, FakeToolbox())
    try:
        eng.send_text("hi")
        assert _wait(lambda: ("done",) in log)
        assert any(e[0] == "info" and "refused the web tools" in e[1] for e in log)
        assert "tools" not in handler.requests[-1]
        assert eng.history[-1]["content"] == mock_strata.ANSWER
        # remembered for the rest of the session
        eng.send_text("again")
        assert _wait(lambda: len([e for e in log if e == ("done",)]) == 2)
        assert "tools" not in handler.requests[-1]
    finally:
        eng.shutdown()
        srv.shutdown()


def test_engine_without_tools_sends_none():
    srv, handler, url = mock_strata.serve("field")
    eng, log = _engine(url, FakeTTS(), FakeToolbox())
    eng.tools_enabled = False
    try:
        eng.send_text("hi")
        assert _wait(lambda: ("done",) in log)
        assert "tools" not in handler.requests[-1]
        assert "look things up" not in handler.requests[-1]["messages"][0]["content"]
    finally:
        eng.shutdown()
        srv.shutdown()


def test_player_reports_frames_while_playing(tmp_path):
    import numpy as np
    from phosphor.audio import Player
    frames = []
    player = Player("sleep 0.4", on_frame=frames.append)
    pcm = (np.sin(np.arange(22050) / 10) * 10000).astype(np.int16).tobytes()
    t0 = time.time()
    player.play(pcm, 22050)
    assert time.time() - t0 >= 0.35
    assert len(frames) >= 8
    assert np.abs(frames[2]).max() > 1000  # real audio while playing
    assert np.abs(frames[-1]).max() == 0  # silence at the end so the display settles


# ------------------------------------------------------------------ 0.2.2: missing answers

def test_overthinking_is_retried_without_thinking():
    srv, handler, url = mock_strata.serve("overthink")
    tts = FakeTTS()
    eng, log = _engine(url, tts, FakeToolbox())
    eng.reasoning_effort = "medium"
    try:
        eng.send_text("a hard question")
        assert _wait(lambda: ("done",) in log)
        assert _wait(lambda: eng.state == IDLE)
        first, second = handler.requests[0], handler.requests[1]
        assert first["reasoning_effort"] == "medium"
        assert first["max_tokens"] == 700 + 3000          # answer budget + thinking budget
        assert second["reasoning_effort"] == "none"
        assert second["chat_template_kwargs"] == {"enable_thinking": False}
        assert any(e[0] == "info" and "thinking ran out of room" in e[1] for e in log)
        spoken = " ".join(t for t, _ in tts.spoken)
        assert spoken == mock_strata.OVERTHINK_ANSWER     # the answer, not the thinking
        assert eng.history[-1]["content"] == mock_strata.OVERTHINK_ANSWER
    finally:
        eng.shutdown()
        srv.shutdown()


def test_no_thinking_default_sends_both_switches():
    srv, handler, url = mock_strata.serve("overthink")
    eng, log = _engine(url, FakeTTS(), FakeToolbox())
    try:
        assert eng.reasoning_effort == "none"
        eng.send_text("hi")
        assert _wait(lambda: ("done",) in log)
        assert len(handler.requests) == 1                 # answered first time, no retry
        assert handler.requests[0]["max_tokens"] == 700
    finally:
        eng.shutdown()
        srv.shutdown()


def test_system_prompt_knows_today_and_says_to_search():
    from datetime import date
    from phosphor.engine import date_prompt
    assert "Sunday, 01 November 2026" in date_prompt(date(2026, 11, 1))
    srv, handler, url = mock_strata.serve("field")
    eng, log = _engine(url, FakeTTS(), FakeToolbox())
    try:
        eng.send_text("hi")
        assert _wait(lambda: ("done",) in log)
        system = handler.requests[0]["messages"][0]["content"]
        assert date.today().strftime("%d %B %Y") in system
        assert "search before answering" in system
        assert "did not hear" not in system and "training data" not in system
    finally:
        eng.shutdown()
        srv.shutdown()


def test_follow_up_keeps_last_findings():
    srv, handler, url = mock_strata.serve("tool")
    eng, log = _engine(url, FakeTTS(), FakeToolbox())
    eng.max_tool_rounds = 3
    try:
        eng.send_text("search something")
        assert _wait(lambda: log.count(("done",)) == 1)
        n = len(handler.requests)
        eng.tools_enabled = False   # the follow-up just talks
        eng.send_text("read me what you found")
        assert _wait(lambda: log.count(("done",)) == 2)
        follow = handler.requests[n]["messages"]
        roles = [m["role"] for m in follow]
        assert roles == ["system", "user", "assistant", "tool", "assistant", "user"]
        assert "42" in follow[3]["content"]               # the search result came along
        # one more turn: the old findings are dropped to save context
        eng.send_text("thanks")
        assert _wait(lambda: log.count(("done",)) == 3)
        assert "tool" not in [m["role"] for m in handler.requests[-1]["messages"]]
    finally:
        eng.shutdown()
        srv.shutdown()


def test_failed_turn_leaves_no_made_up_reply():
    class Empty:
        def stream_chat(self, messages, **kw):
            yield ("done", {"finish_reason": "stop", "answer_chars": 0})

        def ping(self):
            return "x"

    cfg = config.load(config.CONFIG_DIR / "nope.toml")
    errors = []
    eng = VoiceEngine(cfg, Reg(FakeSTT(), FakeTTS()), Callbacks(error=errors.append),
                      client=Empty(), recorder_factory=FakeRecorder, player=FakePlayer(),
                      toolbox=FakeToolbox())
    try:
        eng.send_text("hello?")
        assert _wait(lambda: errors)
        # no "(I did not manage...)" line: small models read it as something they said
        assert eng.history == []
    finally:
        eng.shutdown()


def test_a_429_is_tried_again_once_after_the_wait_the_site_asks_for(monkeypatch):
    """0.17.0: Wikipedia answers a busy moment with 429 and a Retry-After."""
    import email.message
    import urllib.error
    from phosphor import tools
    calls, slept = [], []

    class Resp:
        status = 200
        headers = email.message.Message()

        def read(self, n):
            return b'{"ok": 1}'

        def geturl(self):
            return "https://en.wikipedia.org/w/api.php"

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    def fake_open(req, timeout=None):
        calls.append(req.get_header("User-agent"))
        if len(calls) == 1:
            h = email.message.Message()
            h["Retry-After"] = "1"
            raise urllib.error.HTTPError(req.full_url, 429, "Too Many", h, None)
        return Resp()
    monkeypatch.setattr(tools._opener, "open", fake_open)
    # the name stands for a public address here; no name server is asked
    monkeypatch.setattr(tools, "_addresses", lambda host, port: [
        (2, 1, 6, "", ("93.184.215.14", port))])
    monkeypatch.setattr(tools.time, "sleep", lambda s: slept.append(s))
    _, text = tools.fetch("https://en.wikipedia.org/w/api.php?x=1")
    assert text == '{"ok": 1}' and len(calls) == 2 and slept == [1.0]
    assert calls[0].startswith("Phosphor/") and "github.com/The-Cate-Tech" in calls[0]
    # a second 429 is reported, not retried forever
    calls.clear()

    def always_busy(req, timeout=None):
        calls.append(1)
        raise urllib.error.HTTPError(req.full_url, 429, "Too Many", email.message.Message(), None)
    monkeypatch.setattr(tools._opener, "open", always_busy)
    with pytest.raises(tools.ToolError, match="429"):
        tools.fetch("https://en.wikipedia.org/w/api.php?x=1")
    assert len(calls) == 2


# ------------------------------------------------- 0.17.0: vatican.va's own document lists

_POPE_PAGE = """<ul><li><div class="item"><h2><a href="/content/francesco/en/encyclicals/documents/
papa-francesco_20150524_enciclica-laudato-si.html"> Laudato si' (24 May 2015) </a></h2>
<a href="/content/francesco/it/encyclicals/documents/x.html">IT</a></div></li>
<li><h2><a href="/content/francesco/en/encyclicals/documents/20241024-enciclica-dilexit-nos.html">
Dilexit nos (24 October 2024)</a></h2></li></ul><a href="/content/vatican/en.html">English</a>"""
_PAUL_PAGE = """<h2><a href="/content/paul-vi/en/encyclicals/documents/hf_p-vi_enc_25071968_humanae-vitae.html">
Humanae Vitae (July 25, 1968)</a></h2>"""
_CCC_PAGE = """<A HREF=__P2N.HTM>III. The Final Purification, or Purgatory</A>
<a href=_AIUTO.HTM>Help</a><a href=__P8.HTM><b>Article 3 THE SACRAMENT OF THE EUCHARIST</b></a>"""
_V2_PAGE = """<a href="documents/vat-ii_const_19651118_dei-verbum_en.html">Dei Verbum</a>
<a href="documents/vat-ii_const_19651118_dei-verbum_ar.html">Arabic</a>
<a href="documents/vat-ii_const_19641121_lumen-gentium_en.html">Lumen Gentium</a>
<a href="https://evil.example.org/documents/x_en.html">Not the Vatican</a>"""


def _fake_vatican(monkeypatch, tmp_path, calls=None, fail=False):
    from phosphor import config, tools
    monkeypatch.setattr(config, "DATA_DIR", tmp_path)
    monkeypatch.setattr(tools, "_vatican_index", None)
    pages = {"/content/francesco/en/encyclicals.index.html": _POPE_PAGE,
             "/content/paul-vi/en/encyclicals.index.html": _PAUL_PAGE,
             "/archive/ENG0015/_INDEX.HTM": _CCC_PAGE,
             "/archive/hist_councils/ii_vatican_council/index.htm": _V2_PAGE}

    def fetch(url, timeout=12.0, **k):
        if calls is not None:
            calls.append(url)
        path = url.split("vatican.va", 1)[-1]
        if fail:
            raise tools.ToolError("could not reach www.vatican.va: offline")
        if path in pages:
            return url, pages[path]
        if "/documents/" in path or path.endswith(".HTM"):
            return url, ("<html><title>Doc</title><body><p>PREFACE 1. The opening words of "
                         "the document.</p><p>9. Tradition and Scripture flow from the same "
                         "wellspring.</p></body></html>")
        raise tools.ToolError(f"{url} answered HTTP 404")
    monkeypatch.setattr(tools, "fetch", fetch)
    return tools


def test_vatican_lists_are_read_once_and_kept_for_a_week(monkeypatch, tmp_path):
    calls = []
    tools = _fake_vatican(monkeypatch, tmp_path, calls)
    idx = tools.vatican_index()
    titles = {t for t, _, _ in idx}
    assert {"Laudato si' (24 May 2015)", "Humanae Vitae (July 25, 1968)", "Dei Verbum",
            "III. The Final Purification, or Purgatory",
            "Article 3 THE SACRAMENT OF THE EUCHARIST"} <= titles
    # other languages, help pages, other sites and the language menu are left out
    assert not any("/it/" in u or "_ar." in u or "AIUTO" in u or "evil" in u
                   or u.endswith("/en.html") for _, u, _ in idx)
    assert all(u.startswith("https://www.vatican.va/") for _, u, _ in idx)
    assert tools._vatican_index_path().exists()  # 404s (no such list) don't spoil it
    n = len(calls)
    monkeypatch.setattr(tools, "_vatican_index", None)  # a new start of Phosphor
    assert tools.vatican_index() == idx and len(calls) == n  # from the cache


@pytest.mark.parametrize("query,expect", [
    ("Laudato Si care for our common home", "Laudato si'"),
    ("Humanae vitae", "Humanae Vitae"),
    ("catechism purgatory", "Purgatory"),
    ("catechism eucharist", "EUCHARIST"),
    ("Vatican II Dei Verbum", "Dei Verbum"),
])
def test_vatican_questions_find_the_right_document(monkeypatch, tmp_path, query, expect):
    tools = _fake_vatican(monkeypatch, tmp_path)
    best = tools.vatican_match(query, tools.vatican_index())
    assert best and expect in best[0][1] and best[0][0] >= 0.35


def test_one_shared_word_isnt_a_match(monkeypatch, tmp_path):
    tools = _fake_vatican(monkeypatch, tmp_path)
    idx = tools.vatican_index()
    # the 0.17.0 bug: "Humanae vitae" matched Evangelium Vitae, one word each
    others = [("Evangelium Vitae (25 March 1995)", "https://www.vatican.va/a/documents/ev_en.html", "x"),
              ("Dignitatis Humanae", "https://www.vatican.va/b/documents/dh_en.html", "x")]
    assert tools.vatican_match("Humanae vitae", others) == []
    assert tools.vatican_match("Humanae vitae", idx + others)[0][1].startswith("Humanae Vitae")
    assert tools.vatican_match("artificial intelligence", idx) == []


def test_a_named_document_opens_at_its_start_and_a_topic_at_its_passage(monkeypatch, tmp_path):
    tools = _fake_vatican(monkeypatch, tmp_path)
    searched = []
    monkeypatch.setattr(tools, "search", lambda *a, **k: searched.append(a) or [])
    out = tools.vatican_documents("Vatican II Dei Verbum")
    assert "dei-verbum_en.html" in out and "PREFACE 1. The opening" in out
    shown = []
    real = tools.best_passages
    monkeypatch.setattr(tools, "best_passages", lambda text, focus, limit: shown.append(focus) or real(text, focus, limit))
    tools.vatican_documents("Vatican II Dei Verbum")
    assert shown == []  # the name alone: the opening, not a hunt for the name in it
    out = tools.vatican_documents("Dei Verbum tradition scripture")
    assert shown == ["tradition scripture"] and "9. Tradition" in out
    assert searched == []  # no search engine was asked


def test_vatican_falls_back_to_search_and_says_so_when_both_fail(monkeypatch, tmp_path):
    tools = _fake_vatican(monkeypatch, tmp_path)
    asked = []

    def search(q, n=6, timeout=12.0):
        asked.append(q)
        return [tools.Result("Antiqua et nova", "https://www.vatican.va/roman_curia/x_en.html",
                             "On artificial intelligence"),
                tools.Result("Elsewhere", "https://example.org/ai", "not the Vatican")]
    monkeypatch.setattr(tools, "search", search)
    out = tools.vatican_documents("artificial intelligence")
    assert asked == ["site:vatican.va artificial intelligence"]
    assert "Antiqua et nova" in out and "example.org" not in out

    def refused(*a, **k):
        raise tools.ToolError("web search is being refused right now")
    monkeypatch.setattr(tools, "search", refused)
    out = tools.vatican_documents("artificial intelligence")
    assert "No document on vatican.va's lists matches" in out and "refused" in out
    # vatican.va itself unreachable and the search refused: an honest error
    tools = _fake_vatican(monkeypatch, tmp_path / "x", fail=True)
    monkeypatch.setattr(tools, "search", refused)
    with pytest.raises(tools.ToolError):
        tools.vatican_documents("Laudato si")


def test_a_refused_duckduckgo_search_falls_back_to_wikipedia_said_plainly(monkeypatch, tmp_path):
    from phosphor import config, tools
    monkeypatch.setattr(config, "DATA_DIR", tmp_path)

    def refused(*a, **k):
        raise tools.ToolError("web search is being refused right now (HTTP 202)")
    monkeypatch.setattr(tools, "ddg_search", refused)
    asked = []

    def fetch(url, timeout=12.0, **k):
        asked.append(url)
        return url, json.dumps({"query": {"search": [
            {"title": "Rocky Linux", "snippet": 'an <span class="searchmatch">enterprise</span> distribution'}]}})
    monkeypatch.setattr(tools, "fetch", fetch)
    out = tools.web_search("rocky linux release")
    assert out.startswith("DuckDuckGo refused this search, so these are Wikipedia's")
    assert "https://en.wikipedia.org/wiki/Rocky_Linux" in out and "an enterprise distribution" in out
    assert asked and asked[0].startswith(tools.WIKI_API)
    # nothing on Wikipedia either: the original refusal, so the model is told the truth
    monkeypatch.setattr(tools, "fetch", lambda *a, **k: ("u", '{"query": {"search": []}}'))
    with pytest.raises(tools.ToolError, match="refused"):
        tools.web_search("something obscure")
    # SearXNG chosen: never swapped for something else
    tools.set_search_engine("searxng")
    monkeypatch.setattr(tools, "searxng_search", lambda *a, **k: refused())
    monkeypatch.setattr(tools, "fetch", fetch)
    asked.clear()
    with pytest.raises(tools.ToolError):
        tools.web_search("rocky linux release")
    assert asked == []
