# Changes after M15

## CC-243: SKILL.md front matter quoted (portability)
- The `description:` line in `scholarship-fellowship-intelligence/SKILL.md` is now wrapped in double quotes. The words are unchanged.
- Why: the line contains ": " ("skill: when both are installed"). Claude Code accepts that. Strict YAML readers, such as the open `skills` installer, reject it with "Nested mappings are not allowed" and skip the skill.
- Effect: the skill now installs through `npx skills add`. Behaviour is unchanged. 603 tests pass on Python 3.13.
- Side effect: the SHA-256 of `SKILL.md` no longer matches `M15/MANIFEST.sha256`. That manifest records the M15 state and is left as it was.
- Added: `README.md`, `install.sh`.

## CC-245: import step and private folders (draft, not run on any model)
- `sfi_store.py import --file EXPORT --candidate-consent [--replace]` restores a candidate from a file made by `export`. All or nothing: every file is checked against its contract, must belong to the exported candidate and sit at its own path; unknown files, unsafe paths and history copies are not imported (history is skipped). An existing candidate is refused unless `--replace`, which keeps the old folder in `.import-backup/`. 24 new tests (`tests/test_m16_import.py`).
- Fix found on the way: `put` created folders above the last level (for example `applications/<programme>`) with default permissions (0755). Every level is now 0700, as the docstring said. The data root was already 0700, so no one else could reach them.
- `SKILL.md` §3 says when to offer an export and how to import; §6 lists the new command.
- Tests: 627 pass on Python 3.13. The new test file also passes on 3.11 and 3.12. No model has run the new SKILL.md text.

## Devices (after CC-243)
- Added `dist/scholarship-fellowship-intelligence.zip`: a reproducible upload file for claude.ai (web, desktop, phone). `install.sh --zip` builds it, `--verify-zip` checks it is current and meets the upload rules (one root folder named like the skill, SKILL.md, valid name, description under 1024).
- README: claude.ai install steps and what changes there. Skill rules unchanged. The phone app, the claude.ai sandbox and the export-and-attach workflow are untested.

## CC-244 (DRAFT, not approved, not run on any model): browser fallback and deeper search
- `references/rules-untrusted-content.md` §3: one exception to "no other tool". When `sfi_fetch.py` exits 0 but the page shows under 300 characters of visible text, the agent may open that URL once in its own browser, read-only (no login, CAPTCHA, forms or off-site links). Method OPENED-EXCERPT, confidence at most MEDIUM_HIGH, key facts confirmed elsewhere. Never after exit 2, 3, 4 or 5.
- `references/pack-c2-opportunities.md`: step 1 says to use the search tool's deeper mode for discovery; new step 4a points to the exception.
- No script, schema or test changed. OPENED-EXCERPT already exists. The MEDIUM_HIGH cap is a rule, not enforced by a script.
- Tested 2026-12-22 on stand-in pages: see `eval/cc244/RESULTS.md`. One sentence (scan the rendered text with `sfi_page.py --plain`) was added after the runs and is untested. Version not bumped.

## Licence
- Added an MIT `LICENSE` (`LICENSE` at the repository root, `LICENSE.txt` in the skill folder) and a README licence note. No code changed.

## Public release
- The milestone build records (`M01` to `M15`), the CC-244 test evidence (`eval/`) and the old git history are not part of the public repository. Earlier entries above name files in them (for example `M15/MANIFEST.sha256`, `eval/cc244/RESULTS.md`); those files are in the maintainer's private archive. The skill's references such as "M01/07 §2.4" point to the same archive. Skill behaviour, scripts and tests are unchanged: 627 tests pass.

## CC-246: Python 3.9 or newer (was 3.11)
- Approved by the maintainer. The minimum Python is now 3.9, so the Python that comes with a Mac works without Homebrew. Changed: `install.sh` check, `SKILL.md` section 2, README.
- One code change: `sfi_validate._valid_datetime` pads or cuts the fraction of a second to 6 digits before parsing. Before, a timestamp such as `10:00:00.5Z` was valid on 3.11 and later and refused on 3.9 and 3.10. Now it is valid on all of them. The `sfi_dates` and other date checks already allowed one form only, so they did not change.
- 3 new tests (`tests/test_m17_python39.py`); the timestamp test fails on 3.9 without the fix.
- Tested on Linux only. Not tested on a Mac, and not tested on Apple's own Python 3.9 (different SSL library).

## CC-247: Mac certificate fix and a plain network error
- Found on a real Mac (Python 3.14.11 from python.org): every page fetch stopped with `ROBOTS_UNREADABLE (URLError)` because that Python had no certificate list (`CERTIFICATE_VERIFY_FAILED`). Setting `SSL_CERT_FILE=/etc/ssl/cert.pem` fixed it by hand.
- `sfi_fetch.py` now does that itself, only on macOS, only when Python found no certificates and no certificate variable is set. Certificate checking stays on.
- Network errors now name the real reason, and a certificate failure adds the fix. Before they said only `URLError`.
- 8 new tests (`tests/test_m18_certificates.py`). Tested: the logic with a stand-in, and the message against a real certificate failure on Linux. Not tested: the fallback itself on a Mac. The maintainer's Mac needs to confirm it.
