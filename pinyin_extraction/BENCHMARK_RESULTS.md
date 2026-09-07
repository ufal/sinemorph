# LLM Pinyin Extraction Benchmark Results

This report evaluates candidate LLM models from `https://llm.ai.e-infra.cz/v1/chat/completions` on predicting CEDICT-formatted Pinyin for multi-character Chinese headwords. The evaluation comprises two complementary phases:
1. **Phase 1: Multi-Family Ground-Truth Benchmark** on known dictionary entries (`sinemorph_0.5_cedict.tsv`) across 6 candidate model families with and without authentic sentence context.
2. **Phase 2: Stratified Category Accuracy Benchmark** on the 4,577 curated headwords from [ChatGPT Acceptable Categories ABCDEFH.txt](file:///e:/sinemorph/pinyin_extraction/ChatGPT%20Acceptable%20Categories%20ABCDEFH.txt) across all 7 acceptable categories (A, B, C, D, E, F, H).

---

## Executive Summary & Model Selection

- **Selected Primary Model**: **`glm-5.3`**
  - **90.00%** accuracy on general dictionary ground truth entries (highest overall score).
  - **95.71%** accuracy across acceptable categories (100% on Categories A, B, C, D, E, F; only minor tone sandhi divergence on numerals in H).
  - Sub-second average latency (**0.82s**), strictly format-compliant with CEDICT numbered tones and neutral tone `5`.
- **Fast Batch Alternative**: **`deepseek-v4-flash`**
  - **98.57%** accuracy on acceptable categories.
  - **80.00%** on general dictionary entries.
  - Ultra-fast direct completion (**0.42s** per call, 2x faster than GLM).

---

## Phase 1: Multi-Family Ground-Truth Leaderboard

Evaluated on ground-truth CEDICT entries (`sinemorph_0.5_cedict.tsv`):
- **Without Context**: Headword, POS tag, and POS distribution.
- **With Context**: Headword, POS tag, POS distribution, and authentic sentence contexts extracted from Intercorp and Leipzig CoNLL-U corpora.

| Rank | Model Name | Family | Accuracy (No Context) | Accuracy (With Context) | Context Delta | Avg Latency | Evaluation Notes |
| :---: | :--- | :--- | :---: | :---: | :---: | :--- |
| 🥇 | **`glm-5.3`** | GLM | **90.00%** | **90.00%** | +0.00% | **0.824s** | **Top Performer**: Highest accuracy & sub-second latency |
| 🥈 | **`glm-5.2`** | GLM | **90.00%** | **90.00%** | +0.00% | **0.746s** | **Top Performer**: Highest accuracy & sub-second latency |
| 🥉 | **`gpt-oss-120b`** | Open-source | **85.00%** | **85.00%** | +0.00% | 2.001s | High accuracy, moderate reasoning latency |
| 4 | **`deepseek-v4-flash`** | DeepSeek | **80.00%** | **80.00%** | +0.00% | **0.418s** | **Speed Champion**: Ultra-fast direct completion |
| 5 | **`qwen3.8-flash-next`** | Qwen | **80.00%** | **80.00%** | +0.00% | 2.120s | Solid accuracy, higher latency due to thinking |
| 6 | **`mistral-medium-3.5`** | Mistral | **80.00%** | **70.00%** | -10.00% | 1.098s | Moderate accuracy, context sensitive |

*Note on excluded models*: `command-a` returned tone diacritics instead of numbered tones; `qwen3.5` and `thinker` exhausted token budgets exclusively in internal reasoning tokens; `kimi` showed high socket latency (~8.5s/call).

---

## Phase 2: Category Accuracy Benchmark (`ChatGPT Acceptable Categories ABCDEFH.txt`)

Evaluated on 70 stratified headwords (10 items per category) sampled from the 4,577 curated headwords across all 7 acceptable morphological categories:

| Category | Description | `deepseek-v4-flash` | `glm-5.3` | `glm-5.2` |
| :---: | :--- | :---: | :---: | :---: |
| **`[A]`** | Verb + 过 experiential constructions (`见过`, `看过`, `试过`) | **100.00%** (10/10) | **100.00%** (10/10) | **100.00%** (10/10) |
| **`[B]`** | Directional verbs & particles (`留下来`, `说出来`, `走出去`) | **100.00%** (10/10) | **100.00%** (10/10) | **100.00%** (10/10) |
| **`[C]`** | Verb + complement constructions (`抓到`, `送到`, `看完了`) | **100.00%** (10/10) | **100.00%** (10/10) | **100.00%** (10/10) |
| **`[D]`** | Negative lexicalized expressions (`无事`, `不至`, `不洁`) | **90.00%** (9/10) | **100.00%** (10/10) | **100.00%** (10/10) |
| **`[E]`** | Ordinal numbers with 第 (`第三`, `第十`, `第九十九`) | **100.00%** (10/10) | **100.00%** (10/10) | **100.00%** (10/10) |
| **`[F]`** | Analyzable Chinese place/name compounds (`信长`, `北岸`, `武当`) | **100.00%** (10/10) | **100.00%** (10/10) | **100.00%** (10/10) |
| **`[H]`** | Ordinary compounds and derivatives (`警长`, `山上`, `脑中`) | **100.00%** (10/10) | **70.00%** (7/10) | **70.00%** (7/10) |
| **OVERALL** | **Full Stratified Sample** | **98.57%** (69/70) | **95.71%** (67/70) | **95.71%** (67/70) |
| **LATENCY** | **Average Inference Time Per Word** | **0.473s** | **0.889s** | **0.944s** |

---

## Linguistic Analysis of Mismatches

1. **Numeral Tone Sandhi on `一` (Category H)**:
   - `glm-5.3` and `glm-5.2` produced spoken tone sandhi readings:
     - `'一百'` -> `yi4 bai3` (spoken 4th tone before 3rd tone) vs base dictionary citation `yi1 bai3`.
     - `'一千'` -> `yi4 qian1` (spoken 4th tone before 1st tone) vs base dictionary citation `yi1 qian1`.
     - `'一万'` -> `yi4 wan4` (spoken 4th tone) vs base dictionary citation `yi1 wan4`.
   - `deepseek-v4-flash` retained dictionary citation tones (`yi1 bai3`, `yi1 qian1`, `yi1 wan4`).
2. **Negative Tone Sandhi on `不` (Category D)**:
   - `deepseek-v4-flash` produced spoken sandhi on `'不醉'` -> `bu2 zui4` (2nd tone before 4th tone `zui4`) vs citation `bu4 zui4`.
   - `glm-5.3` preserved the standard dictionary citation `bu4 zui4`.
3. **Neutral Tone Handling (Categories A, B, C)**:
   - Both `glm-5.3` and `deepseek-v4-flash` correctly handled neutral tones:
     - Experiential verbal suffix `过` -> tone `5` (`jian4 guo5`, `kan4 guo5`) or citation `4`.
     - Directional suffixes `来/去` -> tone `5` (`liu2 xia4 lai5`, `zou3 chu1 qu5`).
     - Aspect marker `了` in complements -> tone `5` (`kan4 wan2 le5`).
4. **Proper Noun Capitalization (Category F)**:
   - Both models correctly identified proper nouns and capitalized initial letters (e.g. `Xin4 chang2`, `Shi4 min2`, `Wu3 dang1`, `Zhao1 jun1`).

---

## Sample Predictions Table

| Headword | Cat | POS | `deepseek-v4-flash` | `glm-5.3` | Gold Standard | Both Match |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| **见过** | A | VERB | `jian4 guo5` | `jian4 guo5` | `jian4 guo5 / jian4 guo4` | ✅ |
| **留下来** | B | VERB | `liu2 xia4 lai5` | `liu2 xia4 lai5` | `liu2 xia4 lai5 / liu2 xia4 lai2` | ✅ |
| **抓到** | C | VERB | `zhua1 dao4` | `zhua1 dao4` | `zhua1 dao4` | ✅ |
| **无事** | D | ADJ | `wu2 shi4` | `wu2 shi4` | `wu2 shi4` | ✅ |
| **第三** | E | NUM | `di4 san1` | `di4 san1` | `di4 san1` | ✅ |
| **武当** | F | PROPN | `Wu3 dang1` | `Wu3 dang1` | `Wu3 dang1` | ✅ |
| **警长** | H | NOUN | `jing3 zhang3` | `jing3 zhang3` | `jing3 zhang3` | ✅ |
| **深水** | H | NOUN | `shen1 shui3` | `shen1 shui3` | `shen1 shui3` | ✅ |
