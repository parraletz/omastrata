#!/usr/bin/env python3
"""Fixed local Strata actions. No shell interpolation or downloaded code."""
import argparse
import contextlib
import fcntl
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request

HOME = Path.home()
STATE = Path(os.environ.get("XDG_STATE_HOME", HOME / ".local/state")) / "omarchy/strata"
STRATA = HOME / ".local/bin/strata"
HELPER = Path(__file__).resolve()
URL = "http://127.0.0.1:8080"
UNIT = "omarchy-strata"
MODELS = {
    "qwen": {
        "id": "qwen3.6-35b-a3b-ud-q4_k_xl",
        "preset": "qwen36-local",
        "args": ["--context", "64k", "--set", "kv=fp16", "--vision", "cpu"],
    },
    "inkling": {
        "id": "inkling-2-mini-sq-15",
        "preset": "prueba-local",
        "args": ["--context", "8k", "--vision", "off"],
    },
}


def identify(data):
    """Only recognise a single known Strata model, never trust a remote name."""
    rows = data.get("data", []) if isinstance(data, dict) else []
    if not isinstance(rows, list) or len(rows) != 1 or not isinstance(rows[0], dict):
        return ""
    row = rows[0]
    if row.get("owned_by") != "strata":
        return ""
    return next((key for key, spec in MODELS.items() if row.get("id") == spec["id"]), "")


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """Refuse redirects: the probe must never leave loopback."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise urllib.error.HTTPError(
            req.full_url, code, "Redirect refused: loopback-only probe", headers, fp
        )


def server():
    # Ignore proxy environment variables and refuse redirects for this
    # loopback-only probe. A redirect is treated as an unrecognized service.
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), _NoRedirect())
    try:
        with opener.open(URL + "/v1/models", timeout=2) as response:
            raw = response.read(65537)
        if len(raw) > 65536:
            return {"ready": False, "occupied": True, "model": ""}
        key = identify(json.loads(raw))
        return {"ready": bool(key), "occupied": True, "model": key}
    except (OSError, ValueError, urllib.error.URLError):
        try:
            with socket.create_connection(("127.0.0.1", 8080), timeout=0.3):
                occupied = True
        except OSError:
            occupied = False
        return {"ready": False, "occupied": occupied, "model": ""}


def write_state(value):
    STATE.mkdir(parents=True, exist_ok=True)
    value = dict(value, time=time.time())
    tmp = STATE / f"action.{os.getpid()}.tmp"
    tmp.write_text(json.dumps(value), encoding="utf-8")
    tmp.replace(STATE / "action.json")


def read_state():
    try:
        path = STATE / "action.json"
        if path.stat().st_size <= 4096:
            value = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(value, dict):
                return value
    except (OSError, ValueError):
        pass
    return {}


@contextlib.contextmanager
def action_lock():
    STATE.mkdir(parents=True, exist_ok=True)
    with (STATE / "action.lock").open("a") as handle:
        fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield


def busy():
    try:
        with action_lock():
            return False
    except BlockingIOError:
        return True


def active_phase(action):
    phase = action.get("phase") if isinstance(action, dict) else ""
    if phase not in ("starting", "stopping"):
        return ""
    try:
        age = time.time() - float(action.get("time") or 0)
    except (TypeError, ValueError):
        return ""
    return phase if 0 <= age <= 1800 else ""


def status():
    result = server()
    action = read_state()
    phase = active_phase(action)
    result["busy"] = busy() or bool(phase)
    result["phase"] = phase
    result["failed"] = action.get("failed") is True and not result["busy"]
    try:
        out = subprocess.run(
            ["nvidia-smi", "--query-gpu=memory.used,memory.total",
             "--format=csv,noheader,nounits"],
            capture_output=True, text=True, timeout=3, check=True,
        ).stdout.splitlines()[0]
        used, total = [int(n.strip()) for n in out.split(",")]
        if 0 <= used <= total <= 1048576:
            result.update(gpuUsed=used / 1024, gpuTotal=total / 1024)
    except (OSError, ValueError, IndexError, subprocess.SubprocessError):
        pass
    try:
        for line in Path("/proc/meminfo").read_text().splitlines():
            if line.startswith("MemAvailable:"):
                result["ramFree"] = int(line.split()[1]) / 1048576
                break
    except (OSError, ValueError):
        pass
    return result


def apply(action, target, confirmed):
    with action_lock():
        write_state({"phase": "stopping" if action == "stop" else "starting"})
        try:
            current = server()
            if current["occupied"] and not current["ready"]:
                raise RuntimeError("Port 8080 is not serving a recognised Strata model; nothing stopped.")
            switching = current["ready"] and (action == "stop" or current["model"] != target)
            if switching and not confirmed:
                raise RuntimeError("Stopping or switching a loaded model requires confirmation.")
            if action == "start" and current["ready"] and current["model"] == target:
                raise RuntimeError("That model is already serving.")
            if action == "stop" and not current["ready"]:
                raise RuntimeError("No model is serving.")
            with (STATE / "operation.log").open("w", encoding="utf-8") as log:
                def run(args):
                    subprocess.run([str(STRATA), "launch", *args],
                                   stdout=log, stderr=subprocess.STDOUT,
                                   stdin=subprocess.DEVNULL, timeout=780, check=True)
                if switching:
                    run(["--stop", "--preset", MODELS[current["model"]]["preset"]])
                if action == "start":
                    spec = MODELS[target]
                    run(["--preset", spec["preset"], *spec["args"], "--parallel", "1",
                         "--access", "local", "--port", "8080", "--yes", "--no-tui"])
                    if server()["model"] != target:
                        raise RuntimeError("Strata returned without serving the requested model.")
                elif server()["ready"]:
                    raise RuntimeError("The model is still serving after stop.")
            write_state({"phase": "idle", "failed": False})
        except Exception as exc:
            with (STATE / "operation.log").open("a", encoding="utf-8") as log:
                log.write(f"\nOperation failed: {exc}\n")
            write_state({"phase": "idle", "failed": True})
            raise


def request(action, target, confirmed):
    """A transient user unit survives popup close or shell plugin reload."""
    if busy():
        raise RuntimeError("Another Strata operation is already running.")
    write_state({"phase": "stopping" if action == "stop" else "starting"})
    # The running server keeps its unit's cgroup alive, so a fixed name could
    # never be reused. A unique name per action is collected once it empties.
    unit = f"{UNIT}-{int(time.time())}-{os.urandom(3).hex()}"
    command = [
        "systemd-run", "--user", "--collect", "--quiet",
        f"--unit={unit}", "--property=RuntimeMaxSec=1800",
        "--property=KillMode=process",
        sys.executable, str(HELPER), "apply", action,
    ]
    if target:
        command += [target]
    if confirmed:
        command += ["--confirmed"]
    try:
        subprocess.run(command, capture_output=True, text=True, timeout=10, check=True)
    except Exception as exc:
        with (STATE / "operation.log").open("a", encoding="utf-8") as log:
            log.write(f"\nCould not start the operation unit: {exc}\n")
        write_state({"phase": "idle", "failed": True})
        raise
    return {"accepted": True}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("command", choices=["status", "request", "apply"])
    parser.add_argument("action", nargs="?", choices=["start", "stop"])
    parser.add_argument("target", nargs="?", choices=list(MODELS))
    parser.add_argument("--confirmed", action="store_true")
    args = parser.parse_args()
    if args.command == "status":
        result = status()
    else:
        if not args.action or (args.action == "start" and not args.target):
            parser.error("start requires a model; stop requires an action")
        if args.command == "request":
            result = request(args.action, args.target, args.confirmed)
        else:
            apply(args.action, args.target, args.confirmed)
            result = {"ok": True}
    print(json.dumps(result))


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print(json.dumps({"ok": False, "error": str(exc)[:1000]}))
        sys.exit(1)
