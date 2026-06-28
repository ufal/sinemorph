# Synthetic-Guided ML Annotator Report

This model annotates the full Chinese lemmas corpus with two continuous scores:
1. **Predicted Score (1.0 - 10.0):** Predicts lexical quality.
2. **Phrase Probability (0.0 - 1.0):** Probability that the lemma is a phrase/idiom.

## 1. Score Prediction Performance (5-Fold CV)

| Regressor Model | Mean Absolute Error (MAE) | Pearson Correlation ($r$) |
| :--- | :---: | :---: |
| Ridge Regression | 2.3713 | 0.1575 |
| SVR (RBF Kernel) | 2.2060 | 0.2185 |
| Random Forest Regressor | 2.2946 | 0.2812 |

## 2. Phrase Detection Performance (5-Fold CV)

| Classifier Model | Macro F1 | Accuracy | Recall (Phrase) | Precision (Phrase) |
| :--- | :---: | :---: | :---: | :---: |
| Logistic Regression | 0.8435 | 0.8668 | 0.7559 | 0.8126 |
| SVM (RBF, Prob) | 0.7671 | 0.7729 | 0.9684 | 0.5866 |
| Random Forest Classifier | 0.8263 | 0.8460 | 0.7966 | 0.7649 |

## 3. Selected Architectures
- Score Regressor: `SVR (RBF Kernel)`
- Phrase Classifier: `Logistic Regression`
