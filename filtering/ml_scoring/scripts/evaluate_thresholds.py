import csv

unified = "data/interim/unified_lemmas.tsv"
scored = "filtering/ml_scoring/synthetic_ml_scored_lemmas.tsv"

freqs = {}
total_corpus_tokens = 0
print("Reading unified lemmas for frequencies...")
with open(unified, "r", encoding="utf-8") as f:
    reader = csv.DictReader(f, delimiter="\t", quoting=csv.QUOTE_NONE)
    for row in reader:
        simp = row.get("simplified")
        if simp:
            i_freq = float(row.get("intercorp_freq")) if row.get("intercorp_freq") else 0.0
            l_freq = float(row.get("leipzig_freq")) if row.get("leipzig_freq") else 0.0
            tot = i_freq + l_freq
            freqs[simp] = tot
            total_corpus_tokens += tot

scored_data = []
print("Reading scored lemmas...")
with open(scored, "r", encoding="utf-8") as f:
    reader = csv.DictReader(f, delimiter="\t")
    for row in reader:
        simp = row["simplified"]
        try:
            score = float(row["predicted_score"])
            prob = float(row["phrase_probability"])
        except ValueError:
            continue
        scored_data.append({
            "simp": simp,
            "score": score,
            "prob": prob,
            "freq": freqs.get(simp, 0.0)
        })

print("-" * 50)
print(f"Total Corpus Tokens: {total_corpus_tokens:,.0f}")
print(f"Total Unique Lemmas: {len(scored_data):,}")
print("-" * 50)

import math

non_phrases = [d for d in scored_data if d['prob'] < 0.50]
for d in non_phrases:
    d['rank'] = d['score'] * math.log1p(d['freq'])

non_phrases.sort(key=lambda x: x['rank'], reverse=True)

print(f"Total Non-Phrases: {len(non_phrases):,}")
def sample_boundary(N):
    top = non_phrases[:N]
    just_missed = non_phrases[N:N+20]
    print(f"\n=====================================")
    print(f"BOUNDARY: {N:,} WORDS")
    print(f"=====================================")
    print(f"--- Lowest Ranked Words INSIDE Top {N} ---")
    for i, d in enumerate(top[-10:]):
        print(f"Rank {N-9+i}: {d['simp']} (Score: {d['score']:.2f}, Freq: {d['freq']:,.0f}, Rank: {d['rank']:.2f})")
    
    print(f"\n--- Highest Ranked Words OUTSIDE Top {N} ---")
    for i, d in enumerate(just_missed[:10]):
        print(f"Rank {N+1+i}: {d['simp']} (Score: {d['score']:.2f}, Freq: {d['freq']:,.0f}, Rank: {d['rank']:.2f})")

sample_boundary(35000)
sample_boundary(25000)
sample_boundary(10000)


