# Phase 4: Cross-Script Evaluation (`trankit_eval/`)

This phase contains the automated evaluation framework used to benchmark the performance of Trankit's parsing models across different Chinese scripts (Traditional vs. Simplified). The evaluation ensures strict alignment with the Universal Dependencies (UD) GSD and GSDSimp gold datasets, overcoming character-matching constraints through token alignment.

## Core Objective

The primary goal is to empirically answer critical questions regarding the Sinemorph pipeline architecture:
1. **What works best for Simplified original text?** Should we use the native `chinese` (Simplified) Trankit model, or does it yield better results to convert the text to Traditional Chinese via OpenCC (`s2t`) and use the `traditional-chinese` Trankit model?
2. **How much degradation occurs in cross-script parsing?** How does the traditional model perform on OpenCC-converted text compared to native text?

## Evaluation Framework Design

The evaluation is conducted in four phases to test all permutations of native vs. cross-script parsing. To satisfy `conll18_ud_eval`'s strict character matching constraints (which normally crash when evaluating texts with differing punctuation, such as `「` vs `“` or irreversible OpenCC character mappings), the script dynamically maps the predicted tokens back to the exact character sequence of the target Gold CoNLL-U dataset. 

### The 4 Phases

*   **Phase 1: Baseline Trad (Trad Model on Trad Text)**
    *   **Input:** GSD Traditional Text.
    *   **Model:** `traditional-chinese`.
    *   **Evaluation:** GSD Traditional Gold.
*   **Phase 2: The Intercorp Pipeline (Trad Model on Simp Text)**
    *   **Input:** GSDSimp Text.
    *   **Workflow:** Convert Simplified to Traditional using OpenCC (`s2t`) → Parse with `traditional-chinese` model → Map the generated tokens back to Simplified characters.
    *   **Evaluation:** GSDSimp Gold.
*   **Phase 3: Baseline Simp (Simp Model on Simp Text)**
    *   **Input:** GSDSimp Text.
    *   **Model:** `chinese`.
    *   **Evaluation:** GSDSimp Gold.
*   **Phase 4: Reverse Pipeline (Simp Model on Trad Text)**
    *   **Input:** GSD Traditional Text.
    *   **Workflow:** Convert Traditional to Simplified using OpenCC (`t2s`) → Parse with `chinese` model → Map the generated tokens back to Traditional characters.
    *   **Evaluation:** GSD Traditional Gold.

## Results

| Test Phase | LAS | MLAS | BLEX |
| :--- | :--- | :--- | :--- |
| **Phase 1: Baseline Trad** | 71.14 | 63.69 | 75.74 |
| **Phase 2: Intercorp Pipeline (Trad Model on Simp Text)** | **71.02** | **63.45** | **75.67** |
| **Phase 3: Baseline Simp (Simp Model on Simp Text)** | 70.29 | 62.59 | 74.77 |
| **Phase 4: Reverse Pipeline (Simp Model on Trad Text)** | 70.25 | 62.61 | 74.78 |

*(Tests conducted on the `zh_gsd-ud-test` and `zh_gsdsimp-ud-test` splits).*

## Conclusions & Best Practices

### 1. What works best for Simplified original text?
**Converting to Traditional text and using the `traditional-chinese` model is significantly better than using the native Simplified model.**

When dealing with Simplified original text:
*   Running it through the native `chinese` model (Phase 3) yields an LAS of **70.29**.
*   Converting it via OpenCC (`s2t`) and parsing it with the `traditional-chinese` model (Phase 2) yields an LAS of **71.02**.

This confirms that the `traditional-chinese` model is fundamentally stronger (likely due to higher quality training data or treebank annotations). **The best approach for parsing Simplified Chinese is to map it to Traditional, parse it, and map it back.**

### 2. How does the Traditional model perform on converted Simplified text?
**The performance degradation is practically negligible.** 

When the Traditional model parses native Traditional text (Phase 1), it achieves a 71.14 LAS. When it parses OpenCC-converted Simplified text (Phase 2), it achieves a 71.02 LAS. 

This drop of merely **0.12 LAS points** proves that OpenCC's `s2t` conversion is extremely robust and does not disrupt the syntactic structure or tokenization expectations of the Trankit parser.
