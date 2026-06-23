#!/usr/bin/env python3

"""
train_ml_scorer.py
Trains Random Forest models to predict human/ChatGPT annotation scores using 
features extracted from the unified_lemmas.tsv dataset. 
Exports a scored TSV of the entire dataset.
"""

import csv
import math
import argparse
import pandas as pd
import numpy as np
from collections import defaultdict
from sklearn.linear_model import LogisticRegression
from sklearn.model_selection import cross_validate
from sklearn.preprocessing import StandardScaler
from sklearn.pipeline import Pipeline

def extract_features(lemma, row, treebank_set, char_freqs):
    # 1. Dictionary presence
    in_cedict = 1 if row.get('cedict_simplified') else 0
    in_moedict = 1 if row.get('moedict_bopomofo') else 0
    in_wiktionary = 1 if row.get('wiktionary_pos') else 0
    
    # 2. Corpus frequencies
    intercorp_freq = int(row.get('intercorp_freq')) if row.get('intercorp_freq') else 0
    leipzig_freq = int(row.get('leipzig_freq')) if row.get('leipzig_freq') else 0
    
    in_intercorp = 1 if intercorp_freq > 0 else 0
    in_leipzig = 1 if leipzig_freq > 0 else 0
    
    log_intercorp_freq = math.log10(intercorp_freq + 1)
    log_leipzig_freq = math.log10(leipzig_freq + 1)
    
    # 3. POS distribution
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
    
    # 5. Freq Ratio and Interactions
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
        'treebank_x_intercorp': treebank_x_intercorp
    }
    return features

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--annotations", required=True, help="Path to gold annotation CSV")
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

    # Load Annotations
    gold_data = []
    with open(args.annotations, "r", encoding="utf-8") as f:
        reader = csv.reader(f)
        for _ in range(5):
            next(reader)
        header = next(reader)
        # header should be ['', "Viktorie's score", "Viktorie's comment", "ChatGPT's score", 'DIFF', 'WEIGHTED AVG for sorting']
        for row in reader:
            if len(row) < 6:
                continue
            lemma = row[0].strip()
            if not lemma:
                continue
            
            try:
                # Binarize: >= 1 is Keep (1), else Discard (0)
                vik_score = 1 if int(row[1].strip()) >= 1 else 0
            except ValueError:
                continue
            
            try:
                chatgpt_score = 1 if int(row[3].strip()) >= 1 else 0
            except ValueError:
                continue
                
            gold_data.append({
                'lemma': lemma,
                'vik_score': vik_score,
                'chatgpt_score': chatgpt_score
            })

    print(f"Loaded {len(gold_data)} valid annotations.")

    # Build X and y
    feature_list = []
    y_vik = []
    y_chat = []
    for item in gold_data:
        lemma = item['lemma']
        if lemma not in unified_dict:
            row = {}
        else:
            row = unified_dict[lemma]
            
        feats = extract_features(lemma, row, treebank_set, char_freqs)
        feature_list.append(feats)
        y_vik.append(item['vik_score'])
        y_chat.append(item['chatgpt_score'])

    X = pd.DataFrame(feature_list)
    y_vik = np.array(y_vik)
    y_chat = np.array(y_chat)

    feature_cols = X.columns.tolist()

    # Pipelines using Linear Models
    clf_vik = Pipeline([
        ('scaler', StandardScaler()),
        ('lr', LogisticRegression(class_weight='balanced', random_state=42, max_iter=1000))
    ])
    clf_chat = Pipeline([
        ('scaler', StandardScaler()),
        ('lr', LogisticRegression(class_weight='balanced', random_state=42, max_iter=1000))
    ])

    print("Evaluating models with 5-Fold CV...")
    res_vik = cross_validate(clf_vik, X, y_vik, cv=5, scoring=['accuracy', 'f1_macro'])
    res_chat = cross_validate(clf_chat, X, y_chat, cv=5, scoring=['accuracy', 'f1_macro'])

    vik_acc = np.mean(res_vik['test_accuracy'])
    vik_f1 = np.mean(res_vik['test_f1_macro'])
    chat_acc = np.mean(res_chat['test_accuracy'])
    chat_f1 = np.mean(res_chat['test_f1_macro'])

    # Train on full gold dataset
    clf_vik.fit(X, y_vik)
    clf_chat.fit(X, y_chat)

    # Feature importances (Linear Coefficients)
    imp_vik = clf_vik.named_steps['lr'].coef_[0]
    imp_chat = clf_chat.named_steps['lr'].coef_[0]

    # Write Report
    with open(args.report, "w", encoding="utf-8") as f:
        f.write("# ML Scoring Model Report\n\n")
        f.write(f"**Training Set Size:** {len(gold_data)} labeled examples.\n\n")
        
        f.write("## 1. Cross-Validation Performance (5-Fold)\n")
        f.write("| Target | Metric 1 | Metric 2 |\n")
        f.write("| :--- | :--- | :--- |\n")
        f.write(f"| **Viktorie's Score** | Accuracy: {vik_acc:.4f} | Macro F1: {vik_f1:.4f} |\n")
        f.write(f"| **ChatGPT's Score** | Accuracy: {chat_acc:.4f} | Macro F1: {chat_f1:.4f} |\n\n")
        
        f.write("## 2. Feature Importances (Learned Coefficients)\n")
        f.write("*Note: Positive coefficients predict 'Keep' (1), negative coefficients predict 'Discard' (0).*\n\n")
        f.write("| Feature Name | Viktorie Coef | ChatGPT Coef |\n")
        f.write("| :--- | :---: | :---: |\n")
        for idx, col in enumerate(feature_cols):
            f.write(f"| `{col}` | {imp_vik[idx]:.4f} | {imp_chat[idx]:.4f} |\n")

    print(f"Models trained. Cross-validation performance written to {args.report}")

    print("Running inference across entire unified_lemmas.tsv...")
    all_lemmas = []
    all_features = []
    for lemma, row in unified_dict.items():
        all_lemmas.append(lemma)
        all_features.append(extract_features(lemma, row, treebank_set, char_freqs))

    X_all = pd.DataFrame(all_features)
    pred_vik = clf_vik.predict(X_all)
    pred_chat = clf_chat.predict(X_all)

    # Export
    with open(args.output, "w", encoding="utf-8", newline="") as f:
        writer = csv.writer(f, delimiter="\t", lineterminator="\n")
        writer.writerow(["traditional", "viktorie_pred", "chatgpt_pred"])
        for i in range(len(all_lemmas)):
            writer.writerow([all_lemmas[i], pred_vik[i], pred_chat[i]])

    print(f"Scored outputs written to {args.output}")

if __name__ == "__main__":
    main()
