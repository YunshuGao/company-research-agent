"""Checks that run without an API key and without the internet."""

from types import SimpleNamespace as NS

from invagent import notify, research
from invagent.data import fetch
from invagent.notify import split_message
from invagent.tools import ALL_TOOLS


def _usage():
    return NS(input_tokens=1000, output_tokens=100, cache_creation_input_tokens=0, cache_read_input_tokens=0)


def _message(stop_reason, *blocks):
    return NS(stop_reason=stop_reason, content=list(blocks), usage=_usage())


class FakeMessages:
    """Stands in for the Claude client: `turns` is what the tool loop yields, `final` is the forced answer."""

    def __init__(self, turns, final=None):
        self.turns, self.final, self.create_calls = turns, final, []

    def tool_runner(self, **kwargs):
        self.kwargs = kwargs
        return iter(self.turns)

    def create(self, **kwargs):
        self.create_calls.append(kwargs)
        return self.final


def _agent(messages):
    agent = research.Agent.__new__(research.Agent)
    agent.client = NS(beta=NS(messages=messages))
    agent.model = "claude-opus-5-5"
    agent.history = []
    agent.usage = {"input": 0, "cache_write": 0, "cache_read": 0, "output": 0}
    return agent


def test_there_are_13_tools_with_descriptions():
    names = [t.name for t in ALL_TOOLS]
    assert len(names) == len(set(names)) == 13
    assert all(t.description for t in ALL_TOOLS)


def test_a_finished_answer_is_returned_as_it_is():
    messages = FakeMessages([_message("end_turn", NS(type="text", text="Done."))])
    assert _agent(messages).run("question") == "Done."
    assert messages.kwargs["max_iterations"] == research.MAX_ITERATIONS
    assert messages.create_calls == []


def test_when_the_steps_run_out_the_tools_are_switched_off_and_it_still_writes():
    tool_call = NS(type="tool_use", id="t1", name="get_quote", input={"symbol": "MSFT"})
    final = _message("end_turn", NS(type="text", text="Report. Not verified: margin."))
    messages = FakeMessages([_message("tool_use", tool_call)], final)

    assert _agent(messages).run("question") == "Report. Not verified: margin."

    call = messages.create_calls[0]
    assert call["tool_choice"] == {"type": "none"}
    last_turn = call["messages"][-1]["content"]
    assert last_turn[0]["tool_use_id"] == "t1" and last_turn[0]["is_error"]
    assert "could not be verified" in last_turn[1]["text"]


def test_cost_estimate():
    agent = _agent(FakeMessages([]))
    agent.usage = {"input": 1_000_000, "cache_write": 0, "cache_read": 0, "output": 100_000}
    assert agent.cost() == 4.00 + 2.00


def test_a_long_filing_can_be_searched(monkeypatch):
    page = "<html><body><p>" + "x " * 5000 + "Customer A was 16% of revenue. " + "y " * 5000 + "</p></body></html>"
    reply = NS(headers={"content-type": "text/html"}, content=page.encode(), text=page, raise_for_status=lambda: None)
    monkeypatch.setattr(fetch.httpx, "get", lambda *a, **k: reply)
    found = fetch.read_document("https://example.com/10q", find="customer a")
    assert "16% of revenue" in found["text"] and len(found["text"]) < 3000
    assert "not found" in fetch.read_document("https://example.com/10q", find="dividend")["text"]


def test_long_messages_are_split_without_losing_a_line():
    text = "\n".join(["Header", "```", *[f"row {i}" for i in range(200)], "```"])
    parts = split_message(text, limit=300)
    assert all(len(p) <= 310 and p.count("```") % 2 == 0 for p in parts)
    assert [l for p in parts for l in p.split("\n") if l.startswith("row")] == [f"row {i}" for i in range(200)]


def test_whatsapp_checks_the_reply_and_never_shows_the_key(monkeypatch, capsys):
    from types import SimpleNamespace

    monkeypatch.setattr(notify, "WHATSAPP_PHONE", "000")
    monkeypatch.setattr(notify, "WHATSAPP_APIKEY", "test-key")
    monkeypatch.setattr(notify, "TELEGRAM_BOT_TOKEN", "")
    reply = SimpleNamespace(text="APIKey is invalid", raise_for_status=lambda: None)
    monkeypatch.setattr(notify.httpx, "get", lambda *a, **k: reply)
    notify.send("hello")
    out = capsys.readouterr().out
    assert "WhatsApp send failed" in out and "test-key" not in out


def test_whatsapp_sends_every_part(monkeypatch):
    from types import SimpleNamespace

    got = []
    monkeypatch.setattr(notify, "WHATSAPP_PHONE", "000")
    monkeypatch.setattr(notify, "WHATSAPP_APIKEY", "test-key")
    monkeypatch.setattr(notify, "TELEGRAM_BOT_TOKEN", "")
    monkeypatch.setattr(notify.time, "sleep", lambda s: None)
    reply = SimpleNamespace(text="Message queued", raise_for_status=lambda: None)
    monkeypatch.setattr(notify.httpx, "get", lambda url, params, timeout: got.append(params["text"]) or reply)
    text = "\n".join(f"line {i}" for i in range(400))
    notify.send(text)
    assert len(got) > 1 and "\n".join(got) == text
