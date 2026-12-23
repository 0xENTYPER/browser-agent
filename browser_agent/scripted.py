"""A fixed policy for the bundled practice site, and a tiny server for that site. Used by the tests and by
`python -m browser_agent demo` to exercise the real browser loop without a key. It is not a model."""
from __future__ import annotations

import functools
import http.server
import re
import threading
from contextlib import contextmanager
from pathlib import Path
from typing import Callable

from .agent import Action

SITE = Path(__file__).resolve().parent / "demo_site"
ELEMENT = re.compile(r'^\[(\d+)\] (.+?) "(.*?)"', re.M)


def current_page(prompt: str) -> str:
    """The page part of a step's prompt."""
    return prompt.split("<page>\n", 1)[1].rsplit("\n</page>", 1)[0]


def find(page: str, name: str, kind: str = "") -> int | None:
    """The number of the first element whose name contains `name` (case-insensitive)."""
    for ref, k, label in ELEMENT.findall(page.split("\nText:")[0]):
        if name.lower() in label.lower() and kind in k:
            return int(ref)
    return None


class Scripted:
    """Wraps a function (page text, step number) -> Action."""

    def __init__(self, fn: Callable[[str, int], Action]):
        self.fn, self.n, self.seen, self.prompts = fn, 0, [], []

    def next_action(self, system: str, user: str, tools: list[dict]) -> Action:
        self.n += 1
        page = current_page(user)
        self.seen.append(page)
        self.prompts.append(user)
        action = self.fn(page, self.n)
        action.id = f"scripted_{self.n}"
        return action


def free_course_policy(page: str, n: int) -> Action:
    """Goal: find the free agents course and open unit 1."""
    title = re.search(r"^Title: (.*)$", page, re.M).group(1)
    if title.startswith("Unit 1"):
        heading = re.search(r"Unit 1: [^.]*?(?= An agent| Note|$)", page.split("\nText:")[1])
        return Action("done", {"success": True, "answer": f"Opened {heading.group(0).strip() if heading else title}"})
    if title.startswith("Agents course"):
        return Action("click", {"ref": find(page, "Unit 1", "link")})
    if title.startswith("Courses"):
        if "courses shown" not in page:
            return Action("type", {"ref": find(page, "Filter courses"), "text": "free", "submit": True})
        return Action("click", {"ref": find(page, "Agents course", "link")})
    return Action("click", {"ref": find(page, "Courses", "link")})


@contextmanager
def serve_demo_site():
    """Serve the practice site on a free local port; yields its base URL."""
    class Quiet(http.server.SimpleHTTPRequestHandler):
        def log_message(self, *args) -> None:
            pass

    handler = functools.partial(Quiet, directory=str(SITE))
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_address[1]}/"
    finally:
        server.shutdown()
        server.server_close()
