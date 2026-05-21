#!/usr/bin/env python3
import os
import pandas as pd
import numpy as np

def main():
    dataset_path = "data/morphemes/morpheme_disambiguation_dataset.tsv"
    if not os.path.exists(dataset_path):
        print(f"Error: {dataset_path} does not exist.")
        return

    # Load dataset
    df = pd.read_csv(dataset_path, sep="\t")

    print("======================================================================")
    print("UNIFIED MORPHEME DISAMBIGUATION DATASET STATISTICS:")
    print(f"Total entries: {len(df)}")
    print(df["label"].value_counts().to_string())
    print("======================================================================")

    # Let's inspect the mean values for bound vs free morpheme candidates
    print("MEAN VALUES BY CLASS (BOUND VS FREE):")
    cols_to_compare = [
        "cos_standalone_word",
        "dist_standalone_word",
        "cos_context_standalone",
        "dist_context_standalone",
        "cos_context_word",
        "dist_context_word",
        "freq_ratio"
    ]
    mean_comparison = df.groupby("label")[cols_to_compare].mean().T
    print(mean_comparison.round(5).to_string())
    print("======================================================================")

    # Train a fast machine learning model (Logistic Regression) to test classification power
    print("TRAINING CLASSIFIER (Predicting 'bound' vs 'free'):")
    # Clean data (drop NaNs or infs if any)
    df_clean = df.dropna(subset=cols_to_compare + ["label"]).copy()
    
    # Binary target
    y = (df_clean["label"] == "bound").astype(int)
    X = df_clean[cols_to_compare]

    # Standardize features
    X_mean = X.mean()
    X_std = X.std()
    X_scaled = (X - X_mean) / X_std

    # Add bias term
    X_scaled["bias"] = 1.0

    # Simple Logistic Regression using NumPy
    # Since we have >60,000 rows, a quick gradient descent will find the optimal coefficients instantly
    w = np.zeros(X_scaled.shape[1])
    lr = 0.1
    epochs = 200
    
    X_arr = X_scaled.values
    y_arr = y.values
    
    for epoch in range(epochs):
        z = np.dot(X_arr, w)
        # Sigmoid function safely
        pred = 1.0 / (1.0 + np.exp(-np.clip(z, -50, 50)))
        grad = np.dot(X_arr.T, (pred - y_arr)) / len(y_arr)
        w -= lr * grad

    # Compute training accuracy
    z_final = np.dot(X_arr, w)
    pred_labels = (1.0 / (1.0 + np.exp(-np.clip(z_final, -50, 50))) >= 0.5).astype(int)
    accuracy = np.mean(pred_labels == y_arr)
    
    print(f"Classification Accuracy: {accuracy * 100:.2f}%")
    print("======================================================================")

    # Output feature importances (learned coefficients)
    feature_names = list(X_scaled.columns)
    coef_series = pd.Series(w, index=feature_names).drop("bias")
    print("FEATURE IMPORTANCE (Learned Coefficients - Higher positive means strongly predicts bound):")
    print(coef_series.sort_values(ascending=False).round(5).to_string())
    
    print("======================================================================")
    print("INTERPRETATION & KEY FINDINGS:")
    print("1. cos_context_standalone (Semantic Drift):")
    print(f"   - Bound morphs mean: {mean_comparison.loc['cos_context_standalone', 'bound']:.4f}")
    print(f"   - Free morphs mean:  {mean_comparison.loc['cos_context_standalone', 'free']:.4f}")
    print("   - Low similarity between contextualized and standalone representations is a primary indicator")
    print("     that a character has drifted to a different (bound) meaning within a specific compound.")
    print("2. freq_ratio:")
    print(f"   - Bound morphs mean: {mean_comparison.loc['freq_ratio', 'bound']:.4f}")
    print(f"   - Free morphs mean:  {mean_comparison.loc['freq_ratio', 'free']:.4f}")
    print("   - As expected, bound morphs occupy a much larger fraction of their character's total distribution.")
    print("======================================================================")

if __name__ == "__main__":
    main()
