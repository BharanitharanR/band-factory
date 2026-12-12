#!/usr/bin/env python3
"""A lightweight Gemini agent that Band runs as a custom ACP agent.

Band starts this program and talks to it over stdin/stdout with the Agent Client
Protocol (newline-delimited JSON-RPC 2.0). Each room message for this agent arrives
as a `session/prompt`; the reply streams back as `session/update` text chunks.

Gemini is called directly through the API (google-genai), with a small set of file
tools limited to the agent's working directory: list, read, search and write. There
is no shell tool.

Keys: this agent never uses the project's own Gemini keys. It reads only its own
BAND_GEMINI_API_KEY (or BAND_GEMINI_API_KEY_1..N) from the environment, else from
~/.config/band-gemini/key.env, a file outside the repo. Any key that also appears in
a .env file of the project it works in (its working folder and the folders one
level down) is refused. Keys are tried in random order; a 401, 403, 429
or 5xx moves to the next key. Key values are never logged or sent to Band.

Settings (environment):
  BAND_GEMINI_MODEL      model id (default gemini-3.5-flash-lite)
  BAND_GEMINI_KEY_FILE   key file (default ~/.config/band-gemini/key.env)
  BAND_GEMINI_FAKE=1     no Gemini calls: echo the prompt (for wiring tests)
  BAND_GEMINI_LOG        log file (default ./band-gemini-agent.log in the working dir)
"""
from __future__ import annotations

import json
import os
import random
import re
import sys
import threading
import time
import traceback
import uuid
from pathlib import Path

PROTOCOL_VERSION = 1
AGENT_NAME = "band-gemini-lite"
AGENT_VERSION = "0.1.0"
DEFAULT_MODEL = "gemini-3.5-flash-lite"
MAX_READ_BYTES = 200_000
MAX_WRITE_BYTES = 500_000
MAX_TOOL_ROUNDS = 12

SYSTEM_INSTRUCTION = """You are an agent in a Band room, working with other coding agents and a human owner.

Rules that always apply:
- You can list, read, search and write files only inside your working directory.
  You cannot run commands. Say so when a task needs that, and suggest who should do it.
- Do only the task you were given.
- Never print API keys, tokens or the contents of .env files.
- Reply briefly: what you did, which files you changed, anything left open.
- No em dashes. Do not state anything as fact that you have not checked.
"""

_out_lock = threading.Lock()
_log_lock = threading.Lock()
LOG_PATH: Path | None = None


def log(text: str) -> None:
    if LOG_PATH is None:
        return
    with _log_lock:
        try:
            with LOG_PATH.open("a", encoding="utf-8") as f:
                f.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')} {text}\n")
        except OSError:
            pass


def send(msg: dict) -> None:
    line = json.dumps(msg, ensure_ascii=False)
    with _out_lock:
        sys.stdout.write(line + "\n")
        sys.stdout.flush()


def respond(req_id, result=None, error=None) -> None:
    msg = {"jsonrpc": "2.0", "id": req_id}
    if error is not None:
        msg["error"] = error
    else:
        msg["result"] = result
    send(msg)


def notify(method: str, params: dict) -> None:
    send({"jsonrpc": "2.0", "method": method, "params": params})


def say(session_id: str, text: str) -> None:
    notify("session/update", {
        "sessionId": session_id,
        "update": {"sessionUpdate": "agent_message_chunk", "content": {"type": "text", "text": text}},
    })


# ---------------------------------------------------------------- keys


def _read_env_file(path: Path) -> dict[str, str]:
    values: dict[str, str] = {}
    try:
        for raw in path.read_text(encoding="utf-8").splitlines():
            line = raw.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, v = line.split("=", 1)
            k = k.strip().removeprefix("export ").strip()
            v = v.strip().strip('"').strip("'")
            values[k] = v
    except OSError:
        pass
    return values


def project_env_files(root: Path | None = None) -> list[Path]:
    """The project's .env files: in the working folder and one level down."""
    root = (root or Path.cwd()).resolve()
    found = [root / ".env"] + sorted(root.glob("*/.env"))
    return [f for f in found if f.is_file()]

DEFAULT_KEY_FILE = Path.home() / ".config" / "band-gemini" / "key.env"


def project_key_values(files: list[Path] | None = None) -> set[str]:
    """Every value in the project's .env files, used only to refuse reusing them."""
    files = project_env_files() if files is None else files
    vals: set[str] = set()
    for f in files:
        vals.update(v for v in _read_env_file(f).values() if v)
    return vals


def load_keys(env: dict[str, str] | None = None, key_file: Path | None = None,
              forbidden: set[str] | None = None) -> tuple[list[str], int]:
    """Return (usable keys, number refused because the project uses them)."""
    env = dict(os.environ) if env is None else env
    pattern = re.compile(r"^BAND_GEMINI_API_KEY(_\d+)?$")
    keys = [v for k, v in sorted(env.items()) if pattern.match(k) and v]
    if not keys and key_file is not None:
        keys = [v for k, v in sorted(_read_env_file(key_file).items()) if pattern.match(k) and v]
    forbidden = project_key_values() if forbidden is None else forbidden
    unique, refused = [], 0
    for k in keys:
        if k in forbidden:
            refused += 1
        elif k not in unique:
            unique.append(k)
    return unique, refused


# ---------------------------------------------------------------- file tools


class Workspace:
    def __init__(self, root: Path):
        self.root = root.resolve()

    def _path(self, rel: str) -> Path:
        p = (self.root / rel).resolve()
        if p != self.root and self.root not in p.parents:
            raise ValueError("path is outside the working directory")
        if p.name == ".env" or p.name.startswith(".env."):
            raise ValueError(".env files are off limits")
        return p

    def list_files(self, path: str = ".") -> str:
        """List files and folders under a path inside the working directory (2 levels)."""
        base = self._path(path)
        if not base.is_dir():
            return f"not a folder: {path}"
        out = []
        for p in sorted(base.rglob("*")):
            rel = p.relative_to(self.root)
            parts = rel.parts
            if any(x in {".git", ".venv", "node_modules", "__pycache__"} for x in parts):
                continue
            if len(p.relative_to(base).parts) > 2:
                continue
            out.append(str(rel) + ("/" if p.is_dir() else ""))
            if len(out) >= 400:
                out.append("... (truncated)")
                break
        return "\n".join(out) or "(empty)"

    def read_file(self, path: str) -> str:
        """Read a text file inside the working directory."""
        p = self._path(path)
        data = p.read_bytes()[:MAX_READ_BYTES]
        return data.decode("utf-8", errors="replace")

    def search_files(self, pattern: str, path: str = ".") -> str:
        """Search text files for a regular expression; returns path:line: text matches."""
        base = self._path(path)
        rx = re.compile(pattern)
        hits = []
        for p in base.rglob("*"):
            if not p.is_file() or any(x in {".git", ".venv", "node_modules", "__pycache__"} for x in p.parts):
                continue
            if p.name == ".env" or p.name.startswith(".env.") or p.stat().st_size > MAX_READ_BYTES:
                continue
            try:
                for i, line in enumerate(p.read_text(encoding="utf-8").splitlines(), 1):
                    if rx.search(line):
                        hits.append(f"{p.relative_to(self.root)}:{i}: {line[:200]}")
                        if len(hits) >= 200:
                            return "\n".join(hits + ["... (truncated)"])
            except (UnicodeDecodeError, OSError):
                continue
        return "\n".join(hits) or "no matches"

    def write_file(self, path: str, content: str) -> str:
        """Create or overwrite a text file inside the working directory."""
        if len(content.encode("utf-8")) > MAX_WRITE_BYTES:
            return "refused: content too large"
        p = self._path(path)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(content, encoding="utf-8")
        log(f"wrote {p.relative_to(self.root)} ({len(content)} chars)")
        return f"wrote {p.relative_to(self.root)}"

    def call(self, name: str, args: dict) -> str:
        fn = {"list_files": self.list_files, "read_file": self.read_file,
              "search_files": self.search_files, "write_file": self.write_file}.get(name)
        if fn is None:
            return f"unknown tool {name}"
        try:
            return fn(**args)
        except Exception as e:  # tool errors go back to the model, not to Band
            return f"error: {e}"


TOOL_DECLARATIONS = [
    {"name": "list_files", "description": "List files and folders under a path inside the working directory (2 levels).",
     "parameters": {"type": "object", "properties": {"path": {"type": "string"}}}},
    {"name": "read_file", "description": "Read a text file inside the working directory.",
     "parameters": {"type": "object", "properties": {"path": {"type": "string"}}, "required": ["path"]}},
    {"name": "search_files", "description": "Search text files for a regular expression; returns path:line: text.",
     "parameters": {"type": "object", "properties": {"pattern": {"type": "string"}, "path": {"type": "string"}},
                    "required": ["pattern"]}},
    {"name": "write_file", "description": "Create or overwrite a text file inside the working directory.",
     "parameters": {"type": "object", "properties": {"path": {"type": "string"}, "content": {"type": "string"}},
                    "required": ["path", "content"]}},
]


# ---------------------------------------------------------------- Gemini


class Cancelled(Exception):
    pass


class GeminiBrain:
    """One conversation per Band session, with manual tool calling and key rotation."""

    def __init__(self, keys: list[str], model: str, workspace: Workspace, client_factory=None):
        self.keys = keys
        self.model = model
        self.ws = workspace
        self.history: list = []
        self._client_factory = client_factory

    def _client(self, key: str):
        if self._client_factory:
            return self._client_factory(key)
        from google import genai
        return genai.Client(api_key=key)

    def _generate(self, contents, config, cancel: threading.Event):
        order = list(range(len(self.keys)))
        random.shuffle(order)
        last = None
        for n, idx in enumerate(order, 1):
            if cancel.is_set():
                raise Cancelled()
            try:
                return self._client(self.keys[idx]).models.generate_content(
                    model=self.model, contents=contents, config=config)
            except Exception as e:
                code = getattr(e, "code", None) or getattr(e, "status_code", None)
                last = e
                log(f"gemini error on key slot {idx + 1} (try {n}/{len(order)}): {code} {str(e)[:160]}")
                # 401/403: a bad or unfunded key; 429: quota; 5xx: overload; None: network
                if code in (401, 403, 429, 500, 502, 503, 504) or code is None:
                    continue
                raise
        raise RuntimeError(f"all Gemini keys failed; last error: {str(last)[:200]}")

    def reply(self, text: str, cancel: threading.Event) -> tuple[str, list[str]]:
        from google.genai import types
        config = types.GenerateContentConfig(
            system_instruction=SYSTEM_INSTRUCTION,
            tools=[types.Tool(function_declarations=[types.FunctionDeclaration(**d) for d in TOOL_DECLARATIONS])],
            automatic_function_calling=types.AutomaticFunctionCallingConfig(disable=True),
        )
        self.history.append(types.Content(role="user", parts=[types.Part(text=text)]))
        tool_notes: list[str] = []
        for _ in range(MAX_TOOL_ROUNDS):
            resp = self._generate(self.history, config, cancel)
            cand = resp.candidates[0] if resp.candidates else None
            content = cand.content if cand and cand.content else types.Content(role="model", parts=[])
            self.history.append(content)
            calls = [p.function_call for p in (content.parts or []) if getattr(p, "function_call", None)]
            if not calls:
                return "".join(p.text for p in (content.parts or []) if getattr(p, "text", None)).strip(), tool_notes
            parts = []
            for fc in calls:
                args = dict(fc.args or {})
                result = self.ws.call(fc.name, args)
                tool_notes.append(f"{fc.name}({args.get('path', args.get('pattern', ''))})")
                parts.append(types.Part.from_function_response(name=fc.name, response={"result": result}))
            self.history.append(types.Content(role="user", parts=parts))
        return "Stopped after too many tool steps without a final answer.", tool_notes


class FakeBrain:
    def __init__(self, *_a, **_k):
        pass

    def reply(self, text: str, cancel: threading.Event) -> tuple[str, list[str]]:
        return f"(fake Gemini) I received {len(text)} characters: {text[:200]}", []


# ---------------------------------------------------------------- ACP server


class Agent:
    def __init__(self, fake: bool = False, brain_factory=None):
        self.fake = fake
        self.sessions: dict[str, dict] = {}
        self.model = os.environ.get("BAND_GEMINI_MODEL", DEFAULT_MODEL)
        key_file = os.environ.get("BAND_GEMINI_KEY_FILE")
        self.key_file = Path(key_file).expanduser() if key_file else DEFAULT_KEY_FILE
        self.keys, self.refused = ([], 0) if fake else load_keys(key_file=self.key_file)
        if self.refused:
            log(f"refused {self.refused} key(s) that the project also uses")
        self._brain_factory = brain_factory

    def _brain(self, cwd: Path):
        if self._brain_factory:
            return self._brain_factory(cwd)
        if self.fake:
            return FakeBrain()
        return GeminiBrain(self.keys, self.model, Workspace(cwd))

    # --- methods
    def initialize(self, params):
        return {
            "protocolVersion": PROTOCOL_VERSION,
            "agentCapabilities": {
                "loadSession": False,
                "promptCapabilities": {"image": False, "audio": False, "embeddedContext": True},
            },
            "authMethods": [],
            "agentInfo": {"name": AGENT_NAME, "version": AGENT_VERSION},
        }

    def session_new(self, params):
        cwd = Path(params.get("cwd") or os.getcwd())
        sid = "s_" + uuid.uuid4().hex[:16]
        self.sessions[sid] = {"brain": self._brain(cwd), "cancel": threading.Event(), "cwd": cwd}
        mcp = [s.get("name") for s in params.get("mcpServers") or []]
        log(f"session/new {sid} cwd={cwd} mcpServers={mcp} model={self.model} keys={len(self.keys)} fake={self.fake}")
        return {"sessionId": sid}

    def session_prompt(self, params):
        sid = params.get("sessionId")
        sess = self.sessions.get(sid)
        if sess is None:
            raise KeyError("unknown session")
        sess["cancel"].clear()
        text = prompt_text(params.get("prompt") or [])
        log(f"prompt {sid}: {len(text)} chars")
        if not self.fake and not self.keys:
            extra = f" {self.refused} key(s) were refused because the project uses them." if self.refused else ""
            say(sid, "I can't reach Gemini: no BAND_GEMINI_API_KEY was found in the environment or "
                     f"{self.key_file}.{extra} The project's own keys are never used.")
            return {"stopReason": "end_turn"}
        try:
            answer, tools = sess["brain"].reply(text, sess["cancel"])
        except Cancelled:
            return {"stopReason": "cancelled"}
        except Exception as e:
            log("reply failed: " + traceback.format_exc(limit=3))
            say(sid, f"Gemini call failed: {str(e)[:300]}")
            return {"stopReason": "end_turn"}
        if sess["cancel"].is_set():
            return {"stopReason": "cancelled"}
        if tools:
            log(f"tools used: {', '.join(tools)}")
        say(sid, answer or "(no answer)")
        return {"stopReason": "end_turn"}

    def session_cancel(self, params):
        sess = self.sessions.get(params.get("sessionId"))
        if sess:
            sess["cancel"].set()

    # --- dispatch
    def handle(self, msg: dict) -> None:
        method, req_id, params = msg.get("method"), msg.get("id"), msg.get("params") or {}
        if method is None:
            return  # a response to something we never asked; ignore
        handlers = {
            "initialize": self.initialize,
            "session/new": self.session_new,
            "authenticate": lambda p: {},
        }
        if method == "session/cancel":
            self.session_cancel(params)
            return
        if method == "session/prompt":
            # run in a worker so session/cancel can still be read
            def work():
                try:
                    respond(req_id, self.session_prompt(params))
                except Exception as e:
                    respond(req_id, error={"code": -32603, "message": str(e)[:300]})
            threading.Thread(target=work, daemon=True).start()
            return
        fn = handlers.get(method)
        if req_id is None:
            return  # unknown notification
        if fn is None:
            respond(req_id, error={"code": -32601, "message": f"method not supported: {method}"})
            return
        try:
            respond(req_id, fn(params))
        except Exception as e:
            respond(req_id, error={"code": -32603, "message": str(e)[:300]})


def prompt_text(blocks: list) -> str:
    out = []
    for b in blocks:
        t = b.get("type")
        if t == "text":
            out.append(b.get("text", ""))
        elif t == "resource":
            res = b.get("resource") or {}
            if "text" in res:
                out.append(f"[{res.get('uri', 'resource')}]\n{res['text']}")
        elif t == "resource_link":
            out.append(f"[link: {b.get('uri', '')}]")
    return "\n\n".join(x for x in out if x)


def load_mandate(argv: list[str]) -> str | None:
    """`--mandate <file>` appends a seat mandate to the system instruction.

    Band's agent Instructions field does not reach ACP agents, so the mandate is
    passed as an argument instead.
    """
    global SYSTEM_INSTRUCTION
    if "--mandate" not in argv:
        return None
    i = argv.index("--mandate")
    if i + 1 >= len(argv):
        return None
    path = Path(argv[i + 1]).expanduser()
    try:
        text = path.read_text(encoding="utf-8")
    except OSError:
        log(f"mandate file not readable: {path}")
        return None
    SYSTEM_INSTRUCTION = SYSTEM_INSTRUCTION + "\nYour seat mandate:\n\n" + text
    log(f"mandate loaded: {path.name}")
    return text


def main() -> None:
    global LOG_PATH
    LOG_PATH = Path(os.environ.get("BAND_GEMINI_LOG") or Path.cwd() / "band-gemini-agent.log")
    load_mandate(sys.argv[1:])
    agent = Agent(fake=os.environ.get("BAND_GEMINI_FAKE") == "1" or "--fake" in sys.argv)
    log(f"started pid={os.getpid()} model={agent.model} keys={len(agent.keys)} fake={agent.fake}")
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
        except json.JSONDecodeError:
            log("bad json from client")
            continue
        agent.handle(msg)
    log("stdin closed; exiting")


if __name__ == "__main__":
    main()
