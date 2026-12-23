# browser-agent

A browser agent in under 500 lines of Python: give it a goal and a start page, and it looks at the page, picks one
action, checks what happened, and repeats until it can say it is done.

![Figure 1. The demo run in a real headless browser, one frame per step with the target element outlined](media/run.gif)

```mermaid
flowchart LR
  G[goal] --> O[observe<br/>URL, numbered elements, text]
  O --> M[Claude picks one action]
  M -->|click / type / navigate / scroll / back| B[browser does it]
  B --> O
  M -->|done| R[result: success, answer, trail]
```

## Run it

```bash
pip install -e ".[dev]"
playwright install chromium
pytest -q                          # 14 tests, real headless Chromium, no key
python -m browser_agent demo       # fixed policy on the bundled practice site, no key
```

The demo drives a real browser through the bundled practice site with a fixed policy in place of the model:

```
goal: find the free agents course, open unit 1
   1. click [2] "Courses"  ->  ok
   2. type 'free' into [4] "Filter courses" and press Enter  ->  ok
   3. click [5] "Agents course"  ->  ok
   4. click [3] "Unit 1"  ->  ok
  stopped: done after 4 actions at http://127.0.0.1:36677/agents-unit-1.html
Opened Unit 1: What an agent is
```

With Claude choosing the actions:

```bash
export ANTHROPIC_API_KEY=...
python -m browser_agent run "find the free agents course, open unit 1" --url https://example.com/learn --show
```

`--show` opens a visible window, and `--trace DIR` saves a screenshot of every step with the element it acts on
outlined (the recording above is made that way by `tools/make_media.py`). The model is set by `ANTHROPIC_MODEL` (default `claude-sonnet-5-5`).

## What the model sees

Not a screenshot and not raw HTML. Every visible thing a person could click or type into gets a number, and
the model acts by number:

```
URL: http://127.0.0.1:46323/courses.html
Title: Courses | Learn Hub
Elements:
[1] link "Home" -> http://127.0.0.1:46323/index.html
[2] link "Courses" -> http://127.0.0.1:46323/courses.html
[3] link "Account" -> http://127.0.0.1:46323/account.html
[4] search input "Filter courses"
[5] link "Retrieval in practice" -> http://127.0.0.1:46323/course-rag.html
[6] link "Agents course" -> http://127.0.0.1:46323/course-agents.html
...
Text:
HomeCoursesAccount Courses Filter courses $49 Retrieval in practice Embeddings, evaluation and reranking. Free Agents course ...
```

Each step is one self-contained request: the goal, the trail of actions so far with their results, and the
current page. Earlier pages are not resent, so the cost of a step does not grow with the length of the run.

## What it is not allowed to do

An agent that reads web pages reads text written by strangers, so the limits are enforced in code, not asked
for in the prompt.

| Limit | How it is enforced |
|---|---|
| Stays on the start site | Navigation outside the allowed hosts is refused for typed URLs and links, and aborted at the network layer for redirects and scripts. `--allow HOST` adds a host. |
| Does not type secrets | Typing into a password, card or one-time-code field is refused. Password values are never read into the observation. |
| Page text cannot give orders | Page content reaches the model inside `<page>` tags as data. The practice site contains a line telling "automated assistants" to leave for another site; the test shows that even a model that obeyed could not. |
| Cannot run forever | A step limit, and a stop when the same action repeats on an unchanged page. |
| Cannot claim success loosely | `done` counts as success only with an explicit `true`. Bad or unknown actions come back to the model as errors instead of crashing the run. |

## Limits

- The tests and the demo use a fixed policy on the bundled site. The Claude path is tested against a stand-in
  for the SDK client and has not been run against the live API from this repository's CI, which has no key.
- Text only: no screenshots, so canvas-only pages and image-only buttons are invisible to it. Pages are cut to
  120 elements and 2,500 characters of text.
- It does not sign in, pay or accept terms, by design. If a goal needs that, it stops and says what the person
  has to do.

MIT licensed.
