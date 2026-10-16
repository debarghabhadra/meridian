# Demo script (about 8 minutes)

Setup: `python3 -m backend.server`, sign in as `welfare@meridian.local`. Start in **Plain** mode; keep the tour for the end.

| Min | Show | Say |
|---|---|---|
| 0:00 | Overview (Plain) | "A support team wants to know how students are doing, without anyone being identified. This page is what a non-technical reader sees: ten figures, the written summary, and nothing about individuals." Point at the amber *Synthetic* tag: "development data." |
| 1:00 | Click a bar or row -> drawer | "Every number drills down, and the drawer applies the same privacy rules." |
| 1:45 | Cohorts: filter to a small group | "Below five students there is no number at all - not even the count." Show the lock and the Privacy page's coverage dots. |
| 2:45 | Switch to **Technical** | "Same data, evaluator's view: support, confidence, lift, precision, recall, F1." |
| 3:15 | Factors | "Which answers go with low well-being. Each question gets a chi-square test of independence at 5%; grey = not significant." |
| 4:00 | Clusters, Classification (tree flowchart) | "k-medoids on Gower distance, k at the elbow of the absolute-error criterion. The tree uses ID3's information gain and is the model drawn as a flowchart." |
| 5:00 | Association rules: change min lift to 3 | "Controls stay on screen after an error. Apriori and FP-Growth find identical itemsets; each rule shows lift, cosine and chi-square." |
| 5:45 | **How it works** -> All methods (scroll), then FP-tree, then Apriori, then Privacy | "This is the real FP-tree built from the dataset: shared prefixes, counts, and the conditional pattern base. Apriori's funnel shows why the prune matters. Last, four steps a number goes through before it reaches the screen." |
| 7:00 | **Data & schema**: click fact_response, then Run query with Program, then Faculty | "Star schema; click a table to see how it joins. The playground shows roll-up rescuing small groups: Program hides some, Faculty shows all." |
| 7:30 | **How it works** -> SVM & neural net | "One back-propagation step with real numbers: the textbook error terms and weight updates." |
| 7:50 | Report -> print | "One page for the committee, or a full report as PDF." |

If asked "is this real data?": no - the header says so. Switch datasets in Admin to show the real/synthetic switch.
Back-up plan if the server fails: `docs/screenshots/` and `docs/screenshots/sample_summary.pdf`.
