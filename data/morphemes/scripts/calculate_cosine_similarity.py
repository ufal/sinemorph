#!/usr/bin/env python3
"""
Calculate cosine similarity between word/morpheme embeddings and individual character embeddings
using a pre-trained transformer model (default: bert-base-chinese).
"""

import argparse
import csv
import os
import sys
import numpy as np

def main():
    parser = argparse.ArgumentParser(description="Calculate semantic cosine similarities using BERT embeddings.")
    parser.add_argument("--used-in", required=True, help="Input used_in_morphs.tsv file")
    parser.add_argument("--compound-txt", required=True, help="Input compound_words.txt file")
    parser.add_argument("--output-used-in", default="used_in_morphs_with_similarity.tsv", help="Output path for used_in_morphs with similarity")
    parser.add_argument("--output-compound", default="compound_words_with_similarity.tsv", help="Output path for compound words with similarity")
    parser.add_argument("--model-name", default="bert-base-chinese", help="Hugging Face pre-trained model name")
    parser.add_argument("--batch-size", type=int, default=256, help="Batch size for embedding generation")
    args = parser.parse_args()

    # Deferred imports of heavy ML packages to keep arg-parsing fast
    print("Loading PyTorch and Transformers...")
    try:
        import torch
        from transformers import BertTokenizer, BertModel
    except ImportError:
        print("Error: PyTorch and Transformers are required. Please run pip install torch transformers sentencepiece")
        sys.exit(1)

    device = "cuda" if torch.cuda.is_available() else "cpu"
    print(f"Using device: {device}")

    # Verify input files
    if not os.path.exists(args.used_in):
        print(f"Error: {args.used_in} does not exist.")
        sys.exit(1)
    if not os.path.exists(args.compound_txt):
        print(f"Error: {args.compound_txt} does not exist.")
        sys.exit(1)

    # 1. Parse used_in_morphs
    used_in_rows = []
    texts_to_embed = set()

    print(f"Reading {args.used_in}...")
    with open(args.used_in, "r", encoding="utf-8") as f:
        reader = csv.DictReader(f, delimiter="\t")
        for row in reader:
            morph = row.get("morph", "").strip()
            wordforms_str = row.get("morpheme_wordforms", "").strip()
            if not morph or not wordforms_str:
                continue

            wordforms = [w.strip() for w in wordforms_str.split("|") if w.strip()]
            for wordform in wordforms:
                used_in_rows.append({
                    "morph": morph,
                    "morpheme_wordform": wordform
                })
                
                texts_to_embed.add(morph)
                texts_to_embed.add(wordform)
                # Add constituent characters
                for char in wordform:
                    texts_to_embed.add(char)

    # 2. Parse compound_words
    compound_rows = []
    print(f"Reading {args.compound_txt}...")
    with open(args.compound_txt, "r", encoding="utf-8") as f:
        for line in f:
            word = line.strip()
            if not word:
                continue
            compound_rows.append({"word": word})
            texts_to_embed.add(word)
            for char in word:
                texts_to_embed.add(char)

    print(f"Total unique texts to embed: {len(texts_to_embed)}")

    # 3. Load model and tokenizer
    print(f"Loading {args.model_name} model and tokenizer...")
    tokenizer = BertTokenizer.from_pretrained(args.model_name)
    model = BertModel.from_pretrained(args.model_name)
    model.to(device)
    model.eval()

    # 4. Generate embeddings in batches
    embeddings = {}
    unique_texts = sorted(list(texts_to_embed), key=len)

    print("Generating embeddings...")
    for i in range(0, len(unique_texts), args.batch_size):
        batch = unique_texts[i:i + args.batch_size]
        inputs = tokenizer(batch, padding=True, truncation=True, return_tensors="pt")
        inputs = {k: v.to(device) for k, v in inputs.items()}

        with torch.no_grad():
            outputs = model(**inputs)

        mask = inputs["attention_mask"]
        for j, text in enumerate(batch):
            seq_len = mask[j].sum().item()
            # seq_len includes CLS (index 0) and SEP (index seq_len-1)
            if seq_len > 2:
                # Average pooling over word tokens excluding CLS and SEP
                token_embeddings = outputs.last_hidden_state[j, 1:seq_len - 1]
            else:
                # Fallback to CLS if extremely short
                token_embeddings = outputs.last_hidden_state[j, 0:1]

            mean_emb = token_embeddings.mean(dim=0).cpu().numpy()
            embeddings[text] = mean_emb

    print("Embeddings generated successfully.")

    # 5. Helper function for cosine similarity
    def cosine_similarity(v1, v2):
        dot_product = np.dot(v1, v2)
        norm_v1 = np.linalg.norm(v1)
        norm_v2 = np.linalg.norm(v2)
        if norm_v1 == 0 or norm_v2 == 0:
            return 0.0
        return float(dot_product / (norm_v1 * norm_v2))

    # 6. Process used_in_morphs similarities
    print("Calculating similarities for used_in_morphs...")
    for row in used_in_rows:
        morph = row["morph"]
        wordform = row["morpheme_wordform"]

        # Bound morph similarity: sim(wordform, morph)
        if wordform in embeddings and morph in embeddings:
            bound_sim = cosine_similarity(embeddings[wordform], embeddings[morph])
        else:
            bound_sim = 0.0

        # Alter morph similarity: average of sim(wordform, other_char)
        alter_chars = [c for c in wordform if c != morph]
        if not alter_chars:
            alter_sim = 0.0
        else:
            sims = []
            for c in alter_chars:
                if wordform in embeddings and c in embeddings:
                    sims.append(cosine_similarity(embeddings[wordform], embeddings[c]))
            alter_sim = sum(sims) / len(sims) if sims else 0.0

        row["bound morph cosine sim"] = round(bound_sim, 5)
        row["alter morph cosine sim"] = round(alter_sim, 5)

    # Write used_in_morphs results
    # Write used_in_morphs results
    dir_used = os.path.dirname(args.output_used_in)
    if dir_used:
        os.makedirs(dir_used, exist_ok=True)
    with open(args.output_used_in, "w", encoding="utf-8", newline="\n") as f:
        writer = csv.writer(f, delimiter="\t")
        writer.writerow(["morph", "morpheme_wordform", "bound morph cosine sim", "alter morph cosine sim"])
        for row in used_in_rows:
            writer.writerow([
                row["morph"],
                row["morpheme_wordform"],
                row["bound morph cosine sim"],
                row["alter morph cosine sim"]
            ])
    print(f"Saved used_in_morphs with similarity to {args.output_used_in}")

    # 7. Process compound_words similarities
    print("Calculating similarities for compound_words...")
    for row in compound_rows:
        word = row["word"]
        if len(word) >= 2:
            char1 = word[0]
            char2 = word[1]

            if word in embeddings and char1 in embeddings:
                sim1 = cosine_similarity(embeddings[word], embeddings[char1])
            else:
                sim1 = 0.0

            if word in embeddings and char2 in embeddings:
                sim2 = cosine_similarity(embeddings[word], embeddings[char2])
            else:
                sim2 = 0.0
        else:
            sim1 = 0.0
            sim2 = 0.0

        row["char1_cosine_sim"] = round(sim1, 5)
        row["char2_cosine_sim"] = round(sim2, 5)

    # Write compound_words results
    dir_compound = os.path.dirname(args.output_compound)
    if dir_compound:
        os.makedirs(dir_compound, exist_ok=True)
    with open(args.output_compound, "w", encoding="utf-8", newline="\n") as f:
        writer = csv.writer(f, delimiter="\t")
        writer.writerow(["word", "char1_cosine_sim", "char2_cosine_sim"])
        for row in compound_rows:
            writer.writerow([
                row["word"],
                row["char1_cosine_sim"],
                row["char2_cosine_sim"]
            ])
    print(f"Saved compound_words with similarity to {args.output_compound}")

if __name__ == "__main__":
    main()
