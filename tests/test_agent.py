import pytest

from app.agent import MAX_ROUNDS

from .conftest import ask
from .fake_claude import tool


def results(request):
    return [b for b in request["messages"][-1]["content"] if b["type"] == "tool_result"]


def test_claude_looks_things_up_and_the_evidence_is_kept(client, claude, seed):
    seed("nginx", [(10, "ERROR upstream timed out"), (9, "ERROR upstream timed out"), (5, "all good")])
    claude.turns = [
        [tool("overview", since="24h"), tool("find_problems", since="24h")],
        [tool("search_logs", terms=["upstream"], since="1h")],
        "The **upstream** timed out twice.",
    ]
    events = ask(client, "it's broken <b>")
    assert [e["type"] for e in events if e["type"] in ("start", "step", "done")] == ["start", "step", "step", "step", "done"]
    assert "".join(e["text"] for e in events if e["type"] == "text") == "The **upstream** timed out twice."

    overview, problems = results(claude.requests[1])
    assert "nginx: 3 lines, 2 errors, 0 warnings" in overview["content"]
    assert "×2" in problems["content"]
    assert "Showing 2 of 2" in results(claude.requests[2])[0]["content"]

    c = client.get("/api/conversations/1").json()
    assert [m["content"] for m in c["messages"]] == ["it's broken <b>", "The **upstream** timed out twice."]
    assert c["messages"][1]["meta"]["steps"][2]["note"].endswith("2 matches")
    assert "What Loggy looked at" in client.get("/api/conversations/1/export").text


def test_cost_is_counted_once(client, claude):
    claude.turns = ["hi", "hi again"]
    claude.usage = {"input_tokens": 1000, "output_tokens": 100, "cache_creation_input_tokens": 2000, "cache_read_input_tokens": 10_000}
    one = (1000 * 2 + 100 * 10 + 2000 * 2.5 + 10_000 * 0.1) / 1e6
    ask(client, "a")
    ask(client, "b", 1)
    assert client.get("/api/settings").json()["spent_total"] == pytest.approx(2 * one)
    assert client.get("/api/conversations").json()[0]["total_cost"] == pytest.approx(2 * one)
    # The second question carries the first exchange.
    assert [m["role"] for m in claude.requests[1]["messages"]] == ["user", "assistant", "user"]


def test_requests_fit_the_current_api(client, claude, app):
    app.state.db.set_setting("user_context", "Has a cat")
    ask(client, "a")
    r = claude.requests[0]
    assert r["model"] == "claude-sonnet-5-6"
    assert not {"temperature", "top_p", "top_k", "thinking"} & r.keys()
    assert "Has a cat" in str(r["messages"]) and "Has a cat" not in r["system"]
    assert r["cache_control"] == {"type": "ephemeral"}


def test_the_budget_ends_the_search(client, claude, seed):
    seed("a", [(1, "x")])
    client.put("/api/settings", json={"budget_usd": 0.01})
    claude.usage["input_tokens"] = 4000  # $0.009 a round
    claude.turns = [[tool("overview", since="1h")], "Best I can say."]
    ask(client, "q")
    assert claude.requests[1]["tool_choice"] == {"type": "none"}
    assert "limit for this question" in claude.requests[1]["messages"][-1]["content"][-1]["text"]


def test_it_cannot_loop_forever(client, claude, seed):
    seed("a", [(1, "x")])
    claude.turns = lambda body: "Enough." if body["tool_choice"]["type"] == "none" else [tool("overview", since="1h")]
    client.put("/api/settings", json={"budget_usd": 20})
    assert ask(client, "q")[-1]["type"] == "done"
    assert len(claude.requests) == MAX_ROUNDS


def test_bad_tool_calls_go_back_to_claude(client, claude, seed):
    seed("a", [(1, "x")])
    claude.turns = [
        [tool("search_logs", since="1h"), tool("search_logs", terms=["x"], since="soon"), tool("rm_rf"),
         tool("search_logs", terms=["x"], since="1h", sources=["nope"]), tool("search_logs", terms="x", since="1h")],
        "ok",
    ]  # fmt: skip
    assert ask(client, "q")[-1]["type"] == "done"
    got = results(claude.requests[1])
    assert all(r["is_error"] for r in got)
    assert "The sources are: a" in got[3]["content"]


def test_switched_off_sources_stay_private(client, claude, seed):
    seed("diary", [(1, "ERROR dear diary")])
    seed("web", [(1, "ERROR hello")])
    client.patch("/api/sources/diary", json={"enabled": False})
    claude.turns = [[tool("find_problems", since="1h"), tool("search_logs", terms=["r"], since="1h"), tool("read_logs", around="1m"),
                     tool("timeline", since="1h"), tool("overview", since="1h"), tool("search_logs", terms=["r"], since="1h", sources=["diary"])], "ok"]  # fmt: skip
    ask(client, "q")
    assert "dear diary" not in str(claude.requests)
    assert "hello" in str(claude.requests[1])


@pytest.mark.parametrize("status, words", [(401, "API key"), (404, "no longer offers"), (429, "rate limit"), (529, "having trouble")])
def test_failures_are_explained_and_can_be_retried(client, claude, status, words):
    claude.turns = [status, "Better now."]
    last = ask(client, "q")[-1]
    assert last["type"] == "error" and words in last["message"]
    assert ask(client, "", 1)[-1]["type"] == "done"
    assert [m["content"] for m in client.get("/api/conversations/1").json()["messages"]] == ["q", "Better now."]


def test_failure_after_spending_is_recorded_and_retry_works(client, claude, seed):
    seed("a", [(1, "x")])
    claude.turns = [[tool("overview", since="1h")], 500, "Fine."]
    assert ask(client, "q")[-1]["type"] == "error"
    assert client.get("/api/settings").json()["spent_total"] > 0
    ask(client, "", 1)
    assert claude.requests[-1]["messages"][-1]["content"][-1]["text"] == "q"
    assert len(claude.requests[-1]["messages"]) == 1


def test_read_logs_keeps_the_moment_when_busy(client, claude, seed):
    seed("a", [(10 - i / 1000, f"line {i} " + "z" * 300) for i in range(2000)])
    claude.turns = [[tool("read_logs", around="9m", minutes=5)], "ok"]
    ask(client, "q")
    text = results(claude.requests[1])[0]["content"]
    assert "line 1000 " in text and "of 2000 matching" in text and "NOT everything" in text and len(text) < 25_000


def test_new_problems_are_marked(app, seed):
    seed("a", [(60 * 30, "ERROR known thing 1"), (5, "ERROR known thing 2"), (4, "ERROR surprise")])
    now_since = app.state.store.search(0, 2**62)[0][-1]["ts"] - 3_600_000
    assert {p["example"]: p["is_new"] for p in app.state.store.patterns(now_since, 2**62)} == {
        "ERROR known thing 2": False, "ERROR surprise": True}  # fmt: skip
