# Comprehensive Findings Report: Synthetic-Guided Dual-Head ML Annotator

## 1. Background & Core Objective
The target task is to filter **491,112 Chinese lemmas** down to a clean, high-quality morphological lexicon. Initial attempts to train traditional machine learning models directly on a small, human-annotated dataset (222 words) hit a strict performance ceiling. The sample size was too small to capture the feature distribution, resulting in classifiers that either over-filtered valid words or collapsed into a dummy baseline.

To bypass this bottleneck, we implemented a hybrid pipeline:
1.  **LLM-in-the-loop Bootstrapping:** We queried a state-of-the-art Large Language Model (`deepseek-v4-pro`) to label a larger, randomized pool of **5,000 lemmas** from our corpus.
2.  **Traditional ML Distillation:** We used the 5,000 synthetic labels to train two independent traditional ML models (a continuous regressor and a phrase probability classifier) to annotate all 490k+ lemmas instantly.

---

## 2. Decoupled Synthetic Data Labeling
Linguistic classification contains inherent cognitive conflict. For example, a common idiom like `九牛一毛` (a drop in the ocean) is high-quality vocabulary but is a syntactic phrase, not a morphological word. Forcing an LLM or classifier to rate this on a single 1–10 quality scale leads to class confusion.

To resolve this, we queried the LLM using a **decoupled schema**:
*   **`score` (1-10):** Measures lexical validity and typicality (1 = noise/typo, 10 = core lexical word).
*   **`is_phrase` (Boolean):** Explicitly flags whether the entry is a phrase, idiom, or full sentence.

This separation yielded clean, unconflicted training labels for our 5,000-word seed pool.

---

## 3. Pivot to a Dual-Head Annotator
Rather than training a binary "Keep/Discard" classifier (which forces a hard threshold on the user), we pivoted to a **dual-head continuous annotator**. For every lemma, the pipeline outputs:
1.  **Predicted Quality Score (1.00 - 10.00):** Continuous quality prediction.
2.  **Phrase Probability (0.00 - 1.00):** Continuous probability of being a syntactic phrase.

This grants the researcher full flexibility to adjust filtering parameters downstream (e.g. strict core lexicon vs. inclusive vocabulary) without retraining.

---

## 4. Advanced Phrase-Detection Feature Engineering
To enable the tabular ML models to recognize syntactic phrasing without access to a full parser, we engineered 4 new highly targeted features from the dictionary fields:
*   **`has_pinyin_spaces`:** Scans Pinyin entries across dictionaries. Compounds are written as single strings (e.g. `dàibǐ`), while phrases/idioms contain spaces (e.g. `da bai lang`).
*   **`has_particle`:** Flags lemmas of length $\ge 3$ containing grammatical particles/stopwords (`的`, `之`, `了`, `在`, `與`, `而`, `以`, `於`, `得`, `著`). An internal particle is a strong indicator of syntactic phrase structures (e.g., `一定之規` containing `之`).
*   **`has_idiom_gloss`:** Scans English translation fields for lexicographical labels like `"idiom"`, `"chengyu"`, or `"phrase"`.
*   **`has_capitalized_gloss`:** Detects capital letters in the middle of English translations (excluding common lowercase words), acting as a strong heuristic for multi-word proper names (e.g., `薩丁尼亞島` / `Sardinia Island`).

---

## 5. Model Selection & Cross-Validation Metrics
We ran a 5-Fold Cross-Validation search across multiple model architectures on the 5,000 synthetic labels.

### Task A: Score Regressor (Predicting continuous quality 1-10)
We optimized models to minimize Mean Absolute Error (MAE) and maximize Pearson Correlation ($r$) with the LLM labels.

| Regressor Architecture | Mean Absolute Error (MAE) | Pearson Correlation ($r$) | Rationale |
| :--- | :---: | :---: | :--- |
| Ridge Regression | 1.9972 | 0.4919 | Simple linear baseline; struggles with non-linear feature interactions. |
| **SVR (RBF Kernel)** | **1.7055** | **0.5451** | **Selected.** Provides the lowest overall error rate and excellent generalization. |
| Random Forest Regressor | 1.8247 | 0.5624 | Strong correlation, but slightly higher absolute error. |

### Task B: Phrase Classifier (Predicting phrase probability 0-1)
We optimized models to maximize Macro F1 and Precision/Recall balance.

| Classifier Architecture | Macro F1 | Accuracy | Recall (Phrase) | Precision (Phrase) | Rationale |
| :--- | :---: | :---: | :---: | :---: | :--- |
| **Logistic Regression** | **0.8322** | **87.12%** | **0.7652** | **0.7430** | **Selected.** Best balanced F1 score. Avoids over-flagging single words. |
| SVM (RBF Kernel) | 0.7748 | 0.7984 | 0.9382 | 0.5617 | High recall but very low precision (over-flags standard words as phrases). |
| Random Forest Classifier | 0.7843 | 0.8078 | 0.9444 | 0.5737 | Similar to SVM; over-aggressive phrase classification. |

---

## 6. Output & Downstream Filtering
The final output is saved to [synthetic_ml_scored_lemmas.tsv](file:///e:/sinemorph/filtering/ml_scoring/synthetic_ml_scored_lemmas.tsv). It contains the following structure:

```tsv
traditional          predicted_score    predicted_is_phrase    phrase_probability
朝代                 8.45               false                  0.0623
朝乾夕惕             9.90               true                   0.9894
朝代循環             8.59               true                   0.9028
朝他                 2.12               false                  0.1251
```

### Suggested Filtering Rules:
*   **Optimal Viktorie-Matching Lexicon:** `predicted_score >= 5.80 AND phrase_probability < 0.48`
    *   *Note: This threshold was mathematically optimized against Viktorie's 222 gold annotations (binarizing score 2 as Keep and scores 0 & 1 as Discard), achieving 68% accuracy and 83.7% recall.*
*   **Strict Morphological Core:** `predicted_score >= 8.0 AND phrase_probability < 0.5`
    *   *Sizing:* Retains **57,237 lemmas** (12.84% of the 445k corpus).
    *   *Validation:* Achieves **71.62% accuracy**, **85.37% precision** (extremely clean, minimal false positives), and **38.04% recall** (conservative, high false negatives) against Viktorie's gold annotations. Throws out lots of words that Viktorie kept.
*   **Inclusive Vocabulary (rejecting only syntax/noise):** `predicted_score >= 5.0 AND phrase_probability < 0.5`
*   **Idiom Collection:** `predicted_score >= 8.0 AND phrase_probability >= 0.5`

---

## 7. Model Feature Glossary

The dual-head annotator uses **24 distinct features** extracted from dictionary meta-data, corpora frequencies, POS distributions, and string patterns. They are grouped into six main categories:

### A. Dictionary Presence
*   **`in_cedict`:** Binary flag (1/0) indicating if the lemma is present in CC-CEDICT.
*   **`in_moedict`:** Binary flag (1/0) indicating if the lemma is present in Taiwan's Ministry of Education dictionary.
*   **`in_wiktionary`:** Binary flag (1/0) indicating if the lemma is present in Wiktionary.
*   **`total_dictionaries_count`:** Integer sum (`in_cedict + in_moedict + in_wiktionary`) from 0 to 3, representing dictionary overlap.

### B. Corpus Frequency
*   **`in_intercorp`:** Binary flag (1/0) indicating if the lemma appears in the Intercorp parallel corpus.
*   **`in_leipzig`:** Binary flag (1/0) indicating if the lemma appears in the Leipzig corpus.
*   **`log_intercorp_freq`:** Log-transformed frequency ($\log(1 + \text{freq})$) in Intercorp to compress highly skewed raw counts.
*   **`log_leipzig_freq`:** Log-transformed frequency in Leipzig.
*   **`corpus_dispersion`:** Binary flag (1/0) indicating if the lemma is present in both Intercorp and Leipzig, signaling balanced distribution.

### C. Part-of-Speech (POS) Distribution
*   **`num_pos_tags`:** Count of unique POS tags associated with the lemma across corpora.
*   **`is_noun` / `is_verb` / `is_adj`:** Binary flags indicating if the lemma has ever been tagged as a NOUN, VERB, or ADJ, respectively.
*   **`pos_dominance`:** Ratio of the most frequent POS tag count to the total POS count. Measures if a lemma has one clear syntactic category or behaves erratically.

### D. Structural & Tokenization Boundaries
*   **`word_length`:** Character length of the lemma. Essential for detecting multi-word phrases and idioms.
*   **`in_treebank`:** Binary flag indicating if the lemma appears in Universal Dependency (UD) Treebank token lists. Since UD tokenizers segment text at word boundaries, syntactic phrases (e.g. `有統計學意義`) will never exist as single tokens in the treebank.
*   **`freq_ratio`:** The ratio of the lemma's total frequency to the maximum frequency of its constituent characters. For syntactic phrases, this is near-zero (as characters like `有` or `的` are vastly more frequent than the phrase itself).

### E. Interaction Terms
*   **`cedict_x_intercorp`:** `in_cedict` multiplied by `log_intercorp_freq`. Captures the importance of dictionary presence scaled by actual corpus frequency.
*   **`cedict_x_leipzig`:** `in_cedict` multiplied by `log_leipzig_freq`.
*   **`treebank_x_intercorp`:** `in_treebank` multiplied by `log_intercorp_freq`. High value indicates common, well-attested morphological words.

### F. Phrase & Name Detection Heuristics
*   **`has_pinyin_spaces`:** Binary flag indicating if the Pinyin representation in any dictionary contains spaces (e.g. `da bai lang`), which immediately signals multi-word segmentation.
*   **`has_particle`:** Flags lemmas of length $\ge 3$ containing grammatical particles (`的`, `之`, `了`, `在`, `與`, `而`, `以`, `於`, `得`, `著`). These are strong indicators of syntactic phrase structures.
*   **`has_idiom_gloss`:** Flags entries whose English glosses contain keywords like `"idiom"`, `"chengyu"`, or `"phrase"`.
*   **`has_capitalized_gloss`:** Detects capital letters in the middle of English translations (excluding common lowercase words), indicating proper noun phrases (e.g., place or person names).
