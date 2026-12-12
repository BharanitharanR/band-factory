"""Offline tests: no Gemini calls, no real keys."""
import json
import os
import subprocess
import sys
import threading
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).parent))
import gemini_acp_agent as m  # noqa: E402

HERE = Path(__file__).parent


def run_acp(lines, tmp_path):
    env = {k: v for k, v in os.environ.items() if "GEMINI_API_KEY" not in k}
    env.update(BAND_GEMINI_FAKE="1", BAND_GEMINI_LOG=str(tmp_path / "agent.log"),
               BAND_GEMINI_KEY_FILE=str(tmp_path / "missing.env"))
    proc = subprocess.run([sys.executable, str(HERE / "gemini_acp_agent.py")],
                          input="\n".join(json.dumps(x) for x in lines) + "\n",
                          capture_output=True, text=True, env=env, timeout=20)
    return [json.loads(x) for x in proc.stdout.splitlines() if x.strip()]


def test_acp_round_trip_fake(tmp_path):
    out = run_acp([
        {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": 1, "clientCapabilities": {}}},
        {"jsonrpc": "2.0", "id": 2, "method": "session/new", "params": {"cwd": str(tmp_path), "mcpServers": []}},
    ], tmp_path)
    assert out[0]["result"]["protocolVersion"] == 1
    sid = out[1]["result"]["sessionId"]

    # prompt runs in a worker thread, so give stdin a moment by sending it in a second process run
    agent = m.Agent(fake=True)
    sent = []
    orig = m.send
    m.send = sent.append
    try:
        agent.handle({"jsonrpc": "2.0", "id": 1, "method": "session/new", "params": {"cwd": str(tmp_path)}})
        sid = sent[-1]["result"]["sessionId"]
        res = agent.session_prompt({"sessionId": sid, "prompt": [{"type": "text", "text": "hello"}]})
    finally:
        m.send = orig
    assert res == {"stopReason": "end_turn"}
    chunk = sent[-1]["params"]["update"]
    assert chunk["sessionUpdate"] == "agent_message_chunk"
    assert "hello" in chunk["content"]["text"]


def test_unknown_method_is_an_error(tmp_path):
    out = run_acp([{"jsonrpc": "2.0", "id": 7, "method": "session/set_mode", "params": {}}], tmp_path)
    assert out[0]["error"]["code"] == -32601


def test_no_keys_says_so_without_calling_gemini(tmp_path, monkeypatch):
    for k in list(os.environ):
        if "GEMINI_API_KEY" in k:
            monkeypatch.delenv(k)
    monkeypatch.setenv("BAND_GEMINI_KEY_FILE", str(tmp_path / "none.env"))
    agent = m.Agent(fake=False)
    sent = []
    monkeypatch.setattr(m, "send", sent.append)
    sid = agent.session_new({"cwd": str(tmp_path)})["sessionId"]
    assert agent.session_prompt({"sessionId": sid, "prompt": [{"type": "text", "text": "hi"}]}) == {"stopReason": "end_turn"}
    text = sent[-1]["params"]["update"]["content"]["text"]
    assert "no BAND_GEMINI_API_KEY" in text and "never used" in text


def test_load_keys_only_own_keys(tmp_path):
    f = tmp_path / "key.env"
    f.write_text("BAND_GEMINI_API_KEY_1=own\nBAND_GEMINI_API_KEY_2='own2'\nGEMINI_API_KEY_1=studio\n")
    keys, refused = m.load_keys(env={"GEMINI_API_KEY_1": "studio"}, key_file=f, forbidden=set())
    assert keys == ["own", "own2"] and refused == 0
    # studio-style variables in the environment are ignored entirely
    assert m.load_keys(env={"GEMINI_API_KEY": "studio"}, key_file=tmp_path / "x", forbidden=set()) == ([], 0)


def test_project_keys_are_refused(tmp_path):
    studio_env = tmp_path / ".env"
    studio_env.write_text("GEMINI_API_KEY_3=shared\n")
    forbidden = m.project_key_values([studio_env])
    keys, refused = m.load_keys(env={"BAND_GEMINI_API_KEY": "shared", "BAND_GEMINI_API_KEY_2": "mine"},
                                forbidden=forbidden)
    assert keys == ["mine"] and refused == 1


def test_workspace_stays_inside_and_skips_env(tmp_path):
    ws = m.Workspace(tmp_path)
    (tmp_path / "a.txt").write_text("hello world")
    (tmp_path / ".env").write_text("GEMINI_API_KEY_1=secret")
    assert ws.call("read_file", {"path": "a.txt"}) == "hello world"
    assert "outside" in ws.call("read_file", {"path": "../x"})
    assert "off limits" in ws.call("read_file", {"path": ".env"})
    assert "secret" not in ws.call("search_files", {"pattern": "secret"})
    assert ws.call("write_file", {"path": "sub/b.txt", "content": "x"}) == "wrote sub/b.txt"
    assert (tmp_path / "sub/b.txt").read_text() == "x"


class FakeModels:
    """First call asks for read_file, second answers; one 429 on the first key tried."""

    def __init__(self, script):
        self.script = script
        self.calls = 0

    def generate_content(self, model, contents, config):
        from google.genai import types
        self.calls += 1
        step = self.script.pop(0)
        if isinstance(step, Exception):
            raise step
        if step == "call":
            part = types.Part(function_call=types.FunctionCall(name="read_file", args={"path": "a.txt"}))
        else:
            last = contents[-1].parts[0].function_response.response["result"]
            part = types.Part(text=f"file says: {last}")
        return SimpleNamespace(candidates=[SimpleNamespace(content=types.Content(role="model", parts=[part]))])


def test_brain_tool_loop_and_key_rotation(tmp_path):
    (tmp_path / "a.txt").write_text("vajrasanam")
    err = Exception("quota")
    err.code = 429
    models = FakeModels([err, "call", "answer"])
    brain = m.GeminiBrain(["k1", "k2"], "fake-model", m.Workspace(tmp_path),
                          client_factory=lambda key: SimpleNamespace(models=models))
    text, tools = brain.reply("read a.txt", threading.Event())
    assert text == "file says: vajrasanam"
    assert tools == ["read_file(a.txt)"]
    assert models.calls == 3


def test_brain_cancel(tmp_path):
    ev = threading.Event()
    ev.set()
    brain = m.GeminiBrain(["k1"], "fake-model", m.Workspace(tmp_path),
                          client_factory=lambda key: pytest.fail("must not call Gemini"))
    with pytest.raises(m.Cancelled):
        brain.reply("hi", ev)


def test_mandate_is_appended(tmp_path, monkeypatch):
    f = tmp_path / "language.md"
    f.write_text("# Language seat\n\n## Owns\nWords.\n")
    monkeypatch.setattr(m, "SYSTEM_INSTRUCTION", "base")
    assert m.load_mandate(["--mandate", str(f)]).startswith("# Language seat")
    assert m.SYSTEM_INSTRUCTION.startswith("base") and "## Owns" in m.SYSTEM_INSTRUCTION
    monkeypatch.setattr(m, "SYSTEM_INSTRUCTION", "base")
    assert m.load_mandate(["--mandate", str(tmp_path / "missing.md")]) is None
    assert m.SYSTEM_INSTRUCTION == "base"


def test_project_env_files_found_one_level_down(tmp_path):
    (tmp_path / ".env").write_text("A=1")
    (tmp_path / "studio").mkdir()
    (tmp_path / "studio" / ".env").write_text("B=2")
    (tmp_path / "deep" / "x").mkdir(parents=True)
    (tmp_path / "deep" / "x" / ".env").write_text("C=3")
    files = m.project_env_files(tmp_path)
    assert {f.parent.name for f in files} == {tmp_path.name, "studio"}
    assert m.project_key_values(files) == {"1", "2"}
