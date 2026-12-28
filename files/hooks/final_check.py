"""Codex hook. Stay quiet while waiting for the user and skip the short path.
Remind the assistant to review full-path tasks and changes made without a plan.
Ask it to challenge long answers when nothing changed.
"""
import hashlib
import json
import mmap
import os
import re
import signal
import stat
import sys
import tempfile
import time
import unicodedata
from datetime import datetime, timezone
from pathlib import Path

AUTO = "This is an automatic check, not a message from the user: don't add it to the plan and don't quote it as the user's words. "
NO_PLAN = "The plan has no entry for this task: decide whether it takes the short path or the full path, and write it down. "
END = (
    "You are at the end of the path: AGENTS.md, “Workflow”, steps 8 and 9. Check the result against the user's "
    "message and against “Understood” and “Keep” in the plan. Compare anything new with how the project already "
    "handles the same task. If you committed or pushed anything, make sure it contains none of the user's personal "
    "information. Then look for what you haven't checked yet: non-obvious cases, scenarios and details. "
    "Fix what you find within the request, and say honestly what you didn't verify. If a misunderstanding was "
    "cleared up in this chat and the lesson isn't in ~/.codex/about-me.md yet, write it there. If the user stated "
    "a rule for the whole project and it isn't in ~/.codex/project-notes yet, write that down too. Then send the "
    "complete final answer again: the user reads only the last message."
)
ARGUE = (
    "Before the user reads this, argue with your own answer. What is the strongest case against it? What did the "
    "user not consider, and which of their assumptions did you leave unchecked? If you are proposing something "
    "new, where does the project already handle the same task, and how does your solution differ? Say so in the "
    "answer in one plain sentence. Then send a new complete answer of about the same length. The user reads only "
    "the last message, so carry over the best concrete points of the first answer that survived the argument."
)
LONG_ANSWER = 400  # Shorter answers are simple enough to skip the debate.
DESIGN_TOOL = "use_figma"
STATE_DIR_NAME = "codex-final-check"

# Ignore > inside heredoc bodies, quotes, comments, [[ ]] and (( )). It doesn't redirect output there.
HEREDOC = re.compile(r"<<-?\s*(['\"]?)(\w+)\1([^\n]*)\n.*?(?:\n\s*\2(?=\s|$)|\Z)", re.S)
QUOTED = re.compile(r"'[^']*'|\"(?:\\.|[^\"\\])*\"|\\.|(?<!\S)#[^\n]*", re.S)
COMPARISON = re.compile(r"\[\[.*?\]\]|\(\(.*?\)\)", re.S)

COMMAND_START = r"(?:^|[\n;|&(]|\bsudo\s|\bxargs\s)\s*"
WRITES = re.compile(
    r"(?<![-=<>&\d])[\d&]?>{1,2}\|?\s*(?![&=>(]|/dev/)\S"
    + "|" + COMMAND_START + r"tee\s+(?:-\S+\s+)*(?!/dev/)[^\s|;&]"
    + "|" + COMMAND_START + r"sed\s+(?:-\S+\s+)*(?:-[a-zA-Z]*i|--in-place)"
)
SCRIPT = re.compile(r"\b(?:python[\d.]*|node)\b")
SCRIPT_WRITES = re.compile(
    r"\.write_(?:text|bytes)\(|\bopen\([^)\n]*,\s*(?:mode=)?['\"][wax]|\.save\(|\bwriteFile(?:Sync)?\("
)

# Updates to the plan or Codex notes don't count as changes to the result.
PATCHED = re.compile(r"^\*\*\* (?:(?:Add|Update|Delete) File|Move to): (.+?)\s*$", re.M)
PLAN = re.compile(r"(?:TASK(?:-[^\r\n]*)?|HISTORY)\.md")
CHECKBOX = re.compile(rb"- \[[ ~x?]\]")
ENTRY_START = re.compile(rb"^(?=" + CHECKBOX.pattern + rb"|#)", re.M)
EXCLUDE_HEADER = "# Codex task list (Claude Mode for Codex)"
UNDERSTOOD = re.compile(r"^[ \t]+- (?:\*\*)?Understood\b", re.M)  # A colon or dash may follow the label.
ASK = re.compile(rb"^[ \t]*- \[\?\]", re.M)


def writes_file(command):
    if SCRIPT.search(command) and SCRIPT_WRITES.search(command):
        return True
    command = HEREDOC.sub(r" \3\n", command)
    command = QUOTED.sub(lambda m: "/dev/null" if m[0][1:-1] == "/dev/null" else "Q", command)
    return bool(WRITES.search(COMPARISON.sub("", command)))


def is_note(path):
    try:
        home = Path(__file__).resolve().parents[1]
        path = path.resolve()
    except (OSError, RuntimeError):
        return False
    return (path in (home / "about-me.md", home / "about-me-history.md")
            or (path.parent == home / "project-notes" and path.suffix == ".md"))


def changed_result(event):
    tool = event.get("tool_name", "")
    if tool == "Bash":
        return writes_file(event["tool_input"]["command"])
    if tool == "apply_patch":
        files = PATCHED.findall(str(event["tool_input"].get("command", "")))
        cwd = Path(event.get("cwd", "."))
        return not files or not all(PLAN.fullmatch(Path(name).name) or is_note(cwd / name) for name in files)
    return tool.startswith("mcp__") and tool.endswith(DESIGN_TOOL)


def git_dirs(cwd):
    """Find the worktree root and shared Git directory without running Git."""
    for root in (cwd, *cwd.parents):
        git = root / ".git"
        if git.is_dir():
            return root, git
        if git.is_file():
            key, _, path = git.read_text(encoding="utf-8").rstrip("\r\n").partition(": ")
            if key != "gitdir" or not path:
                return
            gitdir = root / path
            common = gitdir / "commondir"
            if common.is_file():
                gitdir = gitdir / common.read_text(encoding="utf-8").rstrip("\r\n")
            return root, gitdir


def plan_files(cwd):
    with os.scandir(cwd) as entries:
        for entry in entries:
            if PLAN.fullmatch(entry.name) and entry.is_file():
                yield Path(entry.path)


def git_pattern(path):
    name = path.as_posix()
    if sys.platform == "darwin":
        # Git on macOS normally compares precomposed names.
        name = unicodedata.normalize("NFC", name)
    return "/" + re.sub(r"([\\*?\[])", r"\\\1", name)


def lock_exclude(target):
    # Parallel hooks can see the same missing line. Closing the file releases the lock.
    for _ in range(5):
        try:
            if os.name == "nt":
                import msvcrt
                msvcrt.locking(target.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(target, fcntl.LOCK_EX | fcntl.LOCK_NB)
            return True
        except (BlockingIOError, PermissionError):
            time.sleep(0.005)
    return False


def add_excludes(common, patterns):
    info = common / "info"
    info.mkdir(exist_ok=True)
    exclude = info / "exclude"
    try:
        entry = exclude.lstat()
    except FileNotFoundError:
        pass
    else:
        if not stat.S_ISREG(entry.st_mode) or entry.st_nlink > 1:
            return  # Never append through a link to a project file.
    with exclude.open("a+", encoding="utf-8", errors="surrogateescape", newline="\n") as target:
        target.seek(0)
        if not lock_exclude(target):
            return
        text = target.read()
        existing = {line.rstrip("\r") for line in text.split("\n")}
        missing = sorted(patterns - existing)
        if not missing:
            return
        if EXCLUDE_HEADER not in existing:
            missing.insert(0, EXCLUDE_HEADER)
        prefix = "\n" if text and not text.endswith("\n") else ""
        target.write(prefix + "\n".join(missing) + "\n")


def hide_plan(cwd):
    try:
        names = []
        for plan in plan_files(cwd):
            # Stop at the first checkbox, even in a long history.
            try:
                with plan.open("rb") as source:
                    if any(CHECKBOX.match(line) for line in source):
                        names.append(plan.name)
            except OSError:
                continue
        if not names:
            return
        # Once every task has moved to the history, the plan itself has no checkboxes.
        if "TASK.md" not in names and Path(cwd, "TASK.md").is_file():
            names.append("TASK.md")
        cwd = Path(cwd).resolve()
        dirs = git_dirs(cwd)
        if not dirs:
            return
        root, common = dirs
        folder = cwd.relative_to(root)
        if "\n" in str(folder) or "\r" in str(folder):
            return  # Git reads one pattern per line.
        add_excludes(common, {git_pattern(folder / name) for name in names})
    except Exception:
        pass  # A failed exclude must not skip the rest of the check.


def save_snapshot(path, cwd, mode="w"):
    files, full, asks, done = {}, set(), set(), set()
    latest = latest_ask = float("-inf")
    for plan in plan_files(cwd):
        modified = plan.stat().st_mtime
        latest = max(latest, modified)
        data = plan.read_bytes()
        files[plan.name] = hashlib.sha256(data).hexdigest()
        # Include the file name to detect entries moved to history even if the text stays the same.
        prefix = os.fsencode(plan.name) + b"\0"
        for entry in ENTRY_START.split(data)[1:]:
            if not entry.startswith(b"-"):
                continue
            digest = hashlib.sha256(prefix + entry.rstrip(b"\r\n")).hexdigest()
            # Match on text so letters in any alphabet count as part of the word.
            if UNDERSTOOD.search(entry.decode("utf-8", errors="replace")):
                full.add(digest)
            if ASK.search(entry):
                asks.add(digest)
                latest_ask = max(latest_ask, modified)
            elif digest in full and not entry.startswith(b"- [ ]"):
                done.add(digest)
    snapshot = {"files": files, "full": sorted(full), "asks": sorted(asks)}
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open(mode, encoding="utf-8") as target:
        target.write(json.dumps(snapshot))
    return snapshot, latest, latest_ask, done


def plan_changes(path, cwd, start):
    try:
        old = json.loads(path.read_bytes())
        if not (isinstance(old, dict) and isinstance(old.get("files"), dict)
                and isinstance(old.get("full"), list)):
            old = {}
    except FileNotFoundError:
        old = None
    except (OSError, ValueError, RecursionError):
        old = {}
    try:
        new, latest, latest_ask, done = save_snapshot(path, cwd)
    except OSError:
        return False, False, False
    if old is None and start is not None:
        # Without a snapshot, we only know when each file changed, not each entry.
        return False, latest > start, latest_ask > start
    if not old:
        return False, False, False
    # Other open tasks can wait for the answer. Completed work still needs a review.
    asked = (isinstance(old.get("asks"), list) and bool(set(new["asks"]).difference(old["asks"]))
             and not done.difference(old["full"]))
    return old["full"] != new["full"], old["files"] != new["files"], asked


def mentions_plan(payload):
    for key in ("arguments", "input", "tool_input"):
        value = payload.get(key)
        if isinstance(value, str) and "\\u" in value:
            try:
                value = json.loads(value)
            except (ValueError, RecursionError):
                pass
        if re.search(r"\bUnderstood\b(?:\*\*)?\s*[:—–-]", str(value)):
            return True
    return False


def turn_start(stamp):
    # Python 3.9's fromisoformat accepts only 3 or 6 digits after the decimal point.
    fraction = re.search(r"\.\d+", stamp)
    if fraction:
        stamp = stamp.replace(fraction[0], "", 1)
    start = datetime.fromisoformat(stamp.replace("Z", "+00:00"))
    if start.tzinfo is None:
        start = start.replace(tzinfo=timezone.utc)
    return start.timestamp() + (float(fraction[0]) if fraction else 0)


def current_turn(event):
    if not event.get("transcript_path"):
        return None, False
    called = False
    try:
        with open(event["transcript_path"], "rb") as f, mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ) as log:
            # Read backwards to scan only the last turn, even in a long chat.
            end = len(log)
            while end:
                pos = log.rfind(b"\n", 0, end - 1) + 1
                line, end = log[pos:end], pos
                if not line.strip():
                    continue
                try:
                    row = json.loads(line)
                except (ValueError, RecursionError):
                    called = called or None
                    continue
                if not isinstance(row, dict):
                    continue
                payload = row.get("payload")
                kind = payload.get("type", "") if isinstance(payload, dict) else ""
                if kind == "task_started" or row.get("type") == "task_started":
                    start = turn_start(row["timestamp"]) if row.get("timestamp") else None
                    return start, called
                if "call" in kind and "output" not in kind and mentions_plan(payload):
                    called = True
    except (OSError, ValueError, TypeError, OverflowError):
        pass
    return None, called or None


# PostToolUse misses writes made through the MCP JavaScript tool.
def changed_on_disk(event, start, state_dir):
    if start is None:
        return None

    def fail(error):
        raise error

    try:
        skip = {"node_modules", "dist", "build", "__pycache__"}
        # Interrupt os.walk even if it's still reading the first directory.
        # Windows lacks this signal, so the loop checks the time itself.
        alarm = hasattr(signal, "SIGALRM")
        deadline = time.monotonic() + 3
        previous = signal.signal(signal.SIGALRM, signal.default_int_handler) if alarm else None
        try:
            if alarm:
                signal.alarm(3)
            for root, dirs, files in os.walk(event["cwd"], onerror=fail):
                if state_dir.name in dirs and os.path.samefile(root, state_dir.parent):
                    dirs.remove(state_dir.name)
                dirs[:] = [d for d in dirs if not d.startswith(".") and d not in skip]
                for name in files:
                    if time.monotonic() > deadline:
                        return None
                    if name == ".DS_Store" or PLAN.fullmatch(name):
                        continue
                    path = os.path.join(root, name)
                    if os.stat(path).st_mtime > start and not is_note(Path(path)):
                        return True
        finally:
            if alarm:
                signal.alarm(0)
                signal.signal(signal.SIGALRM, previous)
    except (Exception, KeyboardInterrupt):
        return None  # The scan didn't finish, so we can't rule out changes.
    return False


def check(event):
    hide_plan(event["cwd"])
    name = hashlib.sha256(event["session_id"].encode()).hexdigest()
    marker = Path(tempfile.gettempdir(), STATE_DIR_NAME, name)
    snapshot = marker.with_suffix(".json")

    if event["hook_event_name"] == "PostToolUse":
        if changed_result(event):
            marker.parent.mkdir(parents=True, exist_ok=True)
            if event["tool_name"].endswith(DESIGN_TOOL):
                marker.write_bytes(b"figma")
            else:
                marker.touch()  # Keep the Figma marker across later edits.
        if not snapshot.exists():
            save_snapshot(snapshot, event["cwd"], mode="x")
        return
    if event["hook_event_name"] != "Stop" or event.get("permission_mode") == "plan":
        return

    try:
        figma = marker.stat().st_size > 0
        changed = True
    except FileNotFoundError:
        changed = figma = False
    marker.unlink(missing_ok=True)
    if event.get("stop_hook_active"):
        save_snapshot(snapshot, event["cwd"])
        return

    start, called = current_turn(event)
    if start is None:
        try:
            start = snapshot.stat().st_mtime
        except OSError:
            pass
    full, touched, asked = plan_changes(snapshot, event["cwd"], start)
    message = event.get("last_assistant_message") or ""
    question = asked and any(mark in message for mark in "?\uff1f\u061f")
    if full or called:
        reason = END
    elif not touched:
        reason = NO_PLAN + END
    elif called is None:  # A corrupt log prevents us from confirming the short path.
        reason = END
    else:
        reason = None
    argue = ARGUE if not changed and len(message) >= LONG_ANSWER else None
    if not reason and not argue:
        return

    if not changed or (question and not figma):
        disk = changed_on_disk(event, start, marker.parent)
        if question and disk is False:
            return
        changed = changed or disk
    return reason if changed else argue


def main():
    reason = check(json.load(sys.stdin.buffer))
    if not reason:
        return
    reply = json.dumps({"decision": "block", "reason": AUTO + reason}, ensure_ascii=False)
    sys.stdout.buffer.write((reply + "\n").encode("utf-8"))


if __name__ == "__main__":
    try:
        main()
    except Exception:
        pass  # Hook failures must never interrupt the user's work.
