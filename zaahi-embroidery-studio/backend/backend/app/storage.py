"""On-disk project storage with retention cleanup.

Layout: DATA_DIR/projects/<uuid>/
  project.json   state (analysis, design size, edits, order, token hash)
  art.png        rasterized artwork      separation.png  color separation
  design.pes     last validated PES      result.json     last digitize result
"""
from __future__ import annotations

import json
import os
import re
import shutil
import threading
import time
import uuid

from fastapi import HTTPException

from .config import settings

_locks: dict[str, threading.Lock] = {}
_locks_guard = threading.Lock()
_ID = re.compile(r"^[0-9a-f]{32}$")


def root() -> str:
    p = os.path.join(settings.DATA_DIR, "projects")
    os.makedirs(p, exist_ok=True)
    return p


def lock_for(pid: str) -> threading.Lock:
    with _locks_guard:
        return _locks.setdefault(pid, threading.Lock())


def new_id() -> str:
    return uuid.uuid4().hex


def path(pid: str, name: str = "") -> str:
    if not _ID.match(pid or ""):
        raise HTTPException(404, "Project not found.")
    if name and (os.sep in name or name.startswith(".")):
        raise HTTPException(400, "Bad file name.")
    return os.path.join(root(), pid, name) if name else os.path.join(root(), pid)


def create(pid: str, state: dict) -> None:
    os.makedirs(path(pid), mode=0o700, exist_ok=False)
    save(pid, state)


def load(pid: str) -> dict:
    p = path(pid, "project.json")
    if not os.path.exists(p):
        raise HTTPException(404, "Project not found.")
    with open(p, "r", encoding="utf-8") as f:
        return json.load(f)


def save(pid: str, state: dict) -> None:
    state["updated"] = time.time()
    p = path(pid, "project.json")
    tmp = p + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(state, f)
    os.replace(tmp, p)


def write_bytes(pid: str, name: str, data: bytes) -> None:
    with open(path(pid, name), "wb") as f:
        f.write(data)


def read_bytes(pid: str, name: str) -> bytes:
    p = path(pid, name)
    if not os.path.exists(p):
        raise HTTPException(404, "File not found.")
    with open(p, "rb") as f:
        return f.read()


def delete(pid: str) -> None:
    shutil.rmtree(path(pid), ignore_errors=True)


def cleanup_once() -> int:
    now, removed = time.time(), 0
    for pid in os.listdir(root()):
        pj = os.path.join(root(), pid, "project.json")
        try:
            with open(pj, "r", encoding="utf-8") as f:
                st = json.load(f)
            age = now - st.get("updated", 0)
            limit = settings.SAVED_RETENTION_DAYS * 86400 if st.get("saved") else settings.RETENTION_HOURS * 3600
            if age > limit:
                shutil.rmtree(os.path.join(root(), pid), ignore_errors=True)
                removed += 1
        except FileNotFoundError:
            d = os.path.join(root(), pid)
            if os.path.isdir(d) and now - os.path.getmtime(d) > 3600:
                shutil.rmtree(d, ignore_errors=True)
        except Exception:
            continue
    return removed


def start_cleanup_thread(interval_s: int = 900) -> None:
    def loop():
        while True:
            try:
                cleanup_once()
            except Exception:
                pass
            time.sleep(interval_s)
    threading.Thread(target=loop, daemon=True, name="zes-cleanup").start()
