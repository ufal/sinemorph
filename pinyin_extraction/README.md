# Sinemorph Pinyin Extraction & Refinement Pipeline

This directory contains the automated pipeline for extracting, standardizing, and evaluating Pinyin representations for **Sinemorph 0.5** / **0.6** headwords.

---

## 1. Overview & Data Sources

The goal of this pipeline is to replace legacy Pinyin readings in Sinemorph with comprehensive multi-reading Pinyin adhering to standard CEDICT conventions.

### Core Data Sources
1. **CEDICT** (`data/raw/cedict/cedict_ts.u8`): Primary source. Provides multi-reading Pinyin and preserves proper noun capitalization (e.g. `He2` vs `he2`).
2. **Moedict** (`data/interim/moedict.tsv`): Secondary dictionary source. Diacritic tone marks are converted to numbered tones with neutral tone `5` and `u:` for `ü` (matching CEDICT). Headword readings from MOEDICT are **unioned/merged** with CEDICT readings for overlapping headwords.
3. **Context-Aware LLM Generation**: Fallback source. Generates CEDICT-formatted Pinyin for residual headwords not found in CEDICT or Moedict.

---

## 2. Pinyin Formatting & Data Sanitation Rules

### Formatting Specifications
* **Delimiter**: Multiple Pinyin readings for a headword are joined using a slash surrounded by spaces: ` / ` (e.g., `liao3 / le5`).
* **Neutral Tone**: Represented with number `5` (e.g., `de5`, `zi5`, `le5`).
* **Ü Vowel Convention**: Standardized to `u:` for `l` and `n` consonants (e.g., `lu:4`, `nu:3`), matching CEDICT.
* **Capitalization**: Retained for proper names and loanwords (e.g., `He2`, `A ka1`).
* **Hyphen Cleaning**: Hyphens (`-`) are automatically removed across all Pinyin strings (e.g., `yuan2 zhi1-yuan2 wei4` $\rightarrow$ `yuan2 zhi1 yuan2 wei4`).

### Erizeration (`儿`) Standardization (`r5`)
* **Standalone Syllable**: All erized finals containing `儿` are formatted with standalone `r5` (e.g. `zhe4 r5`).
* **Merged Syllables Cleanup**: Merged erization syllables (e.g. `zhur3`, `manr4`, `pir1`) are split into base syllable tones + `r5` (e.g., `zhu3 r5`, `man4 r5`, `pi1 r5`).
* **Lost Tone Restoration (`r5`)**: Headwords with neutral tone lost during dictionary erization (e.g., `筋节儿 jin1 jier5`) are restored using root character citation tones (e.g. `jin1 jie2 r5`).

### Handling Raw Bracket Artifacts (`[pinyin]`)
* **Cleaning & Deduplication**: Outer bracket artifacts from pure Chinese Pinyin readings in raw CEDICT (`[[liao3]]`) are automatically stripped.
* **Non-Chinese Bracketed Conventions**: Genuine bracketed entries containing non-Chinese letters or numbers (e.g., `[san1-C]`, `[3C]`) are preserved in full.

---

## 3. Workflow & Script Breakdown

```mermaid
flowchart TD
    A[sinemorph-0.5.tsv] --> B[Phase 1: extract_cedict.py]
    B --> C[sinemorph_0.5_cedict.tsv]
    C --> D[Phase 2: sample_eval.py]
    D --> E[cedict_eval_samples.tsv]
    C --> F[Phase 3: extract_moedict.py + tone_converter.py]
    F --> G[sinemorph_0.5_moedict.tsv]
    G --> H[Phase 4: sample_eval.py]
    H --> I[moedict_eval_samples.tsv]
    G --> J[Phase 4b: sample_eval.py]
    J --> K[both_dicts_eval_samples.tsv]
    G --> L[Phase 5: llm_fallback.py]
    L --> M[llm_prompts.jsonl]
    L --> N[sinemorph_0.6_final.tsv]
    N --> O[Phase 6: sample_eval.py]
    O --> P[llm_eval_samples.tsv]
```

### Scripts Description
1. `scripts/tone_converter.py`
   - Converts Moedict tone diacritics to CEDICT numbered tones.
   - Cleans hyphens and standardizes erization to `r5`.
2. `scripts/extract_cedict.py`
   - Extracts all CEDICT readings, cleans bracket artifacts, cleans hyphens and erization, and joins multi-readings.
3. `scripts/extract_moedict.py`
   - Extracts MOEDICT readings and **unions/merges** them with existing CEDICT readings into a combined multi-pinyin list.
4. `scripts/sample_eval.py`
   - Generates 200 random sample headwords per word length group (1-char, 2-char, 3-char, 4+ chars).
   - Resource-exclusive sampling modes: `CEDICT` (CEDICT only), `Moedict` (MOEDICT only), `Both` (overlapping headwords in both dictionaries), `LLM` (residual LLM fallback).
5. `scripts/llm_fallback.py`
   - Packages residual uncovered words into structured LLM context prompts (`output/llm_prompts.jsonl`).
   - Generates character-aware CEDICT-formatted Pinyin for 100% dataset completion (`output/sinemorph_0.6_final.tsv`).
6. `scripts/benchmark_llm_models.py`
   - Dual-benchmark runner comparing candidate LLM models from the e-infra API on predicting CEDICT-formatted Pinyin (with and without sentence context).
7. `scripts/benchmark_categories.py`
   - Evaluates LLM accuracy across stratified samples from the 7 acceptable morphological categories (`ChatGPT Acceptable Categories ABCDEFH.txt`).

### LLM Model Selection
Following rigorous multi-family benchmarking across 6 model families (see [BENCHMARK_RESULTS.md](BENCHMARK_RESULTS.md)), **`glm-5.3`** was selected as the primary model:
- **Dictionary Ground Truth Accuracy**: **90.00%** (highest across all tested models, tied with `glm-5.2`).
- **Category Accuracy on Curated Residuals**: **95.71%** (100% on Categories A, B, C, D, E, F; only minor spoken tone sandhi divergence on numerals).
- **Latency**: Sub-second (**0.82s** average).
- **Formatting**: Fully format-compliant with numbered tones (1-5), neutral tone `5`, and proper noun capitalization.

---

## 4. Output Datasets & Metrics

| Output File | Stage | Coverage Count | Coverage % | Description |
| :--- | :--- | :---: | :---: | :--- |
| `output/sinemorph_0.5_cedict.tsv` | Phase 1 (CEDICT) | 89,802 | 69.08% | CEDICT extractions |
| `output/sinemorph_0.5_moedict.tsv` | Phase 3 (Moedict Union) | 123,384 | 94.91% | CEDICT (39,990) + MOEDICT (33,582) + Both (49,812) |
| `output/sinemorph_0.6_final.tsv` | Phase 5 (LLM Fallback) | **127,157** | **100.00%** | Deliverable dataset (123,384 dictionary + 3,773 curated LLM fallback) |

### Evaluation Sample Sets
- `output/cedict_eval_samples.tsv` (800 items, headwords present ONLY in CEDICT)
- `output/moedict_eval_samples.tsv` (600 items, headwords present ONLY in MOEDICT)
- `output/both_dicts_eval_samples.tsv` (800 items, headwords present in BOTH dictionaries)
- `output/llm_eval_samples.tsv` (469 items, headwords generated by LLM fallback)

---

## 5. Running the Pipeline

From the project root:
```bash
make pinyin
```

Or within `pinyin_extraction/`:
```bash
make all           # Execute end-to-end pipeline
make clean         # Wipe output directory
make cedict        # Phase 1: CEDICT extraction
make sample-cedict # Phase 2: CEDICT sampling
make moedict       # Phase 3: MOEDICT extraction & union
make sample-moedict# Phase 4: MOEDICT sampling
make sample-both   # Phase 4b: Overlap sampling
make llm           # Phase 5: LLM fallback & final dataset
make sample-llm    # Phase 6: LLM sampling
```
