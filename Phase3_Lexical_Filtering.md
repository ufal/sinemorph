# Phase 3: Lexical Filtering & Disambiguation

This phase contains the logic for refining the massive, noisy list of raw lemmas extracted from the corpus into a clean, high-confidence morphological dictionary. Because automated parsers (like Trankit) often hallucinate lemmas, chunk words incorrectly, or extract garbage strings (like foreign text, punctuation, or OCR errors), we must rigorously filter the extraction before it becomes the final `nodes.tsv` and `edges.tsv` graph.

---

## The Filtering Pipeline Rationale

The filtering pipeline applies a funnel approach: we start with millions of unique tokens extracted from Intercorp and Leipzig, and progressively disqualify tokens that do not meet strict linguistic, morphological, and statistical criteria.

### 1. Wiktionary Tag & Bad Morph Filtering (`filter_unified_tsv.py`)
In addition to a manual bad morph list, the pipeline leverages the rich semantic metadata from Wiktionary. Any lemma that contains specific Wiktionary tags (e.g., `colloquial`, `archaic`, `slang`, `obsolete`, `dialectal`, `vulgar`, `historical`) is automatically discarded. This ensures that the final morphological graph strictly models the core, standard lexicon.

### 2. Exclusion Blocklists (`filter_cedict_proposals.py`)
Even if a word is real (and thus scores highly), it might not belong in our core morphological dictionary. We maintain explicit TSV blocklists to filter out specific subsets of the Chinese lexicon:
*   **Idioms (Chengyu):** Highly restricted 4-character idioms that do not undergo standard morphological derivation.
*   **Variants & Literary:** Archaic or highly variant characters that muddy the relationships between standard modern lemmas.
*   **Numerals:** To prevent infinite graph nodes (e.g., 三十三, 三十四...).

This script dynamically converts the traditional proposal lists to **Simplified Chinese** to match the dataset's primary key before sweeping the TSV.

### 3. POS Tag Disambiguation & Frequency Pruning (`filter_pos_by_treebank.py`)
Because Trankit outputs Universal Dependency (UPOS) tags but our frequency extraction inevitably captures anomalous or hallucinatory tags, this script applies a dual-layer filter to the POS distributions:
*   **Treebank Cross-Referencing:** The parser might occasionally tag `貓` (cat) as a VERB in a highly anomalous sentence. To combat this, the script cross-references the extracted POS tags against a whitelist of valid POS tags for that specific word in standard Chinese Treebanks (CTB). Theoretically impossible tags are instantly dropped.
*   **The 10% Frequency Threshold:** Even if a word is not explicitly mapped in the treebank, it is subject to a strict statistical constraint. The script calculates the total frequency of all POS tags for a given word in a corpus. Any specific POS tag that accounts for less than 10% of that word's total frequency is considered a parser anomaly (or a statistically insignificant morphological edge-case) and is dropped. 

After applying both filters, the total frequencies are mathematically recalculated to reflect only the valid morphological roles.

### 4. Statistical Confidence Scoring (`filter_by_score.py`)
NLP parsers generate a lot of "one-off" errors (e.g., mis-tokenizing `Lockedroom` as a Chinese noun). To combat this and transition to a high-precision architecture, we replaced our previous heuristic scoring with **Strategy F (Scaled Composite Rank)** derived from our Machine Learning annotator.

**The Scoring Rules:**
*   **Predicted Score:** We ingest the baseline validity score (`predicted_score`) output by the Synthetic ML Annotator models for each lemma.
*   **Corpus Frequency (Logarithmic):** We add `log10(1 + corpus_frequency)` based on total appearances in Intercorp and Leipzig. Logarithmic scaling ensures that the difference between 1 and 10 occurrences provides a meaningful boost, while massive frequencies (e.g., 10,000 vs 100,000) merely reflect commonality without heavily skewing the ranking.
*   **Composite Formula:** The final score is calculated as `combined_rank = predicted_score + log10(1 + frequency)`.

**Hard Disqualifications:**
*   **Non-Han Characters:** Any lemma that contains a non-Han character (e.g., English, numbers, Cyrillic) is instantly dropped via the `^\p{Han}+$` regex. We are building a Chinese morphological graph, so mixed-script tokens are considered noise.
*   **Length:** Words longer than 5 characters are dropped. True Chinese morphological roots and standard compounds rarely exceed 4-5 characters. Anything longer is usually an un-split phrase (a parser tokenization error).
*   **Bound Forms:** Lemmas strictly defined as `(bound form)` in CEDICT are dropped, as they cannot stand alone as independent nodes in our morphological graph.
*   **Phrase Probability:** Any lemma flagged by the ML model as highly likely to be a phrase or conversational fragment (`phrase_probability >= 0.5`) is strictly discarded.
*   **Thresholding & Top-K Slicing:** Lemmas failing to meet a minimum `combined_rank` threshold are dropped. The remaining lemmas are then sorted by rank in descending order, and the pipeline extracts only the top K (e.g., 50,000) to balance corpus coverage against morphological purity.

### 5. Machine Learning Lexical Scoring (`train_synthetic_ml_scorer.py`)
While the previous steps utilize strict heuristics, this step introduces a supervised learning approach using a combination of regression and classification.
*   **Feature Extraction:** It calculates over 20 morphosyntactic features for every word anchored on its **Simplified** key, such as length, corpus dispersion, polyfunctionality (POS entropy), dictionary backing, and structural particles.
*   **Prediction:** Through 5-Fold Cross Validation, it trains a classifier and a regressor, applying the learned models across the entire `unified_lemmas.tsv` to assign a predicted validity score (1-10) and a Phrase Probability to all ~490,000 extractions.
*   *For a detailed breakdown of the model's performance and feature importances, see `filtering/ml_scoring/README.md`.*

### 6. Finalizing the Graph (`append_resource_signature.py`)
Once the dataset is fully filtered and scored, this script generates a `resource_signature` (e.g., marking which dictionaries and corpora validate the lemma). This signature, alongside the ML predicted scores, becomes a permanent metadata field in the final `nodes.tsv`, allowing end-users to filter the graph based on their own confidence thresholds.
