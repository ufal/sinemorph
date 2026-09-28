# Three-Way LLM Benchmark: Universal Dependencies UPOS Tagging

**Total Samples Evaluated**: 152 (covering all 17 UPOS categories)

## Overall Performance Summary

| Model | Accuracy (%) | Correct / Total | Avg Latency |
| :--- | :---: | :---: | :---: |
| **`mini`** | **94.74%** | 144/152 | 1.50 s |
| **`glm-5.3`** | **94.08%** | 143/152 | 2.57 s |
| **`deepseek-v4-flash`** | **91.45%** | 139/152 | 4.25 s |

## Category-by-Category UPOS Accuracy Breakdown

| UPOS | Description | Total Samples | `mini` | `glm-5.3` | `deepseek-v4-flash` |
| :--- | :--- | :---: | :---: | :---: | :---: |
| **ADJ** | Adjective | 22 | 86.4% (19/22) | 81.8% (18/22) | 86.4% (19/22) |
| **ADP** | Adposition | 7 | 100.0% (7/7) | 100.0% (7/7) | 100.0% (7/7) |
| **ADV** | Adverb | 12 | 91.7% (11/12) | 91.7% (11/12) | 66.7% (8/12) |
| **AUX** | Auxiliary | 4 | 100.0% (4/4) | 100.0% (4/4) | 100.0% (4/4) |
| **CCONJ** | Coord. Conjunction | 4 | 100.0% (4/4) | 100.0% (4/4) | 100.0% (4/4) |
| **DET** | Determiner | 4 | 100.0% (4/4) | 100.0% (4/4) | 75.0% (3/4) |
| **INTJ** | Interjection | 4 | 100.0% (4/4) | 100.0% (4/4) | 100.0% (4/4) |
| **NOUN** | Noun | 32 | 93.8% (30/32) | 90.6% (29/32) | 87.5% (28/32) |
| **NUM** | Numeral | 4 | 100.0% (4/4) | 100.0% (4/4) | 100.0% (4/4) |
| **PART** | Particle | 4 | 100.0% (4/4) | 100.0% (4/4) | 100.0% (4/4) |
| **PRON** | Pronoun | 6 | 100.0% (6/6) | 100.0% (6/6) | 100.0% (6/6) |
| **PROPN** | Proper Noun | 4 | 100.0% (4/4) | 100.0% (4/4) | 100.0% (4/4) |
| **PUNCT** | Punctuation | 3 | 100.0% (3/3) | 100.0% (3/3) | 100.0% (3/3) |
| **SCONJ** | Subord. Conjunction | 4 | 100.0% (4/4) | 100.0% (4/4) | 75.0% (3/4) |
| **SYM** | Symbol | 3 | 100.0% (3/3) | 100.0% (3/3) | 100.0% (3/3) |
| **VERB** | Verb | 32 | 93.8% (30/32) | 96.9% (31/32) | 100.0% (32/32) |
| **X** | Other / Foreign | 3 | 100.0% (3/3) | 100.0% (3/3) | 100.0% (3/3) |
