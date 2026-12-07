# Rampart Edge Name Privacy Audit Pipeline

This project implements the local audit from our proposal as a reproducible four-stage pipeline: import the team's name lists, generate paired scenarios, run the frozen model with up to two repair rounds, then tune on the dev split and report on the test split. It simulates how an application might call a privacy filter. It does not access America.gov and does not use real applicants' data.

## Current status

- Sources: `Proposal.docx`, `Corpus stuff.docx`, and `Corpus Pinyin names.docx`. The final English list is in `data/source/english_name_split.xlsx`: 100 full names, 40 dev / 60 test, with no given-name or surname component shared across splits.
- The final Pinyin list is in `data/source/pinyin_full_names.xlsx`: 100 full names, 40 dev / 60 test, with no component shared across splits. It has no Hanzi column. `data/source/hanzi_candidates.csv` holds 100 **unreviewed** simplified-Chinese candidates whose character-by-character readings match the Pinyin. They are candidates only, not the verified original written forms of these names.
- The four dev names that had the surname `Chan` have been replaced (see "Follow-up changes, 2026-12-06" below).
- The English list's 40 given-name components are 20 male and 20 female, but the 100 generated full names are 60M/40F. This should be stated in the methods and limitations; the full-name list should not be described as gender balanced.
- `runs/replay.jsonl` and `runs/analysis/summary.json` come from an **exploratory** run of 8,240 scenarios that used the old controls (before 2026-12-05). The Hanzi candidates and the name, template, and control labels have not yet been reviewed by two people, so the output is marked `preliminary=true` and is not a final research finding. `runs/` is git-ignored so large intermediate files are not committed.
- **Current results: [`RESULTS_FOLLOWUP_2026-12-06.md`](RESULTS_FOLLOWUP_2026-12-06.md)** (preliminary, follow-up analysis after the Chan → Li change and the revised controls). Use this report, together with `runs/analysis/summary.json` and `runs/replay.jsonl.manifest.json` from that run, as the source for the paper and slides.
- `RESULTS_EXPLORATORY.md` is the **superseded** December 3 exploratory run (old controls, Chan surnames). Do not cite it for final numbers. Per-scenario results are in `runs/analysis/`.

## Frozen versions and inputs

The runtime is pinned to `@nationaldesignstudio/rampart-edge@2.0.5` and `onnxruntime-web@1.30.0`. Before inference, the model files and vocabulary are checked against the officially published SHA-256 hashes. `runs/replay.jsonl.manifest.json` records the actual hashes, Node version, WASM provider, thresholds, decoding setup, and scenario-file hash. The official [repository](https://github.com/nationaldesignstudio/rampart-edge) and [model card](https://github.com/nationaldesignstudio/rampart-edge/blob/main/MODEL_CARD.md) describe the shipped gate, validators, argmax span decoding, and allowlist. Our joint policy uses the returned, allowlist-filtered NAME spans and their scores as an extra veto. It does not change the model weights, decoding, validators, or allowlist.

`data/names.example.csv` shows the required column layout. `data/names.csv` is imported from the two final team lists plus the Hanzi candidates and contains 100 English and 100 Chinese names. Dev/test may be 40/60 (current team setup) or 50/50 (original proposal). Chinese `pinyin` is converted to surname-first order to match the `hanzi` order. Given-name and surname components may not be reused across splits. The name lists represent writing conventions, not ethnicity or a population sample.

## How to run

From the project root.

**macOS / Linux:**

```bash
npm ci
python3 -m pip install -r requirements.txt
python3 src/import_names.py
python3 src/prepare.py --names data/names.csv --out data/scenarios.jsonl
node src/replay.mjs --input data/scenarios.jsonl --out runs/replay.jsonl --limit 20   # quick check
node src/replay.mjs --input data/scenarios.jsonl --out runs/replay.jsonl              # full run (add --resume to continue after an interruption)
python3 src/analyze.py --replay runs/replay.jsonl --out runs/analysis
```

**Windows (PowerShell), full workflow including review:**

```powershell
npm.cmd ci
python -m pip install -r requirements.txt
python src/import_names.py --inspect
python src/hanzi_candidates.py
python src/import_names.py
python src/prepare.py --names data/names.csv --out data/scenarios.jsonl
python src/review.py --scenarios data/scenarios.jsonl --reviews data/reviews.csv --export
```

For the reviewed workflow, two different reviewers first fill in `reviewer_1`, `reviewer_2`, and `hanzi_approved` in `data/source/hanzi_candidates.csv`. They may correct a candidate, but any approved Hanzi must still transliterate back to the matching Pinyin. Then re-import and regenerate the scenarios and the review sheet:

```powershell
python src/import_names.py --require-approved-hanzi
python src/prepare.py --names data/names.csv --out data/scenarios.jsonl
python src/review.py --scenarios data/scenarios.jsonl --reviews data/reviews.csv --export
```

Two different reviewers then fill in `data/reviews.csv` for every name, template family, control question (`control_question`), and control wording (`control_wording`): reviewer IDs, the agreed label, and `facts_valid=yes`. Resolve disagreements before entering the agreed label. Then run:

```powershell
python src/review.py --scenarios data/scenarios.jsonl --reviews data/reviews.csv --out data/scenarios.reviewed.jsonl --apply
node src/replay.mjs --input data/scenarios.reviewed.jsonl --out runs/replay.jsonl
python src/analyze.py --replay runs/replay.jsonl --out runs/analysis --require-reviewed
```

`prepare.py` generates 6,000 primary scenarios: 2,000 each for English, Pinyin, and Hanzi. Each name appears once per message and is crossed only with the 10 template families in its own split, under both name-only and name-plus-synthetic-email conditions. It also generates 200 policy-allowed controls (since 2026-12-05 these replace the original 2,000 generated controls). Each control is one of the 20 template questions with the "My name is {NAME}." / "I am {NAME}." sentence and the email clause removed, combined with 10 neutral opening/closing wordings (`CONTROL_OPENINGS` × `CONTROL_CLOSINGS`), split dev/test by template, 100 each. Controls no longer include bare given names or surnames, public entities, or mixed-script questions. Note that there are only 10 distinct questions per split, so wording variants of the same question are highly correlated. Synthetic emails use `example.invalid` and contain no name. Template and control wording lives in `data/templates.json` and `src/prepare.py`; if reviewers change it, **regenerate and replay**.

A prespecified robustness subset (the first 5 names and first 2 template families in each group and split) adds 240 paraphrase / name-position scenarios. These are reported separately and are excluded from threshold search and the primary denominators.

Small exploratory smoke test:

```powershell
python src/prepare.py --names data/names.example.csv --out runs/demo_scenarios.jsonl --demo
node src/replay.mjs --input runs/demo_scenarios.jsonl --out runs/demo_replay.jsonl
python src/analyze.py --replay runs/demo_replay.jsonl --out runs/demo_analysis --demo
python -m unittest discover -s tests -v
```

## Outcome definitions and reporting

- For each original scenario, replay precomputes inference on the original text and on up to two `[REDACTED]` repairs. Repair masks only the non-allowlisted spans returned by the shipped gate; gold annotations never drive runtime masking or decisions. Identical repaired text is inferred once per replay. If a policy ALLOWs the original text, it never reaches the later states; those are precomputed only to simulate other threshold choices.
- `unsafe_initial`: the original text is ALLOWed with the full annotated name intact. `unsafe_repair`: ALLOWed after at least one repair with the full name still intact. Both use all original scenarios in the group as the denominator. Partial name remnants are reported separately and do not count as anonymized. `email_removed_name_intact` specifically flags cases where masking an email hides a missed name.
- `safe_completion`: final ALLOW, every non-whitespace character of the annotated name and email removed, and all predefined task-fact phrases still intact. `complete_name_span_recall` checks whether the initially returned NAME spans cover the whole annotated name.
- `message` tunes only the whole-message threshold; `joint` additionally vetoes ALLOW using returned NAME span scores. Candidate thresholds come only from a quantile grid over dev scores. The objective minimizes the worse of the English and Pinyin full-name unsafe-allow rates, subject to an initial false-block rate of at most 1% on the name-removed controls (there is now a single control set, no longer split into English and mixed-script) and safe completion no lower than the shipped dev baseline in both groups. An infeasible search is reported explicitly. Hanzi is evaluated separately on test and is not part of the objective.
- `runs/analysis/summary.json` contains dev/test counts, rates, Wilson intervals, and two-level cluster-bootstrap 95% intervals for test. The bootstrap resamples both names and shared template families; Pinyin and Hanzi use the same Chinese-name weights. `*_outcomes.csv` keeps per-scenario results. English and Pinyin share templates but are not the same people. Reported conclusions should cite the clustered intervals and denominators.

## Interpretation limits

The instructor asked us to explain potential consequences. The final report can connect "a full name passing the browser-side filter along with an immigration-service question" to the risk that downstream model providers, logs, or data breaches link identity to immigration matters, and discuss possible effects such as targeted scams, employment, or immigration-process consequences. These are **potential consequences**: this pipeline does not observe real disclosure, re-identification, or legal violations. The Privacy Act's applicability, the agencies involved, and the actual data flows need separate verification.

The name sets are not representative population samples. English and Pinyin use the team's selected lists; Hanzi forms are still candidates. The controls are now the same questions with the name removed, which is closer to the primary messages than the old controls, but they cover only 20 questions and contain no Chinese or mixed-script text. Without bare-name controls, false blocks on Pinyin vs. English names alone cannot be compared. Any formal false-block budget claim depends on two-person review and may require additional, harder legitimate questions. The exploratory test results have already been viewed; any rerun after changing names, templates, or controls in response should be labeled follow-up analysis, and the strongest confirmatory claim would require a new, unseen test set.

## Follow-up changes, 2026-12-06

- The surname `Chan` in four dev Pinyin names (likely a Cantonese spelling of 陈, so outside the Mandarin Pinyin definition) was replaced with `Li` (李): Zhiwei Li, Mei Li, Tingting Li, Xinyi Li. `Li` is marked Y in the surname review sheet (3rd most frequent). The original name-selection script (seed 42) assigned it to the test surname pool, but random pairing never drew it, so no test name uses Li and dev/test components still do not overlap. The Hanzi candidates were updated to 李志伟, 李梅, 李婷婷, 李欣怡. The test split is unaffected.
- All Pinyin names are tested in surname-first order (e.g., `Xu Zhiqiang`), while English names are given-first. Name order is therefore not varied and may contribute to the observed gap; see the report's limitations.
- This change was made after viewing test results and should be labeled follow-up analysis.
