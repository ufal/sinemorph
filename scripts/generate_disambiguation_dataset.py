#!/usr/bin/env python3
"""
Generate a unified morpheme disambiguation dataset containing vector space, 
contextual drift, and lexical distribution measures.
"""

import argparse
import csv
import os
import sys
import numpy as np

def main():
    parser = argparse.ArgumentParser(description="Generate morpheme disambiguation and semantic drift dataset.")
    parser.add_argument("--used-in", default="data/morphemes/used_in_morphs.tsv", help="Input used_in_morphs.tsv file")
    parser.add_argument("--compound-txt", default="data/morphemes/compound_words.txt", help="Input compound_words.txt file")
    parser.add_argument("--lemmas-tsv", default="data/processed/final_lemmas_with_signature.tsv", help="Input final_lemmas_with_signature.tsv file")
    parser.add_argument("--output", default="data/morphemes/morpheme_disambiguation_dataset.tsv", help="Output path for the unified dataset")
    parser.add_argument("--model-name", default="bert-base-chinese", help="Hugging Face pre-trained model name")
    parser.add_argument("--batch-size", type=int, default=256, help="Batch size for embedding generation")
    args = parser.parse_args()

    # Verify input files
    lemmas_file = args.lemmas_tsv
    if not os.path.exists(args.used_in):
        print(f"Error: {args.used_in} does not exist.")
        sys.exit(1)
    if not os.path.exists(args.compound_txt):
        print(f"Error: {args.compound_txt} does not exist.")
        sys.exit(1)
    if not os.path.exists(lemmas_file):
        print(f"Error: {lemmas_file} does not exist.")
        sys.exit(1)

    print("Loading PyTorch and Transformers...")
    try:
        import torch
        from transformers import BertTokenizer, BertModel
    except ImportError:
        print("Error: PyTorch and Transformers are required.")
        sys.exit(1)

    device = "cuda" if torch.cuda.is_available() else "cpu"
    print(f"Using device: {device}")

    # 1. Load Lexical Frequencies from lemmas TSV
    print("Building frequency lookup dictionary...")
    freq_lookup = {}
    with open(lemmas_file, "r", encoding="utf-8") as f:
        reader = csv.DictReader(f, delimiter="\t")
        for row in reader:
            word = row.get("traditional", "").strip()
            if not word:
                continue
            
            # Leipzig frequency
            try:
                lf = float(row.get("leipzig_freq", "0"))
            except (ValueError, TypeError):
                lf = 0.0

            # Intercorp frequency
            try:
                if_val = float(row.get("intercorp_freq", "0"))
            except (ValueError, TypeError):
                if_val = 0.0

            freq_lookup[word] = lf + if_val

    # 2. Parse datasets and collect unique texts to embed
    dataset_entries = []
    texts_to_embed = set()

    # Parse Bound Morpheme cases
    print(f"Parsing bound morphemes from {args.used_in}...")
    with open(args.used_in, "r", encoding="utf-8") as f:
        reader = csv.DictReader(f, delimiter="\t")
        for row in reader:
            morph = row.get("morph", "").strip()
            wordforms_str = row.get("morpheme_wordforms", "").strip()
            if not morph or not wordforms_str:
                continue

            wordforms = [w.strip() for w in wordforms_str.split("|") if w.strip()]
            for wordform in wordforms:
                if len(wordform) != 2:
                    continue # Focus on 2-character words for precise structural symmetry
                
                char_position = 1 if wordform[0] == morph else (2 if wordform[1] == morph else 0)
                if char_position == 0:
                    continue

                dataset_entries.append({
                    "word": wordform,
                    "char": morph,
                    "char_position": char_position,
                    "label": "bound"
                })
                
                texts_to_embed.add(wordform)
                texts_to_embed.add(morph)
                for char in wordform:
                    texts_to_embed.add(char)

    # Parse Free Compound cases
    print(f"Parsing free compounds from {args.compound_txt}...")
    with open(args.compound_txt, "r", encoding="utf-8") as f:
        for line in f:
            word = line.strip()
            if not word or len(word) != 2:
                continue
            
            # Add both constituent characters as separate instances of free compound components
            for pos, char in enumerate(word, 1):
                dataset_entries.append({
                    "word": word,
                    "char": char,
                    "char_position": pos,
                    "label": "free"
                })
            
            texts_to_embed.add(word)
            for char in word:
                texts_to_embed.add(char)

    print(f"Total unique texts to embed: {len(texts_to_embed)}")
    print(f"Total dataset candidates to evaluate: {len(dataset_entries)}")

    # 3. Load model and tokenizer
    print(f"Loading {args.model_name}...")
    tokenizer = BertTokenizer.from_pretrained(args.model_name)
    model = BertModel.from_pretrained(args.model_name)
    model.to(device)
    model.eval()

    # 4. Generate standalone and contextualized embeddings in batches
    embeddings_standalone = {}
    embeddings_contextualized = {}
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
            # Standalone pooled embedding
            if seq_len > 2:
                token_embeddings = outputs.last_hidden_state[j, 1:seq_len - 1]
            else:
                token_embeddings = outputs.last_hidden_state[j, 0:1]

            mean_emb = token_embeddings.mean(dim=0).cpu().numpy()
            embeddings_standalone[text] = mean_emb

            # Contextualized character embeddings within the wordform
            if len(text) >= 2 and (seq_len - 2) == len(text):
                context_embs = {}
                for k, char in enumerate(text):
                    char_emb = outputs.last_hidden_state[j, k + 1].cpu().numpy()
                    context_embs[char] = char_emb
                embeddings_contextualized[text] = context_embs

    print("Embeddings generated successfully.")

    # 5. Distance and Similarity metrics helpers
    def cosine_similarity(v1, v2):
        dot_product = np.dot(v1, v2)
        norm_v1 = np.linalg.norm(v1)
        norm_v2 = np.linalg.norm(v2)
        if norm_v1 == 0 or norm_v2 == 0:
            return 0.0
        return float(dot_product / (norm_v1 * norm_v2))

    def euclidean_distance(v1, v2):
        return float(np.linalg.norm(v1 - v2))

    # 6. Calculate all vector and frequency measures for each entry
    print("Calculating measures...")
    output_rows = []
    for entry in dataset_entries:
        word = entry["word"]
        char = entry["char"]
        
        # Lookups
        v_word = embeddings_standalone.get(word)
        v_char = embeddings_standalone.get(char)
        
        v_char_ctx = None
        if word in embeddings_contextualized:
            v_char_ctx = embeddings_contextualized[word].get(char)

        if v_word is None or v_char is None:
            continue

        # A. Standalone-to-Word measures
        cos_standalone_word = cosine_similarity(v_char, v_word)
        dist_standalone_word = euclidean_distance(v_char, v_word)

        # B. Context-to-Standalone measures (semantic drift)
        if v_char_ctx is not None:
            cos_context_standalone = cosine_similarity(v_char_ctx, v_char)
            dist_context_standalone = euclidean_distance(v_char_ctx, v_char)
            
            cos_context_word = cosine_similarity(v_char_ctx, v_word)
            dist_context_word = euclidean_distance(v_char_ctx, v_word)
        else:
            # Fallbacks if token-character alignment failed
            cos_context_standalone = 0.0
            dist_context_standalone = 0.0
            cos_context_word = 0.0
            dist_context_word = 0.0

        # C. Lexical/Frequency measures
        word_freq = freq_lookup.get(word, 0.0)
        char_freq = freq_lookup.get(char, 0.0)
        freq_ratio = (word_freq / char_freq) if char_freq > 0.0 else 0.0

        output_rows.append([
            word,
            char,
            entry["char_position"],
            entry["label"],
            round(cos_standalone_word, 5),
            round(dist_standalone_word, 5),
            round(cos_context_standalone, 5),
            round(dist_context_standalone, 5),
            round(cos_context_word, 5),
            round(dist_context_word, 5),
            round(word_freq, 5),
            round(char_freq, 5),
            round(freq_ratio, 5)
        ])

    # 7. Write to output TSV file
    os.makedirs(os.path.dirname(args.output), exist_ok=True)
    with open(args.output, "w", encoding="utf-8", newline="\n") as f:
        writer = csv.writer(f, delimiter="\t")
        writer.writerow([
            "word",
            "char",
            "char_position",
            "label",
            "cos_standalone_word",
            "dist_standalone_word",
            "cos_context_standalone",
            "dist_context_standalone",
            "cos_context_word",
            "dist_context_word",
            "word_freq",
            "char_freq",
            "freq_ratio"
        ])
        writer.writerows(output_rows)

    print(f"Generated unified disambiguation dataset at {args.output}")

if __name__ == "__main__":
    main()
