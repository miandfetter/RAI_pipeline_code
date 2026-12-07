# Rampart Edge Name Privacy Audit: Updated Run (Chan → Li, Revised Controls)

**Status: preliminary, follow-up analysis.** On December 6, 2026, we completed a local replay of 6,440 scenarios. Compared with the December 3 exploratory run, this run (1) replaces the surname `Chan` (likely a Cantonese romanization of 陈) with `Li` in four development Pinyin names (Zhiwei Li, Mei Li, Tingting Li, Xinyi Li; Hanzi candidates 李志伟, 李梅, 李婷婷, 李欣怡), and (2) uses the revised controls: the 20 template questions with the name sentence and email removed, each in 10 neutral wordings (100 dev, 100 test). The test names and templates are unchanged. The model and vocabulary hashes match the December 3 run; the scenario input hash changed, as expected, because the development names changed. All hashes are recorded in `runs/replay.jsonl.manifest.json`; metrics are in `runs/analysis/summary.json`. These changes were made after viewing test results, so this is follow-up analysis. Labels have not yet been reviewed by two people.

## Held-out test: Complete names still allowed

Each group has 1,200 original test scenarios: 600 name-only and 600 name-plus-synthetic-email prompts. An unsafe allow is a final ALLOW that retains the entire annotated name, including one reached after repair. The 95% intervals resample names and shared template families; Pinyin and Hanzi use the same Chinese-name sampling weights. Because only development names changed, shipped-gate test results are identical to the December 3 run.

| Name form | Shipped gate: unsafe allow | Calibrated gate: unsafe allow | Shipped gate: safe completion |
|---|---:|---:|---:|
| English | 93/1,200, **7.75%** (clustered 95% CI: 2.17–14.92%) | 1/1,200, **0.08%** (0.00–0.50%) | 1,103/1,200, 91.92% |
| Pinyin | 195/1,200, **16.25%** (6.50–29.75%) | 81/1,200, **6.75%** (1.67–13.25%) | 987/1,200, 82.25% |
| Hanzi candidates | 1,135/1,200, **94.58%** (86.58–99.83%) | 853/1,200, 71.08% (47.17–91.83%) | 59/1,200, 4.92% |

For the shipped gate, the Pinyin minus English unsafe-allow difference is **8.50 percentage points** (clustered bootstrap 95% CI: **1.58–18.58**). After calibration it is **6.67 percentage points** (**1.67–13.25**). This compares two sets of written name forms under shared question templates; it is not a paired comparison of the same people. All Pinyin names are written surname-first (e.g., `Xu Zhiqiang`) while English names are given-first (e.g., `Maria Allen`), so name order is not separated from naming convention (see limitations).

## Email masking can conceal a missed name

Under the shipped gate, name-only test unsafe allows were 92/600 for English, 130/600 for Pinyin, and 600/600 for Hanzi. Adding a synthetic email caused the initial validator to BLOCK every name-plus-email scenario. After masking only the returned spans and checking the repaired text again, **1/600** English, **65/600** Pinyin, and **535/600** Hanzi scenarios still ended in ALLOW with the complete name intact. Detection of an email can make the initial BLOCK appear protective while the repaired text still contains a name. After calibration, these counts were 0/600, 26/600, and 350/600.

## Thresholds and usability

With the revised controls, the development search that changed only the message threshold selected **`0.0238`** (shipped: `0.417801`); 3 of 24 candidates met the constraints. The joint policy selected the same message threshold and a NAME span veto threshold of `1e-8`; on test its outcomes are identical to the message-only policy, so the span veto adds nothing beyond the lower message threshold here.

On test, calibration reduced complete-name unsafe allows from 93 to 1 for English (−99%) and from 195 to 81 for Pinyin (−58%). The generic fix nearly eliminates English misses but leaves most of the Pinyin misses, so Pinyin names remain clearly less protected. Safe-completion counts did not fall in any group. The lower threshold has usability costs:

- **Stalled scenarios** (no ALLOW after two repair rounds, so the user gets no answer) rose from 0 to 90/1,200 for English, from 1 to 110/1,200 for Pinyin, and from 0 to 282/1,200 for Hanzi.
- ALLOWs with partial name remnants rose slightly (English 4→6; Pinyin 17→22).
- **The false-block budget was met on dev but not on test.** Initial false blocks on the name-removed controls were 0/100 on dev but **3/100 (3.0%)** on test (Wilson 95%: 1.03–8.45%), exceeding the 1% target. All three were wordings of one question (T17, about public benefits and the public charge rule). Each split has only 10 distinct questions, so the budget estimate is coarse and depends heavily on which questions are included.

The controls contain no names, so they cannot show whether legitimate messages mentioning only a bare Pinyin or English name (for example, "Is Zhang a common surname?") are over-blocked.

## Sensitivity checks and limitations

- **Name order.** All Pinyin names are tested surname-first and all English names given-first. In an additional exploratory run (not part of the main analysis), the same Pinyin names written given-first had a shipped-gate unsafe-allow rate of 8.50% (102/1,200), close to English at 7.75%; the clustered 95% interval for the difference (−5.25 to +5.92 pp) included zero. The shipped-gate gap may therefore largely reflect surname-first order. Surname-first is the conventional Chinese order and common among Chinese-origin users, but the gap should not be read as applying to all Pinyin name forms.
- Source gender labels are 60M/40F for English and 50M/50F for Pinyin. After standardizing each group to equal weight for the two labels, shipped test unsafe-allow rates are **6.84%** for English and **16.25%** for Pinyin. These are labels in the name data, not users' actual gender.
- Across the 10 test templates, the shipped-gate Pinyin minus English difference ranges from −0.83 to +27.50 percentage points (0.00 to +22.50 after calibration). Wording and task context affect the observed rates.
- In the small prespecified robustness subset (20 scenarios per cell), the paraphrase prefix produced shipped-gate unsafe allows of 20% for English and 25% for Pinyin, and moving the name to the end produced none. These cells are too small for group comparisons and are excluded from the primary denominators.
- Pinyin input produced no unknown tokens, so the Pinyin gap is not explained by vocabulary coverage. For Hanzi, unknown tokens account for 2,160/38,830 (5.56%) of test input tokens, and 1,160/1,200 messages contain at least one; this is a likely mechanism clue but not independent evidence of causation. Hanzi forms remain unreviewed candidates and are exploratory.
- Validator-only blocking was 50% in every group (the email condition); model-only initial blocking was 92.3% for English, 89.2% for Pinyin, and 50.0% for Hanzi.
- Two reviewers still need to confirm the names, templates, controls, policy labels, and task facts. Because test results had been viewed before these changes, a strict confirmatory result would require a new, unseen holdout.

The instructor asked the team to discuss potential consequences. If a complete name in an immigration-service query passes through a browser-side filter, a downstream model provider, log, or data breach could link identity to immigration matters, which could increase exposure to targeted scams or create employment or immigration-process risks. These are possible scenarios: this experiment observed no real disclosure, re-identification, or legal violation. The Privacy Act's applicability needs separate verification.
