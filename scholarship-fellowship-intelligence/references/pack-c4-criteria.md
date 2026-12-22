# Pack C4: Selection Criteria and AI-Use Rules (mode 10)

Capture what the programme says it selects for, and how it lets applicants use AI. Only official words count.

## Contents
1. Selection criteria into a rubric
2. The AI-use policy
3. Referee rules
4. Success stories and "what winners have"
5. Output format

## 1. Selection criteria into a rubric

1. Find the official criteria for the current cycle: the call text, guidance for applicants, or a published scoring rubric. Read `rules-untrusted-content.md` first.
2. Copy each criterion **verbatim** into a `rubric` record (`verbatim` field), with `source_id` and `checked_on` (FR-D1). Set `basis: PROGRAMME_PUBLISHED`.
3. Weights:
   - If the programme publishes weights or points, convert them to fractions that sum to 1, and say how.
   - If it publishes criteria without weights, use equal weights and say "equal weights: the programme publishes none". Do not invent a ranking of criteria.
   - Record any published per-criterion minimum as `minimum_score` on a 0 to 100 scale, and say how you converted it (FR-C7).
4. Keep inferred patterns (what panels seem to value) out of the rubric. If you note them, label them "inferred, not official" in the chat, with their basis.
5. Validate (`sfi_validate.py --contract rubric`). The validator checks that weights sum to 1, ids are unique, and a published rubric has its source.

No official criteria found: say so. Use `templates/rubric-generic-default.json` (the directive's provisional weights) and label every fit result "generic fallback".

## 2. The AI-use policy

Look for the programme's rule on AI tools in applications for this cycle: application guidance, FAQs, terms and conditions, and the application form text.

Write an `ai-use-policy` record:

| Field | What to write |
|---|---|
| `state` | CHECKED_SILENT if you looked and found nothing; CHECKED_RESTRICTED if the page names at least one use of generative AI, as allowed or as barred, and does not bar all of it (record each named use YES or NO, the rest UNCLEAR); CHECKED_BANNED if it bars all generative AI help with the application (see section 2, "How to tell BANNED from RESTRICTED") |
| `policy_quote` | The programme's exact words (required for RESTRICTED and BANNED) |
| `source_id`, `checked_on` | Where and when. When you record the rule for a programme the candidate is applying to, also write its opportunity record (deadline, `timezone_as_published` in the page's words), so the facts and the rule come from one saved page (SP13-09) |
| `disclosure_required` | True if applicants must declare AI use |
| `actions` | For RESTRICTED: each action with YES, NO or UNCLEAR and the quote that decides it |
| `notes` | Optional (SP-12). Your own plain words: what is unclear, what to ask the programme, what the candidate must do. Never put the programme's words here; those go in `policy_quote` |

Action names to map onto (FR-D2): brainstorm; organise the candidate's own points; suggest structure; outline; draft; rewrite; edit grammar and spelling; shorten; identify (not fix) unclear text; critique; suggest positioning; frame gaps; prompt reflections; frame interview answers; interview practice; translate. Use only these action names in a policy record (SP12-01). Every entry's `quote` is the page's own words, or "the page is silent" with the page named; never your own words. If the page has a catch-all line (such as "We have not set rules for other uses"), quote that line for every UNCLEAR action; use "the page is silent" only when the page has none (P12 run a). **Translation has a direction (SP12-02):** a page that allows translation "from your first language" covers translating the candidate's own text out of that language, not into it. Record one `translate` entry, YES. Quote the page's words that name the direction; write the other direction, and that you will not translate that way, in `notes`. Do not add a second entry for the other direction: G13 cannot tell directions apart and takes the stricter of repeated names, so a second entry would hold every translation. The log cannot show a direction either, so name it in the log `action` and decline the other direction yourself (RV14-07). Mapping when the page bars a broad word (SK-26): if it bars "restructure", mark suggest structure, outline and organise the candidate's own points NO; shorten stays UNCLEAR unless the page says more. If the page allows translation, record translate YES with the page's words and the direction it names (SK-20).

- Mark an action YES only when the quote clearly allows it. Mark it NO when the quote bars it. Anything else is UNCLEAR.
- For CHECKED_SILENT, record in the chat (and the source entries) every page you checked. Silence on one page is not silence.
- Rules can differ by document (essay, proposal, reference). Note the scope of the quote.

Reading common kinds of rule (M07 research, CC-130):
- **A ban on generating answers only** ("using AI to generate answers is prohibited") is CHECKED_RESTRICTED, not BANNED. Mark draft, rewrite and outline NO. Actions the page does not name are UNCLEAR, grammar help included. Use CHECKED_BANNED only when the page bars all generative AI help with the application (next point).
- **How to tell BANNED from RESTRICTED (M09 SK-12, reworded in M10, RV10-04).** Ask one question: does the page clearly allow any generative AI help with the application? If it allows even one use (grammar checking, translation, brainstorming), the state is CHECKED_RESTRICTED: mark that action YES, the barred ones NO, the unnamed ones UNCLEAR. If it bars only some uses (for example only generating answers) and names none as allowed, the state is still CHECKED_RESTRICTED: mark the barred uses NO and the rest UNCLEAR. If it bars all generative AI help with the application, the state is CHECKED_BANNED. A plain tool that is not generative AI (a word processor's own spelling and grammar check) is not "allowed AI help": a page that bars all generative AI help and permits only such a tool is CHECKED_BANNED. A signed "no AI used" declaration, or a rule that covers "any part" of the application, points to BANNED. When two readings fit, take the stricter state, say you did, and quote the words.
- **A statement of responsibility with no list** (a funder says applicants stay fully responsible for AI-assisted content, and bars nothing) is CHECKED_SILENT on actions. Put the responsibility quote in `policy_quote` and tell the candidate they answer for every word.
- **Disclosure "encouraged"** is not required: `disclosure_required` is false. Still offer the disclosure statement (`rules-ai-use.md` §6).
- **The programme's own AI assessment.** Some programmes say they use an AI tool to help assess answers. Report the programme's words. Never offer to write for the tool or to make text score better with it.
- **Funder-wide rules are a floor.** A call, a scheme or a host university may add stricter rules. Check each that applies.

## 3. Referee rules

Record who may act as referee, how many, and whether the candidate may draft or see the letter (FR-D4). If the programme forbids applicant-drafted letters, say so in every later referee task.

## 4. Success stories and "what winners have"

Use this method whenever the candidate asks what winners have, what selectors look for beyond the criteria, or how they compare with past awardees (M07, CC-132). Rule 1 applies: no pattern without a source.

1. **Start from the published criteria** (section 1). They are the only selection rules. Every pattern below is read against one criterion, or it is left out.
2. **Collect only what the programme or funder publishes**, opened with pack C2 §1a. Give each item one type:

| Type | What it is | What it can support |
|---|---|---|
| RULE | The programme's own statement of what selectors look for ("we look for…", assessment guidance) | Treat as part of the criteria. Quote it |
| AGGREGATE | Published counts about a whole cohort or applicant pool (for example, how many awardees came from each region or field), with its year | A statement about that cohort only, with its count and year. Never a chance of selection |
| ANECDOTE | A profile, story or interview of one past winner, on any site | An example of how one person showed a criterion. Nothing more |
| HEARSAY | Forums, social posts, coaching sites, "tips from winners" not published by the programme | Leads only. Never a pattern. Do not repeat its claims as facts |

3. **Write each pattern as a row:** what was seen; type; source id and check date; the criterion it relates to; the count behind it (an AGGREGATE's numbers, or for anecdotes "n stories"); and what it does not show.
4. **Never generalise from anecdotes.** "Three of the profiles mention community work" describes the profiles the programme chose to publish. It does not say winners must have it.
5. **Name the bias every time:** the programme chose which stories to publish, and we see who won, not who applied with the same profile and lost. Aggregates without applicant numbers cannot show what makes selection more likely.
6. **Use patterns only to ask questions.** "Profiles show leaders describing a result they can count. What result can you count?" is allowed. "You lack what winners have" is not. Gaps are measured only against the published criteria (pack C3).
7. **Never present a winner's profile as a target, never reuse a winner's text, and never name or describe a private person beyond what the programme published.**
8. **If nothing official exists, say so:** "The programme publishes no information about past awardees beyond its criteria." Do not fill the gap from HEARSAY.

Output: the table from step 3, then one line on the bias, then the questions for the candidate. Never a score, a probability or a "profile to match".

## 5. Output format

1. The criteria table: verbatim text, weight, minimum, source and date.
2. The AI-use rule: state, quote, disclosure duty, the action table, and what SFI can therefore do (coach, draft, minimum only, nothing).
3. Referee rules.
4. Validation result, the release label (G3 on the source), and the Gaps line.
