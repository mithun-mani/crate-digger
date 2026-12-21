"""One background update at a time, with progress the page can poll."""

from __future__ import annotations

import sys
import threading

from .. import db, pipeline


class Job:
    def __init__(self, db_path, config):
        self.db_path = db_path
        self.config = config
        self._lock = threading.Lock()
        self._state = {"running": False, "messages": [], "error": None}
        self.thread: threading.Thread | None = None

    def status(self) -> dict:
        with self._lock:
            return {**self._state, "messages": list(self._state["messages"])}

    def start(self, steps: list[str], folder: str | None = None) -> None:
        unknown = set(steps) - set(pipeline.DEFAULT_LIMITS)
        if unknown or not (steps or folder):
            raise ValueError("Nothing valid to run")
        with self._lock:
            if self._state["running"]:
                raise ValueError("An update is already running")
            self._state = {"running": True, "messages": [], "error": None}
        self.thread = threading.Thread(target=self._run, args=(steps, folder), daemon=True)
        self.thread.start()

    def _say(self, message: str) -> None:
        with self._lock:
            self._state["messages"] = (self._state["messages"] + [message])[-12:]

    def _run(self, steps, folder) -> None:
        conn, error = None, None
        try:
            conn = db.connect(self.db_path)
            if folder:
                self._say("Importing your history")
                self._say(pipeline.import_history(conn, folder))
            pipeline.run(conn, self.config, steps, self._say)
            self._say("Done")
        except Exception as problem:  # report it in the page, keep serving
            error = str(problem)
            print(f"Update failed: {problem!r}", file=sys.stderr)
        finally:
            if conn:
                conn.close()
            with self._lock:
                self._state["running"] = False
                self._state["error"] = error
