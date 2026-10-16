# Meridian - privacy-preserving student well-being analytics

A data mining and data warehousing project (KIIT, CS30013). Anonymous survey answers about study, life and phone
habits plus the WHO-5 well-being questionnaire are loaded into a star-schema warehouse, explored with OLAP, and mined
with clustering, classification, prediction and association rules. Every number that leaves the server passes a
privacy layer (k-anonymity with k = 5, rounding, suppression). It describes groups only: it never scores or lists an
individual student, and WHO-5 below 50 is a screening indicator, not a diagnosis. Only methods on the course
handout are used.

## Run it locally

```bash
python3 -m venv .venv && source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -r requirements.txt                          # Python 3.9+; pandas, numpy, scikit-learn, scipy, PyJWT
python -m backend.server                                 # http://127.0.0.1:8000
```

The first start builds the warehouse from the bundled synthetic data (a few seconds). Sign in with a demo
account (created only in development; the app asks you to change the password):

| Email | Password | Role |
|---|---|---|
| admin@meridian.local | admin123 | admin: datasets, upload, query activity, audit log |
| welfare@meridian.local | welfare123 | welfare lead: every analysis page |
| researcher@meridian.local | research123 | researcher: every analysis page |
| coordinator@meridian.local | coord123 | academic coordinator: cohort pages for one program |

To start again from scratch, stop the server and delete `data/meridian.db`.

Tests: `python -m unittest` (about 2 minutes; includes a run of the dashboard JavaScript against a live server if Node.js is installed).

**Deploying:** see [docs/DEPLOY.md](docs/DEPLOY.md) (production settings, Docker, accounts, HTTPS).

## Project layout

```
backend/
  config.py      settings (environment variables) and the questionnaire schema - the only dataset-specific file
  etl.py         CSV -> clean -> derive WHO-5 / risk flag / digital strain -> star schema in SQLite (one transaction)
  privacy.py     k-suppression, homogeneity guard, complementary suppression, rounding, coverage
  mining.py      Gower distance, PAM, Apriori, FP-Growth (own implementations), the five classifiers
  insight.py     analysis-lab and "how it works" computations (ID3, Naive Bayes by hand, chi-square, regression, ...)
  narrative.py   template-written summaries (no AI): sentences filled from already-suppressed numbers
  service.py     every API endpoint, role and scope checks (framework-independent)
  auth.py        PBKDF2 passwords, signed tokens, rate limits, audit log, account administration
  server.py      the HTTP server (standard library), static files, security headers
frontend/        index.html, app.js (pages), deep.js + hiw.js (Under the hood), charts.js (SVG), style.css - no build step
data/            synthetic datasets (see below); meridian.db is created here at run time and never committed
scripts/         generate_synthetic.py, generate_realistic.py, manage_users.py
tests/           unit, API and end-to-end tests
docs/            DEPLOY.md, AS_BUILT.md, VIVA.md, DEMO_SCRIPT.md, AUDIT.md, screenshots/
Dockerfile, .env.example
```

## Data

| File | What it is |
|---|---|
| `data/student_wellbeing_synthetic_signal.csv` | Default. 1,000 synthetic responses with planted relationships (`scripts/generate_synthetic.py`). |
| `data/student_wellbeing_realistic_5367.csv` | 5,367 synthetic responses with realistic distributions, response styles and survey mess (`scripts/generate_realistic.py`). Upload it from Admin. |
| `data/student_wellbeing_synthetic_1000.csv` | Pure noise; the tests check that no model finds anything in it. |

All bundled data is synthetic, and every page says so. Real responses are uploaded from the Admin page
(the Google Forms CSV export is accepted as-is, including text answers to the WHO-5 grid). Each upload is kept as its
own dataset beside the others; the header switches between them. Columns are matched by their code (`Q1.` to `Q24.`,
`W1.` to `W5.`), so question wording can change but the codes and answer options must not. Keep real exports out of
the repository (`.gitignore` excludes `data/real/`, `real_*.csv` and `*.db`).

## What is in the app

* **Explore:** Overview (WHO-5 distribution, program x year heatmap), Cohorts (roll-up, drill-down, slice, dice),
  Factors (per-question gaps, chi-square test of independence).
* **Models:** Clusters (k-medoids by PAM on Gower distance, k at the elbow of the absolute-error criterion),
  Classification (ID3-criterion decision tree with its IF-THEN rules, Naive Bayes, k-NN, linear SVM, back-propagation
  network; 5-fold cross-validation, confusion matrix, accuracy, precision, recall, F1), Association rules (Apriori and
  FP-Growth, support, confidence, lift, chi-square, cosine).
* **Trust:** Privacy (rules and a reportability-vs-detail chart).
* **Under the hood:** Data & schema (clickable star / snowflake schema, OLAP playground, load log, data dictionary,
  descriptive statistics), Analysis lab (Pearson correlation, agglomerative dendrogram, chi-square table, simple linear
  regression), How it works (every method worked step by step on the live data, indexed by the course modules).
* **Report:** one-page summary or full report, printable to PDF.
* **Plain / Technical** reading levels, a short tour, click-to-drill on charts.

## Privacy model

* Groups with fewer than 5 students show no numbers at all; groups where everyone shares one outcome are hidden;
  if a row or column of a table has exactly one hidden cell, a second one is hidden so it cannot be recovered by
  subtraction; every count shown is rounded to 5.
* Rules are mined with at least k students behind them; small clusters are hidden; nothing is ever plotted per student.
* Coordinators are limited to their program on the server. Queries are logged and rate-limited.
* No names, emails, IDs or timestamps are stored; the respondent code is used only to drop duplicates.
* k-anonymity is not anonymity: it lowers re-identification risk but does not stop linkage with outside data, and
  many queries can still narrow a small group. Treat access to the tool as access to sensitive data.

## Known limits

* The bundled data is synthetic: findings describe the generator, not students.
* The screening model is moderate on survey answers alone and must never be applied to individuals.
* No trend view across survey rounds yet (needs a second real round).
* Tested in Chromium at desktop and phone widths; not tested in Safari or Firefox. The Docker image was not built
  in the development environment (see docs/DEPLOY.md).
