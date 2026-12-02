"""Bridge to the OpenCode background service — the reasoning layer.

Uses the same authenticated CLI the desktop app uses, so no API key and no
separate billing. Verified: free models return real answers at cost 0.

Contract: the brain may only narrate facts it is given. Keep prompts factual
and validate the output (see docs/BLUEPRINT.md section 8).
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import time
from pathlib import Path

from ..config import settings
from ..db import init_db


def find_cli() -> str:
    """Locate the OpenCode CLI without hardcoding a version."""
    if settings.opencode_cli:
        return settings.opencode_cli
    if env := os.environ.get("OPENCODE_CLI"):
        return env

    appdata = os.environ.get("APPDATA")
    if appdata:
        base = Path(appdata) / "ai.opencode.desktop" / "cli"
        if base.exists():
            candidates = sorted(
                base.glob("*/opencode-cli.exe"),
                key=lambda p: p.parent.name,
                reverse=True,
            )
            if candidates:
                return str(candidates[0])

    for name in ("opencode-cli", "opencode"):
        if found := shutil.which(name):
            return found
    raise FileNotFoundError("OpenCode CLI not found. Set SM_OPENCODE_CLI to opencode-cli.exe.")


def _log(
    task: str,
    model: str,
    session: str | None,
    cost: float,
    tin: int,
    tout: int,
    latency: float,
    ok: bool,
    note: str,
) -> None:
    try:
        con = init_db()
        try:
            con.execute(
                """
                INSERT INTO llm_usage
                    (task, model, session_id, cost_usd, input_tokens, output_tokens,
                     latency_s, ok, note)
                VALUES (?,?,?,?,?,?,?,?,?)
                """,
                [task, model, session, cost, tin, tout, latency, ok, note[:500]],
            )
        finally:
            con.close()
    except Exception as exc:  # noqa: BLE001 - usage logging must never block work
        print(f"[brain] usage log skipped: {exc}")


def run(
    prompt: str,
    *,
    model: str | None = None,
    session: str | None = None,
    task: str = "generic",
    timeout: int | None = None,
) -> dict:
    """One-shot call. Returns text, cost, tokens, session_id, ok."""
    cli = find_cli()
    model = model or settings.brain_model
    cmd = [cli, "run", "--format", "json", "--archived", "-m", model]
    if session:
        cmd += ["-s", session]
    cmd.append(prompt)

    started = time.time()
    try:
        proc = subprocess.run(
            cmd,
            check=False,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout or settings.brain_timeout_s,
            cwd=str(Path.cwd()),
        )
    except subprocess.TimeoutExpired as exc:
        latency = time.time() - started
        _log(task, model, session, 0.0, 0, 0, latency, False, "timeout")
        raise TimeoutError(f"brain timed out after {latency:.0f}s") from exc

    texts: list[str] = []
    cost = 0.0
    tin = tout = 0
    session_id = session
    for line in proc.stdout.splitlines():
        line = line.strip()
        if not line.startswith("{"):
            continue
        try:
            event = json.loads(line)
        except json.JSONDecodeError:
            continue
        kind = event.get("type")
        if kind == "step_start":
            session_id = event.get("sessionID") or session_id
        elif kind == "text":
            part = event.get("part") or {}
            if part.get("type") == "text" and part.get("text"):
                texts.append(part["text"])
        elif kind == "step_finish":
            part = event.get("part") or {}
            cost += float(part.get("cost") or 0)
            tokens = part.get("tokens") or {}
            tin += int(tokens.get("input") or 0)
            tout += int(tokens.get("output") or 0)

    text = "".join(texts).strip()
    ok = bool(text) and proc.returncode == 0
    latency = time.time() - started
    stderr = (proc.stderr or "")[-2000:]

    _log(task, model, session_id, cost, tin, tout, latency, ok, stderr or "ok")

    return {
        "text": text,
        "cost": cost,
        "tokens": {"input": tin, "output": tout},
        "session_id": session_id,
        "latency_s": round(latency, 2),
        "ok": ok,
        "returncode": proc.returncode,
        "stderr": stderr,
    }
