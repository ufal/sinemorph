# Synthetic-Guided ML Annotator Report

This model annotates the full Chinese lemmas corpus with two continuous scores:
1. **Predicted Score (1.0 - 10.0):** Predicts lexical quality.
2. **Phrase Probability (0.0 - 1.0):** Probability that the lemma is a phrase/idiom.

## 1. Score Prediction Performance (5-Fold CV)

| Regressor Model | Mean Absolute Error (MAE) | Pearson Correlation ($r$) |
| :--- | :---: | :---: |
| Ridge Regression | 1.9972 | 0.4919 |
| SVR (RBF Kernel) | 1.7055 | 0.5451 |
| Random Forest Regressor | 1.8247 | 0.5624 |

## 2. Phrase Detection Performance (5-Fold CV)

| Classifier Model | Macro F1 | Accuracy | Recall (Phrase) | Precision (Phrase) |
| :--- | :---: | :---: | :---: | :---: |
| Logistic Regression | 0.8322 | 0.8712 | 0.7652 | 0.7430 |
| SVM (RBF, Prob) | 0.7748 | 0.7984 | 0.9382 | 0.5617 |
| Random Forest Classifier | 0.7843 | 0.8078 | 0.9444 | 0.5737 |

## 3. Selected Architectures
- Score Regressor: `SVR (RBF Kernel)`
- Phrase Classifier: `Logistic Regression`
