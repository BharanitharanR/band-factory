# Factory

A reusable team of three coding-agent seats that work together in one Band room. The
seats and their mandates stay the same from project to project; everything about one
project goes in the job message pasted into the room.

## Seats

| Seat | Runtime | Mandate | What it does |
|---|---|---|---|
| Architect | Claude Code | `mandates/architect.md` | Splits the job into stages, gives each stage to one seat, reviews every change and reruns its tests |
| Developer | Codex | `mandates/developer.md` | Changes code one stage at a time, test-first, and reports the commands it ran |
| Language | Gemini Lite (custom ACP agent in `seats/gemini-lite`) | `mandates/language.md` | Prompts, user-facing text, translations, sample data for tests, text review; no code, no commands |

## How work flows

1. The job goes into the room.
2. The architect turns it into ordered stages and sends each one to a seat as one
   message: what to do, which files it may touch, what done means, and the test that
   must pass.
3. The developer builds the stage, or the language seat writes the text or data it
   needs. Each sends back the files it changed and its evidence.
4. The architect reruns the tests itself, then passes the stage or sends it back with
   each problem listed.
5. When every stage passes, the architect reports what changed and what to check.

## Where things live

- `mandates/`: one generic mandate per seat. Each has the same four sections: Owns,
  Picks up work, Passes work on, Says no when.
- `seats/gemini-lite/`: the Gemini Lite runtime, its tests and setup.
- `tools/check_mandates.py`: checks that the mandates stay generic.
- Job messages are not kept here. Each project keeps its own job next to its code.

## Rules for this repo

- Run `python3 tools/check_mandates.py mandates/*.md` before every commit. It must
  report 0 findings.
- When a correction keeps coming up in the room, add it to the right mandate as a new
  "Says no when" line, in generic words.
- Never commit keys, tokens or `.env` files.

## Reused work

Everything here was written before any hackathon kick-off: the mandates, the Gemini
Lite seat and the mandate checker.
