# band-factory

A planner, a builder and a checker for Band, plus an optional language seat, ready to
point at any project. See [FACTORY.md](FACTORY.md) for the seats and how work flows.

## Use it on a project

First set up OpenSpec once on this machine and once per project:

```bash
npm install -g @fission-ai/openspec
cd <project>
openspec init
```

When `openspec init` asks which tools to set up, pick Claude Code and Codex, so every
seat gets the OpenSpec skills. It adds an `openspec/` folder to the project.

Then create each seat in the Band app under **Agents > New agent**, with the project folder
as its working directory. For Codex and Claude Code, select **Instructions > Choose
instructions file** and pick the seat's mandate. The file stays linked, so edits here
reach the agent.

1. **Planner:** runtime Claude Code, instructions file `mandates/planner.md`. It uses
   OpenSpec to write and validate the plan.
2. **Builder:** turn Codex on in **Settings > Integrations** first. Runtime Codex,
   instructions file `mandates/builder.md`.
3. **Checker:** runtime Claude Code, instructions file `mandates/checker.md`.
4. **Language (optional):** set up once as in `seats/gemini-lite/README.md`; its
   mandate goes in as the `--mandate` argument.
5. Create a room with the seats and paste the project's job message into it.

## Check the mandates

```bash
python3 tools/check_mandates.py mandates/*.md
```

Exit 0 and 0 findings means every mandate is still generic.
