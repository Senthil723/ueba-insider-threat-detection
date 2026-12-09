# Behavioral Insider Threat Detection (UEBA)

A personal project that learns each user's normal behavior from activity logs
and ranks users whose behavior changes in ways that resemble insider data theft.
Built with Python, pandas and scikit-learn.

Author: Senthilmurugan

## What it does

Insiders already have legitimate access, so rule-based tools often miss them.
UEBA (User and Entity Behavior Analytics) compares each user with **their own**
history instead of one global rule. This project:

1. Builds one feature row per user per day from logon, USB and file-copy logs.
2. Compares each day with that user's earlier days (per-user z-scores).
3. Scores days with an Isolation Forest and ranks users by their highest daily score.
4. Evaluates the retrospective user ranking and, separately, whether scored
   user-days overlap the dataset's attack windows.
5. Analyses false positives and what an analyst would check.

## Data

CERT Insider Threat Test Dataset, release r4.2 (Carnegie Mellon University
SEI/CERT with ExactData, LLC). **Synthetic data**, not from a real company.
It is a "dense needle" dataset: 70 of the 1,000 users are planted insiders,
far more than a real organization would have.

I use three logs: `logon.csv`, `device.csv` and `file.csv`, covering about
17 months. The answer key was not used to train the model or choose the
original scoring settings. The later attack-window checks are retrospective
evaluation diagnostics.

> Copyright (c) 2011 ExactData, LLC, All Rights Reserved. The data is **not**
> redistributed in this repository. Download it from KiltHub (search "Insider
> Threat Test Dataset") and follow the licence file inside the download.
> The MIT licence in this repository covers my code only.

## Behaviors targeted

| Behavior | Resembles (MITRE ATT&CK) |
|----------|--------------------------|
| Logins at unusual hours for that user | T1078 Valid Accounts |
| Sudden or first-time USB use | T1052.001 Exfiltration over USB |
| Many more files copied to USB than usual | T1052.001 Exfiltration over USB |

The mapping says what the behavior resembles. It does not prove an attack.

## Results (version 1)

The original scoring design was fixed and committed **before** the first
comparison with the answer key (see the commit history and
`docs/design-decisions.md`). The attack-window checks below were added later
as retrospective diagnostics; they did not change the scores or ranking.

### Retrospective user ranking

1,000 users, 70 insiders. Users are ranked by their highest daily anomaly score
over the full dataset. An insider counts as found even if that user's selected
highest-scoring day falls outside the recorded attack window. These numbers
measure retrospective user ranking, not whether an alert fired during an attack.

| Top k | Insiders found | Precision | Recall | Random picking finds |
|-------|----------------|-----------|--------|----------------------|
| 10    | 10             | 1.00      | 0.14   | 0.7  |
| 25    | 24             | 0.96      | 0.34   | 1.8  |
| 50    | 46             | 0.92      | 0.66   | 3.5  |
| 100   | 59             | 0.59      | 0.84   | 7.0  |
| 200   | 68             | 0.34      | 0.97   | 14.0 |

ROC AUC: 0.979.

### By dataset attack scenario

| Scenario (as described by the dataset) | Insiders | In top 100 | Median rank |
|----------------------------------------|----------|------------|-------------|
| 1: after-hours USB use, then leaves | 30 | 29 | 16 |
| 2: job searching, then heavy USB use | 30 | 29 | 42 |
| 3: sysadmin keylogger and mass email | 10 | 1 | 172 |

Scenario 3 is mostly invisible in these three logs, and the results show it.

### Comparison with simpler methods

| Method | Top 10 | Top 25 | Top 50 | Top 100 | AUC |
|--------|--------|--------|--------|---------|-----|
| Global rule: total files copied | 0 | 1 | 1 | 5 | 0.818 |
| Global rule: total USB connects | 0 | 0 | 2 | 13 | 0.844 |
| Global rule: odd-hour first logons | 0 | 2 | 12 | 12 | 0.699 |
| Per-user z-score only (max of 3 signals) | 10 | 14 | 20 | 30 | 0.914 |
| Per-user z-score only (sum of 3 signals) | 10 | 20 | 25 | 41 | 0.939 |
| **Isolation Forest v1** | **10** | **24** | **46** | **59** | **0.979** |

The per-user baseline gave most of the gain over global rules, and Isolation
Forest added more. The forest also received a first-ever-USB-use flag that the
z-score variants did not, so the gain is not credited to the model alone.

### False positives

Four of the top 50 users were not planted insiders. Two had very short
baselines (11 and 13 earlier days). Two were real deviations from long
baselines, so they would still deserve a look from an analyst. Details are in
`docs/false-positive-analysis.md`.

### Selected alert day and attack window

For each insider in the top k, the selected highest-scoring day was compared
with that user's answer-key start and end dates (inclusive). The three day
columns partition the insider count; non-insiders are excluded from them.

| Top k | Insiders found | Day before window | Day in window | Day after window |
|-------|----------------|-------------------|---------------|------------------|
| 10    | 10             | 5                 | 4             | 1                |
| 25    | 24             | 11                | 10            | 3                |
| 50    | 46             | 15                | 28            | 3                |
| 100   | 59             | 18                | 38            | 3                |
| 200   | 68             | 22                | 43            | 3                |

A date overlap is not proof that a malicious event occurred on that day.
This is still a retrospective, one-alert-per-user view; the separate daily
queue analysis below uses scored user-days instead.

### Illustrative retrospective daily queue

For each calendar day with scored user-days, a separate analysis takes up to
the 10 highest anomaly scores for that day. The same user can enter the queue
on more than one day. A queued row counts as in-window only when its user is a
planted insider and that day falls within the answer-key dates.

At a daily queue size of 10, there were 491 scored days and 4,904 selected
user-day alerts. Of those, 299 fell within an insider's recorded window;
65 of the 70 insiders had at least one such queued day. Among those 65 users,
the median first in-window queued day was 2 calendar days after the recorded
start. The 299 rows count user-day overlaps and can include repeated alerts
for the same insider. A daily capacity of 10 is illustrative, not a validated
threshold or a live alerting policy: the
model was fitted on the full dataset before this retrospective evaluation.

## Exploratory time-split check

This later check uses the same features and fixed model settings, but fits the
forest only on eligible user-days through **2010-09-14**, the calendar midpoint
of eligible feature dates chosen without the answer key. It scores only later
user-days, from 2010-09-15 to 2011-05-17, and writes separate output files so
the original version 1 results remain available. The standard pipeline runner
above produces the original version 1 run; this check is a separate command.

The forest trained on 167,707 user-days and scored 152,565 later user-days
from 938 users. Evaluation uses the **48 answer-key insiders whose attack
windows overlap the scored period**. Among the top 50 ranked users, 38 were
members of that cohort; their selected days were in-window for 24, before for
13, and after for 1. ROC AUC was 0.975. A retrospective daily top-10 queue
selected 2,444 user-day alerts across 245 scored days: 203 selected rows were
in-window, and 44 of the 48 eligible insiders had at least one in-window row.
The median first such queued day was 2 calendar days after the recorded window
start among those 44 users.

Run it after creating `features_baseline.csv`. Set `UEBA_OUTPUT_DIR` to the
folder containing that file if you used a custom output path:

```
python src/model.py --train-through 2010-09-14 --temporal-output-dir path/to/temporal-output
python src/evaluate.py --alerts path/to/temporal-output/alerts_users.csv --scored path/to/temporal-output/features_scored.csv --answers path/to/insiders.csv
```

`--temporal-output-dir` is optional; by default, the model writes to
`temporal_train_through_2010-09-14` under `UEBA_OUTPUT_DIR`. The evaluator
infers the eligible answer-key cohort from the scored date range. This is one
time-split test on the same synthetic dataset, not external validation or a
prospective live-alert estimate. Its 48-person cohort differs from the
70-person full-period cohort used in the version 1 tables.

## Analyst dashboard

A local, SIEM-style dashboard (Streamlit) shows the results the way an analyst
would work with them. It is **not** a real SIEM: it reads the saved result
files and does not collect logs live.

- **Overview:** alert counts by severity, main signal, month and MITRE
  technique, the top 10 riskiest users, and company-wide activity per week.
- **Alert queue:** ranked alerts with filters and a CSV download.
- **Alert detail:** why a user was flagged, the flagged day compared with the
  user's usual behavior, what an analyst would check, and an activity timeline.
- **Evaluation:** precision and recall at k, and ROC AUC (counts only).

Severity bands follow rank (Critical = top 10, High = 11-50, Medium = 51-100).
This is a triage convention for the project, not a model output.

The dashboard runs **locally only**, because the dataset licence does not allow
publishing the data. User IDs are anonymized by default, and the screenshots
below show no real IDs or raw rows.

![Overview](docs/images/overview-1.png.png)
![Alert detail](docs/images/alert-detail-1.png.png)
![Evaluation](docs/images/evaluation.png.png)

## Limitations

- Synthetic, dense-needle data: real-world precision would be far lower
  because real insiders are much rarer. These numbers are not a real-world estimate.
- Results come from a single run on one dataset.
- The original top-k and ROC AUC results rank users by their highest-scoring
  day. The separate daily queue numbers are retrospective user-day results.
- Logon, USB and file-copy logs cannot see most of scenario 3.
- Features follow the behaviors the dataset readme lists as detectable.
- Minimum history of 10 days is too low for stable scores in a user's first weeks.

## How to run

Tested with Python 3.12, pandas, scikit-learn and Streamlit
(`pip install -r requirements.txt`).

1. Download the r4.2 data and the answer key, and extract `logon.csv`,
   `device.csv`, `file.csv` and `insiders.csv` outside the repository.
2. Run the pipeline from the project folder. It runs feature extraction,
   baseline scoring, the model, explanations, and evaluation in order:

```
python src/run_pipeline.py --data-dir path/to/r4.2 --output-dir path/to/output --answers path/to/insiders.csv
```

The three path options are optional. Their defaults are `D:\ueba-data\r4.2`,
`D:\ueba-data\output`, and `D:\ueba-data\answers\insiders.csv`. You can also
set `UEBA_DATA_DIR`, `UEBA_OUTPUT_DIR`, and `UEBA_ANSWERS` in the environment;
command-line path options take precedence. Set `UEBA_OUTPUT_DIR` and
`UEBA_ANSWERS` for the dashboard too when using custom paths.

3. Open the local dashboard:

```
python -m streamlit run src/app.py --server.address=127.0.0.1
```

The dashboard requires `features_daily.csv` and `alerts_explained.csv` from
the pipeline. The `explain.py` stage creates `alerts_explained.csv`; it is
required for the dashboard. Run `error_analysis.py`, `naive_baseline.py`, and
`zscore_baseline.py` separately for the documented comparisons.

`evaluate.py` also accepts paths and a daily queue size, for example:

```
python src/evaluate.py --alerts path/to/alerts_users.csv --answers path/to/insiders.csv --scored path/to/features_scored.csv --daily-top-n 10
```

All four options are optional; path defaults follow the shared configuration
and `UEBA_OUTPUT_DIR` / `UEBA_ANSWERS` environment variables. The daily queue
defaults to 10 scored user-days per calendar day. It is an illustrative
retrospective analysis, not a live alerting policy.

## Repository layout

```
docs/        scope, design decisions, results, false-positive analysis, learning log
docs/images/ dashboard screenshots
src/         pipeline scripts and the dashboard (app.py)
```

## Roadmap

Phase 4 (done)
- A local analyst dashboard (Streamlit) in `src/app.py`.

Phase 3 (partly done)
- Done: plain-language alert reasons with a confidence label
  (`src/explain.py`), a draft triage guide, and a MITRE mapping
  (`docs/mitre-mapping.md`).
- Not built yet: validating the reasons with an analyst, richer
  explanations.

Not built yet
- Phase 2: LDAP role and unusual-PC features, web browsing logs, a second model.
