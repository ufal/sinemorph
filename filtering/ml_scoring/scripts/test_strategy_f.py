import csv
import math
unified = 'data/interim/unified_lemmas.tsv'
scored = 'filtering/ml_scoring/synthetic_ml_scored_lemmas.tsv'
freqs = {}
total_corpus_tokens = 0
with open(unified, 'r', encoding='utf-8') as f:
    reader = csv.DictReader(f, delimiter='\t', quoting=csv.QUOTE_NONE)
    for row in reader:
        simp = row.get('simplified')
        if simp:
            tot = float(row.get('intercorp_freq') or 0) + float(row.get('leipzig_freq') or 0)
            freqs[simp] = freqs.get(simp, 0) + tot
            total_corpus_tokens += tot

scored_data = []
with open(scored, 'r', encoding='utf-8') as f:
    reader = csv.DictReader(f, delimiter='\t')
    for row in reader:
        try:
            scored_data.append({'simp': row['simplified'], 'score': float(row['predicted_score']), 'prob': float(row['phrase_probability'])})
        except: pass

non_phrases = [d for d in scored_data if d['prob'] < 0.50]
for d in non_phrases:
    d['rank'] = d['score'] + math.log10(1 + freqs.get(d['simp'], 0))

non_phrases.sort(key=lambda x: x['rank'], reverse=True)

def sample_boundary(N):
    top = non_phrases[:N]
    just_missed = non_phrases[N:N+20]
    kept_f = sum(freqs.get(d['simp'], 0) for d in top)
    cov = kept_f / total_corpus_tokens * 100
    print(f'\n=====================================')
    print(f'STRATEGY F (score + log10(freq)) BOUNDARY: {N:,} WORDS | Cov: {cov:.2f}%')
    print(f'=====================================')
    print(f'--- Lowest Ranked Words INSIDE Top {N} ---')
    for i, d in enumerate(top[-10:]):
        print(f'Rank {N-9+i}: {d["simp"]} (Score: {d["score"]:.2f}, Freq: {freqs.get(d["simp"],0):,.0f}, Rank: {d["rank"]:.2f})')
    print(f'\n--- Highest Ranked Words OUTSIDE Top {N} ---')
    for i, d in enumerate(just_missed[:10]):
        print(f'Rank {N+1+i}: {d["simp"]} (Score: {d["score"]:.2f}, Freq: {freqs.get(d["simp"],0):,.0f}, Rank: {d["rank"]:.2f})')

sample_boundary(100000)
sample_boundary(50000)
sample_boundary(25000)
