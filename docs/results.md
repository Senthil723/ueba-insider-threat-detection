# Results: Version 1 ranking and retrospective diagnostics

## Retrospective user ranking

Dataset: CERT Insider Threat Test Dataset r4.2 (synthetic, "dense needle").
1,000 users, 70 planted insiders (30 / 30 / 10 across scenarios 1, 2, 3).
The original scoring design was fixed before comparing with the answer key.
The attack-window checks below were added later as retrospective diagnostics;
they did not change the scores or ranking.
Users are ranked by their highest daily Isolation Forest anomaly score over
the full dataset. An insider counts as found regardless of whether their
selected highest-scoring day is inside the recorded attack window. These
metrics do not measure detection during an attack.

| Top k | Insiders found | Precision | Recall | Expected from random picking |
|-------|----------------|-----------|--------|------------------------------|
| 10    | 10             | 1.00      | 0.14   | 0.7  |
| 25    | 24             | 0.96      | 0.34   | 1.8  |
| 50    | 46             | 0.92      | 0.66   | 3.5  |
| 100   | 59             | 0.59      | 0.84   | 7.0  |
| 200   | 68             | 0.34      | 0.97   | 14.0 |

ROC AUC: 0.979

| Dataset scenario | Insiders | In top 100 | Median rank |
|------------------|----------|------------|-------------|
| 1                | 30       | 29         | 16          |
| 2                | 30       | 29         | 42          |
| 3                | 10       | 1          | 172         |

## Selected alert day versus attack window

For each planted insider in the top k, the selected highest-scoring day was
compared with that user's answer-key start and end calendar dates, inclusive.
Before, in-window, and after counts partition the insider count; non-insiders
are excluded. This checks date overlap, not whether a malicious event occurred
on that day.

| Top k | Insiders found | Selected day before window | Selected day in window | Selected day after window |
|-------|----------------|----------------------------|------------------------|---------------------------|
| 10    | 10             | 5                          | 4                      | 1                         |
| 25    | 24             | 11                         | 10                     | 3                         |
| 50    | 46             | 15                         | 28                     | 3                         |
| 100   | 59             | 18                         | 38                     | 3                         |
| 200   | 68             | 22                         | 43                     | 3                         |

This is a retrospective, one-alert-per-user analysis. A separate day-level
queue analysis examines scored user-days without first selecting each user's
highest-scoring day.

## Illustrative retrospective daily queue

For each calendar day with scored user-days, the analysis takes up to the 10
highest anomaly scores for that day. A user may appear on several days. A
queued row counts as in-window only if that user is a planted insider and the
row's day falls between the answer-key start and end calendar dates,
inclusive.

| Daily top-10 measure | Result |
|----------------------|--------|
| Calendar days with scored user-days | 491 |
| Selected user-day alerts | 4,904 |
| Selected user-day alerts inside answer-key windows | 299 |
| Distinct insiders with at least one in-window queued day | 65 / 70 |
| Median days from window start to first in-window queued day, among those 65 insiders | 2 calendar days |

The 299 rows count user-day overlaps and can include repeated alerts for the
same insider. The daily capacity of 10 is illustrative, not a validated
operational threshold. The model was fitted on the full dataset before this
retrospective evaluation, so these figures do not estimate live detection.

Run `python src/evaluate.py` to reproduce the ranking, selected-day overlap,
and daily queue reports with the default file paths and a daily queue size of
10. All input options are optional: `--alerts` selects `alerts_users.csv`,
`--answers` selects `insiders.csv`, `--scored` selects `features_scored.csv`,
and `--daily-top-n` sets the number of scored user-days taken per calendar day.

## Limitations
- Synthetic, dense-needle data: real-world precision would be much lower
  because real insiders are far rarer.
- Logon, USB and file-copy logs cannot see most of scenario 3 (keylogger
  and mass email), and the results confirm it.
- The original top-k and ROC AUC results are user-level ranking metrics.
  The separate day-level analysis above is retrospective and does not validate
  a live alerting system.
- Features follow the behaviors the dataset readme lists as fair game.
- These are single-run results. The original scoring settings were not tuned
  using the answer key; the daily queue analysis was added retrospectively.


## Baseline comparison (version 1)

Same 1,000 users and 70 insiders. Naive rules were fixed before running
(after-hours means a first logon before 06:00 or at/after 18:00).
Ties in the naive rankings were broken randomly (seed 42).

| Method | Top 10 | Top 25 | Top 50 | Top 100 | AUC |
|--------|--------|--------|--------|---------|-----|
| Isolation Forest v1 | 10 | 24 | 46 | 59 | 0.979 |
| Naive: total files copied | 0 | 1 | 1 | 5 | 0.818 |
| Naive: total USB connects | 0 | 0 | 2 | 13 | 0.844 |
| Naive: odd-hour first logons | 0 | 2 | 12 | 12 | 0.699 |
| Random picking (expected) | 0.7 | 1.8 | 3.5 | 7.0 | 0.5 |

Notes
- The per-user baseline approach ranks far more insiders at the top of
  the queue than global rules on this dataset.
- A high AUC does not guarantee a useful top of the queue: "total files
  copied" has AUC 0.818 but found 1 insider in its top 50.
- Isolation Forest uses each user's worst day; naive rules use totals.
- The per-user z-score-only comparison is reported below.

  
## Per-user z-score ranking vs Isolation Forest (version 1)

Same 1,000 users and 70 insiders. Rules were fixed before running:
daily score = max or sum of three signals (absolute logon-time z-score,
USB z-score, files-copied z-score); user score = the user's highest day.
Ties broken randomly (seed 42). No model, no training.

| Method | Top 10 | Top 25 | Top 50 | Top 100 | AUC |
|--------|--------|--------|--------|---------|-----|
| z-score only: max of 3 signals | 10 | 14 | 20 | 30 | 0.914 |
| z-score only: sum of 3 signals | 10 | 20 | 25 | 41 | 0.939 |
| Isolation Forest v1 | 10 | 24 | 46 | 59 | 0.979 |
| Random picking (expected) | 0.7 | 1.8 | 3.5 | 7.0 | 0.5 |

Notes
- Per-user z-scores alone already beat the global rules in the earlier
  comparison; Isolation Forest improved the ranking further on this dataset.
- The forest also received a first-ever-USB-use flag that the z-score
  variants did not, so the gain cannot be credited to the model alone.
- Single run on synthetic, dense-needle data. Not a real-world estimate.

## Exploratory time-split check (later analysis)

The calendar midpoint of eligible feature dates, **2010-09-14**, was chosen
without consulting the answer key. The fixed version 1 Isolation Forest
settings were fitted on 167,707 eligible user-days through that date. Only
152,565 later user-days, from 2010-09-15 through 2011-05-17, were scored;
those rows covered 938 users. The model selected each scored user's highest
post-cutoff day to create a separate ranked alert file. Original version 1
outputs were not overwritten.

Evaluation includes only the **48 of 70 answer-key insiders whose recorded
attack windows overlap the scored period**. This cohort is the denominator for
the temporal recall and distinct-insider measures; it differs from the
70-insider full-period cohort above.

| Temporal measure | Result |
|------------------|--------|
| Insiders among top 50 ranked users | 38 / 50 |
| Top-50 insider selected days inside recorded window | 24 |
| Top-50 insider selected days before / after window | 13 / 1 |
| User-ranking ROC AUC | 0.975 |
| Scored calendar days / daily top-10 user-day alerts | 245 / 2,444 |
| Daily top-10 user-day alerts inside recorded windows | 203 |
| Eligible insiders with at least one in-window daily-queue row | 44 / 48 |
| Median first in-window queued day after window start, among those 44 insiders | 2 calendar days |

The daily queue can include repeated rows for the same insider. A row inside
an answer-key date window is a date overlap, not proof of malicious activity
on that day. The model was fitted before the scored period, but this remains
one retrospective time-split test on the same synthetic dataset. It is not
external validation or a prospective live-alert estimate.

After generating `features_baseline.csv`, set `UEBA_OUTPUT_DIR` to its folder
when using a custom path, then run:

```
python src/model.py --train-through 2010-09-14 --temporal-output-dir path/to/temporal-output
python src/evaluate.py --alerts path/to/temporal-output/alerts_users.csv --scored path/to/temporal-output/features_scored.csv --answers path/to/insiders.csv
```

The temporal output directory must differ from the version 1 output directory.
If `--temporal-output-dir` is omitted, the model writes under
`UEBA_OUTPUT_DIR/temporal_train_through_2010-09-14`. The evaluator infers the
eligible answer-key cohort from the scored calendar dates.
