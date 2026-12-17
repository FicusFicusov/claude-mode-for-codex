# Installation. Codex follows these instructions

You were asked to install a kit of rules and hooks from the `files/` folder. A hook is a small command that Codex runs automatically when a certain event happens. With this kit, Codex first looks at what the user is talking about, then thinks, and checks its work against the request before handing it over. It also keeps notes with the rules of each project.

The user may not be a programmer. Run the commands yourself, use simple words in the user's language, and explain every technical word.

## Limits

- Change only the files listed in “What goes where”, and only in the Codex settings folder. Don't change `config.toml` or `auth.json`, and don't read the contents of `auth.json`.
- Delete nothing. Make a copy of every file before you replace it.
- Don't approve the hooks for the user: don't edit `[hooks.state]` and don't start Codex with the hook check bypassed. The user will press Trust themselves.
- Don't change any files in the kit's folder, and don't start a `TASK.md` plan there, even if your rules normally require one.
- Codex may ask the user for permission to write to the settings folder. Tell them in advance that this is normal and what exactly you will write.
- If writing to the settings folder is blocked, request permission. If you can't get it, stop, say so and explain how to allow it. Don't work around it: no installer scripts and no copies of the kit in other places.

## 1. Look around

1. **The kit.** If you only have a link, clone `https://github.com/FicusFicusov/claude-mode-for-codex` into a new temporary folder. It can be discarded after the installation.
2. **The settings folder.** It is `$CODEX_HOME` if that variable is set. Otherwise it is `~/.codex` on Mac and Linux, `%USERPROFILE%\.codex` on Windows.
3. **What is already there:** `AGENTS.md`, `AGENTS.override.md`, `about-me.md`, `about-me-history.md`, `hooks.json`, the `hooks` and `project-notes` folders. Also look for hooks in `config.toml`.
4. **Python 3.9 or newer.** The final check needs it.
   - Mac: run `xcode-select -p` first. If it succeeds, use `/usr/bin/python3`. If it fails, don't run `/usr/bin/python3`, because it would open an installer window. Look for another `python3`, for example in `/opt/homebrew/bin` and `/usr/local/bin`.
   - Linux: `command -v python3`.
   - Windows: `py -3 --version`, then `python --version`.

Say in two or three sentences what you found and what you will do. Then go ahead without asking the user anything. Ask only where these instructions explicitly tell you to.

## 2. Make a backup

Create `backups/before-claude-mode_<date and time>/` in the settings folder. Copy every file you are going to change into it, along with this `INSTALL.md`. In the same folder, add a `README.txt` that lists which files existed before and which ones are new. With it, everything can be put back.

## 3. What goes where

| From `files/` | To the settings folder | If the file already exists |
|---|---|---|
| `AGENTS.md` | `AGENTS.md` | Put the new text in. Add the entire previous text at the end, under “## My previous rules” |
| `about-me.md` | `about-me.md` | Keep it as it is |
| `about-me-history.md` | `about-me-history.md` | Keep it as it is |
| `hooks.json` | `hooks.json` | Add the new hooks. Keep all the previous hooks |
| `hooks/final_check.py` | `hooks/final_check.py` | Replace |
| `hooks/remind.py` | `hooks/remind.py` | Replace. Needed only on Windows |

- **The kit is already installed.** This is an update: don't duplicate “My previous rules” or the hooks. Name the backup `backups/update-claude-mode_<date and time>/`, so it isn't confused with the settings from before the kit. Don't touch `project-notes`: these are the user's notes.
- **Previous rules contradict the new ones.** Install the whole kit anyway and don't wait for an answer. Leave the disputed previous rule under “My previous rules” and add this note to it: “not active, waiting for the user's choice”. In your last message, show each pair of rules in simple words, recommend which rule of the two to keep, and ask. After the answer, remove either the note or the rule itself.
- **There is a non-empty `AGENTS.override.md`.** Codex reads it instead of `AGENTS.md`, so the new rules won't work. Tell the user and ask what to do.
- **The settings folder is not `~/.codex`.** Replace that path with the real one in `AGENTS.md`, `hooks.json`, both `.py` files and, if you are creating it, `about-me.md`.
- **Windows.** In `commandWindows`, use full paths to the files, without `%USERPROFILE%`. If `python` works and `py -3` doesn't, use `python`. This kit hasn't been tested on Windows yet, so check every command from section 4 especially carefully.
- **Python is not at `/usr/bin/python3`.** Put its full path into `command`.
- **Python wasn't found.** Install everything except the `PostToolUse` and `Stop` hooks, and skip them in sections 4 and 5. Tell the user that the final check doesn't work yet and that the task list (`TASK.md`, `HISTORY.md`) won't be hidden from Git, and suggest installing Python. On Mac the command is `xcode-select --install`; it opens a system window.

Don't shorten, translate or improve the text of the rules.

## 4. Check

1. `hooks.json` is valid JSON. It has all the new hooks and all the previous hooks.
2. The `UserPromptSubmit` hook command prints “First open what the user is talking about…”. The `SessionStart` command prints “The chat was compacted…”.
3. The `Stop` hook command works. Run it exactly as it is in `hooks.json` and give it this JSON as input. Replace `<empty folder>` with the full path to a new temporary folder, and `<500 letters>` with the letter “é” repeated 500 times.

   ```
   {"hook_event_name":"Stop","session_id":"install-test","cwd":"<empty folder>","last_assistant_message":"<500 letters>"}
   ```

   The output must contain `"decision": "block"`. With the text “Done” instead of the 500 letters, the command prints nothing.
4. The rules in `AGENTS.md` match `files/AGENTS.md`, except for the replacements from section 3.
5. The task list stays out of Git. If Git is installed, create a new temporary folder, run `git init` in it and create `TASK.md` with the line `- [ ] Test`. Run the `PostToolUse` hook command exactly as it is in `hooks.json` with this JSON as input:

   ```
   {"hook_event_name":"PostToolUse","session_id":"install-test","cwd":"<that folder>","tool_name":"Bash","tool_input":{"command":"pwd"}}
   ```

   After that, `git status --short` in that folder must print nothing.

If something failed, fix it and check again. If you can't fix it, say honestly what doesn't work.

## 5. Tell the user

Keep it short and cover four things:

1. **What was installed** and where the backup of the previous files is.
2. **What they need to do.** The hooks won't run without this step. If this is an update and the hook commands haven't changed, the user doesn't need to do anything: say so and skip the step.
   - In the app: open Settings. In the left column, find the Coding group → Hooks → the User config row. It shows four commands marked New hook: `UserPromptSubmit`, `SessionStart`, `PostToolUse` and `Stop`. Press **Trust** on each one (this allows the command to run) and make sure its switch is on. If the commands aren't there, press **Reload hooks** or restart the app.
   - In the terminal: the `/hooks` command.
   - The warning that hooks run outside the sandbox is normal. Explain what these hooks do: the first two print a reminder, the third and fourth check the plan and the answer and keep the task list out of the user's commits. They send nothing to the internet.
3. **When it starts working.** In new chats, Codex reads the rules automatically. In old chats, the user needs to write: “Re-read AGENTS.md from the Codex settings folder”.
4. **Three questions to get to know them.** Skip them if `about-me.md` already has the answers. Ask all three at once; this is an exception to “one question at a time”. They can answer in any form or write “skip”:
   - What is your name and what do you do?
   - What makes answers easier for you to read: short or detailed, with steps or without?
   - What drives you crazy in AI answers?

Write the answers into `about-me.md`, under “About them”, in the user's own words. Leave out anything that file says not to record. Where they didn't answer, leave the line as it was.

## How to undo everything

If the user asks to remove the kit, restore the files from the newest `backups/before-claude-mode_…` folder, and move the files that didn't exist before into that same folder. If the user added their own hooks later, keep them working: leave `hooks.json` in place with only their hooks in it. Ask what to do with `about-me.md`, `about-me-history.md` and the `project-notes` folder, and leave them in place until the user answers: they may contain useful notes by now. Leave the task lists (`TASK.md`, `TASK-<topic>.md`, `HISTORY.md`) in the user's projects and say that they are there. The kit hid them from Git with lines under `# Codex task list (Claude Mode for Codex)` in `.git/info/exclude`. Remove those lines if the user wants Git to show the files again.
