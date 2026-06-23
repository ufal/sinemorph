# ML Lexical Scoring & Annotation Prediction

This directory contains the machine learning pipeline used to automatically score and rank the validity of every lemma in the `unified_lemmas.tsv` dataset. 

While the previous filtering steps rely on strict rule-based heuristics (e.g., dropping anything `< 10` frequency or not in the treebank), this module uses **Logistic Regression** to mimic human lexicographical judgment.

---

## 1. The Goal
We had a small gold-standard dataset of ~222 lemmas (`gold_standard_scores.csv`) that were manually reviewed and scored by human annotators (Viktorie) and an LLM (ChatGPT). 

To make the learning task mathematically viable for such a tiny dataset, the original 0-1-2 scoring was simplified into a **Binary Classification**:
*   `1` = Keep (Core vocabulary, idioms, rare words)
*   `0` = Discard (Parser errors, noise, OCR artifacts)

Because it is impossible to manually review all ~490,000 extracted words, this script extracts 20 morphological and statistical features from the `unified_lemmas.tsv` file and trains supervised ML models to predict whether Viktorie or ChatGPT would "Keep" or "Discard" any given word.

## 2. Feature Engineering
The script (`train_ml_scorer.py`) extracts the following features for every word:

### A. Dictionary Presence (Binary & Combinations)
*   `in_cedict`, `in_moedict`, `in_wiktionary`
*   `total_dictionaries_count` (0-3): The sheer number of dictionaries corroborating the word.

### B. Corpus Statistics & Interactions
*   `in_intercorp`, `in_leipzig`: Does it appear in these corpora?
*   `corpus_dispersion`: Does it appear in *both*? (Highly indicative of a real word).
*   `log_intercorp_freq`, `log_leipzig_freq`: Log-10 transformed frequencies to prevent massive outliers from dominating the weights.
*   **Mathematical Interactions:** e.g., `treebank_x_intercorp`, `cedict_x_intercorp`. The model learns that high frequency *with* dictionary backing is good, but high frequency *without* it might be an OCR error.

### C. Morphosyntactic Features
*   `word_length`: Longer words (4+ chars) are heavily penalized as they are often un-split phrases.
*   `num_pos_tags`: Polyfunctionality.
*   `is_noun`, `is_verb`, `is_adj`: Explicit flags for core grammatical classes.
*   `pos_dominance`: The percentage of time a word acts as its primary POS tag.
*   `in_treebank`: Is it validated by the CTB/GSD Treebanks?
*   **`freq_ratio`**: The frequency of the word divided by the maximum standalone frequency of its constituent characters. This helps flag parser chunking errors when highly independent characters are hallucinated as a single compound word.

## 3. Methodology & Evaluation
Because the gold dataset is extremely small (~222 rows), Random Forests and Deep Learning were heavily overfitting. We utilize **Logistic Regression** (a robust, linear model) equipped with `class_weight='balanced'` to prevent overfitting and force generalization based on broad linguistic trends.

To rigorously evaluate the model without a traditional train/test split, the script uses **5-Fold Cross-Validation**. The dataset is split into 5 chunks, training on 4 and testing on 1, rotating until every word has been evaluated exactly once as unseen data. 

## 4. Output
1.  **`ml_scoring_report.md`**: An automatically generated report detailing the 5-fold cross-validation accuracy, F1 scores, and exactly which features pushed the model to output "Keep" vs "Discard" (Learned Coefficients).
2.  **`ml_scored_lemmas.tsv`**: The final output. The models are trained on the full gold dataset, and then inference is run across the *entire* `unified_lemmas.tsv`. This TSV assigns a binary prediction (1 or 0) from Viktorie and ChatGPT to every word in the Sinemorph project.

## 5. Usage
To run the model training and inference pipeline, simply execute:
```bash
make
```
*(Note: This is automatically executed as part of the `make ml-score` step in the root Makefile).*
