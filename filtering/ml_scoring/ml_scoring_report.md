# ML Scoring Model Report

**Training Set Size:** 222 labeled examples.

## 1. Cross-Validation Performance (5-Fold)
| Target | Metric 1 | Metric 2 |
| :--- | :--- | :--- |
| **Viktorie's Score** | Accuracy: 0.6841 | Macro F1: 0.6531 |
| **ChatGPT's Score** | Accuracy: 0.6975 | Macro F1: 0.6597 |

## 2. Feature Importances (Learned Coefficients)
*Note: Positive coefficients predict 'Keep' (1), negative coefficients predict 'Discard' (0).*

| Feature Name | Viktorie Coef | ChatGPT Coef |
| :--- | :---: | :---: |
| `in_cedict` | 0.8863 | 0.3587 |
| `in_moedict` | -0.3408 | -0.5172 |
| `in_wiktionary` | 0.3976 | 0.5553 |
| `in_intercorp` | 0.6307 | 0.4574 |
| `in_leipzig` | 0.0007 | 0.0028 |
| `log_intercorp_freq` | -0.3274 | 0.3861 |
| `log_leipzig_freq` | 0.0006 | 0.0022 |
| `num_pos_tags` | 0.0757 | 0.3072 |
| `is_noun` | 0.4340 | 0.1702 |
| `is_verb` | -0.3685 | 0.1964 |
| `is_adj` | -0.5141 | 0.5910 |
| `pos_dominance` | 0.5466 | 0.4800 |
| `word_length` | 0.0839 | 0.4540 |
| `total_dictionaries_count` | 0.5892 | 0.2593 |
| `corpus_dispersion` | 0.0007 | 0.0028 |
| `in_treebank` | 1.0551 | 0.0368 |
| `freq_ratio` | -0.3673 | -0.9754 |
| `cedict_x_intercorp` | -0.9171 | 0.2459 |
| `cedict_x_leipzig` | 0.0006 | 0.0022 |
| `treebank_x_intercorp` | 0.7592 | 0.2560 |
