# band-factory

Three generic agent seats for Band, ready to point at any project. See
[FACTORY.md](FACTORY.md) for the seats and how work flows.

## Use it on a project

1. **Gemini Lite:** set it up once (`seats/gemini-lite/README.md`), with its working
   directory set to the project.
2. **Developer (Codex):** in Band, **Settings > Integrations**, turn Codex on. Then
   **Agents > New agent**, runtime Codex, working directory the project, and under
   **Instructions** select **Choose instructions file** and pick
   `mandates/developer.md`. The file stays linked, so edits here reach the agent.
3. **Architect (Claude Code):** **Agents > New agent**, runtime Claude Code, working
   directory the project, instructions file `mandates/architect.md`.
4. Create a room with the three seats and paste the project's job message into it.

## Check the mandates

```bash
python3 tools/check_mandates.py mandates/*.md
```

Exit 0 and 0 findings means every mandate is still generic.
