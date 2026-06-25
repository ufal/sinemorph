# Synthetic-Guided ML Annotator Report

This model annotates the full Chinese lemmas corpus with two continuous scores:
1. **Predicted Score (1.0 - 10.0):** Predicts lexical quality.
2. **Phrase Probability (0.0 - 1.0):** Probability that the lemma is a phrase/idiom.

## 1. Score Prediction Performance (5-Fold CV)

| Regressor Model | Mean Absolute Error (MAE) | Pearson Correlation ($r$) |
| :--- | :---: | :---: |
| Ridge Regression | 2.0829 | 0.4282 |
| SVR (RBF Kernel) | 1.7700 | 0.5012 |
| Random Forest Regressor | 1.9099 | 0.5157 |

## 2. Phrase Detection Performance (5-Fold CV)

| Classifier Model | Macro F1 | Accuracy | Recall (Phrase) | Precision (Phrase) |
| :--- | :---: | :---: | :---: | :---: |
| Logistic Regression | 0.8009 | 0.8280 | 0.9077 | 0.6075 |
| SVM (RBF, Prob) | 0.7747 | 0.7994 | 0.9277 | 0.5635 |
| Random Forest Classifier | 0.7820 | 0.8058 | 0.9405 | 0.5711 |

## 3. Selected Architectures
- Score Regressor: `SVR (RBF Kernel)`
- Phrase Classifier: `Logistic Regression`
