"""Supervise the HTTP server and durable notification dispatcher together.

Both inherit the App's existing service credentials. If either process exits,
stop its sibling and exit so the container restart policy recovers both.
"""
import signal
import subprocess
import sys
import time
from threading import Event


def main():
    stopping = Event()
    for sig in (signal.SIGTERM, signal.SIGINT):
        signal.signal(sig, lambda *_args: stopping.set())
    children = []
    code = 0
    try:
        commands = [
            ["gunicorn", "mj_backend.wsgi:application", "--bind", "0.0.0.0:8000", "--workers", "3", "--timeout", "120"],
            [sys.executable, "manage.py", "dispatch_feedback_notifications"],
        ]
        for command in commands:
            children.append(subprocess.Popen(command, start_new_session=True))
        while not stopping.wait(0.5):
            if any(child.poll() is not None for child in children):
                code = 1
                break
    finally:
        for child in children:
            if child.poll() is None:
                child.terminate()
        deadline = time.monotonic() + 25
        for child in children:
            try:
                child.wait(timeout=max(0.1, deadline - time.monotonic()))
            except subprocess.TimeoutExpired:
                child.kill()
                child.wait()
    return code


if __name__ == "__main__":
    raise SystemExit(main())
