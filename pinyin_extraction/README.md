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
| `output/sinemorph_0.6_final.tsv` | Phase 5 (LLM Fallback) | **124,028** | **100.00%** | Deliverable dataset (123,384 dictionary + 644 curated LLM fallback) |

### Evaluation Sample Sets
- `output/cedict_eval_samples.tsv` (800 items, headwords present ONLY in CEDICT)
- `output/moedict_eval_samples.tsv` (600 items, headwords present ONLY in MOEDICT)
- `output/both_dicts_eval_samples.tsv` (800 items, headwords present in BOTH dictionaries)
- `output/llm_eval_samples.tsv` (422 items, headwords generated by LLM fallback)

---

## 6. Universal Dependencies (UD v2) Part-of-Speech Enrichment & Phrase Elimination

Starting in Sinemorph 0.6, the pipeline incorporates an automated, multi-source **Universal Dependencies (UD v2) Part-of-Speech (POS) enrichment and phrase sanitation engine**.

### 1. The Root Cause of Missing POS
In earlier releases of Sinemorph (such as 0.5), Part-of-Speech tags and token distributions (`main_pos`, `pos_distrib`) were calculated exclusively from empirical corpus frequencies across the Intercorp and Leipzig corpora. 
Consequently, **42,344 headwords had zero corpus occurrences (`freq_ppm = 0.0`)**, leaving both `main_pos` and `pos_distrib` completely unpopulated.

### 2. Lexical Provenance Discovery
Cross-referencing all 42,344 unannotated headwords against the raw and interim lexical resources revealed that **100.0% of these words originated from CEDICT or MOEDICT**:
* **Present in CEDICT** (`data/interim/cedict.tsv`): **25,635** (60.5%)
* **Present in MOEDICT** (`data/interim/moedict.tsv`): **22,845** (54.0%)
* **Present in Both Dictionaries**: **6,136** (14.5%)
* **Union (Present in at least one dictionary)**: **42,344 (100.0%)**

### 3. Strict Universal Dependencies (UPOS) Compliance

#### Elimination of Non-Standard Tags (`PHRASE`, `PROVERB`)
`PHRASE` and `PROVERB` are not recognized in Universal Dependencies (UPOS has exactly 17 defined tags: `ADJ`, `ADV`, `INTJ`, `NOUN`, `PROPN`, `VERB`, `ADP`, `AUX`, `CCONJ`, `DET`, `NUM`, `PART`, `PRON`, `SCONJ`, `PUNCT`, `SYM`, `X`). Multi-word expressions, idioms (成語), proverbs (諺語), and allegorical sayings (歇後語) are not atomic words and should not be nodes in the Chinese morphological graph.

All phrases are extracted into a persistent filter blocklist:
* **`data/interim/phrases_and_idioms_to_filter.txt`** (and mirrored in `pinyin_extraction/output/`)
* **618 multi-word phrases and idioms filtered out**, including:
  * All 413 legacy `PHRASE` entries (e.g. `娘希匹`, `细思极恐`, `海底捞月`, `黑不溜秋`, `饱餐一顿`).
  * All 10 legacy `PROVERB` entries (e.g. `酒后吐真言`, `血浓于水`, `虎父无犬子`, `成王败寇`).
  * 73 CEDICT explicit idioms and sayings (e.g. `风韵犹存`, `颗粒无收`, `非黑即白`, `非诚勿扰`).
  * 63 MOEDICT `歇後語` and `諺語` (e.g. `买咸鱼放生`, `人勤地不懒`, `关公卖豆腐`, `出手见高低`).
  * 59 length $\ge 5$ colloquial sayings (e.g. `虎嘴上拔毛`, `不算一件事`, `颇不以为然`, `甘瓜抱苦蒂`, `粉团儿似的`).

#### Onomatopoeia Standardized to `ADV`
In Universal Dependencies:
* While sound words in pure isolation or exclamations can be categorized as `INTJ`, Chinese ideophones and onomatopoeia (擬聲詞 / 象聲詞) overwhelmingly function syntactically as **adverbials (状语) modifying predicates** (e.g. 雨*淅淅瀝瀝*地下, 水*嘩啦啦*地流, *撲通*跳下水, *刺溜*滑過去).
* Following UD Chinese-GSD treebank conventions, all onomatopoeias from MOEDICT (`擬聲詞`) and CEDICT (`(onom.)`) are strictly mapped to **`ADV`**.

---

### 4. Bound Morpheme Extraction (`bound_morphs_moedict.tsv`)

Single-character entries in MOEDICT that lack independent syntactic Part of Speech and redirect to multi-character compounds (e.g., `參見「...」條`) are extracted as **bound morphemes (黏著語素 / 連綿詞)**.
* **Extraction Script**: `neo4j/extract_bound_morphemes.py`
* **Output Deliverable**: `data/interim/bound_morphs_moedict.tsv` (and `neo4j/output/bound_morphs_moedict.tsv`).
* Contains **1,605 bound morpheme references** mapping single characters to their parent compounds (e.g., `玻` $\rightarrow$ `玻璃`, `蛛` $\rightarrow$ `蜘蛛`, `菠` $\rightarrow$ `菠菜`, `鵡` $\rightarrow$ `鸚鵡`).

---

### 5. Multi-Stage POS Enrichment Architecture

The enrichment script `pinyin_extraction/scripts/enrich_headword_pos.py` executes 5 deterministic resolution stages:

```
[Missing Headwords (42,219)]
        │
        ├─► Stage 1: MOEDICT Single Characters (100% of length 1 resolved)
        │      • Variant characters (「X」的異體字) ──► UPOS from canonical character X in morpheme_pinyin_pos.tsv
        │      • Bound morphemes (參見「X」條) ──────► UPOS from compound word X in bound_morphs_moedict.tsv
        │      • Explicit variant mapping ──────────► 18 archaic/variant characters resolved
        │
        ├─► Stage 2: MOEDICT Taxonomic Category Prefixes
        │      • PROPN: 人名, 地名, 國名, 城市名, 縣名, 河川名, 山名, 湖泊名, 島名, 朝代名, 帝號 (1,262 words)
        │      • NOUN:  植物名, 動物名, 病名, 書名, 職官名, 樂器名, 武器名, 星座名, 戲曲劇目, 量詞, 器具 (2,468 words)
        │      • ADV:   擬聲詞 (Onomatopoeia) ──► 57 words
        │
        ├─► Stage 3: CEDICT Syntax, Classifiers, & English Head Parsing (25,124 words)
        │      • VERB:  Infinitive syntax ('to <verb>') ──► 4,634 verbs
        │      • NOUN:  Classifier tags ('CL:...'), domain tags ('(math.)', '(medicine)'), taxa ('(... species)') ──► 1,887 nouns
        │      • AUX:   English modal auxiliaries ('must', 'should', 'can') ──► 4 modal verbs
        │      • NLTK:  Bidirectional parenthetical stripping & lexical head parsing (NN/JJ/RB/VB/CD heads) ──► 18,599 words
        │      • Fallback Policy: Unparsed ambiguous fallbacks are NOT defaulted to NOUN; they are preserved as untagged and left for LLM inference.
        │
        ├─► Stage 4: MOEDICT Cross-Reference & Variant Propagation (1,086 words)
        │      • 「X」的異體字, 參見「X」條, 同「X」, 也作「X」, 也稱為「X」 ──► Inherit UPOS of target X
        │
        └─► Stage 5: Expanded Definitional Formulas & Nominal Heads (5,817 words)
               • Entity Definition Patterns: '一種...', '...的人', '...的器物', '...制度', '...時期' ──► NOUN
               • Genre / Domain Entity Markers: 詞牌名, 樂器名, 礦物名, 食物, 疾病, 官名 ──► NOUN
               • Action Predicates: '親自...', '當面...', '招來...', '發生...' ──► VERB
               • Nominal Head Suffixes: High-confidence compound heads (子, 机, 器, 学, 员, 师, 症, 剂) ──► NOUN

---

### 6. Dataset Transformation & Final Audit

#### Quantitative Comparison

| Metric | Before POS Pipeline | Rule-Based Stages 1–5 | Final Deliverable (with GLM-5.3) | Net Impact |
| :--- | :--- | :--- | :--- | :--- |
| **Total Headwords** | 124,028 | 123,407 | **123,407** | **-621** (phrases/sayings/slogans removed) |
| **Tagged Headwords** | 81,684 (65.86%) | 116,025 (94.02%) | **123,407 (100.00%)** | **+41,723** (+34.14% absolute increase) |
| **Untagged Headwords** | 42,344 (34.14%) | 7,382 (5.98%) | **0 (0.00%)** | **-42,344** (100% resolved) |
| **Legacy `PHRASE` Tags** | 413 | 0 | **0** | **100% eliminated** |
| **Legacy `PROVERB` Tags** | 10 | 0 | **0** | **100% eliminated** |

#### Complete Universal Dependencies (UPOS) Distribution (100.0% Tagged)

```
NOUN      : 78,393  (63.52%)
VERB      : 30,290  (24.54%)
ADJ       :  7,091   (5.75%)
PROPN     :  4,320   (3.50%)
ADV       :  1,746   (1.41%)  <-- Contains all onomatopoeias (擬聲詞)
PART      :    505   (0.41%)
NUM       :    249   (0.20%)
PRON      :    197   (0.16%)
AUX       :    192   (0.16%)
ADP       :    150   (0.12%)
DET       :     90   (0.07%)
INTJ      :     64   (0.05%)
CCONJ     :     62   (0.05%)
PUNCT     :     44   (0.04%)
X         :     10   (0.01%)
SCONJ     :      4   (0.00%)
--------------------------------
Total     : 123,407 (100.00%)
Untagged  : 0 (0.00%)
```

---

### 7. File Deliverables & Pipeline Commands

* **`pinyin_extraction/scripts/extract_phrases_and_idioms.py`**: Extracts multi-word phrases, chengyu, proverbs, and colloquial sayings across Sinemorph, CEDICT, and MOEDICT into `data/interim/phrases_and_idioms_to_filter.txt`.
* **`pinyin_extraction/scripts/enrich_headword_pos.py`**: Runs deterministic Stages 1–5 POS enrichment and phrase filtering pipeline.
* **`pinyin_extraction/scripts/batch_tag_glm.py`**: Production batch tagging pipeline using GLM-5.3 (temperature=0.0) with thread-safe JSONL caching and automatic TSV application.
* **`pinyin_extraction/output/glm53_pos_cache.jsonl`**: Complete persistent cache containing 7,382 GLM-5.3 predictions with definitions, English meanings, and latencies.
* **`pinyin_extraction/output/model_comparison_results.md`**: Full benchmark report comparing `mini`, `glm-5.3`, and `deepseek-v4-flash`.
* **`data/interim/bound_morphs_moedict.tsv`**: Full mapping of MOEDICT single-character bound morphemes to parent compound words.
* **`pinyin_extraction/output/sinemorph_0.6_final.tsv`**: Final deliverable dataset with standardized Pinyin, filtered phrases, and 100% enriched UPOS tags.
* **`sinemorph-0.6.tsv`**: Root-synchronized deliverable dataset.
* **`pinyin_extraction/output/gold_pos_eval_samples.tsv`**: 152-sample balanced gold evaluation benchmark covering all 17 UPOS categories.
* **`pinyin_extraction/scripts/compare_llm_models.py`**: Three-way evaluation script benchmarking `mini`, `glm-5.3`, and `deepseek-v4-flash`.

---

### 8. POS Tagger Benchmark & Enhanced LLM Lexicographical Tagging

To determine the optimal automated strategy for resolving the remaining ~7k low-frequency entries lacking POS, we conducted a rigorous comparative benchmark evaluating **Approach A (spaCy `zh_core_web_sm`)** against **Approach B (Enhanced LLM via e-infra API)**.

#### A. Gold Benchmark Design (100 Balanced Samples)
The evaluation dataset (`pinyin_extraction/output/gold_pos_eval_samples.tsv`) satisfies four strict linguistic and structural requirements:
1. **High Corpus Confidence**: Headwords with $\text{freq} \ge 2.0\text{ ppm}$ and $\ge 85\%$ dominant UPOS in Sinemorph's treebank-derived Leipzig/Intercorp distribution.
2. **Authentic Sentential Context**: Genuine MOEDICT sentence frames ($\text{length} \ge 8$, full punctuation clauses).
3. **Dual Lexicographical Glossing**: Both MOEDICT traditional Chinese category text (`[名]`, `[動]`, `[形]`) and CC-CEDICT English translation glosses (`to <verb>`, descriptive adjective meanings).
4. **Comprehensive Stratified Distribution (All 17 UPOS Categories)**:
   - **NOUN**: 32 samples | **VERB**: 32 samples | **ADJ**: 22 samples | **ADV**: 12 samples
   - **ADP**: 7 samples | **PRON**: 6 samples | **AUX**: 4 samples | **CCONJ**: 4 samples
   - **DET**: 4 samples | **INTJ**: 4 samples | **NUM**: 4 samples | **PART**: 4 samples
   - **PROPN**: 4 samples | **SCONJ**: 4 samples | **PUNCT**: 3 samples | **SYM**: 3 samples | **X**: 3 samples
   - **Total**: 152 samples

#### B. Architectural Innovations for High Precision
Initial baseline runs (which achieved 56.0% for spaCy and 68.0% for a raw zero-shot LLM sentence tagger) suffered from task mismatch and token truncation. We implemented four architectural enhancements:
1. **Lexical Citation Prompting**: Shifting the target from *"what is the syntactic function in this specific clause?"* to *"what is the primary dictionary citation UPOS tag?"*. This eliminates errors caused by zero-derivation nominalizations (e.g. `好的開始` where verb `開始` appears in subject position) and coverb shifts (e.g. `給我拿...` where `給` functions as `ADP`).
2. **Dual-Source Glossing**: Feeding both MOEDICT definitions and CC-CEDICT English translations simultaneously, providing cross-lingual disambiguation (`to discuss` $\rightarrow$ `VERB`).
3. **Few-Shot In-Context UD v2 Guidelines**: Explicitly guiding the model on Chinese treebank conventions across all 17 UPOS categories: stative descriptors (`漂亮`, `高興`, `抱歉`, `奇怪`, `瘋狂`) are strictly `ADJ`; conjunctions (`和`, `或者`, `而且`) are `CCONJ`; subord. conjunctions (`如果`, `因為`, `雖然`) are `SCONJ`; modal verbs (`可以`, `應該`, `必須`) are `AUX`; interjections (`哎呀`, `喂`, `哈哈`) are `INTJ`; punctuation (`。`, `，`, `！`) is `PUNCT`; symbols (`％`, `℃`, `￥`) are `SYM`; foreign/acronyms (`DNA`, `iPhone`, `PK`) are `X`.
4. **Reasoning Budget Allocation**: Setting `max_tokens: 450` to allow the reasoning engine to deliberate linguistic evidence before emitting the UPOS tag, with regex fallback parsing on `reasoning_content`.

#### C. Empirical Benchmark Results Across ALL 17 UPOS Categories (152 Samples)

| Metric | Approach A (`spaCy zh_core_web_sm`) | Approach B (Enhanced LLM via e-infra) |
| :--- | :---: | :---: |
| **Overall Accuracy** | **71.05%** (108/152) | **92.11%** (140/152) |
| **Average Latency** | **4.4 ms** / item | **1.36 s** / item |
| **Traditional Chinese Support** | Tokenizer drift / requires S-conversion | Native understanding |

#### Complete Breakdown Across ALL 17 UPOS Categories

| UPOS Category | Description | Total Evaluated | Approach A (`spaCy`) | Approach B (Enhanced LLM) |
| :--- | :--- | :---: | :---: | :---: |
| **ADJ** | Adjective | 22 | 4.5% ( 1/22) | **77.3% (17/22)** |
| **ADP** | Adposition / Preposition | 7 | 57.1% ( 4/ 7) | **100.0% ( 7/ 7)** |
| **ADV** | Adverb | 12 | 100.0% (12/12) | **83.3% (10/12)** |
| **AUX** | Auxiliary / Modal Verb | 4 | 0.0% ( 0/ 4) | **100.0% ( 4/ 4)** |
| **CCONJ** | Coordinating Conjunction | 4 | 75.0% ( 3/ 4) | **100.0% ( 4/ 4)** |
| **DET** | Determiner | 4 | 75.0% ( 3/ 4) | **100.0% ( 4/ 4)** |
| **INTJ** | Interjection | 4 | 100.0% ( 4/ 4) | **100.0% ( 4/ 4)** |
| **NOUN** | Noun | 32 | 84.4% (27/32) | **90.6% (29/32)** |
| **NUM** | Numeral | 4 | 75.0% ( 3/ 4) | **100.0% ( 4/ 4)** |
| **PART** | Particle | 4 | 75.0% ( 3/ 4) | **100.0% ( 4/ 4)** |
| **PRON** | Pronoun | 6 | 100.0% ( 6/ 6) | **100.0% ( 6/ 6)** |
| **PROPN** | Proper Noun | 4 | 100.0% ( 4/ 4) | **100.0% ( 4/ 4)** |
| **PUNCT** | Punctuation | 3 | 100.0% ( 3/ 3) | **100.0% ( 3/ 3)** |
| **SCONJ** | Subordinating Conjunction | 4 | 75.0% ( 3/ 4) | **100.0% ( 4/ 4)** |
| **SYM** | Symbol | 3 | 0.0% ( 0/ 3) | **100.0% ( 3/ 3)** |
| **VERB** | Verb | 32 | 93.8% (30/32) | **93.8% (30/32)** |
| **X** | Other / Foreign / Code-Switching | 3 | 66.7% ( 2/ 3) | **100.0% ( 3/ 3)** |
| **TOTAL** | **All 17 Categories** | **152** | **71.05% (108/152)** | **92.11% (140/152)** |

#### D. Three-Way Model Head-to-Head Benchmark & Production Batch Inference

To select the final production model for tagging the 7,382 remaining headwords, we evaluated **`mini`**, **`glm-5.3`**, and **`deepseek-v4-flash`** across the 152-sample gold benchmark:

| Model | Accuracy (%) | Correct / Total | Avg Latency | Connection Stability |
| :--- | :---: | :---: | :---: | :--- |
| **`mini`** | **94.74%** | **144 / 152** | **1.50 s** | 100% stable (0 timeouts) |
| **`glm-5.3`** | **94.08%** | **143 / 152** | **2.57 s** | 100% stable (0 timeouts) |
| **`deepseek-v4-flash`** | 91.45% | 139 / 152 | 4.25 s | High cluster socket latency / timeouts |

##### Production Batch Run (`GLM-5.3`, Temperature = 0.0)
The complete set of **7,382 untagged headwords** was processed using `pinyin_extraction/scripts/batch_tag_glm.py` with:
- **Model**: `glm-5.3`
- **Temperature**: `0.0` (strictly deterministic)
- **Concurrency**: 3 worker threads
- **Intermediate Caching**: All intermediate results continuously written and synced to `pinyin_extraction/output/glm53_pos_cache.jsonl`.
- **Final Result**: **100.0% of Sinemorph headwords (123,407 / 123,407)** are now fully tagged with Universal Dependencies UPOS categories, with zero untagged words and zero non-UD tags.



