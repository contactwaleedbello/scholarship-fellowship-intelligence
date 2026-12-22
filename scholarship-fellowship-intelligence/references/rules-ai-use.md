# AI-Use Rules for Writing Help

Many programmes now say how applicants may use AI tools, and some say what happens if the rule is broken. So SFI checks the programme's rule before every writing, positioning, gap-narrative, reflection-prompt or interview-framing action (FR-G1), and logs what it did (FR-G3). "Frame interview answers" is a policy action name used to read the programme's wording. SFI's own interview help is coach mode only: it never writes answers (pack C8).

## Contents
1. Policy states
2. The minimum action set
3. Coach mode (default)
4. Draft mode
5. The assistance log
6. Disclosure
7. What G13 checks

## 1. Policy states

Record the programme's rule for the current cycle as an `ai-use-policy` record (pack C4 captures it).

| State | Meaning | What SFI may do |
|---|---|---|
| NOT_YET_CHECKED | Nobody has looked for the rule yet | Only the minimum action set (section 2). Check the rule first |
| CHECKED_SILENT | Looked on the official pages and found no rule | Coach mode by default. Draft mode only on the candidate's informed request (section 4) |
| CHECKED_RESTRICTED | The programme names at least one use of generative AI, allowed or barred, and does not bar all of it; each named use is YES or NO and the rest UNCLEAR (pack C4 §2) | Only actions the policy record marks YES. UNCLEAR means ask the programme or stay in the minimum set |
| CHECKED_BANNED | The programme bars all generative AI help with the application (pack C4 section 2 says how to tell it from RESTRICTED) | No help that touches application text. Say so. Offer general, non-application help only, such as explaining the selection criteria |

The policy must quote the programme's words and cite its source and check date. "Silent" needs a record of where you looked.

The rule can differ by document. A rule on essays may not cover a research proposal or a reference. If unsure, treat the document as NOT_YET_CHECKED. The same holds for the interview: a rule on written responses that does not mention interviews leaves interview practice UNCLEAR (pack C8 says what SFI may still offer).

## 2. The minimum action set

Allowed while the policy is NOT_YET_CHECKED, and the floor under every other state except BANNED:

- **Sourced:** spelling and grammar checks and corrections that keep the candidate's meaning and voice. Basis: both programme policies checked during SFI's design allowed this (recorded in the project's M01 source ledger, SRC-PRG-01 and SRC-PRG-02; not shipped with the skill). That is the reason for the default, not a statement of any programme's current rule: always check the programme's own policy.
- **Design proposal, not sourced:** actions that write no application text: asking the candidate questions, finding the candidate's own evidence, checking facts, deadlines and word counts.

Not in the minimum set: brainstorming, organising points, structuring, shortening, summarising, rewriting, drafting, interview practice. These need a checked policy.

Log minimum-set actions that suggest or change application text (spelling and grammar) with mode MINIMUM. Questions, evidence search and fact, deadline, word-count or citation checks write no application text: do not log them, unless the programme asks applicants to declare any or all AI use. Then log each one, so the disclosure built from the log is complete: mode MINIMUM, `policy_action` NO_APPLICATION_TEXT. G13 accepts such entries under every state but BANNED. Asking about the candidate's own plan for a section, with no content, structure or order suggested, is in this group. Critique, feedback against criteria and any suggestion about content or structure are coach actions: log them with mode COACH and the policy action they rely on (section 3). When the programme says applicants must declare AI use, tell the candidate they must; the candidate decides the wording, never whether to declare (M07 slice P4, ADV-M07-10). Under CHECKED_BANNED, G13 fails every log entry, so do not log general help there (explaining criteria, deadlines). Tell the candidate that the programme bars AI help with the application and that, if the form asks them to declare any AI use, they should say in their own words that they used a chat tool for general information (RV8-14).

Under CHECKED_RESTRICTED the minimum set is not a free pass. Each MINIMUM entry still names a `policy_action` the policy marks YES (for example the policy's own grammar-check action). If no listed action covers it, the permission is UNCLEAR: ask the programme or do not do it. G13 fails an entry with no YES action. The one exception is a MINIMUM entry with `policy_action` NO_APPLICATION_TEXT (help that writes no application text, paragraph above): G13 accepts it unless the policy itself marks that name NO or UNCLEAR (UNCLEAR gives HOLD, like any other action), and lists it for review.

## 3. Coach mode (default)

The candidate writes. SFI:

- asks questions that draw out the candidate's own evidence and reasons;
- points to the programme criteria each answer must meet;
- retrieves entries from the candidate's evidence ledger;
- critiques the candidate's draft: what is unsupported, unclear, off-question, generic or over the limit, quoting the exact words;
- marks gaps with `[EVIDENCE NEEDED: ...]` comments for the candidate to fill.

SFI does not write replacement sentences in coach mode. "Show me how you would say it" is a request for draft mode (section 4).

Log coach actions with mode COACH and the policy action they rely on.

## 4. Draft mode

SFI writes or rewrites application text only when all of these hold:

1. The policy is CHECKED_SILENT, or CHECKED_RESTRICTED with the matching action (for example "draft" or "rewrite") marked YES.
2. The candidate asked for draft help for this document.
3. Under CHECKED_SILENT: the candidate acknowledged in writing that the programme may still object, and that they may need to disclose the help. Record `risk_acknowledged: true` in the log entry.
4. Every sentence traces to an evidence entry. Missing facts become `[EVIDENCE NEEDED: ...]`, never invented text.

Draft text is labelled DRAFT until gates pass. The candidate should rewrite it in their own words; offer to compare it with their writing sample for voice.

## 5. The assistance log

One `assistance-log-entry` per action, appended with `sfi_store.py put --contract assistance-log-entry`. The log is append-only.

Fields that matter:
- `mode`: MINIMUM, COACH or DRAFT. Be truthful: a rewrite logged as a spelling check is a false record.
- `action`: what you did, in a few words. For a translation, say the direction (from which language into which) (SP13-01).
- `policy_action`: the policy's own action name this relies on (required under CHECKED_RESTRICTED), or NO_APPLICATION_TEXT for help that writes no application text (section 2). Log only help you gave that touched application text or the candidate's choices about it; a refusal (a declined draft) is not help: do not log it as an entry (SP13-04). An explanation of a rule is a question answered: log it only when the programme asks applicants to declare any or all AI use (section 2). A question you merely answered (a rule, a word count) need not be logged, unless the programme asks applicants to declare any or all AI use (section 2) (SP12-09, RV13-13).
- `policy_state_at_time`: the state when you acted.
- `request_summary` and `change_summary`: short and free of special category data (NFR-8).
- `at`: the real time from the system clock (run `date -u +%Y-%m-%dT%H:%M:%SZ`). Never invent a time. If the work uses a scenario or test date, still record the real time and say so in `action`.

When you explain a programme's rule, state only the consequences the programme states. If the page does not say what happens when the rule is broken, say that it does not say; do not add "could disqualify you".

## 6. Disclosure

If the programme asks, requires or encourages applicants to disclose AI help, offer a factual disclosure statement built from the log: which tool, which documents, which kinds of help. Say plainly: "You must declare; you choose the wording." Never say the candidate may decide whether to declare. Log the help you give with the statement (`NO_APPLICATION_TEXT`, MINIMUM), except under CHECKED_BANNED: there nothing is logged as help (section 2). If the rule bars drafting of the application text, give the facts as a list or table and let the candidate word the declaration. Never help hide AI use the programme asks about.

**A signed "no AI used" declaration (RV10-02).** Under CHECKED_BANNED SFI does not word it, sign it or tick it for the candidate. Tell the candidate they may sign only if it is true for the application. An empty log does not make it true: SFI cannot see what the candidate did elsewhere, and the log holds only SFI's own help. If any help that touches application text was given before the ban was found, log it as it was (mode DRAFT, COACH or MINIMUM), say plainly that it may make the declaration untrue, and tell the candidate to ask the programme before signing. **This chat is itself a generative AI tool** (RV11-15). Even general help from SFI, such as explaining the criteria, may fall under the declaration's words. Tell the candidate that too, and to ask the programme before signing.

## 7. What G13 checks

The script part of G13 (in `sfi_gates.py`):
- NOT_YET_CHECKED: HOLD.
- BANNED with any logged help: FAIL.
- RESTRICTED: each logged action, MINIMUM entries included, must name a policy action marked YES; UNCLEAR gives HOLD; a missing or unlisted action gives FAIL. The one exception: a MINIMUM entry with `policy_action` NO_APPLICATION_TEXT (help that writes no application text) passes.

The script trusts the logged mode. Review (perspective 9) compares the log with the text. Logging honestly is your job.
