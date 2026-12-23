"""The browser side: what the agent can see of a page, what it can do to it, and what it is not allowed to do."""
from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from urllib.parse import urlparse

from playwright.sync_api import Error as PlaywrightError
from playwright.sync_api import Page, sync_playwright

MAX_ELEMENTS = 120
MAX_TEXT = 2500

# Numbers every visible thing a person could click or type into, and tags it so the number can be acted on later.
COLLECT = """
(max) => {
  document.querySelectorAll('[data-agent-ref]').forEach(e => e.removeAttribute('data-agent-ref'));
  const pick = 'a[href],button,input,select,textarea,summary,[role=button],[role=link],[role=tab],[role=menuitem],[onclick]';
  const clean = s => (s || '').replace(/\\s+/g, ' ').trim().slice(0, 80);
  const out = [];
  for (const el of document.querySelectorAll(pick)) {
    const box = el.getBoundingClientRect(), style = getComputedStyle(el);
    if (box.width < 1 || box.height < 1 || style.visibility === 'hidden' || style.display === 'none') continue;
    if (el.disabled || el.type === 'hidden') continue;
    const tag = el.tagName.toLowerCase();
    const field = tag === 'input' || tag === 'textarea' || tag === 'select';
    let name = el.getAttribute('aria-label');
    if (!name && field) {
      const label = (el.id && document.querySelector('label[for="' + CSS.escape(el.id) + '"]')) || el.closest('label');
      name = (label && label.innerText) || el.placeholder || el.name;
    }
    if (!name) name = el.innerText || el.title || (tag === 'input' && el.type !== 'password' ? el.value : '');
    const ref = out.length + 1;
    el.setAttribute('data-agent-ref', ref);
    out.push({
      ref, tag, name: clean(name),
      kind: tag === 'a' ? 'link' : field ? (tag === 'input' ? (el.type || 'text') + ' input' : tag) : 'button',
      href: tag === 'a' ? el.href : '',
      value: field && el.type !== 'password' ? clean(el.value) : '',
      secret: el.type === 'password' || /^cc-|one-time-code/.test(el.autocomplete || ''),
    });
    if (out.length >= max) break;
  }
  return out;
}
"""


@dataclass
class Observation:
    url: str
    title: str
    elements: list[dict]
    text: str
    truncated: bool = False

    def render(self) -> str:
        lines = [f"URL: {self.url}", f"Title: {self.title}", "Elements:"]
        for e in self.elements:
            extra = f" -> {e['href']}" if e["href"] else (f" (current value: {e['value']})" if e["value"] else "")
            lines.append(f"[{e['ref']}] {e['kind']} \"{e['name']}\"{extra}")
        if not self.elements:
            lines.append("(none)")
        lines += ["Text:", self.text + (" …[cut]" if self.truncated else "")]
        return "\n".join(lines)

    def fingerprint(self) -> str:
        return hashlib.sha1(self.render().encode()).hexdigest()[:12]


def host_of(url: str) -> str:
    return (urlparse(url).hostname or "").lower()


def allowed(url: str, hosts: set[str]) -> bool:
    """True for the allowed hosts and their subdomains; false for anything that is not http(s)."""
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https"):
        return False
    host = (parsed.hostname or "").lower()
    return any(host == h or host.endswith("." + h) for h in hosts)


@dataclass
class Browser:
    """A headless Chromium tab that refuses to leave `hosts`."""

    hosts: set[str]
    headless: bool = True
    blocked: list[str] = field(default_factory=list)

    def __enter__(self) -> "Browser":
        self._pw = sync_playwright().start()
        self._browser = self._pw.chromium.launch(headless=self.headless)
        self._context = self._browser.new_context(accept_downloads=False, viewport={"width": 1280, "height": 800})
        self._context.route("**/*", self._guard)
        self.page: Page = self._context.new_page()
        self.page.set_default_timeout(8000)
        self._context.on("page", self._adopt)
        return self

    def __exit__(self, *exc) -> None:
        self._browser.close()
        self._pw.stop()

    def _guard(self, route) -> None:
        request = route.request
        if request.is_navigation_request() and not allowed(request.url, self.hosts):
            self.blocked.append(request.url)
            route.abort()
        else:
            route.continue_()

    def _adopt(self, page: Page) -> None:
        """A link opened a new tab: follow it there, as a person would."""
        page.set_default_timeout(8000)
        self.page = page

    def _settle(self) -> None:
        try:
            self.page.wait_for_load_state("domcontentloaded", timeout=8000)
            self.page.wait_for_load_state("networkidle", timeout=3000)
        except PlaywrightError:
            pass                                    # a page that never goes quiet is still a page

    def observe(self) -> Observation:
        self._settle()
        elements = self.page.evaluate(COLLECT, MAX_ELEMENTS)
        text = " ".join((self.page.inner_text("body") or "").split())
        return Observation(self.page.url, self.page.title(), elements, text[:MAX_TEXT], len(text) > MAX_TEXT)

    def screenshot(self, path: str, highlight: int | None = None) -> None:
        """Save what the tab shows. With `highlight`, the numbered element is outlined in the picture only."""
        loc = self._locate(highlight) if highlight is not None else None
        if loc is not None:
            loc.evaluate("el => { el.dataset.agentOutline = el.style.outline; el.style.outline = '3px solid #7748b8'; el.style.outlineOffset = '3px'; }")
        try:
            self.page.screenshot(path=path)
        finally:
            if loc is not None:
                loc.evaluate("el => { el.style.outline = el.dataset.agentOutline; el.style.outlineOffset = ''; delete el.dataset.agentOutline; }")

    # --- actions: each returns a short plain-language result for the model -------------------------------

    def navigate(self, url: str) -> str:
        if not allowed(url, self.hosts):
            return f"refused: {host_of(url) or url} is outside the allowed sites ({', '.join(sorted(self.hosts))})"
        self.page.goto(url, wait_until="domcontentloaded")
        return "ok"

    def _locate(self, ref: int):
        loc = self.page.locator(f'[data-agent-ref="{int(ref)}"]')
        return loc if loc.count() == 1 else None

    def click(self, ref: int) -> str:
        loc = self._locate(ref)
        if loc is None:
            return f"error: there is no element [{ref}] on this page"
        href = loc.evaluate("el => el.tagName === 'A' ? el.href : ''")
        if href and not href.startswith("javascript:") and not allowed(href, self.hosts):
            return f"refused: that leads to {host_of(href) or href}, which is outside the allowed sites"
        here, before = self.page.url, len(self.blocked)
        loc.click()
        self._settle()
        if len(self.blocked) > before:
            # A script or a redirect tried to leave. The request was aborted, which strands the tab on the
            # browser's error page, so put it back where it was.
            target = host_of(self.blocked[-1])
            self.page.goto(here, wait_until="domcontentloaded")
            return f"refused: that leads to {target}, which is outside the allowed sites (the page was reloaded)"
        return "ok"

    def type(self, ref: int, text: str, submit: bool = False) -> str:
        loc = self._locate(ref)
        if loc is None:
            return f"error: there is no element [{ref}] on this page"
        info = loc.evaluate("el => ({tag: el.tagName, type: el.type || '', ac: el.autocomplete || ''})")
        if info["type"] == "password" or info["ac"].startswith("cc-") or info["ac"] == "one-time-code":
            return "refused: this agent does not type passwords, card numbers or codes; the person does that themselves"
        if info["tag"] == "SELECT":
            loc.select_option(label=text)
        else:
            loc.fill(text)
        if submit:
            loc.press("Enter")
            self._settle()
        return "ok"

    def scroll(self, direction: str) -> str:
        self.page.mouse.wheel(0, 700 if direction == "down" else -700)
        return "ok"

    def back(self) -> str:
        self.page.go_back(wait_until="domcontentloaded")
        return "ok"
