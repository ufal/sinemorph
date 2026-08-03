# Sinemorph Pinyin Extraction & Refinement Pipeline

This directory contains the automated pipeline for extracting, standardizing, and evaluating Pinyin representations for **Sinemorph 0.5** / **0.6** headwords.

---

## 1. Overview & Data Sources

The goal of this pipeline is to replace legacy Pinyin readings in Sinemorph with comprehensive multi-reading Pinyin adhering to standard CEDICT conventions.

### Core Data Sources
1. **CEDICT** (`data/interim/cedict.tsv`): Primary source. Provides multi-reading Pinyin and preserves proper noun capitalization (e.g. `He2` vs `he2`).
2. **Moedict** (`data/interim/moedict.tsv`): Secondary source. Diacritic tone marks are converted to numbered tones with neutral tone `5` and `u:` for `ü` (matching CEDICT).
3. **Context-Aware LLM Generation**: Fallback source. Generates CEDICT-formatted Pinyin for residual headwords not found in CEDICT or Moedict.

---

## 2. Pinyin Formatting Rules & Bracket Artifact Cleaning

### Formatting Specifications
* **Delimiter**: Multiple Pinyin readings for a headword are joined using a slash surrounded by spaces: ` / ` (e.g., `liao3 / le5`).
* **Neutral Tone**: Represented with number `5` (e.g., `de5`, `zi5`, `le5`).
* **Ü Vowel Convention**: Standardized to `u:` for `l` and `n` consonants (e.g., `lu:4`, `nu:3`), matching CEDICT.
* **Capitalization**: Retained for proper names and loanwords (e.g., `He2`, `A ka1`).

### Handling Raw Bracket Artifacts (`[pinyin]`)
* **Why `[liao3] / le5 / liao3` occurred previously**: In raw CEDICT (`cedict_ts.u8`), cross-reference and variant dictionary lines enclose Pinyin in double brackets `[[liao3]]`. When parsed, this resulted in redundant entries such as `[liao3]` alongside plain `liao3`.
* **Cleaning & Deduplication**: The pipeline automatically strips outer bracket artifacts from pure Chinese Pinyin readings so that `[liao3]` and `liao3` resolve to a single deduplicated `liao3` entry (producing `liao3 / le5`).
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
    G --> J[Phase 5: llm_fallback.py]
    J --> K[llm_prompts.jsonl]
    J --> L[sinemorph_0.6_final.tsv]
    L --> M[Phase 6: sample_eval.py]
    M --> N[llm_eval_samples.tsv]
```

### Scripts Description
1. `scripts/tone_converter.py`
   - Converts Moedict tone diacritics (`āáǎà`, `ēéěè`, `īíǐì`, `ōóǒò`, `ūúǔù`, `ǖǘǚǜ`, `˙`) to CEDICT-style numbered Pinyin (`1-5`).
2. `scripts/extract_cedict.py`
   - Strips existing legacy column 2.
   - Extracts all CEDICT readings, cleans raw bracket artifacts, and joins multi-readings with ` / `.
3. `scripts/extract_moedict.py`
   - Populates headwords still missing Pinyin after CEDICT.
   - Converts Moedict Pinyin to CEDICT format and merges deduplicated readings.
4. `scripts/sample_eval.py`
   - Generates 200 random sample headwords per word length group (1-char, 2-char, 3-char, 4+ chars; total 800 items per evaluation set).
   - Priority stratification:
     - **Cat A**: Single POS with multiple Pinyin readings.
     - **Cat B**: Multiple POS (single or multiple Pinyin readings).
     - **Cat C**: Filler populated entries.
5. `scripts/llm_fallback.py`
   - Packages residual uncovered words into structured LLM context prompts (`output/llm_prompts.jsonl`).
   - Generates character-aware CEDICT-formatted Pinyin for 100% dataset completion (`output/sinemorph_0.6_final.tsv`).

---

## 4. Output Datasets & Metrics

| Output File | Stage | Coverage Count | Coverage % |
| :--- | :--- | :---: | :---: |
| `output/sinemorph_0.5_cedict.tsv` | Phase 1 (CEDICT) | 89,794 | 69.07% |
| `output/sinemorph_0.5_moedict.tsv` | Phase 3 (Moedict) | 123,376 | 94.90% |
| `output/sinemorph_0.6_final.tsv` | Phase 5 (LLM Fallback) | **130,000** | **100.00%** |

Evaluation samples for manual checking (800 headwords each):
- `output/cedict_eval_samples.tsv`
- `output/moedict_eval_samples.tsv`
- `output/llm_eval_samples.tsv`

---

## 5. Running the Pipeline

From the project root:
```bash
make pinyin
```

Or within this directory:
```bash
make all           # Execute end-to-end pipeline
make clean         # Wipe output directory
make cedict        # Step 1 only
make sample-cedict # Step 2 only
make moedict       # Step 3 only
make sample-moedict# Step 4 only
make llm           # Step 5 only
make sample-llm    # Step 6 only
```

---

## 6. Using an LLM API for Fallback Inference

For the residual 6,624 headwords not found in CEDICT or Moedict, Phase 5 exports structured prompt payloads to `output/llm_prompts.jsonl`. 

A sample script is provided in `scripts/run_llm_api_sample.py` to demonstrate how to send these payloads to an LLM API (e.g. OpenAI GPT-4o, Anthropic, Gemini, or a local Ollama / vLLM model) and update the dataset.

### Test Dry Run
```bash
python pinyin_extraction/scripts/run_llm_api_sample.py --dry-run --max-samples 5
```

### Live Run (OpenAI / Ollama)
```bash
# OpenAI GPT-4o-mini
python pinyin_extraction/scripts/run_llm_api_sample.py --provider openai --api-key YOUR_API_KEY

# Local Ollama / vLLM
python pinyin_extraction/scripts/run_llm_api_sample.py --provider ollama
```

