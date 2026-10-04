# 3-Character Compound Word Formation Disambiguation Benchmark

A subproject within **Sinemorph** for evaluating, benchmarking, and resolving structural constituent ambiguity in 3-character Chinese compound words ($ABC$).

---

## 1. Problem Overview & Scope

When constructing the morphological and word-formation knowledge graph in Sinemorph, 3-character words ($ABC$) must be hierarchically bracketed into their immediate constituents:
* **Left-branching `[[AB] + C]`**: The substring $AB$ forms the primary base word, compound, or root, and $C$ is an attached morpheme or suffix (e.g., `[[淋巴] + 结]`, `[[音乐] + 会]`).
* **Right-branching `[A + [BC]]`**: The substring $BC$ forms the primary base word, compound, or root, and $A$ is an attached prefix or modifier (e.g., `[公 + [约数]]`, `[超 + [临界]]`).

Across all 27,005 3-character headwords in `sinemorph-0.6.tsv`:
1. **17,730 words (65.7%)**: Resolved unambiguously by morphological rules in `neo4j/output/word_base_derivations.tsv` (only one valid base word existed or single-affix attachment).
2. **2,839 words (10.5%)**: **Held off due to ambiguous ties** (`neo4j/output/held_off_ambiguous_compounds.tsv`), where *both* $AB$ and $BC$ are legitimate words in Sinemorph.
3. **6,436 words (23.8%)**: Neither $AB$ nor $BC$ exists in `sinemorph-0.6.tsv` (analyzed in Section 4 below).

### The 474 Gold Dataset (`data/gold_474.tsv`)
From Viki's 6,000 human-annotated compounds, exactly **474 words** belong to the 2,839 held-off ambiguous ties where *both* $AB$ and $BC$ exist in Sinemorph. This represents the **true core benchmark** for testing how well models can break ties when surface lexicon lookup alone is insufficient.

---

## 2. Benchmark Results

### Primary Benchmark: The 474 Unresolved Tied Compounds (`gold_474.tsv`)
Evaluated across all 474 tied compounds (378 Left-branching `[[AB] + C]`, 96 Right-branching `[A + [BC]]`):

| Model / Test | Accuracy | Correct / Total | F1 (Right) | F1 (Left) | Notes / Behavior |
| :--- | :---: | :---: | :---: | :---: | :--- |
| **Test 1: Substring Frequency** | **77.00%** | 365 / 474 | 60.6% | 83.8% | Compares $\text{Freq}(AB)$ vs $\text{Freq}(BC)$ |
| **Test 2: Pointwise Mutual Inf (NPMI)** | **78.48%** | 372 / 474 | 61.9% | 85.0% | Normalized PMI of boundary bigrams $(A,B)$ vs $(B,C)$ |
| **Test 3: BERT Cosine Similarity** | **47.26%** | 224 / 474 | 28.2% | 58.3% | $\cos(\vec{v}_{AB}, \vec{v}_{ABC})$ vs $\cos(\vec{v}_{BC}, \vec{v}_{ABC})$ (`bert-base-chinese`) |
| **Test 3b: BGE Cosine Similarity** | **51.69%** | 245 / 474 | 20.2% | 65.4% | `BAAI/bge-small-zh-v1.5` (dense sentence embedding) |
| **Statistical Ensemble (Freq + PMI)** | **77.22%** | 366 / 474 | 60.9% | 83.9% | Margin-weighted statistical agreement |
| **Statistical Consensus (Freq == PMI)** | **81.38%** | 341 / 419 | 67.2% | 87.0% | **88.4% coverage (419 / 474), 81.4% precision** |
| **Test 4: LLM (GLM-5.3 zero-shot)** | **88.61%** | 420 / 474 | 72.2% | 92.8% | Direct morphological constituency prompt via e-infra API |
| **All Models Combined (Freq + PMI + Cos + LLM)** | **84.81%** | 402 / 474 | 67.9% | 90.1% | Weighted majority vote across all 4 signals |
| **Hybrid Consensus (Freq == PMI == LLM)** | **92.49%** | 320 / 346 | 82.4% | 95.2% | **73.0% coverage (346 / 474), 92.5% precision** |

#### Key Insights from the 474 Tied Benchmark:
1. **Statistical Limits on Tied Compounds**: While Substring Frequency achieves $>97\%$ on general words where only one constituent is lexicalized, its accuracy drops to **$77.0\%$** when *both* candidates are words. Accidental high-frequency bigrams (e.g. `约数` in `公约数` or `元音` in `单元音`) frequently mislead pure corpus frequency.
2. **Dense Embeddings Fail on Sub-word Hierarchy**: BERT ($47.26\%$) and BGE ($51.69\%$) perform at or below random guessing. Dense sentence embeddings capture *topical and semantic similarity*, where all components of a compound are closely clustered in vector space, but fail to represent hierarchical syntactic containment.
3. **LLM Superiority on Ambiguous Ties**: GLM-5.3 achieves **$88.61\%$** accuracy, successfully recognizing subtle prefixes and bound roots that statistical frequency misjudges.
4. **Hybrid Consensus for Autonomous Graph Ingestion**: Requiring unanimity between Frequency, NPMI, and the LLM yields **$92.5\%$ precision** over $73\%$ of the tied compounds.

---

### Secondary Reference Benchmarks

#### A. Full Scale on Viki's Available Annotations (2,598 Compounds)
Evaluated across all 2,598 3-character compounds from Viki's gold annotations that are available in Sinemorph and not held off (omitting LLM for high-throughput evaluation):

| Model / Test | Accuracy | Correct / Total | F1 (Right) | F1 (Left) | Notes / Behavior |
| :--- | :---: | :---: | :---: | :---: | :--- |
| **Test 1: Substring Frequency** | **97.23%** | 2,526 / 2,598 | 92.6% | 98.3% | Compares $\text{Freq}(AB)$ vs $\text{Freq}(BC)$ |
| **Test 2: Pointwise Mutual Inf (NPMI)** | **95.50%** | 2,481 / 2,598 | 87.5% | 97.3% | Normalized PMI of boundary bigrams |
| **Test 3: BERT Cosine Similarity** | **57.08%** | 1,483 / 2,598 | 34.3% | 68.1% | `bert-base-chinese` |
| **Test 3b: BGE Cosine Similarity** | **55.50%** | 1,442 / 2,598 | 19.5% | 69.3% | `BAAI/bge-small-zh-v1.5` |
| **Statistical Ensemble (Freq + PMI)** | **97.27%** | 2,527 / 2,598 | 92.3% | 98.3% | Margin-weighted statistical agreement |
| **Statistical Consensus (Freq == PMI)** | **97.82%** | 2,467 / 2,522 | 93.7% | 98.7% | **97.1% coverage (2,522 / 2,598), 97.8% precision** |

#### B. Balanced Stratified Sample (100 Compounds: 50 Left, 50 Right)
* **Test 1 Frequency**: 100.0% | **Test 2 NPMI**: 98.0% | **Test 4 LLM**: 95.0%
* **Hybrid Consensus**: **100.0% precision** (94 / 94, 94% coverage).

---

## 3. Disambiguation Methodology

### Test 1: Substring Frequency
* **Hypothesis**: The true morphological constituent is lexicalized and occurs with significantly higher frequency in the general corpus than the accidental non-constituent bigram.
* **Formulation**:
  $$\text{Prediction} = \begin{cases} \text{Left } [[AB] + C] & \text{if } \text{Freq}(AB) > \text{Freq}(BC) \\ \text{Right } [A + [BC]] & \text{if } \text{Freq}(BC) > \text{Freq}(AB) \end{cases}$$
* **Log-Margin**: $\Delta_F = \log_{10}\frac{\text{Freq}(AB) + 1}{\text{Freq}(BC) + 1}$

### Test 2: Normalized Pointwise Mutual Information (NPMI)
* **Hypothesis**: Characters forming the true constituent have stronger statistical cohesion than characters spanning the constituent boundary.
* **Formulation**:
  $$\text{PMI}(X, Y) = \ln \frac{P(XY)}{P(X)P(Y)}, \quad \text{NPMI}(X, Y) = \frac{\text{PMI}(X, Y)}{-\ln P(XY)}$$
  Compares $\text{NPMI}(A, B)$ against $\text{NPMI}(B, C)$.

### Test 3: Embedding Cosine Similarity (BERT vs. BGE)
* **Hypothesis**: The true constituent is semantically closer to the whole compound $ABC$ than the competing candidate.
* Models: `bert-base-chinese` and `BAAI/bge-small-zh-v1.5`.

### Test 4: Zero-Shot LLM Reasoning (GLM-5.3)
* Queries `glm-5.3` via the e-infra API using a structured morphological prompt to directly identify base constituents vs. affixes.
* Solves lexicalized prefix/suffix attachments that mislead statistical bigram counts.

---

## 4. Resolution Architecture for the 6,436 Unresolved Words

In Sinemorph 0.6, **6,436 3-character headwords** have *neither* $AB$ nor $BC$ in the Sinemorph lexicon. The table below presents the quantitative breakdown and resolution plan:

| Category | Count | % | Examples | Morphological Structure | Neo4j Graph Resolution Strategy |
| :--- | :---: | :---: | :--- | :---: | :--- |
| **Personal Names** | 1,197 | 18.6% | `程元振`, `颜杲卿`, `朱买臣`, `杨沂孙` | Right `[A + [BC]]` (Surname + Given Name) | Tag node `entity_type: 'PERSON'`, connect $A$ (surname) and $BC$ (given name) or directly to character nodes. |
| **Productive Suffixes** | 1,119 | 17.4% | `红箍儿` (儿), `众香子` (子), `变矩器` (器), `读卡机` (机), `土托鱼` (鱼) | Left `[[AB] + C]` (Base + Suffix) | Peeling with **Base Node Minting**: Link $ABC \xrightarrow{\text{suffix}} C$ and create unlisted base node $AB$ (e.g., mint `读卡`). |
| **Toponyms / Geography** | 401 | 6.2% | `高雄县` (县), `常德县` (县), `敬亭山` (山), `云林寺` (寺) | Left `[[AB] + C]` (Toponym + Unit) | Tag `entity_type: 'TOPONYM'`, link $ABC \xrightarrow{\text{toponym_affix}} C$, mint base $AB$ (e.g. `高雄`, `常德`). |
| **Productive Prefixes** | 382 | 5.9% | `大-` (103), `白-` (85), `三-` (59), `小-` (46), `老-` (30), `反-`, `非-` | Right `[A + [BC]]` (Prefix + Base) | Link $ABC \xrightarrow{\text{prefix}} A$ and mint unlisted base node $BC$. |
| **Reduplication / Triplets** | 178 | 2.8% | `香喷喷` ($ABB$), `堆堆帽` ($AAB$), `啪啪啪` ($AAA$) | Morphological Reduplication | Link with `[:REDUPLICATION_OF]` relationship to base character/morpheme. |
| **Transliterations & Loanwords** | ~800–1,200 | ~15% | `巧克力`, `高尔夫`, `马拉松`, `蒙太奇`, `梯恩梯`, `格别乌` | **Monomorphemic** (No sub-word tree) | Do **not** bracket into binary sub-words. Tag `is_monomorphemic: true`, link directly to characters via `[:WRITTEN_WITH]`. |
| **Idioms & Root Compounds** | ~1,600 | ~25% | `越来越多`, `下西洋`, `犯得上`, `装洋蒜`, `金枪鱼`, `马铃薯` | Varied / Semantic Compounding | High-precision LLM constituency annotation and linking to constituent morphemes. |

---

## 5. Usage & Reproducibility

### 1. Run Benchmark on the 474 Gold Tied Dataset (Default)
```bash
python neo4j/compound_disambiguation/evaluate_tests.py
# Equivalent to:
python neo4j/compound_disambiguation/evaluate_tests.py --cohort 474
```
Outputs formatted benchmark table and saves detailed prediction TSV to `output/benchmark_results_474.tsv`.

### 2. Run Benchmark on Full Viki Available Annotations (2,598 Words)
```bash
python neo4j/compound_disambiguation/evaluate_tests.py --cohort viki_available --skip-llm
```

### 3. Run Benchmark on Balanced 100 Sample
```bash
python neo4j/compound_disambiguation/evaluate_tests.py --cohort sample100
```

---

## 6. Directory Layout

```
neo4j/compound_disambiguation/
├── README.md                            # Complete benchmark report & resolution architecture
├── evaluate_tests.py                    # Evaluator supporting 474, 2598, and 100 cohorts
├── data/
│   ├── gold_474.tsv                     # The 474 tied compounds gold dataset
│   └── gold_sample_100.tsv              # Balanced 100-word verified gold sample
├── cache/
│   ├── llm_cache_474.json               # 100% cached GLM-5.3 predictions for all 474 items
│   └── llm_cache_100.json               # Cached GLM-5.3 predictions for 100 sample
└── output/
    ├── benchmark_results_474.tsv        # Complete 474 benchmark evaluation TSV
    ├── benchmark_results_viki_2598.tsv  # 2,598 Viki available words benchmark results
    └── benchmark_results.tsv            # 100-word sample predictions
```
