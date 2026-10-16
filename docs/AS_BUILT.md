# Meridian - as built

Privacy-preserving analytics on an anonymous student well-being survey (Academic, Life, Digital, WHO-5 mental well-being). Population-level only: it never identifies or diagnoses a student.

## 1. Problem and scope
Student support teams cannot see which patterns of study, life and phone habits go with low well-being, and individual-level data is too sensitive to share. Meridian answers population questions ("which groups, which habits") from an anonymous survey, with privacy rules enforced by the server.
Out of scope: individual scoring, diagnosis, identifying anyone, causal claims.

## 2. Data
* Survey of 24 questions + the 5-item WHO-5 (Q1-Q4 context, Q5-Q9 Academic, Q10-Q18 Life, Q19-Q24 Digital). Anonymous; consent required; no names, emails, IDs or timestamps stored.
* Outcome: WHO-5 index = raw sum x 4 (0-100); **below 50 = "elevated risk" screening flag** (a screen, not a diagnosis).
* Development uses a synthetic dataset (1,000 rows, with a planted-signal variant and a no-signal variant used by the tests; plus a realistic 5,367-row file). Real data loads through the same upload and sits beside it in the dataset library.

## 3. Data warehouse (Data & schema page)
Star schema in SQLite: `fact_response` (grain: one anonymous response; measures `who5_index`, `digital_strain`, `risk_flag`, count; the 20 answers q5-q24 are degenerate dimensions stored as band codes) with five dimensions: `dim_program` (program -> faculty), `dim_year` (year -> stage), `dim_residence`, `dim_demographic` and `datasets` (survey round, provenance, load log). Foreign keys are declared and enforced (`PRAGMA foreign_keys = ON`); orphan dimension members are removed when a dataset is replaced or deleted. `dim_band` is a lookup table that decodes the band codes. One view `v_response` joins the star; every query reads it. The snowflake variant exists as real views (`dim_faculty`, `dim_stage`, `dim_program_snow`, `dim_year_snow`) so the snowflake SQL on the schema page runs.
ETL (7 steps, one transaction): read -> match columns by Q/W code -> consent and duplicates -> clean -> check/impute -> derive (WHO-5 score, risk flag, digital strain) -> shuffle and load.
OLAP: roll-up and drill-down along the concept hierarchies, slice and dice by filters; all are SQL group-bys on the view.

## 4. Privacy (enforced server-side)
k = 5 suppression (no numbers at all below k), homogeneity guard (any group where everyone shares one outcome is hidden), complementary suppression per row and column of multi-way tables, counts rounded to 5, query logging and rate limiting, per-user program scopes for coordinators, adaptive grain for small samples, and a regression test that mounts the differencing attack. Documented limits: k-anonymity is not absolute anonymity; many queries can narrow a small group (see Privacy page).

## 5. Data mining (only methods on the CS30013 course handout)
| Technique | Where | Notes |
|---|---|---|
| Clustering | Clusters | Gower distance (ordinal dissimilarity), k-medoids by PAM (BUILD + SWAP), k at the elbow of the absolute-error criterion E; compared with k-means and DBSCAN |
| Classification | Classification | Decision tree with ID3's criterion (information gain; flowchart and IF-THEN rules; ID3 worked at the root), discrete naive Bayes (Laplace), k-NN, linear SVM, back-propagation network (8 sigmoid hidden units, gradient descent); 5-fold cross-validation; confusion matrix, accuracy, precision, recall, F1; best model by F1; predictors exclude the WHO-5 items (no leakage) |
| Association rules | Association rules | Apriori and FP-Growth (identical itemsets, checked against brute force); support, confidence, lift |
| Rule quality | Association rules, How it works | lift, chi-square, cosine (association mining to correlation analysis) |
| Factor analysis | Factors | Per-question gap in low-score share; chi-square test of independence at the 5% level |
| Correlation, hierarchical clustering | Analysis lab | Pearson matrix, chi-square table; agglomerative dendrogram of questions |
| Prediction | Analysis lab, How it works | Simple linear regression (WHO-5 from digital strain) with MAE, MSE, RMSE, MAPE |
| Descriptive statistics | Data & schema | mean, median, mode, quartiles, IQR, SD, box plots; attribute types |
| Which answers matter | Classification | Information gain (ID3) of every question |

Removed because they are not on the course handout: random forest, ROC/AUC, bootstrap confidence intervals, majority-class baseline, permutation (chance) tests, silhouette and cluster stability (ARI), Kulczynski / imbalance ratio / all- and max-confidence, Spearman, Cramer's V, Bonferroni, Cronbach's alpha, Gini/CART, ablation and fairness analyses, and the validation-controls page.

## 6. Testing
Unit, API and end-to-end tests (`python3 -m unittest`) including the HTTP layer and the dashboard JavaScript (fake DOM); the mining tests check that the models find the planted signal in the signal file and do no better than guessing the larger class on the noise file.

## 7. Interface
Plain and Technical reading levels; template-written summaries (deterministic sentences from already-suppressed numbers, no AI); click-to-drill drawer; decision-tree flowchart; one-page summary and full report (print to PDF); scroll-triggered chart animation (once per page load); "How it works" page showing the FP-tree, Apriori pruning, ID3, Naive Bayes, the SVM and a back-propagation step, clustering and the privacy pipeline on the live data.

## 8. Limitations (say these before they are asked)
* Results on the synthetic set describe the generator, not students. Present them as a demonstration; real conclusions need the real data.
* WHO-5 below 50 is a screening threshold; associations are not causes.
* The screening model is moderate on survey answers alone (best F1 about 0.6 on the planted-signal data) and must never be used on individuals.
* Small real samples give few rules and weak models; that is reported, not hidden.
* No longitudinal view yet; HTTPS, a real secret and user management are needed before any non-local use.

## 9. Syllabus coverage (CS30013)
How it works -> All methods maps every method to the course modules and links to where it runs on the data:
preprocessing (attribute types, statistics, cleaning, integration, chi-square / Pearson, normalisation, sampling, discretisation),
warehousing (architecture, star / snowflake / fact constellation, cuboid lattice, OLAP operations, OLTP vs OLAP),
frequent patterns (Apriori, FP-Growth, rule quality and correlation), classification and prediction (ID3, rule-based, naive Bayes,
back-propagation, linear SVM, k-NN, evaluation, linear regression and error measures), clustering (dissimilarity, PAM, k-means, agglomerative, DBSCAN).
Not used, with reasons: genetic algorithms (steps only), divisive / grid / model-based clustering (introductions), clustering high-dimensional data.
