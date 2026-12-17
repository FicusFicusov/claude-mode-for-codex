import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch

from files.hooks import final_check
from files.hooks.final_check import ARGUE, AUTO, END, NO_PLAN

HOOK = Path(final_check.__file__).resolve()
SHORT = "- [x] Fix a typo\n"
FULL = "- [ ] Fix the form\n  - Understood: keep what the user typed\n  - [ ] Verify\n"
START = {"timestamp": "2025-01-01T00:00:00.123Z", "payload": {"type": "task_started"}}
ASK_TOP = """- [?] “why can't I take the tag off a note again??” — Which screen does this happen on?
  - Understood: the user needs to remove a tag from a specific note.
  - [ ] Check that the tag can be removed on that screen.
"""
ASK_NESTED = """- [ ] “save my notes somewhere else too” — keep a copy off the phone.
  - Understood — protect the notes already written.
  - [?] Where should the copies go?
  - [ ] Let the user restore the notes.
"""
LONG_QUESTION = "é" * final_check.LONG_ANSWER + " Where should the copies go?"


class FinalCheckTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.tmp = Path(temp.name)
        self.cwd = self.tmp / "project"
        self.cwd.mkdir()
        self.task = self.cwd / "TASK.md"
        self.history = self.cwd / "HISTORY.md"
        self.log = self.tmp / "chat.jsonl"
        self.session = "chat"
        self.snapshot = self.tmp / final_check.STATE_DIR_NAME / (hashlib.sha256(b"chat").hexdigest() + ".json")
        self.record(START)

    def record(self, *rows):
        with self.log.open("a", encoding="utf-8") as log:
            for row in rows:
                print(json.dumps(row, ensure_ascii=False, separators=(",", ":")), file=log)

    def hook(self, name, **kwargs):
        event = dict(hook_event_name=name, session_id=self.session, cwd=str(self.cwd),
                     transcript_path=str(self.log), **kwargs)
        result = subprocess.run(
            [sys.executable, str(HOOK)], input=json.dumps(event, ensure_ascii=False).encode(),
            env=dict(os.environ, TMPDIR=str(self.tmp), PYTHONIOENCODING="ascii"),
            capture_output=True, check=True, timeout=5,
        )
        self.assertEqual(result.stderr, b"")
        return result.stdout

    def post(self, command="echo ok > result"):
        self.assertEqual(self.hook("PostToolUse", tool_name="Bash", tool_input={"command": command}), b"")

    def stop(self, reason=None, **kwargs):
        output = self.hook("Stop", **kwargs)
        if reason is None:
            self.assertEqual(output, b"")
        else:
            self.assertIn(AUTO.encode(), output)
            self.assertEqual(json.loads(output), {"decision": "block", "reason": AUTO + reason})

    def git(self, *args):
        git = shutil.which("git")
        if not git:
            self.skipTest("Git not found")
        if sys.platform == "darwin" and git == "/usr/bin/git" and args[0] == "init":
            if subprocess.run(["/usr/bin/xcode-select", "-p"], capture_output=True).returncode:
                self.skipTest("Git requires the command line tools")
        env = {key: value for key, value in os.environ.items() if not key.startswith("GIT_")}
        env.update(GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull)
        return subprocess.run([git, *args], cwd=self.cwd, env=env, capture_output=True, check=True, timeout=5).stdout

    def assert_hidden(self):
        self.assertEqual(self.git("status", "--short"), b"")
        self.assertFalse((self.cwd / ".gitignore").exists())

    def test_hide_plan_on_post_and_stop(self):
        self.git("init", "--template=")
        exclude = self.cwd / ".git/info/exclude"
        self.assertFalse(exclude.exists())
        self.task.write_text(SHORT, encoding="utf-8")
        self.post("pwd")
        self.assert_hidden()
        self.history.write_text("# History\n- [~] Check this\n", encoding="utf-8")
        self.stop(permission_mode="plan")
        self.assert_hidden()
        (self.cwd / "TASK-ask.md").write_text(ASK_TOP, encoding="utf-8")
        self.stop(stop_hook_active=True)
        self.assert_hidden()
        (self.cwd / "TASK-form.md").write_text(FULL, encoding="utf-8")
        self.stop()
        self.assert_hidden()
        self.assertEqual(exclude.read_text(encoding="utf-8").splitlines(), [
            "# Codex task list (Claude Mode for Codex)", "/TASK.md", "/HISTORY.md", "/TASK-ask.md", "/TASK-form.md",
        ])

    def test_hide_empty_plan_next_to_history(self):
        self.git("init", "--template=")
        self.task.write_text("# Plan\n\nNo open tasks.\n", encoding="utf-8")
        self.history.write_text(FULL, encoding="utf-8")
        self.post("pwd")
        self.assert_hidden()

    def test_append_excludes_once(self):
        self.git("init")
        exclude = self.cwd / ".git/info/exclude"
        exclude.parent.mkdir(exist_ok=True)
        original = b"# Custom \xff\r\n/TASK.md\r\n*.log"
        exclude.write_bytes(original)
        self.task.write_text(SHORT, encoding="utf-8")
        self.history.write_text(FULL, encoding="utf-8")
        self.post()
        self.post()
        self.assertEqual(exclude.read_bytes(), original + b"\n# Codex task list (Claude Mode for Codex)\n/HISTORY.md\n")
        self.assert_hidden()

    def test_parallel_hooks_share_exclude(self):
        self.git("init", "--template=")
        self.task.write_text(SHORT, encoding="utf-8")
        sub = self.cwd / "sub"
        sub.mkdir()
        (sub / "TASK.md").write_text(FULL, encoding="utf-8")
        with ThreadPoolExecutor(max_workers=4) as pool:
            list(pool.map(final_check.hide_plan, [self.cwd, sub] * 3))
        self.assert_hidden()
        lines = (self.cwd / ".git/info/exclude").read_text(encoding="utf-8").splitlines()
        self.assertCountEqual(lines, ["# Codex task list (Claude Mode for Codex)", "/TASK.md", "/sub/TASK.md"])

    def test_keep_project_files_visible(self):
        self.git("init", "--template=")
        (self.cwd / "TASKS.md").write_text(FULL, encoding="utf-8")
        self.task.write_text("# Tasks\n  - [ ] Indented\n", encoding="utf-8")
        self.history.write_text("# Changes\nAdded - [x] to the docs\n- [X] Other\n", encoding="utf-8")
        self.post("pwd")
        self.assertEqual(self.git("status", "--short").splitlines(), [b"?? HISTORY.md", b"?? TASK.md", b"?? TASKS.md"])
        self.assertFalse((self.cwd / ".git/info/exclude").exists())
        with patch.object(final_check, "git_dirs") as dirs:
            final_check.hide_plan(self.cwd)
            dirs.assert_not_called()

    def test_exclude_only_in_current_folder(self):
        self.git("init", "--template=")
        self.task.write_text(SHORT, encoding="utf-8")
        root = self.cwd
        self.cwd = root / "packages/app [1]"
        self.cwd.mkdir(parents=True)
        (self.cwd / "TASK.md").write_text(FULL, encoding="utf-8")
        (self.cwd / "TASK-[fix me].md").write_text(SHORT, encoding="utf-8")
        (self.cwd / "TASK-cafe\u0301.md").write_text(SHORT, encoding="utf-8")
        self.post("pwd")
        self.assertFalse((self.cwd / ".gitignore").exists())
        self.cwd = root
        self.assertEqual(self.git("status", "--short").splitlines(), [b"?? TASK.md"])
        lines = (root / ".git/info/exclude").read_text(encoding="utf-8").splitlines()
        self.assertIn(r"/packages/app \[1]/TASK-\[fix me].md", lines)

    @unittest.skipIf(os.name == "nt", "Windows forbids these file names")
    def test_literal_git_wildcards(self):
        self.git("init", "--template=")
        (self.cwd / r"TASK-a\*?.md").write_text(SHORT, encoding="utf-8")
        self.post("pwd")
        self.assert_hidden()
        lines = (self.cwd / ".git/info/exclude").read_text(encoding="utf-8").splitlines()
        self.assertIn(r"/TASK-a\\\*\?.md", lines)

    def test_worktree_uses_common_exclude(self):
        self.git("init", "--template=")
        common = self.cwd / ".git"
        self.cwd = self.tmp / "linked"
        self.cwd.mkdir()
        # Older Git versions can't add an orphan worktree to an empty repository.
        gitdir = common / "worktrees/linked"
        gitdir.mkdir(parents=True)
        (gitdir / "HEAD").write_text("ref: refs/heads/linked\n", encoding="utf-8")
        (gitdir / "commondir").write_text("../..\n", encoding="utf-8")
        (gitdir / "gitdir").write_text((self.cwd / ".git").as_posix() + "\n", encoding="utf-8")
        (self.cwd / ".git").write_text(f"gitdir: {gitdir.as_posix()}\n", encoding="utf-8")
        (self.cwd / "TASK.md").write_text(SHORT, encoding="utf-8")
        self.assertEqual(self.git("status", "--short").splitlines(), [b"?? TASK.md"])
        self.post("pwd")
        self.assert_hidden()
        self.assertIn("/TASK.md", (common / "info/exclude").read_text(encoding="utf-8").splitlines())

    def test_relative_gitdir_without_commondir(self):
        gitdir = self.tmp / "git data"
        self.git("init", "--separate-git-dir", str(gitdir), "--template=")
        (self.cwd / ".git").write_text("gitdir: ../git data\n", encoding="utf-8")
        self.task.write_text(SHORT, encoding="utf-8")
        self.post("pwd")
        self.assert_hidden()
        self.assertTrue((gitdir / "info/exclude").is_file())

    def test_tracked_plan_stays_tracked(self):
        self.git("init")
        self.task.write_text(SHORT, encoding="utf-8")
        self.git("add", "TASK.md")
        self.post("pwd")
        self.assertEqual(self.git("status", "--short").splitlines(), [b"A  TASK.md"])
        self.assertFalse((self.cwd / ".gitignore").exists())

    def test_plan_outside_git(self):
        self.task.write_text(SHORT, encoding="utf-8")
        self.post()
        self.stop(NO_PLAN + END)
        self.assertEqual(list(self.cwd.iterdir()), [self.task])

    def test_unwritable_exclude_does_not_skip_check(self):
        self.git("init", "--template=")
        (self.cwd / ".git/info/exclude").mkdir(parents=True)
        self.task.write_text(SHORT, encoding="utf-8")
        self.post()
        self.assertTrue(self.snapshot.is_file())
        self.stop(NO_PLAN + END)
        self.assertFalse((self.cwd / ".gitignore").exists())
        with patch.object(final_check, "add_excludes", side_effect=PermissionError) as write:
            self.assertEqual(self.check_stop(transcript_path=str(self.log)), ARGUE)
            write.assert_called_once()

    def test_exclude_link_to_gitignore(self):
        self.git("init", "--template=")
        ignore = self.cwd / ".gitignore"
        ignore.write_bytes(b"*.log\n")
        exclude = self.cwd / ".git/info/exclude"
        exclude.parent.mkdir(exist_ok=True)
        try:
            exclude.symlink_to(ignore)
        except (OSError, NotImplementedError):
            self.skipTest("Symlinks unavailable")
        self.task.write_text(SHORT, encoding="utf-8")
        self.post("pwd")
        self.assertEqual(ignore.read_bytes(), b"*.log\n")

    def patched(self, *names):
        command = "\n".join(f"*** Update File: {name}" for name in names)
        event = dict(tool_name="apply_patch", cwd=str(self.cwd), tool_input={"command": command})
        with patch.object(final_check, "__file__", str(self.tmp / "settings/hooks/final_check.py")):
            return final_check.changed_result(event)

    def test_only_codex_notes_are_skipped(self):
        for name in ("about-me.md", "about-me-history.md", "project-notes/app.md"):
            with self.subTest(name=name):
                self.assertFalse(self.patched(self.tmp / "settings" / name))
                self.assertFalse(self.patched("../settings/" + name))
                self.assertTrue(self.patched(self.cwd / name))
                self.assertTrue(self.patched(name))
                self.assertTrue(self.patched(".codex/" + name))
        self.assertFalse(self.patched("TASK.md", "../settings/about-me.md", "../settings/project-notes/app.md"))
        self.assertTrue(self.patched("../settings/about-me.md", "result.py"))
        self.assertTrue(self.patched("../settings/project-notes/app.txt"))
        self.assertTrue(self.patched("../settings/project-notes/sub/app.md"))

    def test_notes_through_symlinks(self):
        home = self.tmp / "settings"
        home.mkdir()
        try:
            (self.cwd / "alias").symlink_to(home, target_is_directory=True)
            (home / "project-notes").symlink_to(self.cwd, target_is_directory=True)
        except (OSError, NotImplementedError):
            self.skipTest("Symlinks unavailable")
        self.assertFalse(self.patched("alias/about-me.md"))
        self.assertTrue(self.patched(home / "project-notes/app.md"))

    def test_notes_inside_project_on_disk(self):
        home = self.cwd / "settings"
        home.mkdir()
        (home / "about-me.md").touch()
        with patch.object(final_check, "__file__", str(home / "hooks/final_check.py")):
            self.assertEqual(self.check_stop(transcript_path=str(self.log)), ARGUE)
            (self.cwd / "about-me.md").touch()
            self.assertEqual(self.check_stop(transcript_path=str(self.log)), NO_PLAN + END)

    def test_short_even_with_long_answer(self):
        self.history.write_text(FULL, encoding="utf-8")
        self.hook("PostToolUse")
        self.assertTrue(self.snapshot.is_file())
        (self.cwd / "TASK-fix.md").write_text(SHORT, encoding="utf-8")
        self.post()
        self.stop(last_assistant_message="é" * 400)

    def test_new_full(self):
        self.post()
        self.task.write_text(FULL, encoding="utf-8")
        self.stop(END)

    def test_check_existing_full(self):
        self.task.write_text(FULL, encoding="utf-8")
        self.post()
        self.task.write_text(FULL.replace("[ ]", "[x]", 1), encoding="utf-8")
        self.stop(END)

    def test_move_full_to_history(self):
        self.task.write_text(FULL, encoding="utf-8")
        self.post()
        self.task.rename(self.history)
        self.stop(END)

    def test_remove_full(self):
        self.task.write_text(FULL, encoding="utf-8")
        self.post()
        self.task.write_text(SHORT, encoding="utf-8")
        self.stop(END)

    def test_entry_boundaries(self):
        self.post()
        self.task.write_text(
            "  - Understood: outside a task\n" + SHORT +
            "  - Understoodé: part of a word\n"
            "  - understood: wrong case\n"
            "## Section\n  - Understood: outside a task\n",
            encoding="utf-8",
        )
        self.stop()
        self.post()
        self.task.write_text("- [?] Question\n\t- Understood: text\n- [~] Another task\n", encoding="utf-8")
        self.stop(END)
        self.post()
        self.task.write_text("- [?] Question\n\t- Understood: text\n- [x] Another task\n", encoding="utf-8")
        self.stop()

    def test_plan_unchanged(self):
        self.task.write_text(FULL, encoding="utf-8")
        self.post()
        self.task.touch()
        (self.cwd / "sub").mkdir()
        (self.cwd / "sub" / "TASK.md").write_text(FULL, encoding="utf-8")
        self.stop(NO_PLAN + END)

    def test_answers_without_changes(self):
        self.stop(last_assistant_message="é" * 399)
        self.stop(ARGUE, last_assistant_message="é" * 400)

    def test_snapshot_inside_project_is_not_a_change(self):
        self.tmp = self.cwd
        self.post("pwd")
        self.stop(ARGUE, last_assistant_message="é" * 400)

    def test_no_snapshot_call_and_change_on_disk(self):
        (self.cwd / "result").touch()
        self.record({"payload": {"type": "function_call", "arguments": '{"cmd":"Understood: task"}'}})
        self.stop(END)

    def test_no_snapshot_uses_mtime(self):
        self.record({**START, "timestamp": "2025-01-01T00:00:00.123456789Z"})
        (self.cwd / "result").touch()
        self.task.write_text(SHORT, encoding="utf-8")
        self.stop()
        self.session = "another-chat"
        os.utime(self.task, (1, 1))
        self.stop(NO_PLAN + END)

    def test_only_current_call_inputs_count(self):
        self.record({"payload": {"type": "custom_tool_call", "input": "Understood:"}}, START,
                    {"payload": {"type": "function_call_output", "output": "Understood:"}},
                    {"payload": {"type": "message", "content": "Understood:"}},
                    {"type": "message", "payload": "Understood:"},
                    {"payload": {"type": "function_call", "name": "Understood:", "arguments": "{}"}})
        self.post()
        self.task.write_text(SHORT, encoding="utf-8")
        self.stop()
        self.record({"payload": {"type": "custom_tool_call", "input": "  - Understood: task"}})
        self.post()
        self.stop(END)

    def test_active_stop_refreshes_snapshot_and_clears_marker(self):
        self.post()
        self.stop(NO_PLAN + END)
        self.post()
        self.task.write_text(FULL, encoding="utf-8")
        self.stop(stop_hook_active=True, last_assistant_message="é" * 400)
        self.stop()
        self.post()
        self.stop(NO_PLAN + END)

    def test_plan_mode_skips_stop(self):
        self.post()
        self.stop(permission_mode="plan", last_assistant_message="é" * 400)
        self.stop(NO_PLAN + END)

    def test_corrupt_snapshot_and_log(self):
        self.post()
        self.snapshot.write_bytes(b"{")
        self.log.write_bytes(b"\xff\n")
        self.stop(NO_PLAN + END)
        self.assertIsInstance(json.loads(self.snapshot.read_bytes()), dict)
        self.stop(ARGUE, last_assistant_message="é" * 400)

    def test_large_history(self):
        self.post()
        self.history.write_text("".join(
            f"- [x] Task {i}\n  - Understood: check that the form works correctly\n" for i in range(32000)
        ), encoding="utf-8")
        self.assertGreaterEqual(self.history.stat().st_size, 2 * 1024 ** 2)
        start = time.perf_counter()
        self.stop(END)
        self.assertLess(time.perf_counter() - start, 1)

    def test_question_after_temporary_write_and_next_turn(self):
        self.post("echo ok > /tmp/result")
        self.task.write_text(ASK_TOP, encoding="utf-8")
        self.stop(last_assistant_message="Which screen?")
        self.assertFalse(self.snapshot.with_suffix("").exists())
        self.assertTrue(json.loads(self.snapshot.read_bytes())["asks"])
        self.record(START)
        self.task.write_text(ASK_TOP.replace("[?]", "[x]"), encoding="utf-8")
        (self.cwd / "result").touch()
        self.stop(END, last_assistant_message="Done")

    def test_nested_question_in_long_answer(self):
        self.post("pwd")
        self.task.write_text(ASK_NESTED, encoding="utf-8")
        self.stop(last_assistant_message=LONG_QUESTION)

    def test_other_question_marks(self):
        for mark, plan in (("？", ASK_TOP), ("؟", ASK_NESTED)):
            with self.subTest(mark=mark):
                self.post()
                self.task.write_text(plan, encoding="utf-8")
                self.stop(last_assistant_message=f"Where{mark}")

    def test_changed_question_without_understood(self):
        self.task.write_text(FULL + "- [?] Where?\n", encoding="utf-8")
        self.post("pwd")
        self.task.write_text(FULL + "- [?] When?\n", encoding="utf-8")
        self.stop(last_assistant_message=LONG_QUESTION)

    def test_question_with_project_change(self):
        self.post()
        self.task.write_text(ASK_TOP, encoding="utf-8")
        (self.cwd / "result").touch()
        self.stop(END, last_assistant_message="Where?")
        self.task.write_text(ASK_NESTED, encoding="utf-8")
        (self.cwd / "another").touch()
        self.stop(END, last_assistant_message=LONG_QUESTION)

    def test_question_with_other_full_entry(self):
        done = FULL.replace("- [ ] Fix", "- [x] Fix")
        # The user raised several issues, but only one needs a question.
        for other, reason in ((FULL, None), (done, END)):
            with self.subTest(other=other):
                self.task.write_text("# Plan\n", encoding="utf-8")
                self.stop()
                self.post("echo test > /private/tmp/check")
                self.task.write_text(ASK_TOP + other, encoding="utf-8")
                self.stop(reason, last_assistant_message=LONG_QUESTION)

    def test_unchanged_question(self):
        self.task.write_text(ASK_TOP, encoding="utf-8")
        self.post()
        self.stop(NO_PLAN + END, last_assistant_message="Where?")
        self.task.write_text(ASK_TOP + SHORT, encoding="utf-8")
        self.stop(ARGUE, last_assistant_message=LONG_QUESTION)

    def test_no_question_in_answer(self):
        self.post()
        self.task.write_text(ASK_TOP, encoding="utf-8")
        self.stop(END, last_assistant_message="Done")
        self.task.write_text(ASK_NESTED, encoding="utf-8")
        self.stop(ARGUE, last_assistant_message="é" * 400)

    def test_question_mark_in_text_is_not_a_checkbox(self):
        self.post()
        self.task.write_text(FULL + "  - Write - [?] in the plan\n", encoding="utf-8")
        self.stop(END, last_assistant_message="Where?")

    def test_design_tool_then_regular_write(self):
        self.hook("PostToolUse", tool_name=f"mcp__apps__design__{final_check.DESIGN_TOOL}")
        self.post()
        self.task.write_text(ASK_TOP, encoding="utf-8")
        self.stop(END, last_assistant_message="Where?")
        self.stop(ARGUE, last_assistant_message=LONG_QUESTION)

    def test_old_snapshot(self):
        self.post()
        old = json.loads(self.snapshot.read_bytes())
        old.pop("asks", None)
        self.snapshot.write_text(json.dumps(old), encoding="utf-8")
        self.task.write_text(ASK_TOP, encoding="utf-8")
        self.stop(END, last_assistant_message="Where?")
        self.assertTrue(json.loads(self.snapshot.read_bytes())["asks"])

    def test_first_question_without_snapshot(self):
        self.task.write_text(FULL + ASK_NESTED, encoding="utf-8")
        self.stop(last_assistant_message=LONG_QUESTION)
        self.session = "another-chat"
        os.utime(self.task, (1, 1))
        self.history.write_text(SHORT, encoding="utf-8")
        self.stop(ARGUE, last_assistant_message=LONG_QUESTION)

    def check_stop(self, message=LONG_QUESTION, **kwargs):
        event = dict(hook_event_name="Stop", session_id=self.session, cwd=str(self.cwd),
                     last_assistant_message=message, **kwargs)
        with patch("tempfile.tempdir", str(self.tmp)):
            return final_check.check(event)

    def test_no_transcript(self):
        self.task.write_text(ASK_TOP, encoding="utf-8")
        self.assertEqual(self.check_stop(), ARGUE)
        self.post()
        self.task.write_text(ASK_NESTED, encoding="utf-8")
        self.assertIsNone(self.check_stop())
        self.post()
        os.utime(self.snapshot, (1, 1))
        (self.cwd / "result").touch()
        self.task.write_text(ASK_TOP, encoding="utf-8")
        self.assertEqual(self.check_stop(), END)

    def test_walk_timeout(self):
        self.post()
        self.task.write_text(ASK_TOP, encoding="utf-8")
        with patch("os.walk", side_effect=KeyboardInterrupt) as walk:
            self.assertEqual(self.check_stop(transcript_path=str(self.log)), END)
            walk.assert_called_once()
        self.task.write_text(ASK_NESTED, encoding="utf-8")
        with patch("os.walk", side_effect=KeyboardInterrupt) as walk:
            self.assertEqual(self.check_stop(transcript_path=str(self.log)), ARGUE)
            walk.assert_called_once()

    def test_walk_error_at_end(self):
        def walk(cwd, onerror):
            yield cwd, [], []
            onerror(PermissionError())

        self.post("pwd")
        self.task.write_text(ASK_NESTED, encoding="utf-8")
        with patch("os.walk", walk):
            self.assertEqual(self.check_stop(transcript_path=str(self.log)), ARGUE)

    def test_no_walk_when_decision_is_known(self):
        self.post()
        self.task.write_text(FULL, encoding="utf-8")
        with patch("os.walk") as walk:
            self.assertEqual(self.check_stop(transcript_path=str(self.log)), END)
            self.task.write_text(FULL + SHORT, encoding="utf-8")
            self.assertIsNone(self.check_stop("Done", transcript_path=str(self.log)))
            self.hook("PostToolUse", tool_name=f"mcp__design__{final_check.DESIGN_TOOL}")
            self.task.write_text(ASK_NESTED, encoding="utf-8")
            self.assertEqual(self.check_stop(transcript_path=str(self.log)), END)
            walk.assert_not_called()


if __name__ == "__main__":
    unittest.main()
