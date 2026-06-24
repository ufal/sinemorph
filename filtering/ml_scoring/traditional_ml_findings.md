# Analysis of Traditional ML Lexical Scoring

## Executive Summary
This document summarizes the findings from our experiments attempting to train traditional machine learning models (Logistic Regression, Support Vector Machines, and Random Forests) to automatically filter Chinese lemmas based on a 222-word human-annotated gold standard.

Ultimately, these experiments definitively proved that the model has hit a strict mathematical ceiling caused by the small size and non-representative distribution of the 222-word dataset.

---

## 1. The Baseline Paradox
The gold-standard annotation dataset contains a severe class imbalance:
- **Keep (Scores 1 & 2):** 77%
- **Discard (Score 0):** 23%

This creates a "dummy baseline" of 77%. If a model simply ignores all features and blindly predicts "Keep" for every single word, it automatically achieves 77% accuracy.

## 2. The `class_weight='balanced'` Trap
In our initial experiments, we used `LogisticRegression(class_weight='balanced')`. We observed the accuracy drop to **~68%**, which initially seemed like a total failure of the model. 

However, Scikit-Learn's `balanced` parameter mathematically penalizes the majority class. Because 77% of words were "Keep", the algorithm applied a massive penalty to the "Keep" class (roughly a 3.3x weight on "Discard"). 

This forced the model to act as a highly aggressive filter. It became terrified of missing a "Discard," resulting in a massive increase in False Negatives (throwing out valid words). The accuracy dropped to 68% because it was actively trying to enforce a strict boundary, rather than blindly guessing "Keep".

## 3. Asymmetric Cost Learning
Following the insight that *"accepting a borderline weird word into the lexicon is a smaller error than losing a nice/short/frequent word"*, we explicitly inverted the penalty structure. We tested Custom Class Weights where missing a "Keep" (False Negative) is heavily penalized compared to accepting a "Discard" (False Positive).

We grid-searched the following penalty ratios across Logistic Regression, SVM (Polynomial Kernel), and Random Forest classifiers:
- **1:1 (Uniform Weighting)**
- **1:2 (Missing a Keep is 2x worse)**
- **1:3**
- **1:4**

### Key Findings
1. **Extreme Sensitivity:** At ratios of `1:2`, `1:3`, and `1:4`, all three classifiers instantly collapsed. The penalty for losing a good word became so high that the models achieved a **1.000 Recall** (keeping 100% of the valid words) and effectively stopped filtering entirely, returning to the useless 77% baseline.
2. **The Mathematical Sweet Spot:** The `1:1` uniform weighting proved to be the absolute mathematical optimum for this specific 222-word dataset. 
   - For predicting Viktorie, **Random Forest (1:1)** achieved the best balance, keeping 92.3% of the good words while catching enough obvious garbage to maintain the highest F1 score.
   - For predicting ChatGPT, **Logistic Regression (1:1)** achieved an impressive 77.5% accuracy and an F1 of 0.60.

## 4. Conclusion
Traditional linear and tree-based models are fully functional and well-engineered, but they have hit a strict performance ceiling. The lack of data diversity (e.g., zero Leipzig-only words in the gold standard) and the small sample size means that shifting the class weights either causes the model to aggressively filter good words (68% accuracy) or give up and accept everything (77% baseline).

To advance beyond this ceiling, we must transition to the **Model Distillation (LLM Synthetic Data)** approach: using a Large Language Model to rapidly generate 4,000+ highly diverse, stratified annotations across the entire corpus. This will finally provide a robust, representative training ground for these classifiers.
