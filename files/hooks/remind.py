"""Codex hook that prints a short reminder. Run with remind.py start | compact."""
import sys

TEXT = {
    "start": "First open what the user is talking about, and only then answer. If you need to say anything before "
             "then, say only that you are looking. Then decide whether this is the short path or the full path: "
             "AGENTS.md, “Workflow”.",
    "compact": "The chat was compacted. Before you answer, re-read ~/.codex/AGENTS.md, ~/.codex/about-me.md and "
               "the plan of this chat. Continue with the open items.",
}

sys.stdout.buffer.write((TEXT[sys.argv[1]] + "\n").encode("utf-8"))
