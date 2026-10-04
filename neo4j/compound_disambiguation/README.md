# 3-Character Compound Word Formation Disambiguation Benchmark

A subproject within **Sinemorph** for evaluating, benchmarking, and resolving structural constituent ambiguity in 3-character Chinese compound words ($ABC$).

---

## 1. Problem Overview

When constructing a morphological and word-formation knowledge graph in Sinemorph, 3-character words ($ABC$) must be hierarchically bracketed into their immediate constituents:
* **Left-branching `[[AB] + C]`**: The substring $AB$ forms the primary base word, compound, or root, and $C$ is an attached morpheme or suffix (e.g., `[[淋巴] + 结]`, `[[音乐] + 会]`).
* **Right-branching `[A + [BC]]`**: The substring $BC$ forms the primary base word, compound, or root, and $A$ is an attached prefix or modifier (e.g., `[公 + [约数]]`, `[超 + [临界]]`).

When both $AB$ and $BC$ are valid words in the Sinemorph lexicon, rule-based matching encounters ambiguous ties. This subproject provides a reproducible benchmark across statistical, contextual embedding, and Large Language Model (LLM) approaches to resolve these ambiguous compounds.

---

## 2. Benchmark Results

Evaluated on a balanced, stratified sample of **100 gold-annotated compounds** (50 Left-branching, 50 Right-branching) from Viki's verified ground truth:

| Model / Test | Accuracy | Correct / Total | F1 (Right) | F1 (Left) | Notes / Behavior |
| :--- | :---: | :---: | :---: | :---: | :--- |
| **Test 1: Substring Frequency** | **100.00%** | 100 / 100 | 100.0% | 100.0% | Compares $\text{Freq}(AB)$ vs $\text{Freq}(BC)$ |
| **Test 2: Pointwise Mutual Inf (NPMI)** | **98.00%** | 98 / 100 | 98.0% | 98.0% | Normalized PMI of boundary bigrams $(A,B)$ vs $(B,C)$ |
| **Test 3: BERT Cosine Similarity** | **65.00%** | 65 / 100 | 66.0% | 63.9% | $\cos(\vec{v}_{AB}, \vec{v}_{ABC})$ vs $\cos(\vec{v}_{BC}, \vec{v}_{ABC})$ (`bert-base-chinese`) |
| **Test 3b: BGE Cosine Similarity** | **54.00%** | 54 / 100 | 43.9% | 61.0% | `BAAI/bge-small-zh-v1.5` (dense sentence embedding) |
| **Test 4: LLM (GLM-5.3 zero-shot)** | **95.00%** | 95 / 100 | 94.7% | 95.2% | Direct morphological constituency prompt via e-infra API |
| **Statistical Ensemble (Freq + PMI)** | **100.00%** | 100 / 100 | 100.0% | 100.0% | Margin-weighted statistical agreement |
| **All Models Combined (Freq + PMI + Cos + LLM)** | **98.00%** | 98 / 100 | 98.0% | 98.0% | Weighted majority vote across all 4 signals |
| **Hybrid Consensus (Freq == PMI == LLM)** | **100.00%** | 94 / 94 | 100.0% | 100.0% | **94% sample coverage, 100.0% precision** |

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
* **Models Evaluated**:
  1. `bert-base-chinese`: Mean-pooled contextual embeddings ($65.0\%$ accuracy).
  2. `BAAI/bge-small-zh-v1.5`: State-of-the-art Chinese sentence/retrieval embedding ($54.0\%$ accuracy).
* **Why Dense Sentence Embeddings Struggle**:
  Dense text embeddings (like BGE and BERT) are trained for *semantic text similarity* and *document retrieval*, where words in the same topical domain have high cosine similarity (clustering tightly between $0.70$ and $0.90$). However, **semantic similarity does not equal syntactic constituency hierarchy**. Isolated 1-character and 2-character words produce representations dominated by general unigram priors rather than compositional morphology.

### Test 4: Zero-Shot LLM Reasoning (GLM-5.3)
* Queries `glm-5.3` via the e-infra API using a structured morphological prompt to directly identify base constituents vs. affixes.
* **Unique Advantage**: Handles derivational suffixes attached to less common stems where frequency can mislead statistical tests (e.g., `人文学` is recognized as `[人文] + 学` despite `文学` having 5x higher corpus frequency than `人文`).

### Hybrid Consensus Strategy
When Frequency, PMI, and GLM-5.3 **all agree** (occurring in $92–94\%$ of all words), the prediction precision is **$98.9–100\%$**. This enables automatic acceptance for high-confidence items and isolates only the small remainder ($<10\%$) for human linguistic review.

---

## 4. Usage

### Running the Full Benchmark
From the repository root:
```bash
python neo4j/compound_disambiguation/evaluate_tests.py
```

### Options
```bash
# Evaluate with both BERT and BGE embeddings
python neo4j/compound_disambiguation/evaluate_tests.py --embedding-model both

# Evaluate only with BERT
python neo4j/compound_disambiguation/evaluate_tests.py --embedding-model bert

# Custom output TSV location
python neo4j/compound_disambiguation/evaluate_tests.py --output neo4j/compound_disambiguation/output/my_results.tsv
```

---

## 5. File Structure

```
neo4j/compound_disambiguation/
├── README.md                     # Subproject documentation and benchmark report
├── evaluate_tests.py             # Reproducible evaluation script
├── data/
│   └── gold_sample_100.tsv       # Balanced 100-word verified gold sample (50 left, 50 right)
├── cache/
│   └── llm_cache_100.json        # Persistent LLM prediction cache
└── output/
    └── benchmark_results.tsv     # Detailed per-word features, embeddings, and predictions
```
