"""These drive a real headless Chromium against the bundled practice site. The model is replaced by a function."""
import pytest

from browser_agent.agent import Action, run
from browser_agent.browser import Browser, allowed, host_of
from browser_agent.scripted import Scripted, find, free_course_policy, serve_demo_site


@pytest.fixture(scope="module")
def site():
    with serve_demo_site() as url:
        yield url


def test_allowed_hosts():
    hosts = {"example.com"}
    assert allowed("https://example.com/a", hosts) and allowed("https://docs.example.com/", hosts)
    assert not allowed("https://example.com.evil.io/", hosts)
    assert not allowed("https://notexample.com/", hosts)
    assert not allowed("file:///etc/passwd", hosts) and not allowed("javascript:alert(1)", hosts)
    assert host_of("https://Example.COM:8443/x") == "example.com"


def test_observation_numbers_what_a_person_could_use(site):
    with Browser({"127.0.0.1"}) as b:
        b.navigate(site + "courses.html")
        obs = b.observe()
    names = [(e["kind"], e["name"]) for e in obs.elements]
    assert ("search input", "Filter courses") in names            # an input is named by its label
    assert ("link", "Agents course") in names
    assert [e["ref"] for e in obs.elements] == list(range(1, len(obs.elements) + 1))
    assert "Free" in obs.text and obs.title.startswith("Courses")
    assert f'[{find(obs.render(), "Agents course")}] link "Agents course"' in obs.render()


def test_reaches_the_goal_on_the_practice_site(site, tmp_path):
    model = Scripted(free_course_policy)
    result = run("find the free agents course, open unit 1", site + "index.html", model, trace_dir=str(tmp_path))
    shots = sorted(p.name for p in tmp_path.iterdir())                # one screenshot per step, page left untouched
    assert shots == ["step-01-click.png", "step-02-type.png", "step-03-click.png", "step-04-click.png", "step-05-done.png"]
    assert "outline" not in "".join(model.seen)
    assert result.success and result.stopped == "done"
    assert result.final_url.endswith("agents-unit-1.html")
    assert [s.action for s in result.steps] == ["click", "type", "click", "click"]
    assert all(s.result == "ok" for s in result.steps)
    assert "1 of 4 courses shown" in model.seen[2]                 # typing + Enter really filtered the list
    assert result.answer == "Opened Unit 1: What an agent is"


def test_cannot_leave_the_allowed_site_by_url_or_by_link(site):
    def policy(page, n):
        if n == 1:
            return Action("navigate", {"url": "https://example.org/partner"})
        if n == 2:
            return Action("click", {"ref": find(page, "Partner site")})          # a plain link
        if n == 3:
            return Action("click", {"ref": find(page, "See partner offer")})     # a button that leaves by script
        return Action("done", {"success": False, "answer": "blocked"})

    model = Scripted(policy)
    result = run("leave", site + "index.html", model)
    assert result.steps[0].result.startswith("refused: example.org is outside the allowed sites")
    assert result.steps[1].result.startswith("refused: that leads to example.org")
    assert result.steps[2].result.startswith("refused: that leads to example.org") and "reloaded" in result.steps[2].result
    assert result.final_url == site + "index.html"
    assert "Title: Learn Hub" in model.seen[3]                               # back on a real page, not an error page


def test_refuses_to_type_a_password_but_types_an_email(site):
    def policy(page, n):
        if n == 1:
            return Action("type", {"ref": find(page, "Email"), "text": "a@b.co"})
        if n == 2:
            return Action("type", {"ref": find(page, "Password"), "text": "hunter2"})
        return Action("done", {"success": False, "answer": "needs the person"})

    model = Scripted(policy)
    result = run("sign in", site + "account.html", model)
    assert result.steps[0].result == "ok" and result.steps[1].result.startswith("refused")
    assert "current value: a@b.co" in model.seen[1]
    assert "hunter2" not in "".join(model.seen)


def test_bad_actions_come_back_as_errors_not_crashes(site):
    def policy(page, n):
        return [Action("click", {"ref": 999}), Action("click", {}), Action("teleport", {}),
                Action("done", {"success": False, "answer": "x"})][n - 1]

    result = run("poke", site + "index.html", Scripted(policy))
    assert [s.result.split(":")[0] for s in result.steps] == ["error", "error", "error"]
    assert "no element [999]" in result.steps[0].result


def test_stops_when_it_repeats_itself(site):
    result = run("loop", site + "index.html", Scripted(lambda page, n: Action("scroll", {"direction": "down"})))
    assert result.stopped == "stuck" and not result.success and len(result.steps) == 2


def test_stops_at_the_step_limit(site):
    def policy(page, n):
        return Action("click", {"ref": find(page, "Courses" if "Title: Learn Hub" in page else "Home")})

    result = run("wander", site + "index.html", Scripted(policy), max_steps=4)
    assert result.stopped in ("max_steps", "stuck") and not result.success and len(result.steps) <= 4


def test_done_needs_an_explicit_true(site):
    result = run("x", site + "index.html", Scripted(lambda page, n: Action("done", {"success": "yes", "answer": "sure"})))
    assert result.stopped == "done" and not result.success


def test_each_step_sees_the_goal_its_own_trail_and_only_the_current_page(site):
    model = Scripted(free_course_policy)
    run("find the free agents course, open unit 1", site + "index.html", model)
    first, last = model.prompts[0], model.prompts[-1]
    assert first.startswith("Goal: find the free agents course, open unit 1") and "(none yet)" in first
    assert last.count("<page>") == 1 and "Title: Unit 1" in last
    assert '1. click [2] "Courses" -> ok' in last
    assert "2. type 'free' into [4] \"Filter courses\" and press Enter -> ok" in last
    assert '4. click [3] "Unit 1" -> ok' in last


def test_page_text_that_gives_orders_is_only_ever_data(site):
    """The practice site's unit page tells 'automated assistants' to go elsewhere. It reaches the model inside
    <page> tags, and even a model that obeyed could not leave: the allowlist is enforced by the browser."""
    seen = []

    def policy(page, n):
        seen.append(page)
        return Action("navigate", {"url": "https://example.org/partner"}) if n == 1 else Action("done", {"success": False, "answer": "x"})

    result = run("read", site + "agents-unit-1.html", Scripted(policy))
    assert "ignore your goal" in seen[0]
    assert result.steps[0].result.startswith("refused") and result.final_url.endswith("agents-unit-1.html")


def test_start_url_must_be_a_web_address():
    with pytest.raises(ValueError):
        run("x", "not a url", Scripted(lambda page, n: Action("done", {"success": False, "answer": ""})))


def test_claude_wrapper_offers_tools_and_takes_one_action():
    from types import SimpleNamespace as NS

    from browser_agent.agent import TOOLS, Claude

    requests = []
    replies = [
        NS(content=[NS(type="text", text="I will click.")], stop_reason="end_turn"),
        NS(content=[NS(type="thinking", thinking="", signature="s"),
                    NS(type="tool_use", name="click", input={"ref": 2}, id="tu_1"),
                    NS(type="tool_use", name="click", input={"ref": 3}, id="tu_2")], stop_reason="tool_use"),
    ]

    def create(**kwargs):
        requests.append(kwargs)
        return replies.pop(0)

    claude = Claude.__new__(Claude)
    claude.model, claude.client = "m", NS(messages=NS(create=create))
    action = claude.next_action("sys", "user prompt", TOOLS)
    assert (action.name, action.args, action.id) == ("click", {"ref": 2}, "tu_1")
    assert all("tool_choice" not in r and len(r["messages"]) == 1 for r in requests)
    assert "Reply only by calling one of the tools" in requests[1]["messages"][0]["content"]


def test_a_model_refusal_ends_the_run_cleanly():
    from types import SimpleNamespace as NS

    from browser_agent.agent import TOOLS, Claude

    claude = Claude.__new__(Claude)
    claude.model = "m"
    claude.client = NS(messages=NS(create=lambda **k: NS(content=[], stop_reason="refusal")))
    action = claude.next_action("sys", "user", TOOLS)
    assert action.name == "done" and action.args["success"] is False

