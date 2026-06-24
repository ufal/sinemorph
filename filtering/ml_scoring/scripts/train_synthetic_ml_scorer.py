#!/usr/bin/env python3

import os
import csv
import argparse
import numpy as np
import pandas as pd
from collections import defaultdict
from scipy.stats import pearsonr
from sklearn.preprocessing import StandardScaler
from sklearn.model_selection import KFold
from sklearn.linear_model import Ridge, LogisticRegression
from sklearn.svm import SVR, SVC
from sklearn.ensemble import RandomForestRegressor, RandomForestClassifier
from sklearn.metrics import mean_absolute_error, f1_score, accuracy_score, recall_score, precision_score

def extract_features(lemma, row, treebank_set, char_freqs):
    in_cedict = 1 if row.get('in_cedict') == 'True' else 0
    in_moedict = 1 if row.get('in_moedict') == 'True' else 0
    in_wiktionary = 1 if row.get('in_wiktionary') == 'True' else 0
    in_intercorp = 1 if row.get('in_intercorp') == 'True' else 0
    in_leipzig = 1 if row.get('in_leipzig') == 'True' else 0
    
    intercorp_freq = float(row.get('intercorp_freq', 0.0)) if row.get('intercorp_freq') else 0.0
    leipzig_freq = float(row.get('leipzig_freq', 0.0)) if row.get('leipzig_freq') else 0.0
    
    log_intercorp_freq = np.log1p(intercorp_freq)
    log_leipzig_freq = np.log1p(leipzig_freq)
    
    intercorp_pos_str = row.get('intercorp_pos', '')
    leipzig_pos_str = row.get('leipzig_pos', '')
    
    pos_counts = defaultdict(int)
    for pos_str in [intercorp_pos_str, leipzig_pos_str]:
        if pos_str:
            for p in pos_str.split('|'):
                p = p.strip()
                if not p: continue
                parts = p.split(':')
                tag = parts[0].strip().upper()
                count = int(parts[1].strip()) if len(parts) > 1 and parts[1].strip().isdigit() else 1
                pos_counts[tag] += count
                
    num_pos_tags = len(pos_counts)
    total_pos_count = sum(pos_counts.values())
    pos_dominance = max(pos_counts.values()) / total_pos_count if total_pos_count > 0 else 0.0
    
    is_noun = 1 if 'NOUN' in pos_counts else 0
    is_verb = 1 if 'VERB' in pos_counts else 0
    is_adj = 1 if 'ADJ' in pos_counts else 0
    
    # 4. Meta features
    word_length = len(lemma)
    total_dictionaries_count = in_cedict + in_moedict + in_wiktionary
    corpus_dispersion = 1 if (in_intercorp and in_leipzig) else 0
    in_treebank = 1 if lemma in treebank_set else 0
    
    # 5. Freq Ratio
    word_freq = intercorp_freq + leipzig_freq
    if len(lemma) == 1:
        freq_ratio = 1.0
    else:
        char_f = [char_freqs.get(c, 0.0) for c in lemma]
        max_char_f = max(char_f) if char_f else 0.0
        freq_ratio = (word_freq / max_char_f) if max_char_f > 0 else 0.0
        
    cedict_x_intercorp = in_cedict * log_intercorp_freq
    cedict_x_leipzig = in_cedict * log_leipzig_freq
    treebank_x_intercorp = in_treebank * log_intercorp_freq
    
    # --- New Phrase Detection Features ---
    # 1. Pinyin spaces
    has_pinyin_spaces = 0
    for col in ['cedict_pinyin', 'moedict_pinyin', 'wiktionary_pinyin']:
        pinyin = row.get(col, '').strip()
        if pinyin and ' ' in pinyin:
            has_pinyin_spaces = 1
            break
            
    # 2. Structural particles in the middle
    has_particle = 0
    particles = {"的", "之", "了", "在", "與", "而", "以", "於", "得", "著"}
    if len(lemma) >= 3:
        for char in lemma:
            if char in particles:
                has_particle = 1
                break
                
    # 3. Dictionary gloss idiom matches
    has_idiom_gloss = 0
    for col in ['cedict_meaning_en', 'wiktionary_meaning_en']:
        meaning = row.get(col, '').lower()
        if meaning and ('idiom' in meaning or 'chengyu' in meaning or 'phrase' in meaning):
            has_idiom_gloss = 1
            break
            
    # 4. Capitalization in English translation (Proper noun heuristic)
    has_capitalized_gloss = 0
    meaning = row.get('cedict_meaning_en', '').strip()
    if meaning:
        words_m = meaning.split()
        for wm in words_m[1:]:
            if wm and wm[0].isupper() and wm.lower() not in ['i', 'a', 'the', 'of', 'in', 'and']:
                has_capitalized_gloss = 1
                break
        if words_m and words_m[0].isupper():
            if len(words_m) == 1 or (len(words_m) > 1 and words_m[1] and words_m[1][0].isupper()):
                has_capitalized_gloss = 1

    features = {
        'in_cedict': in_cedict,
        'in_moedict': in_moedict,
        'in_wiktionary': in_wiktionary,
        'in_intercorp': in_intercorp,
        'in_leipzig': in_leipzig,
        'log_intercorp_freq': log_intercorp_freq,
        'log_leipzig_freq': log_leipzig_freq,
        'num_pos_tags': num_pos_tags,
        'is_noun': is_noun,
        'is_verb': is_verb,
        'is_adj': is_adj,
        'pos_dominance': pos_dominance,
        'word_length': word_length,
        'total_dictionaries_count': total_dictionaries_count,
        'corpus_dispersion': corpus_dispersion,
        'in_treebank': in_treebank,
        'freq_ratio': freq_ratio,
        'cedict_x_intercorp': cedict_x_intercorp,
        'cedict_x_leipzig': cedict_x_leipzig,
        'treebank_x_intercorp': treebank_x_intercorp,
        'has_pinyin_spaces': has_pinyin_spaces,
        'has_particle': has_particle,
        'has_idiom_gloss': has_idiom_gloss,
        'has_capitalized_gloss': has_capitalized_gloss
    }
    return features

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--synthetic_scores", required=True, help="Path to synthetic scores CSV")
    parser.add_argument("--unified", required=True, help="Path to unified_lemmas.tsv")
    parser.add_argument("--treebank", required=True, help="Path to treebank valid list")
    parser.add_argument("--output", required=True, help="Path to output ML scored TSV")
    parser.add_argument("--report", required=True, help="Path to output markdown report")
    args = parser.parse_args()

    # Load Treebank
    treebank_set = set()
    with open(args.treebank, "r", encoding="utf-8") as f:
        for line in f:
            parts = line.strip().split("\t")
            if parts:
                treebank_set.add(parts[0])

    # Load Unified TSV
    print("Loading unified lemmas database...")
    unified_dict = {}
    char_freqs = defaultdict(float)
    with open(args.unified, "r", encoding="utf-8") as f:
        reader = csv.DictReader(f, delimiter="\t", quoting=csv.QUOTE_NONE)
        for row in reader:
            trad = row.get("traditional", "")
            if trad:
                unified_dict[trad] = row
                if len(trad) == 1:
                    i_f = float(row.get('intercorp_freq')) if row.get('intercorp_freq') else 0.0
                    l_f = float(row.get('leipzig_freq')) if row.get('leipzig_freq') else 0.0
                    char_freqs[trad] = i_f + l_f

    # Load Synthetic Scores
    print("Loading synthetic scores dataset...")
    synthetic_data = []
    with open(args.synthetic_scores, "r", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        for row in reader:
            word = row.get("word")
            score = row.get("score")
            is_phrase_str = row.get("is_phrase", "false")
            if word and score:
                try:
                    synthetic_data.append({
                        "word": word,
                        "score": float(score),
                        "is_phrase": 1 if is_phrase_str.lower() == "true" else 0
                    })
                except ValueError:
                    continue

    print(f"Loaded {len(synthetic_data)} synthetic scoring annotations.")

    # Build X features
    print("Extracting features for the synthetic dataset...")
    feature_list = []
    for item in synthetic_data:
        lemma = item['word']
        row = unified_dict.get(lemma, {})
        feats = extract_features(lemma, row, treebank_set, char_freqs)
        feature_list.append(feats)

    X = pd.DataFrame(feature_list)
    y_score = np.array([item['score'] for item in synthetic_data])
    y_phrase = np.array([item['is_phrase'] for item in synthetic_data])

    kf = KFold(n_splits=5, shuffle=True, random_state=42)

    # 1. Evaluate Regressors (Predicting score 1-10)
    print("\n--- Cross-Validating Regressors (Score 1-10 Prediction) ---")
    reg_models = {
        'Ridge Regression': Ridge(),
        'SVR (RBF Kernel)': SVR(C=1.0, epsilon=0.1),
        'Random Forest Regressor': RandomForestRegressor(n_estimators=100, max_depth=6, random_state=42)
    }

    reg_results = {}
    for name, model in reg_models.items():
        maes = []
        corrs = []
        for train_idx, test_idx in kf.split(X):
            X_train, X_test = X.iloc[train_idx], X.iloc[test_idx]
            y_train, y_test = y_score[train_idx], y_score[test_idx]
            
            scaler = StandardScaler()
            X_train_scaled = scaler.fit_transform(X_train)
            X_test_scaled = scaler.transform(X_test)
            
            model.fit(X_train_scaled, y_train)
            preds = model.predict(X_test_scaled)
            
            maes.append(mean_absolute_error(y_test, preds))
            if np.std(preds) > 0:
                r_val, _ = pearsonr(y_test, preds)
                corrs.append(r_val)
            else:
                corrs.append(0.0)
                
        mean_mae = np.mean(maes)
        mean_r = np.mean(corrs)
        reg_results[name] = {'mae': mean_mae, 'pearson_r': mean_r}
        print(f"[{name}] MAE: {mean_mae:.4f} | Pearson correlation (r): {mean_r:.4f}")

    # 2. Evaluate Classifiers (Predicting is_phrase 0 or 1)
    print("\n--- Cross-Validating Classifiers (Phrase Detection) ---")
    clf_models = {
        'Logistic Regression': LogisticRegression(class_weight='balanced', random_state=42, max_iter=1000),
        'SVM (RBF, Prob)': SVC(probability=True, class_weight='balanced', random_state=42),
        'Random Forest Classifier': RandomForestClassifier(n_estimators=100, max_depth=6, class_weight='balanced', random_state=42)
    }

    clf_results = {}
    for name, model in clf_models.items():
        f1s = []
        accs = []
        recalls = []
        precisions = []
        for train_idx, test_idx in kf.split(X):
            X_train, X_test = X.iloc[train_idx], X.iloc[test_idx]
            y_train, y_test = y_phrase[train_idx], y_phrase[test_idx]
            
            scaler = StandardScaler()
            X_train_scaled = scaler.fit_transform(X_train)
            X_test_scaled = scaler.transform(X_test)
            
            model.fit(X_train_scaled, y_train)
            preds = model.predict(X_test_scaled)
            
            f1s.append(f1_score(y_test, preds, average='macro'))
            accs.append(accuracy_score(y_test, preds))
            recalls.append(recall_score(y_test, preds))
            precisions.append(precision_score(y_test, preds))
            
        mean_f1 = np.mean(f1s)
        mean_acc = np.mean(accs)
        mean_rec = np.mean(recalls)
        mean_prec = np.mean(precisions)
        clf_results[name] = {'f1_macro': mean_f1, 'accuracy': mean_acc, 'recall': mean_rec, 'precision': mean_prec}
        print(f"[{name}] Macro F1: {mean_f1:.4f} | Accuracy: {mean_acc:.4f} | Recall: {mean_rec:.4f} | Precision: {mean_prec:.4f}")

    # Choose best models
    best_reg_name = min(reg_results.keys(), key=lambda k: reg_results[k]['mae'])
    best_clf_name = max(clf_results.keys(), key=lambda k: clf_results[k]['f1_macro'])
    
    print(f"\nSelected production models:")
    print(f"- Regressor (Score): {best_reg_name}")
    print(f"- Classifier (Phrase): {best_clf_name}")

    # Train final models on 100% of synthetic data
    scaler = StandardScaler()
    X_scaled = scaler.fit_transform(X)
    
    # Regressor
    if 'Ridge' in best_reg_name:
        final_reg = Ridge()
    elif 'SVR' in best_reg_name:
        final_reg = SVR(C=1.0, epsilon=0.1)
    else:
        final_reg = RandomForestRegressor(n_estimators=100, max_depth=6, random_state=42)
    final_reg.fit(X_scaled, y_score)
    
    # Classifier
    if 'Logistic' in best_clf_name:
        final_clf = LogisticRegression(class_weight='balanced', random_state=42, max_iter=1000)
    elif 'SVM' in best_clf_name or 'SVC' in best_clf_name:
        final_clf = SVC(probability=True, class_weight='balanced', random_state=42)
    else:
        final_clf = RandomForestClassifier(n_estimators=100, max_depth=6, class_weight='balanced', random_state=42)
    final_clf.fit(X_scaled, y_phrase)

    # Write Markdown Report
    print(f"Writing evaluation report to {args.report}...")
    with open(args.report, "w", encoding="utf-8") as f:
        f.write("# Synthetic-Guided ML Annotator Report\n\n")
        f.write(f"This model annotates the full Chinese lemmas corpus with two continuous scores:\n")
        f.write("1. **Predicted Score (1.0 - 10.0):** Predicts lexical quality.\n")
        f.write("2. **Phrase Probability (0.0 - 1.0):** Probability that the lemma is a phrase/idiom.\n\n")
        
        f.write("## 1. Score Prediction Performance (5-Fold CV)\n\n")
        f.write("| Regressor Model | Mean Absolute Error (MAE) | Pearson Correlation ($r$) |\n")
        f.write("| :--- | :---: | :---: |\n")
        for name, res in reg_results.items():
            f.write(f"| {name} | {res['mae']:.4f} | {res['pearson_r']:.4f} |\n")
            
        f.write("\n## 2. Phrase Detection Performance (5-Fold CV)\n\n")
        f.write("| Classifier Model | Macro F1 | Accuracy | Recall (Phrase) | Precision (Phrase) |\n")
        f.write("| :--- | :---: | :---: | :---: | :---: |\n")
        for name, res in clf_results.items():
            f.write(f"| {name} | {res['f1_macro']:.4f} | {res['accuracy']:.4f} | {res['recall']:.4f} | {res['precision']:.4f} |\n")
            
        f.write(f"\n## 3. Selected Architectures\n")
        f.write(f"- Score Regressor: `{best_reg_name}`\n")
        f.write(f"- Phrase Classifier: `{best_clf_name}`\n")

    # Run inference across all 490k lemmas
    print("Running inference across all 490,000+ lemmas...")
    all_lemmas = []
    all_features = []
    for lemma, row in unified_dict.items():
        all_lemmas.append(lemma)
        all_features.append(extract_features(lemma, row, treebank_set, char_freqs))
        
    X_all = pd.DataFrame(all_features)
    X_all_scaled = scaler.transform(X_all)
    
    # Predict score
    pred_scores = final_reg.predict(X_all_scaled)
    # Clip values to [1.0, 10.0]
    pred_scores = np.clip(pred_scores, 1.0, 10.0)
    
    # Predict phrase probability
    pred_phrase_probs = final_clf.predict_proba(X_all_scaled)[:, 1]
    pred_phrase_bin = (pred_phrase_probs >= 0.5).astype(int)

    # Save to final output
    print(f"Exporting annotations to {args.output}...")
    with open(args.output, "w", encoding="utf-8", newline="") as f:
        writer = csv.writer(f, delimiter="\t", lineterminator="\n")
        writer.writerow(["traditional", "predicted_score", "predicted_is_phrase", "phrase_probability"])
        for i in range(len(all_lemmas)):
            is_phrase_bool = "true" if pred_phrase_bin[i] == 1 else "false"
            writer.writerow([
                all_lemmas[i],
                f"{pred_scores[i]:.2f}",
                is_phrase_bool,
                f"{pred_phrase_probs[i]:.4f}"
            ])
            
    print("Inference completed successfully.")

if __name__ == "__main__":
    main()
