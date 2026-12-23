"""Records media/run.gif: the fixed-policy demo driving a real headless browser through the bundled
practice site, one frame per step with the element it acts on outlined.
python tools/make_media.py   (needs playwright and pillow)"""
from __future__ import annotations

import base64
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
FONTS = Path(__file__).resolve().parent / "fonts"
PAPER, DOT, INK, SOFT, PURPLE, WASH = "#f3f1f4", "#dccfe5", "#2c2132", "#5d5166", "#7748b8", "#eaddef"


def page(body: str, number: int, name: str, tagline: str, height: int = 750) -> str:
    """A 1200px-wide figure: dotted paper, a framed plate with an offset shadow, and a caption line."""
    face = "".join(
        f"@font-face{{font-family:OS;font-weight:{w};font-style:{s};src:url('{(FONTS / f).as_uri()}')}}"
        for w, s, f in ((400, "normal", "old-standard-tt-latin-400-normal.woff2"),
                        (400, "italic", "old-standard-tt-latin-400-italic.woff2"),
                        (700, "normal", "old-standard-tt-latin-700-normal.woff2")))
    return f"""<!doctype html><meta charset="utf-8"><style>{face}
*{{box-sizing:border-box}}html,body{{margin:0}}
body{{width:1200px;height:{height}px;background:{PAPER};background-image:radial-gradient({DOT} 1.2px,transparent 1.3px);
background-size:24px 24px;font-family:OS,Georgia,serif;color:{INK};position:relative;overflow:hidden}}
.plate{{position:absolute;left:64px;top:54px;width:1072px;height:{height - 198}px;background:{PAPER};border:2px solid {INK}}}
.shadow{{position:absolute;left:80px;top:70px;width:1072px;height:{height - 198}px;border:1.5px solid {PURPLE};
background:{WASH};background-image:radial-gradient({DOT} 1px,transparent 1.1px);background-size:6px 6px}}
.cap{{position:absolute;left:64px;bottom:34px;font-size:34px;letter-spacing:.5px}}.cap b{{font-weight:700}}
.cap i{{color:{PURPLE};margin-left:10px}}
</style><div class="shadow"></div><div class="plate">{body}</div>
<div class="cap"><b>Figure {number}. {name}.</b><i>{tagline}</i></div>"""


def render(html: str, out: Path, height: int = 750) -> None:
    from playwright.sync_api import sync_playwright

    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        tab = browser.new_page(viewport={"width": 1200, "height": height})
        tab.set_content(html)
        tab.evaluate("document.fonts.ready")
        tab.screenshot(path=str(out))
        browser.close()

HEIGHT = 866                                       # the plate holds a 1280x800 screenshot scaled to its width


def main(number: int = 1, out: Path | None = None) -> None:
    from PIL import Image

    from browser_agent.agent import run
    from browser_agent.scripted import Scripted, free_course_policy, serve_demo_site

    goal = "find the free agents course, open unit 1"
    with tempfile.TemporaryDirectory() as tmp:
        with serve_demo_site() as url:
            result = run(goal, url + "index.html", Scripted(free_course_policy), trace_dir=tmp)
        shots = sorted(Path(tmp).glob("step-*.png"))
        lines = [f"step {s.n}: {s.describe()}" for s in result.steps] + [f"done: {result.answer}"]
        frames = []
        for shot, line in zip(shots, lines):
            line = line.replace("&", "&amp;").replace("<", "&lt;")
            data = base64.b64encode(shot.read_bytes()).decode()
            body = (f'<img src="data:image/png;base64,{data}" style="display:block;width:1068px;height:668px;object-fit:cover;object-position:top">'
                    f'<div style="position:absolute;left:0;right:0;bottom:0;padding:13px 22px;background:{INK};color:#fff;font-size:25px">{line}</div>')
            html = page(body, number, "browser-agent", "a goal, a real browser, one action at a time", HEIGHT)
            png = Path(tmp) / f"frame-{shot.stem}.png"
            render(html, png, HEIGHT)
            frames.append(Image.open(png).convert("RGB").quantize(colors=96, dither=Image.Dither.NONE))
    out = out or ROOT / "media" / "run.gif"
    frames[0].save(out, save_all=True, append_images=frames[1:], duration=[1700] * (len(frames) - 1) + [3200], loop=0)
    print(out, f"{out.stat().st_size / 1024:.0f} KB", len(frames), "frames")


if __name__ == "__main__":
    main(int(sys.argv[1]) if len(sys.argv) > 1 else 1, Path(sys.argv[2]) if len(sys.argv) > 2 else None)
