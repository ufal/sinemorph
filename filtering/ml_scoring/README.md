# ML Lexical Scoring & Annotation Pipeline

This directory contains the machine learning pipeline used to automatically score and rank the validity of every lemma in the `unified_lemmas.tsv` dataset.

---

## 1. Pipeline Overview

We support two distinct machine learning pipelines in this module:

### A. Gold-Standard Binary Classifier (`make score`)
*   **Source Data:** `gold_standard_scores.csv` (~222 human-annotated lemmas).
*   **Target:** Binary classification (`1` = Keep, `0` = Discard).
*   **Model:** Logistic Regression with balanced class weights.
*   **Outputs:** 
    *   `ml_scored_lemmas.tsv` (Inference across the entire corpus).
    *   `ml_scoring_report.md` (Cross-validation metrics and learned coefficients).

### B. Synthetic-Guided Dual-Head Annotator (`make score_synthetic`)
*   **Source Data:** `synthetic_scores_20k.csv` (20,000 diverse lemmas randomly sampled from our corpus and annotated by `deepseek-v4-pro` using a decoupled prompting schema).
*   **Target:** Continuous dual-head annotation:
    1.  **Predicted Quality Score (1.00 - 10.00):** Predicting quality/typicality. (SVR RBF Kernel MAE: `2.2060`)
    2.  **Phrase Probability (0.00 - 1.00):** Predicting probability of being an idiom, proper name, or syntactic phrase. (Logistic Regression Accuracy: `0.8668`, Macro F1: `0.8435`)
*   **Models:**
    *   **Score Regressor:** Support Vector Regressor (SVR) with RBF Kernel.
    *   **Phrase Detector Classifier:** Logistic Regression.
*   **Outputs:**
    *   `synthetic_ml_scored_lemmas.tsv` (Continuous annotations across all 490k+ lemmas).
    *   `synthetic_ml_scoring_report.md` (Cross-validation error rates and F1 scores).

---

## 2. Feature Engineering

The pipeline extracts **24 distinct morphological and statistical features** from `unified_lemmas.tsv` using the `simplified` character as the fundamental anchor:

### A. Dictionary Presence
*   `in_cedict`, `in_moedict`, `in_wiktionary`: Binary dictionary existence flags.
*   `total_dictionaries_count`: The number of dictionaries containing the lemma (0-3).

### B. Corpus Frequency
*   `in_intercorp`, `in_leipzig`: Existence in the corpora.
*   `log_intercorp_freq`, `log_leipzig_freq`: Log-transformed frequencies ($\log(1 + \text{freq})$).
*   `corpus_dispersion`: Binary flag (1 if present in both Intercorp and Leipzig, else 0).

### C. Part-of-Speech (POS) Distribution
*   `num_pos_tags`: Count of unique POS tags associated with the lemma.
*   `is_noun`, `is_verb`, `is_adj`: Flags indicating if the lemma behaves as a noun, verb, or adjective.
*   `pos_dominance`: Ratio of the most common POS tag count to the total POS count.

### D. Structural & Tokenization Boundaries
*   `word_length`: Character length of the lemma.
*   `in_treebank`: Binary flag indicating if the lemma exists in the Universal Dependency treebank word list. Since UD tokenizers segment text at word boundaries, syntactic phrases (e.g. `有統計學意義`) will never exist as single treebank tokens.
*   `freq_ratio`: The ratio of the lemma's total frequency to the maximum standalone frequency of its constituent characters. Low ratios flag hallucinated compound words.

### E. Mathematical Interaction Terms
*   `cedict_x_intercorp`: Dictionary presence scaled by corpus frequency.
*   `cedict_x_leipzig`
*   `treebank_x_intercorp`

### F. Phrase & Name Detection Heuristics (Synthetic Scorer only)
*   `has_pinyin_spaces`: Flags if the Pinyin representation contains spaces, signaling multi-word segments.
*   `has_particle`: Flags lemmas of length $\ge 3$ containing grammatical particles (`的`, `之`, `了`, `在`, `與`, `而`, `以`, `於`, `得`, `著`), which signal phrase structure.
*   `has_idiom_gloss`: Flags if the English translation contains keywords like `"idiom"`, `"chengyu"`, or `"phrase"`.
*   `has_capitalized_gloss`: Flags capitalized words in translations (excluding common stopwords), indicating proper noun phrases.

---

## 3. Makefile Commands

A localized `Makefile` manages the end-to-end execution of both pipelines:

*   **`make score`** (or just `make`):
    Runs `train_ml_scorer.py` on the 222 gold-standard rows, executes 5-fold cross validation, writes the coefficient analysis report, and runs binary inference on all 490k lemmas.
    
*   **`make score_synthetic`**:
    Runs `train_synthetic_ml_scorer.py` on the 5,000 synthetic rows, cross-validates SVR Regressors and Logistic Regression Classifiers, writes the annotator performance report, and annotates the entire corpus with predicted scores and phrase probabilities.
    
*   **`make clean`**:
    Deletes generated output files (`ml_scored_lemmas.tsv`, `synthetic_ml_scored_lemmas.tsv`).
