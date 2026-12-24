"""cube-hook: run by the Claude Code hooks (configured in ~/.claude/settings.json).

Port of Sources/CubeHook/main.swift. Claude Code starts it at each event and sends the
event as JSON on stdin. It updates ~/.cube-widget/sessions/<session_id>.json, which the
app watches (same format as the macOS and Fedora versions).

It must never disturb Claude Code: it prints nothing (some events add stdout to Claude's
context), always exits with code 0 (2 would block Claude), and ignores anything it does
not understand. Standard library only, `-I -S`: fast start, no user site-packages.
"""
import json
import os
import sys
from datetime import datetime, timezone

WAITING_TOOLS = ("AskUserQuestion", "ExitPlanMode")
MOVES_ON = ("UserPromptSubmit", "PreToolUse", "PostToolUse", "PostToolUseFailure", "Stop", "StopFailure",
            "SessionStart")


def iso(dt):
    return dt.strftime("%Y-%m-%dT%H:%M:%SZ")


def base_dir():
    custom = os.environ.get("CUBE_WIDGET_DIR")
    return custom if custom else os.path.join(os.path.expanduser("~"), ".cube-widget")


def as_string(value):
    """Task IDs come as strings ("1"), but accept numbers too."""
    if isinstance(value, str):
        return value
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return str(int(value)) if float(value).is_integer() else str(value)
    return None


def permission_detail(tool_input):
    """What a tool would do, in a few words: its command, file, address or pattern, or else
    its whole input (cut after 500 characters)."""
    for key in ("command", "file_path", "notebook_path", "url", "pattern", "path"):
        value = tool_input.get(key)
        if isinstance(value, str) and value:
            return value[:500]
    return json.dumps(tool_input, sort_keys=True, ensure_ascii=False, separators=(",", ":"))[:500]


def questions(tool_input):
    items = []
    for item in tool_input.get("questions") or []:
        if not isinstance(item, dict) or not isinstance(item.get("question"), str):
            continue
        options = [o["label"][:200] for o in item.get("options") or []
                   if isinstance(o, dict) and isinstance(o.get("label"), str)]
        header = item.get("header") if isinstance(item.get("header"), str) else None
        items.append({"question": item["question"][:500], "header": header, "options": options,
                      "multiSelect": bool(item.get("multiSelect", False))})
    return items or None


def processes():
    """pid -> (parent pid, program name) of every process."""
    import ctypes
    from ctypes import wintypes as W

    class Entry(ctypes.Structure):
        _fields_ = [("dwSize", W.DWORD), ("cntUsage", W.DWORD), ("pid", W.DWORD), ("heap", ctypes.c_size_t),
                    ("module", W.DWORD), ("threads", W.DWORD), ("parent", W.DWORD), ("priority", ctypes.c_long),
                    ("flags", W.DWORD), ("name", ctypes.c_wchar * 260)]
    k = ctypes.WinDLL("kernel32")
    k.CreateToolhelp32Snapshot.restype = W.HANDLE
    snapshot = W.HANDLE(k.CreateToolhelp32Snapshot(2, 0))
    entry, table = Entry(dwSize=ctypes.sizeof(Entry)), {}
    ok = k.Process32FirstW(snapshot, ctypes.byref(entry))
    while ok:
        table[entry.pid] = (entry.parent, entry.name)
        ok = k.Process32NextW(snapshot, ctypes.byref(entry))
    return table


def find_claude_process():
    """The Claude Code process: the first parent named claude.exe. None if not found: a wrong
    PID (e.g. a shell that exits right away) would make the app think the session ended."""
    table = processes()
    pid = os.getppid()
    for _ in range(12):
        if pid not in table:
            break
        parent, name = table[pid]
        if name.lower() == "claude.exe":
            return pid
        pid = parent
    return None


def lock_file(path):
    """One hook at a time; released when the process exits."""
    import msvcrt
    import time
    lock = os.open(path, os.O_CREAT | os.O_RDWR | os.O_BINARY, 0o644)
    for _ in range(400):   # 4 s at most
        try:
            msvcrt.locking(lock, msvcrt.LK_NBLCK, 1)
            return
        except OSError:
            time.sleep(0.01)


def replace(tmp, path):
    """Windows refuses to replace a file while the app reads it: try again for a moment."""
    import time
    for _ in range(100):
        try:
            return os.replace(tmp, path)
        except PermissionError:
            time.sleep(0.01)
    os.remove(tmp)


def main():
    try:
        event = json.loads(sys.stdin.buffer.read() or b"null")
    except (ValueError, OSError):
        return
    if not isinstance(event, dict):
        return
    session_id = event.get("session_id")
    # Only letters, digits, dashes and underscores: the ID becomes a file name.
    if not isinstance(session_id, str) or not session_id or not all(
            c.isascii() and (c.isalnum() or c in "-_") for c in session_id):
        return

    name = event.get("hook_event_name") or ""
    base = base_dir()
    sessions = os.path.join(base, "sessions")
    os.makedirs(sessions, exist_ok=True)
    path = os.path.join(sessions, session_id + ".json")

    # Several hooks can run at the same time (tools used in parallel): one at a time reads
    # and writes the files. The lock is released when the process exits.
    lock_file(os.path.join(base, ".lock"))

    if name == "SessionEnd":
        try:
            os.remove(path)
        except OSError:
            pass
        return

    now_dt = datetime.now(timezone.utc)
    now = iso(now_dt)
    transcript = event.get("transcript_path") if isinstance(event.get("transcript_path"), str) else None
    session = None
    try:
        with open(path, encoding="utf-8") as f:
            session = json.load(f)
        if not isinstance(session, dict) or "sessionID" not in session:
            session = None
    except (OSError, ValueError):
        session = None
    if session is None:
        started = now
        if name != "SessionStart" and transcript:
            # Hooks installed while the session was already running: the conversation file
            # was created when it started.
            try:
                st = os.stat(transcript)
                created = getattr(st, "st_birthtime", st.st_mtime)
                started = iso(datetime.fromtimestamp(created, timezone.utc))
            except OSError:
                pass
        session = {"version": 1, "sessionID": session_id, "cwd": event.get("cwd") or "",
                   "transcriptPath": transcript, "status": "done", "startedAt": started,
                   "updatedAt": now, "statusChangedAt": now, "tasks": []}

    def set_status(status):
        if session.get("status") != status:
            session["status"] = status
            session["statusChangedAt"] = now

    tool_name = event.get("tool_name") if isinstance(event.get("tool_name"), str) else "?"
    tool_input = event.get("tool_input") if isinstance(event.get("tool_input"), dict) else {}
    tool_response = event.get("tool_response") if isinstance(event.get("tool_response"), dict) else {}

    # Status
    if name == "PreToolUse" and tool_name in WAITING_TOOLS:
        set_status("waiting")
    elif name in ("UserPromptSubmit", "PreToolUse", "PostToolUse", "PostToolUseFailure"):
        set_status("working")
    elif name == "Stop":
        set_status("done")
        message = event.get("last_assistant_message")
        message = message.strip() if isinstance(message, str) else ""
        session["lastAnswer"] = {"excerpt": message[:4000], "at": now}
    elif name in ("StopFailure", "PermissionRequest"):
        set_status("waiting")
    elif name == "Notification":
        # `idle_prompt` (a minute after the end of an answer) changes nothing.
        if event.get("notification_type") in ("permission_prompt", "elicitation_dialog"):
            set_status("waiting")
    if name == "UserPromptSubmit":
        session["lastPromptAt"] = now

    # Tasks
    tasks = session.setdefault("tasks", [])

    def upsert(task_id, subject, status):
        for task in tasks:
            if task["id"] == task_id:
                if subject is not None:
                    task["subject"] = subject
                if status is not None:
                    task["status"] = status
                return
        tasks.append({"id": task_id, "subject": subject or "", "status": status or "pending"})

    def complete(task_id, subject):
        was_completed = any(t["id"] == task_id and t["status"] == "completed" for t in tasks)
        upsert(task_id, subject, "completed")
        if not was_completed:
            task = next(t for t in tasks if t["id"] == task_id)
            session["lastCompletedTask"] = {"id": task_id, "subject": task["subject"], "at": now}

    def text(value):
        return value if isinstance(value, str) else None

    if name == "TaskCreated":
        task_id = as_string(event.get("task_id"))
        if task_id:
            upsert(task_id, text(event.get("task_subject")), None)
    elif name == "TaskCompleted":
        task_id = as_string(event.get("task_id"))
        if task_id:
            complete(task_id, text(event.get("task_subject")))
    elif name == "PostToolUse":
        if tool_name == "TaskCreate":
            task = tool_response.get("task") if isinstance(tool_response.get("task"), dict) else {}
            task_id = as_string(task.get("id"))
            if task_id:
                upsert(task_id, text(tool_input.get("subject")) or text(task.get("subject")), None)
        elif tool_name == "TaskUpdate":
            task_id = as_string(tool_input.get("taskId"))
            if task_id:
                change = tool_response.get("statusChange") if isinstance(tool_response.get("statusChange"), dict) else {}
                status = text(change.get("to")) or text(tool_input.get("status"))
                if status == "deleted":
                    session["tasks"] = tasks = [t for t in tasks if t["id"] != task_id]
                elif status == "completed":
                    complete(task_id, text(tool_input.get("subject")))
                else:
                    upsert(task_id, text(tool_input.get("subject")), status)

    # Permission asked (a question also comes as a permission request: kept as a question)
    if name == "PermissionRequest" and tool_name == "AskUserQuestion":
        pass
    elif name == "PermissionRequest":
        description = tool_input.get("description")
        session["pendingPermission"] = {
            "tool": tool_name, "detail": permission_detail(tool_input),
            "description": description[:300] if isinstance(description, str) else None, "at": now}
    elif name in MOVES_ON:
        session.pop("pendingPermission", None)

    # Question asked
    if name == "PreToolUse" and tool_name == "AskUserQuestion":
        items = questions(tool_input)
        if items:
            session["pendingQuestion"] = {"items": items, "at": now}
        else:
            session.pop("pendingQuestion", None)
    elif name in MOVES_ON:
        session.pop("pendingQuestion", None)

    # Process
    if transcript:
        session["transcriptPath"] = transcript
    # A resumed session has a new process: SessionStart always looks again.
    if session.get("pid") is None or name == "SessionStart":
        session["pid"] = find_claude_process()
        # Windows has no tty: the Hub names each of its terminals with this variable.
        session["tty"] = os.environ.get("CUBE_HUB_TERMINAL") or None
    session["updatedAt"] = now

    # Written to a temporary file, then renamed: the app never reads a half-written file.
    tmp = f"{path}.{os.getpid()}.tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(session, f, ensure_ascii=False, indent=2, sort_keys=True)
    replace(tmp, path)


if __name__ == "__main__":
    try:
        sys.stdout = open(os.devnull, "w")
        main()
    except Exception:
        pass
    os._exit(0)
