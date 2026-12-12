# Gemini Lite seat

A small custom ACP agent for Band. Band starts it and sends it room messages; it
answers with Gemini through the API, with file tools (list, read, search, write)
limited to its working folder. It has no shell and cannot read `.env` files.

## Keys

It never uses the project's own Gemini keys. It reads only its own key, from
`BAND_GEMINI_API_KEY` (or `_1..N`) in the environment, else from
`~/.config/band-gemini/key.env`, outside every repo. Any key that also appears in a
`.env` file of the project it works in (its working folder, or one folder down) is
refused. With no key of its own it replies that it has no key and makes no call.

Create the key file yourself, in your own terminal, with a key from a separate
Google AI Studio project:

```bash
mkdir -p ~/.config/band-gemini && chmod 700 ~/.config/band-gemini
```

Put one line `BAND_GEMINI_API_KEY=<your key>` in `~/.config/band-gemini/key.env` with
an editor, then run `chmod 600 ~/.config/band-gemini/key.env`.

Several keys are tried in random order; a 401, 403, 429 or 5xx moves to the next key.
Keys are never logged. Log: `band-gemini-agent.log` in the working folder.

## Set up once

```bash
cd seats/gemini-lite
python3 -m venv .venv
.venv/bin/pip install google-genai pytest
.venv/bin/python -m pytest -q
```

The tests are offline: no Gemini calls, no real keys.

## Add it in the Band app

Band refuses to create a custom-command agent from the command line, so use the app.
`<factory>` is the absolute path of this repo, and `<project>` the folder the team
works on.

1. **Agents > New agent**, name `Gemini Lite`, with a description of the seat.
2. **Runtime**: **ACP agent**, then **Custom command** at the top of the list.
   - Command: `<factory>/seats/gemini-lite/.venv/bin/python`
   - Arguments, one per line (three lines):
     ```
     <factory>/seats/gemini-lite/gemini_acp_agent.py
     --mandate
     <factory>/mandates/language.md
     ```
   - Working directory: `<project>`
   - **Connect** should report **Ready.** It only runs the ACP handshake; no Gemini call.
3. **Create agent**.

Band's **Instructions** field does not reach ACP agents, so the mandate goes in as an
argument. Add a line `--fake` to test the wiring without Gemini: it echoes messages back.

## Settings

| Variable | Default |
|---|---|
| `BAND_GEMINI_MODEL` | `gemini-3.5-flash-lite` |
| `BAND_GEMINI_KEY_FILE` | `~/.config/band-gemini/key.env` |
| `BAND_GEMINI_FAKE=1` | off (same as `--fake`) |
| `BAND_GEMINI_LOG` | `band-gemini-agent.log` in the working folder |
