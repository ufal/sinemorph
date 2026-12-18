# Sinemorph: Chinese Morphological Graph Pipeline

Sinemorph is an advanced data pipeline designed to construct a comprehensive, high-confidence word-formation database (morphological graph) of Chinese lexemes. It extracts millions of raw tokens from dictionaries (CEDICT, Moedict, Wiktionary) and massive text corpora (Intercorp, Leipzig), subjects them to deep linguistic parsing, and mathematically filters them to produce a clean, disambiguated morphological network.

Because this project processes gigabytes of text using computationally intensive deep learning models across High-Performance Computing (HPC) clusters, the architecture is highly modular and strictly engineered for memory efficiency, reproducibility, and script-robustness (Traditional vs. Simplified Chinese).

---

## Architectural Overview

To understand the specific rationale, algorithms, and technical challenges overcome in each phase of the project, the documentation is divided into specialized modular files in the root directory:

### 1. [Phase 1: Corpus Processing (Intercorp & Leipzig)](Phase1_Corpus_Processing.md)
**From Raw Corpora to Annotated Dependency Trees.**
This module explains how we handle gigabyte-scale XML files, why we split them into chunks, and how we run the Trankit XLM-R parser efficiently on Slurm GPU clusters. 
*   **Key Insight:** Explains our "Dual-Format Architecture" and how we use OpenCC on the fly to parse Simplified text using the superior `traditional-chinese` model without losing the original simplified character mappings.

### 2. [Phase 2: Building the Unified Schema](Phase2_Unified_Schema.md)
**Fusing Empirical Corpus Data with Standard Dictionaries.**
This module explains how we mathematically join our extracted corpus POS frequencies with raw definition datasets from CEDICT, Moedict, and Wiktionary into a single massive wide-table.
*   **Key Insight:** Details the complex normalization logic (Wiktionary JSONL extraction, Pinyin normalization, Corpus pre-filtering) and the Multi-Way Join algorithms (using Composite Keys to resolve dictionary collisions and "Pinyin gaps").

### 3. [Phase 3: Lexical Filtering & Disambiguation](Phase3_Lexical_Filtering.md)
**From Noisy Extractions to a Clean Morphological Graph.**
NLP parsers hallucinate and extract garbage. This module details the mathematical funnel we use to drop invalid lemmas.
*   **Key Insight:** Explains our composite scoring algorithm (dictionary backing + log10 frequency + dispersion bonuses), treebank POS tag validation, and the explicit blocklists used to ensure only genuine, morphologically active Chinese roots make it into the final `nodes.tsv`.

### 4. [Phase 4: Cross-Script Evaluation](Phase4_Evaluation.md)
**The Empirical Benchmark.**
This file details the custom testing framework we built to evaluate Trankit's cross-script robustness against CoNLL18 strict UD benchmarks.
*   **Key Insight:** Proves empirically that our pipeline architecture—converting Simplified text to Traditional, parsing it, and mapping the tokens back to Simplified—loses virtually zero accuracy (0.12 LAS drop) and significantly outperforms native Simplified parsers.

---

## The Data Flow Lifecycle

If you are executing the pipeline from scratch via the `Makefile`, the data flows through these sequential states:

1. **Source Extraction (`data/raw/` $\rightarrow$ `data/interim/`)**
   Raw XMLs and dictionaries are downloaded. Dictionaries are immediately flattened into standardized schema TSV files. Corpora (like Intercorp Subtitles) are strictly chunked to prevent OOM errors.
2. **Deep Parsing (The Cluster Phase)**
   The text chunks are streamed through Trankit. Incoming Simplified text is converted to Traditional mid-stream to leverage better model weights. The output is a series of parsed CoNLL-U blocks.
3. **Dual-Script Reconstruction**
   The generated CoNLL-U blocks are mapped character-by-character back to their original Simplified source texts, yielding two parallel datasets: `_reverted` (Traditional) and `_simplified` (Simplified).
4. **Aggregation & Feature Mining**
   The chunks are unified. Scripts sweep the massive `intercorp_combined.conllu` to extract raw morphological frequencies, POS distributions, and document-level metadata.
5. **The Filtering Funnel**
   The extracted frequencies are merged with the dictionary TSVs into a `unified_lemmas.tsv`. This massive, noisy list is sequentially passed through the tag filters, blocklists, POS constraints, and scoring algorithms.
6. **Final Output (`data/processed/`)**
   The surviving high-confidence lemmas are assigned a `resource_signature` (e.g., `cMiL` denoting CEDICT + Moedict + Intercorp + Leipzig) and exported as the final, clean morphological graph.

---

## Quick Start (Makefile)

The entire pipeline is orchestrated via a unified `Makefile`.

*   `make venv`: Initializes the Python environment.
*   `make build-unified`: Runs the extraction and aggregation phases to build the initial noisy TSV.
*   `make filter-all`: Runs all filtering steps (Wiktionary tags, bad morphs, blocklists, POS constraints, and score thresholding).
*   `make filter-except-score`: Runs the entire filtering funnel except for the final score thresholding.
*   `make append-signatures`: Runs all filtering steps and appends the final resource signatures to output the final morphological graph.
*   `make calculate-coverage`: Analyzes the generated simplified schema and outputs a Markdown table showing the pairwise percentage overlap of all dictionaries and corpora.
*   *(Note: Processing the full Intercorp corpus via `make tag-intercorp` requires access to an HPC GPU cluster and is meant to be executed via `scripts/run_trankit_array.sh`).*


## License 

This repository contains data and software. Each is covered by a different license:
- All the source code is under MIT license
- All the data is under CC-BY-NC license
