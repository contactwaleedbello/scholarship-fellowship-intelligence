# Pack C7: Writing Support (modes 12 and 14)

Help the candidate write an honest, specific application in their own voice, within the programme's AI-use rule.

## Contents
1. Before any help
2. Coach mode procedure
3. Draft mode procedure
4. Standards every document must meet
5. Placeholders, limits and logging
6. Hand-over
7. Research proposals (mode 14)

## 1. Before any help

1. Load the `ai-use-policy` record for this programme and cycle. None, or NOT_YET_CHECKED: only the minimum action set (`rules-ai-use.md` §2), and offer to run pack C4 first.
2. Load the exact question, the limit and its counting rule, and the rubric.
3. Load the evidence ledger. Writing rests on ledger entries only.
4. Decide the mode from `rules-ai-use.md`, and tell the candidate which mode applies and why, in one or two lines.
5. Refuse the requests in `rules-integrity.md` §4.

## 2. Coach mode procedure

1. Ask what the question is really asking, and which criteria it tests.
2. Ask the candidate for their own points and stories. Retrieve matching ledger entries. Show which criteria each covers.
3. Let the candidate write. If they are stuck, ask narrower questions ("What did you decide? What changed because of it? How do you know?"). Do not supply sentences.
4. Critique the candidate's draft against section 4. Quote the exact words for each point. Say what is unsupported, generic, off-question or over the limit, and which evidence or question would fix it.
5. Mark missing facts with `[EVIDENCE NEEDED: what is missing]` as comments.
6. Log each action (section 5).

## 3. Draft mode procedure

Only when `rules-ai-use.md` §4 allows it.

1. Confirm the candidate asked for draft help for this document, and record the risk acknowledgement when the policy is SILENT.
2. Draft from ledger entries only. Use the evidence-first pattern: context, action (what the candidate did), result (a number or checkable outcome), meaning (why it matters to this programme).
3. Every sentence traces to an evidence id. Connecting claims ("this taught me", "I could not have done it alone") are claims too: use them only if the candidate said so; otherwise write `[EVIDENCE NEEDED: ...]`.
4. Keep the candidate's voice: compare with their own writing sample if they gave one (FR-G6). Keep their regional spelling.
5. Label the text DRAFT and invite the candidate to rewrite it in their own words.
6. Log each action.

## 4. Standards every document must meet

1. Answers the question asked, in the order asked.
2. Within the limit. Aim for 90 to 100 percent of it.
3. Addresses the programme's stated criteria.
4. Uses real evidence: who, what, when, scale, result.
5. Shows impact with numbers the candidate confirmed, without rounding up.
6. One coherent story: problem, what the candidate did, why now, why this programme, what next.
7. Programme-specific "why this programme", from official material only.
8. A concrete plan for afterwards.
9. No generic phrasing: cut openers like "Ever since I was a child", empty intensifiers (passionate, dynamic, innovative, transformative), and any sentence that would fit any applicant.
10. No claim beyond the evidence. "Contributed to" never becomes "led".

## 5. Placeholders, limits and logging

- **Placeholders:** `[EVIDENCE NEEDED: ...]` marks a fact the candidate must supply. Any placeholder blocks release (G16). Never fill one with a guess.
- **Limits:** counted by script, never by eye. G11 in `sfi_gates.py` counts words, characters, or characters without spaces. If the programme states its own counting rule (for example "excluding references"), say whether G11 applies it; it does not unless told.
- **Special category data:** if a draft mentions health, ethnicity, religion or similar, check the candidate chose to use it for this document. G14 blocks it unless the candidate's consent is recorded in `release_consent`.
- **Logging:** after each action, append an `assistance-log-entry` (`rules-ai-use.md` §5). Truthful mode and action.

## 6. Hand-over

Report: the mode used; word or character count against the limit (from the script); the evidence ids used; claims that still need confirmation; open placeholders; and the next step (mode 13 audit). Label DRAFT. Never call a draft ready: only the gates and the audit can lift the label.

## 7. Research proposals (mode 14)

A research proposal is a document under sections 1 to 6, with three extra duties: the research must be the candidate's own, every citation must exist and say what the proposal says it says (FR-G7), and nothing about data, partners, permissions or supervisors may be invented.

### 7a. Before any help

1. Sections 1 and 2 or 3 apply: AI-use rule first, then coach or draft mode. Many programmes and universities restrict AI help with research proposals more than with statements: if the rule is SILENT, use coach mode unless the candidate asks for draft help and accepts the risk.
2. Get the programme's or department's own proposal guidance: length, counting rule (references in or out), required headings. Official sources only (pack C2). If none is found, say so and use 7b as a checklist, not as the programme's format.
3. Ask for the candidate's research question in their own words, the work it builds on (theirs and others'), and any supervisor contact. Do not supply a research question.

### 7b. What to coach towards

If the programme's AI rule says outlining or suggesting a structure is NO, do not show this list or any order of sections: ask open questions about the candidate's own plan, and let the candidate choose the structure. If critique is UNCLEAR under the rule, ask the candidate to check with the programme before giving any (M07 slice P4).

Otherwise, ask the candidate to cover, in the programme's order if it gives one:
1. **Problem and need**: what is not known or not working, and the evidence for that need.
2. **Question and objectives**: one main question; objectives that can be checked.
3. **Literature**: what is known, the gap, and how this work fills it. Each claim about the literature carries a citation.
4. **Method**: design, data or materials, analysis, and why this method answers the question. Access to data or sites: say who grants it and whether it is granted, requested or not yet asked.
5. **Ethics**: approvals the work needs (human participants, animals, personal data) and whether they exist. Never say approval is held unless the candidate confirms it.
6. **Timeline**: stages against the funded period.
7. **Resources and budget**: real figures, or estimates labelled as estimates.
8. **Outcomes and measures**: what will exist at the end, and how success is judged.
9. **Risks**: what could go wrong and the fallback.
10. **Fit**: why this department, group or supervisor, from official pages only.

Critique against these and section 4. A vague method ("I will use mixed methods") gets questions: which data, how many, analysed how.

### 7c. Citations

1. **Extract**: `sfi_citations.py extract --file DRAFT` lists every DOI, link and author-year citation with its line.
2. **Existence**: `sfi_citations.py check --bundle BUNDLE --out DIR --today YYYY-MM-DD` checks each DOI with the DOI service (it needs the hosts `doi.org` and `www.doi.org`; when a network allow-list lacks them every DOI comes back NOT_CHECKED, which is safe but empty; first tested live in M11) and opens each https link, politely, with `sfi_fetch.py`. Paste its `citation_scan` and `citations` into the gate bundle. For each NOT_CHECKED item, ask the candidate to open it in their own browser, or to give you their copy, and record what they report. Never open it with another tool: rules-untrusted-content §3 forbids that for any page `sfi_fetch.py` refused, stopped or failed on. Until a result is recorded, G5 stays HOLD.
3. **Author-year citations** have nothing to check by script. The extractor finds people ("Okafor et al., 2020") and organisations in brackets ("Harbour Authority, 2026"). It can still miss an unusual form, so read the text too. Ask the candidate for the full reference with a DOI or link, then check that.
4. **Support** (review work, FR-G7): for each citation, open the source and find the passage that supports the claim. Record "supports", "partly supports" (say what is missing) or "does not support". A citation that does not support its claim is a HIGH finding. A retracted source is a HIGH finding.
5. G5 gives HOLD while any DOI or link in the documents has no check result, FAIL if any did not resolve, and HOLD offline.

### 7d. Never invent

- Data, results or pilot findings the candidate has not reported.
- Partners, collaborators, permissions, access or ethics approvals.
- Supervisor links. A named supervisor needs the candidate's confirmation that contact exists, and the proposal says only what that contact was ("I have discussed this topic with Dr X by email"), never agreement that was not given.
- Citations. Never suggest a reference from memory as if it exists: search, open and check it first, or ask the candidate.

### 7e. Hand-over

Section 6, plus: the citation table (citation, exists, supports, checked on), open NOT_CHECKED items, and the statements that need the candidate's confirmation (access, ethics, supervisor contact).
