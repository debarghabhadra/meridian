# Meridian - project audit (current state)

The record of what was checked and fixed before submission. The behaviour each item describes is covered by the test-suite
(`python -m unittest`); the throw-away audit probes that first found some of these issues were folded into the tests.

## Verified
* 148 automated tests pass (`python3 -m unittest`, about 2 minutes): ETL and upload edge cases, suppression and rounding, role scopes,
  a differencing-attack regression test, Apriori = FP-Growth = brute force, models find planted signal and not noise, the textbook
  back-propagation step, the HTTP layer, and the dashboard JavaScript on every page (fake DOM).
* Every page and every "How it works" panel rendered in headless Chromium with no JavaScript errors.

## Fixed in this round
* Factors: the "linked" mark uses a chi-square test of independence per question at the 5% level.
* Naive Bayes is now the discrete (categorical) version with Laplace smoothing, as the data is banded answers.
* k-medoids is now real PAM (BUILD + SWAP); it was an alternating assign/update heuristic labelled "PAM".
* Rule counts and confusion-matrix counts are rounded to 5, consistent with the Privacy page.

## Fixed after the external review
* Naive Bayes: the 1-5 scales are shifted to 0-4 before fitting, so Laplace smoothing divides by N + 5 (not N + 6, from a phantom category 0). The hand-worked example now matches the model.
* Privacy: the homogeneity guard applies at every group size (2-diversity on the outcome), and complementary suppression is enforced on every row and column of two- and three-way tables, not only across the whole flattened table. The Overview total is rounded like every other count.
* Warehouse: foreign keys declared and enforced; orphan dimension members removed on replace/delete; dimension row counts on the schema page are for the active dataset; `dim_band` is labelled a lookup table and q5-q24 degenerate dimensions; the snowflake tables are real views, so the displayed SQL runs.
* Decision tree: the evaluated tree and the drawn tree / IF-THEN rules are the same model (depth 3); rule coverage is computed before counts are rounded.
* Gower distance divides by each scale's full range (number of states - 1), as in the worked example, so subsamples keep the same distances.
* Statistics: median and quartiles of ordinal answers use one rule (always a real band).

## Syllabus-only build
Everything not on the CS30013 course handout was removed: random forest, ROC/AUC, bootstrap intervals, the majority-class baseline,
permutation (chance) tests and the Chance check panel, silhouette and stability (ARI), Kulczynski / imbalance ratio / all- and max-confidence,
Spearman, Cramer's V, Bonferroni, Cronbach's alpha, Gini/CART and the Gini-vs-entropy comparison, the ablation and fairness analyses, R2,
Platt calibration, and the Validation page with its control datasets. Their jobs were replaced with syllabus methods: the tree uses ID3's
information gain, "which answers matter" is information gain, the best model is chosen by F1, k is chosen at the elbow of the k-medoids
absolute-error criterion, k-means vs k-medoids is compared on that same criterion, rules are judged by lift, chi-square and cosine, and the
neural network is trained by plain back-propagation (sigmoid units, fixed learning rate) as in the textbook. As a side effect the
Clusters page loads in about 20 seconds on the 5,367-row file the first time (it was about 3.5 minutes because of the stability resampling; the distance matrix is now float32 with one reused buffer) and instantly after that.

## Final audit (before deployment)
* UI: bar-chart and heatmap labels drop a phrase most labels share (for example "School of"), detected from the data, with
  smaller tick text when there are many bars; schema notes are left-aligned; the fact table lists each measure on its own
  row; the Overview KPIs fit on one row; scatter and line charts no longer draw ticks outside their range; the correlation
  heatmap's rotated column labels are no longer clipped; the k-choice chart in How it works is now an elbow line.
* Consistency: p-values use one format everywhere (< 0.001 or three decimals); lift, cosine and chi-square use fixed
  decimals; ID3 gains and entropies use fixed decimals; text that still described removed methods (small-group-only
  homogeneity guard, "rank correlation", "6 lookup tables") was corrected; row counts are marked approximate only for non-admins.
* Deployment: one server module (`backend/server.py`) with production settings from environment variables, start-up
  refusal of unsafe settings (weak secret, weakened hashing, no account), first admin from the environment, no demo
  accounts in production, security headers (CSP, frame denial, no-sniff, HSTS in production), request timeouts,
  an account script (`scripts/manage_users.py`), a Dockerfile and `docs/DEPLOY.md`. The untested FastAPI wrapper and
  the throw-away audit probes were removed. The Gower matrix is float32 with a reused buffer (half the memory).
* Repository: `.gitignore` no longer hides `student_wellbeing_realistic_5367.csv` (the old `*real*.csv` pattern matched it).

## Known limits (state them in the viva)
* The demo data is synthetic, with planted relationships; findings describe the generator, not students.
* k-anonymity limits re-identification within one table; many queries can still narrow a small group (see Privacy page).
* WHO-5 below 50 is a screening threshold, not a diagnosis; associations are not causes.
* The screening model is moderate (best F1 about 0.6 on the planted data) and is never applied to individuals.
* Not tested: Safari / Firefox, Python 3.9 itself (the code is syntax-checked for 3.9), the Docker build.
