"""python -m browser_agent demo                          fixed policy on the bundled site, no key
python -m browser_agent run "goal" --url https://...   Claude drives the browser (needs ANTHROPIC_API_KEY)"""
from __future__ import annotations

import argparse
import sys

from .agent import Claude, Step, run


def show(step: Step) -> None:
    print(f"  {step.n:>2}. {step.describe()}  ->  {step.result}", file=sys.stderr)


def main(argv=None) -> int:
    p = argparse.ArgumentParser(prog="browser_agent", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)
    d = sub.add_parser("demo")
    d.add_argument("--trace", metavar="DIR", help="save a screenshot of every step here")
    r = sub.add_parser("run")
    r.add_argument("goal")
    r.add_argument("--url", required=True, help="page to start on; the agent stays on this site")
    r.add_argument("--allow", action="append", default=[], metavar="HOST", help="another host it may visit (repeatable)")
    r.add_argument("--max-steps", type=int, default=15)
    r.add_argument("--show", action="store_true", help="open a visible browser window")
    r.add_argument("--trace", metavar="DIR", help="save a screenshot of every step here")
    args = p.parse_args(argv)

    if args.cmd == "demo":
        from .scripted import Scripted, free_course_policy, serve_demo_site

        goal = "find the free agents course, open unit 1"
        print(f"fixed policy, no model is called\ngoal: {goal}", file=sys.stderr)
        with serve_demo_site() as url:
            result = run(goal, url + "index.html", Scripted(free_course_policy), on_step=show, trace_dir=args.trace)
    else:
        try:
            result = run(args.goal, args.url, Claude(), args.max_steps, set(args.allow), not args.show, show, args.trace)
        except ValueError as e:
            print(f"error: {e}", file=sys.stderr)
            return 2
    print(f"  stopped: {result.stopped} after {len(result.steps)} actions at {result.final_url}", file=sys.stderr)
    print(result.answer)
    return 0 if result.success else 1


if __name__ == "__main__":
    raise SystemExit(main())
