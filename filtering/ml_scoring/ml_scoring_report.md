# ML Scoring Model Report

**Training Set Size:** 222 labeled examples.
**Cost Strategy:** Evaluated asymmetric weights from 1:1 to 1:4 (Penalizing false negatives).

## 1. Classifier & Weight Comparison (5-Fold CV)

### Viktorie's Score
| Model | Weight Ratio | Accuracy | Macro F1 | Recall (Keep) |
| :--- | :---: | :---: | :---: | :---: |
| Logistic Regression | 1:1 | 0.6986 | 0.6509 | 0.5000 |
| SVM (Poly Kernel) | 1:1 | 0.6893 | 0.6112 | 0.3462 |
| Random Forest | 1:1 | 0.7120 | 0.6691 | 0.5322 |
| Logistic Regression | 1:2 | 0.6400 | 0.6206 | 0.7082 |
| SVM (Poly Kernel) | 1:2 | 0.6130 | 0.5896 | 0.6971 |
| Random Forest | 1:2 | 0.7034 | 0.6926 | 0.7614 |
| Logistic Regression | 1:3 | 0.6127 | 0.6040 | 0.8602 |
| SVM (Poly Kernel) | 1:3 | 0.5585 | 0.5322 | 0.9146 |
| Random Forest | 1:3 | 0.5858 | 0.5718 | 0.8602 |
| Logistic Regression | 1:4 | 0.6216 | 0.6104 | 0.9146 |
| SVM (Poly Kernel) | 1:4 | 0.5452 | 0.5149 | 0.9146 |
| Random Forest | 1:4 | 0.6126 | 0.5983 | 0.9351 |

### ChatGPT's Score
| Model | Weight Ratio | Accuracy | Macro F1 | Recall (Keep) |
| :--- | :---: | :---: | :---: | :---: |
| Logistic Regression | 1:1 | 0.7484 | 0.6999 | 0.4838 |
| SVM (Poly Kernel) | 1:1 | 0.7661 | 0.7023 | 0.4213 |
| Random Forest | 1:1 | 0.7617 | 0.7137 | 0.4824 |
| Logistic Regression | 1:2 | 0.7038 | 0.6810 | 0.6199 |
| SVM (Poly Kernel) | 1:2 | 0.7436 | 0.6971 | 0.4824 |
| Random Forest | 1:2 | 0.7034 | 0.6779 | 0.5934 |
| Logistic Regression | 1:3 | 0.6905 | 0.6821 | 0.7441 |
| SVM (Poly Kernel) | 1:3 | 0.6767 | 0.6677 | 0.7426 |
| Random Forest | 1:3 | 0.6857 | 0.6775 | 0.7559 |
| Logistic Regression | 1:4 | 0.5997 | 0.5976 | 0.7684 |
| SVM (Poly Kernel) | 1:4 | 0.5316 | 0.5196 | 0.9154 |
| Random Forest | 1:4 | 0.5949 | 0.5923 | 0.8037 |

## 2. Final Selection (Best F1 Score)
- **Viktorie**: Automatically selected `Random Forest` (Weight 1:2) for final inference.
- **ChatGPT**: Automatically selected `Random Forest` (Weight 1:1) for final inference.
