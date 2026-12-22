# Security notes and audit (22 December 2026)

Short answer: the skill is plain Python (standard library only) plus text files. It installs nothing, asks for no password, runs no other program and sends nothing to anyone except the public web pages you ask it to read. Below is what I checked and what I did not.

## What the skill can do on your computer
| Action | Where | Detail |
|---|---|---|
| Run Python scripts | `scholarship-fellowship-intelligence/scripts/` | 13 files, about 4,600 lines. Standard library only. No `pip install`. |
| Read public web pages | `sfi_fetch.py`, `sfi_monitor.py` | HTTPS only. Reads robots.txt first. Waits 10 seconds or more between requests to one site. Stops at a login wall or CAPTCHA. Does not log in. |
| Check DOIs | `sfi_citations.py` | Asks `doi.org` only. |
| Write files | your data folder `~/sfi-data/`, a pages folder you name, `~/.cache/sfi/fetch-state.json` (the wait timer) | Refuses to write inside the skill folder or a git repository. Files are created private (0600). |

## What I checked
- **Static scan (bandit 1.9.4) of `scripts/`:** 0 findings. No `subprocess`, `os.system`, `eval`, `exec`, `pickle`, `ctypes`, `socket`, or shell use anywhere in `scripts/`.
- **Network:** the only network code is in `sfi_fetch.py` (HTTPS client with certificate checking on). The script reads three environment variables, `SSL_CERT_FILE`, `REQUESTS_CA_BUNDLE` and `CURL_CA_BUNDLE`, only to find a certificate file. It reads no secrets.
- **Persistence:** no cron, launchd, systemd or login items. Nothing runs unless an assistant starts a script.
- **Hidden characters:** the scan found raw invisible and right-to-left override characters (U+202E and others) in two test files. They are test data for the page-sanitiser. They are harmless, but scanners flag them as a "Trojan Source" pattern and GitHub shows a warning on such files. **Fixed:** they are now written as `\uXXXX` escapes. Same values, same 603 passing tests, bandit High findings now 0.
- **Installer (`install.sh`):** reads and copies files only; no downloads, no `sudo`, no changes outside the skills folder. `--uninstall` removes only the skill folder and never touches `~/sfi-data`.
- **Tests:** 603 tests pass on Python 3.13 (and on 3.11, 3.12 at M15).

## Findings I did not fix
1. **Windows:** `sfi_fetch.py` imports `fcntl` and `pwd`, which exist only on Linux and macOS. On plain Windows Python, the fetcher, the citation checker and the monitor fail at import. Use WSL. Untested on Windows.
2. **Old build records:** the milestone records (`M01` to `M15`) and the model-run evidence (`eval/`) are not in this repository. They held a few raw invisible characters, left as recorded. They hold no private data. They are kept in the maintainer's private archive.
3. **Low-severity scan notes (11)** in the test files only: use of `assert` and `subprocess` in tests. Not shipped in behaviour.

## Not checked
- No antivirus engine scan (none available in my environment). Run your own on the folder if you want.
- No review of third-party tools: `npx skills` is a separate project; its installer warns that skills run with your agent's permissions. Read what you install.
- I have not seen the message that made your friend's assistant ask about Homebrew and malware, so I cannot say what triggered it.

## If your assistant asks about Homebrew or malware protection
- **Homebrew:** the skill needs Python 3.11 or newer. A Mac often has 3.9, so an assistant may suggest Homebrew to install a newer one. It is one way to do it. The python.org installer works too. Nothing in the skill needs Homebrew.
- **Malware or antivirus:** nothing in this skill installs software, disables security tools or asks for them to be off. If an assistant asks you to turn off protection, run an installer from the internet, or use `sudo`, do not do it, and send me the exact message.
- **Check the files yourself:** `scripts/` is short and readable. Search it for `subprocess`, `eval` or `exec`. You will find none.
