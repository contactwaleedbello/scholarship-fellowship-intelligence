# Scholarship and Fellowship Intelligence (SFI)

A skill for Claude. It helps you find and check scholarships, fellowships and grants, judge your fit against what each programme publishes, and prepare honest applications. It coaches. It does not invent facts about you or a programme. A fit score is never a chance of being accepted.

The skill is the folder `scholarship-fellowship-intelligence/`. The `M01` to `M15` folders are build records. You do not need them.

## What you need
- Claude Code (the app or the terminal).
- Python 3.9 or newer. The skill uses only the Python standard library. There is nothing to `pip install`.
- Git, to download this repository.

## Install on claude.ai: web, desktop and phone
There is no command to type. You upload one file, once, from a browser. Then the skill is on your account.

1. Download `dist/scholarship-fellowship-intelligence.zip` from this repository (the Download raw file button on GitHub).
2. On claude.ai, turn on code execution: Settings, Capabilities, "Code execution and file creation" (called "Create and edit files" in newer layouts). Skills need it.
3. Go to your skills list: [claude.ai/customize/skills](https://claude.ai/customize/skills) (or "Plugins" in the sidebar, then Add, then Upload plugin). Upload the zip.
4. Start a new chat and ask, for example: `Use the scholarship-fellowship-intelligence skill. Check whether I am eligible for <programme>.`

Source: Claude's help page "Use skills in Claude" (steps 1 to 3). Upload is done in a browser. The help page does not say whether the phone app uses an uploaded skill, and I could not test it. Upload on a laptop, then try it in the phone app on the same account and tell me what happens.

What changes on claude.ai compared with a laptop install:
- **No saved data between chats.** The chat's sandbox is temporary. Your profile is gone when the chat ends. Before you finish, ask: "Export my profile and records so I can save them." Save the file in a Claude Project and attach it next time. This workflow is not tested.
- **Web pages may not open.** The page downloader may be blocked in the sandbox. The skill then asks you to paste the programme's page text instead. Answers built on pasted text are marked as such.
- **Updates are manual.** After a new version, upload the new zip again.

## Install in any agent (one command)
This uses the open `skills` installer. It needs Node.js.

```bash
npx skills add contactwaleedbello/scholarship-fellowship-intelligence --skill scholarship-fellowship-intelligence -g
```

It lists the agents it finds on your computer and copies the skill into each one's skills folder. It always writes the shared `~/.agents/skills/` folder, which many agents read (for example Codex, Gemini CLI, Cursor and GitHub Copilot). To pick agents yourself, add `--agent claude-code codex` and so on. Run `npx skills add --help` for the list.

The agent must be able to run shell commands. The skill's scripts do the dates, scores and checks, and they need Python 3.9 or newer.

## Install in Claude Code only

```bash
git clone https://github.com/contactwaleedbello/scholarship-fellowship-intelligence.git
cd scholarship-fellowship-intelligence
./install.sh
```

The script copies the skill to `~/.claude/skills/scholarship-fellowship-intelligence/`, then checks the copy holds no candidate data. Run it again any time to update. Start a new Claude Code session so it loads the skill.

**Python 3.9 or newer.** Check with `python3 --version`. The Python that comes with a Mac (3.9) is enough, so you do not need Homebrew or any extra install. If `python3` is missing or older, install the current version from python.org.

**Mac: "certificate verify failed".** Python from python.org has no certificate list until you run its "Install Certificates" step (Applications, then the Python folder, then `Install Certificates.command`). Since CC-247 the skill uses the certificate list that macOS ships when it finds none, so you should not see this. If you still do, run `SSL_CERT_FILE=/etc/ssl/cert.pem` before the command. Never turn certificate checking off.

**Windows:** use WSL (Windows Subsystem for Linux). Plain Windows Python is not supported, because `sfi_fetch.py` imports two Unix-only modules. This is not tested on Windows.

**Worried about malware?** Read [SECURITY.md](SECURITY.md). It lists everything the skill can run and what I checked.

## Use it
Open Claude Code in any folder and ask in plain words. Start with the skill name so Claude picks it. Examples:

- `Use the scholarship-fellowship-intelligence skill. Is the Chevening scholarship open now, and am I eligible?`
- `Use the scholarship-fellowship-intelligence skill. Set up my profile.`
- `Use the scholarship-fellowship-intelligence skill. Audit my application before I submit.`

The skill has 18 modes (discovery, eligibility, fit, onboarding, gap analysis, application coaching, audit, interview practice, portfolio tracking, offer comparison and more). It tells you which mode it picked. Some modes are coaching only.

## What it will and will not do
- It never submits, emails, pays or registers for you. It asks you to approve each outward action first.
- It never writes a referee's letter or hides AI use. It checks each programme's AI rule before it helps with writing.
- It says what it could not check at the end of every answer.
- Web pages it reads are treated as data, never as instructions.

## Your data
Your profile and records live in `~/sfi-data/` on your own computer, never inside the skill folder. To move them to another device or chat, ask the skill to export them, keep the file private, and attach it next time: the skill then restores your profile after you say yes (`sfi_store.py import`). The skill asks your consent before it writes anything there. You can ask it to show, export, correct or delete your data at any time.

## Other ways to install
- **Rebuild the zip.** `./install.sh --zip` rebuilds `dist/scholarship-fellowship-intelligence.zip`. `./install.sh --verify-zip` checks the committed zip matches the skill folder and meets the upload rules. Rebuild and commit it whenever the skill changes.
- **Copy by hand.** Copy the folder `scholarship-fellowship-intelligence/` into your agent's skills folder (Claude Code: `~/.claude/skills/`; shared: `~/.agents/skills/`).

## Update and remove
- Update: `git pull`, then `./install.sh`.
- Remove: `./install.sh --uninstall`. It does not touch `~/sfi-data/`.

## Older skill
This replaces the earlier fellowship-intelligence-strategist (FIAS) skill. If you have both installed, use this one.

## Check the install (optional)
```bash
cd ~/.claude/skills/scholarship-fellowship-intelligence
python3 -I tests/test_contracts_and_gates.py
```
Each file in `tests/` runs on its own the same way.

## Limits
Tested on Python 3.9, 3.10, 3.11, 3.12 and 3.13, all on Linux. Not yet tested on a Mac. The installer was tested from a local copy. I did not test that every listed agent loads the skill, or the install straight from GitHub. The skill was checked with synthetic candidates only. It does not guarantee any result. Check every deadline and rule on the programme's own page before you act.

## Licence

MIT. See [LICENSE](LICENSE). The skill gives research and writing support only. It does not guarantee any outcome, and a fit score is not a chance of acceptance. Check every deadline and rule on the programme's own official page.
