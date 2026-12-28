# Claude Mode for Codex

**Codex that looks before it answers, asks before it guesses, and checks its work before it says “done”.**

Write the way you think: fast, messy, three thoughts at once. Codex works out what you meant, in the language you write in.

This is a small set of rules and hooks for OpenAI Codex, tuned on GPT-6.3-Astra. You paste one message, and Codex installs it for all your projects.

## Install

**1. Paste this into a new Codex chat:**

```
Install https://github.com/FicusFicusov/claude-mode-for-codex
Follow INSTALL.md. Keep my existing settings.
```

Codex will ask for permission to download the kit and to write to its settings folder. It backs up your current settings first.

**2. Turn on the four hooks.** A hook is a small command that Codex runs by itself. Codex doesn't run new hooks until you allow them, so this step is yours:

Settings → **Coding** group → **Hooks** → **User config** → press **Trust** on each of the four.

**Not sure whether to trust them?** Before you press the button, ask Codex: “Read the four hooks from this kit and tell me in plain words what each one runs and what it can change.” Without Trust the rules still work, but the reminders and the final check don't.

If you don't see them, press **Reload hooks** or restart the app. In the terminal version, use `/hooks`.

**3. Start a new chat in any project** and write as usual.

<details>
<summary>The link doesn't work for you? Install from a ZIP</summary>

Download [claude-mode-for-codex.zip](https://github.com/FicusFicusov/claude-mode-for-codex/releases/latest/download/claude-mode-for-codex.zip) and unpack it. In Codex, choose **File → Open Folder…**, pick the unpacked folder, start a new chat and send:

```
Read INSTALL.md in this folder and follow it. Keep my existing settings.
```

Then do steps 2 and 3 above.

</details>

**Already have the kit?** Paste the same message again. Codex updates it and keeps your own rules and notes. If you installed from a ZIP, download the new one first.

## What changes

| Sounds familiar? | With the kit |
|---|---|
| It answers before opening the file you mean | It opens the file or screenshot first |
| It picks one reading of your message and runs with it | It looks for a second reading first. If the project doesn't settle it, it asks one question with both and recommends one |
| You say “look at how others do it and make it better”, and it asks how much to change | It looks, decides and shows you the result. It only asks about what you meant |
| It loses the third of your five requests | It keeps a task list in `TASK.md`, with your own words quoted |
| It fixes one button and leaves the same problem next to it | It fixes the problem everywhere, plus obvious errors on the way |
| It builds for the neat example, and your real file breaks it | It names the worst cases before it starts and builds for them: a damaged file, an empty field, an unknown value |
| It takes the easy way and loses what you liked | It asks itself what you would lose, then fixes the problem where it starts |
| It invents a new way to do what your project already does | It looks for how your project already does it and reuses that |
| You repeat the same project rule in every chat | It writes the rule into that project's notes, and every new chat reads them |
| Its short answer leaves out half of what it found | You get a short answer in the chat and a file with every condition and case it worked through |
| It says “done” without looking | A hook sends it back to compare the result with your request |
| It turns a “thanks!” or a typo into a big project | Chat gets a short reply, a small edit gets one line in the task list, and only real tasks take the full path |
| It forgets how you talk | It keeps notes about you in a file you can read and edit |

It still asks before it commits, publishes, deletes or spends anything.

## A real example

We gave Codex a tiny shopping-list app with the first version of this kit’s rules and one vague complaint:

> I was crossing things out in the shop and the milk vanished again, I hate this

**First it opened the app’s files. Then it asked:**

> What happened just before Milk vanished? This will help me tell whether it was hidden or lost.

It offered five possible answers to pick from, “I’m not sure” included.

**It didn’t patch the first suspicious line.** It replayed the steps and found the real causes:

> I reproduced two ways the list can lose Milk. In a filtered list, tapping × on Bread can delete Milk instead. A newly added item can also disappear after a reload. I’ll fix both and keep the filters working as they do now.

This was one run on a practice project, with the rules but without the hooks. Yours will differ.

## What's inside

Everything goes into your Codex settings folder, usually `~/.codex`.

| File | What it does |
|---|---|
| [`AGENTS.md`](files/AGENTS.md) | The rules: a nine-step path from your message to a checked result |
| [`about-me.md`](files/about-me.md) | Notes about you. Almost empty at first; Codex fills it in as you talk |
| [`about-me-history.md`](files/about-me-history.md) | What changed in those notes, and why |
| `project-notes/` | One file of rules per project. Codex creates it when you state the first rule |
| [`hooks.json`](files/hooks.json) | The four hooks |
| [`final_check.py`](files/hooks/final_check.py) | The check before handing work over |
| [`remind.py`](files/hooks/remind.py) | Reminders for Windows |

| Hook | When it runs | What it does |
|---|---|---|
| `UserPromptSubmit` | You send a message | Reminds Codex to look first and answer second |
| `SessionStart` | A long chat was compacted | Makes it re-read the rules and the plan |
| `PostToolUse` | Codex used a tool | Notices that something changed. Keeps the task list out of your commits |
| `Stop` | Codex is about to finish | Sends it back to check its work. Stays quiet on small edits and while Codex waits for your answer |

The hooks send nothing to the internet and don't change your project's files. If your project uses Git (a tool that saves versions of your files), one hook adds the task list to a private list of files that Git skips, `.git/info/exclude`. That list never leaves your computer. They are short, so read them before you trust them.

## Good to know

- **These are instructions, not guarantees.** Codex will still get you wrong sometimes. Tell it, and it writes the lesson down.
- **You will see `TASK.md` and `HISTORY.md` in your projects.** `TASK.md` is the work still to do, `HISTORY.md` is what's done and checked. The kit keeps both out of your commits by itself and doesn't touch your `.gitignore`. Want to commit them? Look through them first, because they quote your messages, then ask Codex to run `git add -f` on them once.
- **Project notes stay on your computer,** in the Codex settings folder, so they can't end up in a public repository. Codex may ask for permission to write there.
- **Your personal details stay out of your repositories.** The rules tell Codex to check every commit and push for them. Look through important commits yourself too.
- **It is slower on big tasks.** Codex thinks and checks more, so it also uses more of your limit.
- **You may see the summary twice.** The second one comes after the check. Read the last one.
- **Your model and other settings stay yours.** The kit doesn't touch `config.toml`, the file where Codex keeps them.
- **Tested on a Mac** with GPT-6.3-Astra at `max` reasoning. Windows support is written but not tested yet. If you try it, please [open an issue](https://github.com/FicusFicusov/claude-mode-for-codex/issues).
- **The final check needs Python 3.9 or newer.** Codex looks for it during the installation and tells you if it is missing.
- **The rules are in English; your chat doesn't have to be.** Codex answers in your language.

## Undo

Paste this into a new chat:

```
Undo Claude Mode for Codex. Follow “How to undo everything” in INSTALL.md from the newest
backups/before-claude-mode folder in my Codex settings folder.
```

Your previous settings come back from the backup.

## Is this really Claude?

No. The model is still the one you use in Codex. The kit only changes how it works with you: closer to what people like about Claude. It contains no Claude code and no Claude system prompts, and it never contacts Anthropic.

This is an independent, unofficial project. It is not affiliated with or endorsed by OpenAI or Anthropic. Codex, GPT and Claude are trademarks of their owners.

## Tests

```
python3 -m unittest discover -s tests
```

## License

[MIT](LICENSE)
