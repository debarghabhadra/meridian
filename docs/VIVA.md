# Viva sheet: likely questions and short answers

**Why not just publish the survey results?** Even anonymous surveys can identify people in small cells (one woman in a small program). k-anonymity suppression, rounding and query limits stop that.

**What is k-anonymity, and is k = 5 enough?** Every shown group has at least k members. 5 is a common minimum, not a guarantee: many queries can still narrow a group. The Privacy page states this and the regression test shows what is and is not blocked.

**What is complementary suppression?** If only one cell of a table is hidden, subtraction from a known total reveals it, so the next smallest is hidden too.

**Star vs snowflake schema?** Star: one fact table, denormalised dimensions. Program->faculty and year->stage are concept hierarchies stored inside the dimension, so roll-up is a group-by, not a join chain.

**What is the grain of the fact table?** One anonymous survey response.

**Are q5-q24 measures?** No. They are degenerate dimensions: banded answers stored on the fact row and decoded by the `dim_band` lookup table. You group by them, you never sum them. The measures are the WHO-5 index and digital strain (averaged), the risk flag (summed = number elevated) and the row count. A separate dimension per answer was rejected because the combinations are nearly unique per student (a respondent key in disguise).

**Is the snowflake on the schema page real?** Yes: `dim_faculty`, `dim_stage`, `dim_program_snow` and `dim_year_snow` are views in meridian.db, and a test checks that the snowflake roll-up gives exactly the same counts as the star.

**Where are OLAP operations?** Roll-up/drill-down along the hierarchies (Cohorts), slice (filters), dice (multi-dimension breakdown). See the Data & schema page.

**Why ELT/ETL steps in that order?** Consent and duplicates first (never load what you must not keep); clean before checking; derive last, from cleaned values; one transaction so a bad file changes nothing.

**Why k-medoids and Gower, not k-means?** Answers are ordinal bands; k-means centres are averages that are not real answers (e.g. 1.5 between two bands). We ran k-means anyway and scored both with the same yardstick, the absolute-error criterion E on Gower distance; the two groupings put only about half the students together. We keep PAM because each group is described by an actual answer pattern and it is robust to outliers. DBSCAN finds one big cluster or mostly noise: there are no dense regions in banded answers.

**How do you choose k?** Run PAM for k = 2..8 and record the absolute-error criterion E (sum of each student's distance to their medoid, the quantity k-medoids minimises). E always falls as k grows; we take the elbow, the k after which extra clusters lower E only a little. Survey answers rarely form sharp clusters, so groups are presented as a description of the sample, not types of student.

**Apriori vs FP-Growth?** Apriori generates candidates level by level and prunes with downward closure; FP-Growth compresses the data into an FP-tree and mines conditional trees without candidates. Both give identical itemsets here (tested against brute force). Apriori is faster on 1,000 rows because of bitset counting; FP-Growth wins on larger data and lower support. See How it works.

**Support, confidence, lift?** Support = share of students matching; confidence = share of those who are low well-being; lift = confidence / overall rate (above 1 = positively correlated, below 1 = negatively, 1 = independent).

**How do you judge a rule beyond support and confidence?** Lift and the 2x2 chi-square compare it with independence (chi-square above 3.84 = not independent at 5%); cosine gives a second opinion that does not depend on students who match neither side. Every rule is backed by at least k students.

**Which decision tree?** ID3's criterion, information gain: Info(D) = -sum p log2 p, Gain(A) = Info(D) - Info_A(D). The live tree is limited to depth 3 and splits ordered bands into two ranges; How it works -> Classification shows full ID3 (one branch per answer) at the root.

**Why is accuracy not enough?** Elevated risk is a minority (about 40%); a model can look accurate by mostly predicting "not elevated". So we also report precision, recall and F1 from the confusion matrix, and pick the best model by F1.

**Why exclude the WHO-5 items from predictors?** They define the label; including them is leakage.

**Your results look weak. Is the project failing?** The synthetic data is generated; the tests show the pipeline detects a planted signal and finds nothing in pure noise (no model beats guessing the larger class). On real data, a null result is a valid finding.

**Does it diagnose?** No. WHO-5 below 50 is a screening flag. Output is group-level only.

**Is the text written by AI?** No. Deterministic templates fill sentences from already-suppressed numbers; every sentence traces to a number.

**What would you do next?** Run more survey rounds (trend page), PostgreSQL, HTTPS and real user management, ethics approval for deployment.

**Which syllabus topics does the project cover?** How it works -> All methods lists every method by area (warehousing, preprocessing, similarity/statistics, association, classification, clustering) with a link to where it runs, plus the syllabus methods not used (genetic algorithms, divisive / grid / model-based clustering, high-dimensional clustering) and why. Nothing outside the course handout is used.

**What does the linear SVM do, and why is it in the comparison?** It finds the straight boundary with the widest empty margin between elevated and not-elevated groups; each question gets one weight, and the side of the boundary is the predicted class. A small C gives a wide, forgiving margin because the groups overlap.

**What does the neural network do?** A feed-forward network: 20 inputs, one hidden layer of 8 sigmoid units, one sigmoid output. Back-propagation as in the textbook: Err = O(1-O)(T-O) at the output, Err = O(1-O) sum(Err w) at a hidden unit, then w += l Err O and theta += l Err (learning rate l = 0.1, 300 epochs). How it works -> SVM & neural net does one forward pass and one update with real numbers.

**Why are two-way splits called ID3?** The criterion is ID3's (information gain). Because answers are ordered bands, the live tree splits them into two ranges instead of one branch per answer; the multi-way version is worked at the root in How it works.

**Why discrete Naive Bayes?** The answers are categories, so P(answer | class) is a count ratio with Laplace (+1) smoothing; the Gaussian version would assume bell-shaped numbers.

**How do you test whether an answer is linked to low well-being?** Chi-square test of independence on the answer-by-class table at the 5% significance level (expected count = row total x column total / N; df = (rows - 1)(columns - 1)).

**Is lift enough to judge a rule?** No: lift and chi-square depend on the students who match neither side. Cosine does not; How it works -> Rule quality works all three for the top rule.

**Prediction?** Simple linear regression of the WHO-5 index on digital strain by least squares, with Pearson's r and cross-validated MAE, MSE, RMSE and MAPE.

**Why only these methods?** The project was to be built from the topics covered in class (the CS30013 handout). Methods outside it (random forest, ROC/AUC, bootstrap intervals, permutation tests, silhouette, Spearman, Cramer's V and others) were removed.
