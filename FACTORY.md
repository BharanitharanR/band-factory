# Factory

A reusable team of coding-agent seats that work together in one Band room: a planner,
a builder and a checker, plus an optional language seat. The seats and their mandates
stay the same from project to project; everything about one project goes in the job
message pasted into the room.

## Seats

| Seat | Runtime | Mandate | What it does |
|---|---|---|---|
| Planner | Coding Agent A, with OpenSpec | `mandates/planner.md` | Writes the job as an OpenSpec change (proposal, requirements with scenarios, design, tasks), validates it, hands out stages and archives the change at the end |
| Builder | Coding Agent B | `mandates/builder.md` | Changes code one stage at a time, test-first, and hands the change over with the commands it ran |
| Checker | Coding Agent C | `mandates/checker.md` | Reruns the tests itself, reads the change against the stage, and passes or fails it |
| Language (optional) | Coding Agent D | `mandates/language.md` | Prompts, user-facing text, translations, sample data for tests; no code, no commands |

Run the checker on a different model from the builder, so a change is never checked
by the model that wrote it.

## How work flows

1. The job goes into the room.
2. The planner writes it as an OpenSpec change in the project and validates it. It
   then sends each stage to a seat as one message: the change, the task numbers, which
   files it may touch, and the scenarios that must pass.
3. The builder builds the stage and ticks its tasks, or the language seat writes the
   text or data it needs, and hands it to the checker with the files changed and the
   evidence.
4. The checker reruns the tests itself and checks each scenario of the stage. A passed stage goes to the planner; a failed
   one goes back with each problem listed. After two failures for the same reason, it
   goes to the planner to rethink.
5. When every task has passed, the planner archives the change, so the project's
   specs now describe what was built, and reports what changed and what to check.

## OpenSpec

The plan lives in the project, not in the room: OpenSpec keeps each piece of work as a
change folder with a proposal, requirements with scenarios, a design and a numbered
task list, and merges it into the project's specs when it is archived. Every seat reads
the same change, so a stage message only needs the change name and task numbers.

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

