#!/usr/bin/env python3
"""
Śabdavidyā (སྒྲ་རིག་པ།) — Cross-Platform Launcher & Setup Tool (Windows · macOS · Linux)

Usage:
  python sabdavidya.py                 # Auto-setup .venv if needed, run server in foreground
  python sabdavidya.py run --open      # Run server in foreground and open browser automatically
  python sabdavidya.py start [--open]  # Start server in background (writes logs/server.pid & server.log)
  python sabdavidya.py stop            # Stop background server
  python sabdavidya.py restart         # Restart background server
  python sabdavidya.py status          # Show server status
  python sabdavidya.py setup           # Create .venv and install runtime dependencies
  python sabdavidya.py setup --builder # Also install optional MDX dictionary builder dependencies
"""

from __future__ import annotations

import argparse
import os
import platform
import signal
import subprocess
import sys
import time
import urllib.request
import webbrowser
from pathlib import Path

for _s in (sys.stdout, sys.stderr):
    if hasattr(_s, "reconfigure"):
        try:
            _s.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass

APP_DIR = Path(__file__).resolve().parent
VENV_DIR = APP_DIR / ".venv"
LOG_DIR = APP_DIR / "logs"
PID_FILE = LOG_DIR / "server.pid"
LOG_FILE = LOG_DIR / "server.log"
REQ_FILE = APP_DIR / "requirements.txt"
REQ_BUILD_FILE = APP_DIR / "requirements-build.txt"

IS_WINDOWS = platform.system() == "Windows"


def venv_python() -> Path:
    if IS_WINDOWS:
        return VENV_DIR / "Scripts" / "python.exe"
    py3 = VENV_DIR / "bin" / "python3"
    return py3 if py3.exists() else (VENV_DIR / "bin" / "python")


def ensure_venv(with_builder: bool = False, force_install: bool = False) -> Path:
    py = venv_python()
    created = False
    if not py.exists():
        print(f"[Setup] Creating virtual environment in {VENV_DIR} ...")
        subprocess.run([sys.executable, "-m", "venv", str(VENV_DIR)], check=True)
        py = venv_python()
        created = True

    if created or force_install:
        print("[Setup] Installing runtime dependencies from requirements.txt ...")
        subprocess.run([str(py), "-m", "pip", "install", "--upgrade", "pip"], check=False)
        subprocess.run([str(py), "-m", "pip", "install", "-r", str(REQ_FILE)], check=True)

    if with_builder and REQ_BUILD_FILE.exists():
        print("[Setup] Installing dictionary builder dependencies from requirements-build.txt ...")
        subprocess.run([str(py), "-m", "pip", "install", "-r", str(REQ_BUILD_FILE)], check=True)

    return py


def read_pid() -> int | None:
    if not PID_FILE.exists():
        return None
    try:
        return int(PID_FILE.read_text(encoding="utf-8").strip())
    except Exception:
        return None


def is_pid_alive(pid: int | None) -> bool:
    if not pid or pid <= 0:
        return False
    if IS_WINDOWS:
        try:
            res = subprocess.run(
                ["tasklist", "/FI", f"PID eq {pid}", "/NH"],
                capture_output=True,
                text=True,
                check=False,
            )
            return str(pid) in (res.stdout or "")
        except Exception:
            return False
    try:
        os.kill(pid, 0)
        return True
    except OSError:
        return False


def wait_for_http(host: str, port: int, timeout: float = 12.0) -> bool:
    url = f"http://{host}:{port}/api/status"
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            with urllib.request.urlopen(url, timeout=1.5) as resp:
                if resp.status == 200:
                    return True
        except Exception:
            time.sleep(0.3)
    return False


def stop_server() -> None:
    pid = read_pid()
    if not is_pid_alive(pid):
        PID_FILE.unlink(missing_ok=True)
        print("Śabdavidyā is not running.")
        return

    assert pid is not None
    print(f"Stopping Śabdavidyā (PID {pid}) ...")
    try:
        if IS_WINDOWS:
            subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"], capture_output=True, check=False)
        else:
            os.kill(pid, signal.SIGTERM)
            for _ in range(25):
                if not is_pid_alive(pid):
                    break
                time.sleep(0.2)
            if is_pid_alive(pid):
                os.kill(pid, signal.SIGKILL)
    finally:
        PID_FILE.unlink(missing_ok=True)
    print("Stopped.")


def start_background(host: str, port: int, open_browser: bool = False) -> None:
    pid = read_pid()
    if is_pid_alive(pid):
        url = f"http://{host}:{port}"
        print(f"Śabdavidyā is already running (PID {pid}) -> {url}")
        if open_browser:
            webbrowser.open(url)
        return

    py = ensure_venv()
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    log_fp = open(LOG_FILE, "ab")
    cmd = [str(py), "-m", "uvicorn", "server.main:app", "--host", host, "--port", str(port)]

    kwargs: dict = {
        "cwd": str(APP_DIR),
        "stdin": subprocess.DEVNULL,
        "stdout": log_fp,
        "stderr": subprocess.STDOUT,
    }
    if IS_WINDOWS:
        flags = getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
        kwargs["creationflags"] = flags
    else:
        kwargs["start_new_session"] = True

    proc = subprocess.Popen(cmd, **kwargs)
    PID_FILE.write_text(str(proc.pid), encoding="utf-8")

    url = f"http://{host}:{port}"
    if wait_for_http(host, port, timeout=12.0):
        print(f"Started Śabdavidyā in background (PID {proc.pid}) -> {url}")
        if open_browser:
            webbrowser.open(url)
    elif is_pid_alive(proc.pid):
        print(f"Started Śabdavidyā (PID {proc.pid}) -> {url} (still warming up; check {LOG_FILE})")
        if open_browser:
            webbrowser.open(url)
    else:
        PID_FILE.unlink(missing_ok=True)
        print(f"Failed to start Śabdavidyā. Check log: {LOG_FILE}")
        sys.exit(1)


def run_foreground(host: str, port: int, open_browser: bool = False, reload_mode: bool = False) -> None:
    py = ensure_venv()
    url = f"http://{host}:{port}"
    print(f"Starting Śabdavidyā at {url}  (Press Ctrl+C to stop)")

    if open_browser:
        import threading

        def _open_when_ready() -> None:
            if wait_for_http(host, port, timeout=15.0):
                webbrowser.open(url)

        threading.Thread(target=_open_when_ready, daemon=True).start()

    cmd = [str(py), "-m", "uvicorn", "server.main:app", "--host", host, "--port", str(port)]
    if reload_mode:
        cmd.append("--reload")
    try:
        subprocess.run(cmd, cwd=str(APP_DIR), check=True)
    except KeyboardInterrupt:
        print("\nStopped Śabdavidyā.")


def show_status(host: str, port: int) -> None:
    pid = read_pid()
    url = f"http://{host}:{port}"
    if is_pid_alive(pid):
        print(f"Running (PID {pid}) -> {url}")
    elif wait_for_http(host, port, timeout=1.0):
        print(f"Running (foreground / external PID) -> {url}")
    else:
        print("Stopped.")


def main() -> None:
    parser = argparse.ArgumentParser(description="Śabdavidyā Cross-Platform Launcher (Windows / macOS / Linux)")
    parser.add_argument(
        "action",
        nargs="?",
        default="run",
        choices=["run", "start", "stop", "restart", "status", "setup", "open"],
        help="Action to perform (default: run)",
    )
    parser.add_argument("--host", default=os.getenv("HOST", "127.0.0.1"), help="Bind host (default: 127.0.0.1)")
    parser.add_argument("--port", type=int, default=int(os.getenv("PORT", "3189")), help="Bind port (default: 3189)")
    parser.add_argument("--open", dest="open_browser", action="store_true", help="Open web browser automatically")
    parser.add_argument("--reload", action="store_true", help="Enable auto-reload (development)")
    parser.add_argument("--builder", action="store_true", help="Also install optional MDX dictionary builder packages")
    args = parser.parse_args()

    if args.action == "setup":
        ensure_venv(with_builder=args.builder, force_install=True)
        print("✓ Setup complete. Launch with: python sabdavidya.py run --open")
    elif args.action == "start":
        start_background(args.host, args.port, open_browser=args.open_browser)
    elif args.action == "stop":
        stop_server()
    elif args.action == "restart":
        stop_server()
        time.sleep(0.8)
        start_background(args.host, args.port, open_browser=args.open_browser)
    elif args.action == "status":
        show_status(args.host, args.port)
    elif args.action == "open":
        webbrowser.open(f"http://{args.host}:{args.port}")
    else:
        run_foreground(args.host, args.port, open_browser=args.open_browser, reload_mode=args.reload)


if __name__ == "__main__":
    main()
