# ML Scoring Model Report

**Training Set Size:** 222 labeled examples.
**Cost Strategy:** Evaluated asymmetric weights from 1:1 to 1:4 (Penalizing false negatives).

## 1. Classifier & Weight Comparison (5-Fold CV)

### Viktorie's Score
| Model | Weight Ratio | Accuracy | Macro F1 | Recall (Keep) |
| :--- | :---: | :---: | :---: | :---: |
| Logistic Regression | 1:1 | 0.6396 | 0.6069 | 0.4924 |
| SVM (Poly Kernel) | 1:1 | 0.6672 | 0.5833 | 0.3047 |
| Random Forest | 1:1 | 0.6582 | 0.5924 | 0.3374 |
| Logistic Regression | 1:2 | 0.6797 | 0.6778 | 0.7608 |
| SVM (Poly Kernel) | 1:2 | 0.6347 | 0.6306 | 0.8374 |
| Random Forest | 1:2 | 0.6392 | 0.6351 | 0.7608 |
| Logistic Regression | 1:3 | 0.6165 | 0.6073 | 0.8795 |
| SVM (Poly Kernel) | 1:3 | 0.5767 | 0.5630 | 0.8374 |
| Random Forest | 1:3 | 0.6168 | 0.6081 | 0.8146 |
| Logistic Regression | 1:4 | 0.6165 | 0.6052 | 0.9018 |
| SVM (Poly Kernel) | 1:4 | 0.5002 | 0.4620 | 0.8912 |
| Random Forest | 1:4 | 0.5313 | 0.5060 | 0.8807 |

### ChatGPT's Score
| Model | Weight Ratio | Accuracy | Macro F1 | Recall (Keep) |
| :--- | :---: | :---: | :---: | :---: |
| Logistic Regression | 1:1 | 0.7208 | 0.6451 | 0.3588 |
| SVM (Poly Kernel) | 1:1 | 0.7166 | 0.6264 | 0.3088 |
| Random Forest | 1:1 | 0.7122 | 0.6434 | 0.3706 |
| Logistic Regression | 1:2 | 0.6349 | 0.6148 | 0.6632 |
| SVM (Poly Kernel) | 1:2 | 0.7258 | 0.6743 | 0.4456 |
| Random Forest | 1:2 | 0.6212 | 0.5944 | 0.5699 |
| Logistic Regression | 1:3 | 0.6214 | 0.6145 | 0.8007 |
| SVM (Poly Kernel) | 1:3 | 0.5685 | 0.5593 | 0.8757 |
| Random Forest | 1:3 | 0.6260 | 0.6185 | 0.8132 |
| Logistic Regression | 1:4 | 0.5816 | 0.5760 | 0.8632 |
| SVM (Poly Kernel) | 1:4 | 0.5277 | 0.5133 | 0.9257 |
| Random Forest | 1:4 | 0.5633 | 0.5577 | 0.8882 |

## 2. Final Selection (Best F1 Score)
- **Viktorie**: Automatically selected `Logistic Regression` (Weight 1:2) for final inference.
- **ChatGPT**: Automatically selected `SVM (Poly Kernel)` (Weight 1:2) for final inference.
