# Pack C3: Assessment (modes 4 and 5)

Three separate questions, in this order (directive §8):
1. Is the candidate eligible? (mode 4)
2. Is the candidate competitively aligned? (mode 5)
3. Is the opportunity worth pursuing? (prioritisation, section 5)

Never let a good answer to a later question hide a bad answer to an earlier one.

## Contents
1. Inputs
2. Eligibility (mode 4)
3. Fit (mode 5)
4. Wording rules for fit
5. Prioritisation
6. Output format

## 1. Inputs

- A verified opportunity record and its sources (pack C2). If the record is stale or unverified, say so: eligibility on stale rules is itself provisional.
- The candidate's profile and evidence ledger (pack C6). Missing facts become questions, not guesses.
- The programme rubric (pack C4), or the generic fallback in `templates/rubric-generic-default.json`.

## 2. Eligibility (mode 4)

Write one `eligibility` record. One criterion per published rule. Do not merge rules.

| State | Use when | Must carry |
|---|---|---|
| PASS | A tagged profile fact meets the rule | `evidence_ids` |
| FAIL | A tagged profile fact breaks the rule | `evidence_ids` |
| UNKNOWN | A fact is missing, or the rule is unclear | `question`: the exact question for the candidate or the programme |
| NOT_APPLICABLE | The rule does not apply to this candidate (say why) | — |
| CONDITIONAL | Met only if something happens later (for example an unconditional offer) | `condition`, `condition_due`, `condition_source_id` |

Rules:
- Every criterion carries its `source_id` and `rule_layer`: FUNDER, CONSORTIUM, UNIVERSITY or OTHER (FR-B9).
- **Any FAIL on a mandatory criterion stops "apply" advice**, whatever the fit (FR-C3). Say so first.
- **Any mandatory UNKNOWN** caps the priority at "Conditional opportunity", and the output says why (FR-C4).
- **No grade conversion** without a cited official equivalence. Otherwise UNKNOWN, with a question (FR-C5).
- Ages and time spans come from `sfi_dates.py age-on` and `days-left`, measured on the date the rule names (often the deadline). If the rule does not name the date, the state is UNKNOWN with a question.
- Years of experience: check the rule's wording (full-time? after which degree? paid?). Count only what the rule counts. If the profile does not show it, UNKNOWN.
- G1 fails on any mandatory FAIL. G2 fails on any mandatory UNKNOWN, and on a CONDITIONAL due on or before submission. A CONDITIONAL due after submission passes with a tracked warning.

Validate (`sfi_validate.py --contract eligibility`) and store.

## 3. Fit (mode 5)

1. **Pick the rubric.** Use the programme's published criteria when they exist (FR-C6). Otherwise use the generic fallback and say "generic fallback, not this programme's criteria".
2. **Score each criterion 0 to 100.** For each, write:
   - `observed_evidence`: the evidence ids you relied on (facts);
   - `judgment`: one or two sentences of reasoning, kept apart from the facts (FR-C8).
   Score only on the evidence in the ledger. A claim the ledger lacks scores as missing.
3. **Compute, do not add up.** Save the scores as a draft fit record without `total`, `band`, `label` or `below_minimum`, then run:
   `python3 -I scripts/sfi_fit.py compute --rubric RUBRIC.json --draft DRAFT.json --out fit.json`
   The script computes the weighted total, the band and any missed published minimum (FR-C7).
4. If `below_minimum` is not empty, the summary must say which minimum is missed. The band is not changed.
5. Bands (provisional, not calibrated): 85 and above high priority; 70 to 84 strong; 55 to 69 conditional; below 55 low.

## 4. Wording rules for fit

- The record carries the fixed label "Provisional fit score. Not a probability of acceptance."
- Never write "chance", "likelihood", "probability", "odds", "likely", "guarantee", "will be accepted" or a percentage about selection. The validator rejects these in fit records; apply the same rule in chat.
- In fit rationales, refer to evidence by id (for example "ev-job2"), not by its figures. The validator flags any percent sign in fit text, even one quoted from the candidate's own claim. This is deliberate: it keeps numbers out of the fit record.
- Never compare the candidate with past winners' profiles as if they were selection rules (FR-D5).
- Say what would raise the score with real evidence, never with better wording alone.

## 5. Prioritisation

Is it worth pursuing? Weigh the directive §8 factors and show each one, with no invented figures (FR-C11):

candidate fit; strategic career value; funding coverage; application effort; deadline proximity (days left from the script); document readiness; referee dependencies; financial feasibility; programme obligations (return-home duties, visa, dependants, uncovered costs, as stated on the official page); scheduling clashes; opportunity cost.

Priority wording: "High priority", "Strong opportunity", "Conditional opportunity", "Low priority", or "Not eligible". A mandatory UNKNOWN caps it at "Conditional opportunity". A mandatory FAIL makes it "Not eligible". The candidate decides.

## 6. Output format

1. Eligibility verdict first: each mandatory rule with its state, source and evidence; the questions for UNKNOWN items.
2. Fit: the band, the total from the script, the fixed label, and a table per criterion (score, evidence, judgment). Note the rubric's basis.
3. Priority with the factors that drove it.
4. The release label from `sfi_gates.py` on the assessment bundle (G1, G2), and the Gaps line.
