# Sinemorph Project

A repository for developing a comprehensive word-formation database of Chinese lexemes. The project integrates various Chinese dictionaries and corpora into a single unified format to study frequency, syntax, and morphology.

## Directory Structure

The project is structured following standard data pipeline patterns:

- `data/`
  - `raw/`: External, original source data (e.g., CEDICT, Intercorp, Leipzig, Moedict, Wiktionary, Chinese Treebank). Data here is immutable.
  - `interim/`: Intermediate outputs from scripts (intersections, cleaned text, unified schemas).
  - `processed/`: Final aggregated, computed, or fully analyzed files ready for consumption.
- `filtering/`: Scripts dedicated to refining and filtering the unified data (e.g., filtering out noise, assigning resource signatures).
- `scripts/`: Core Python scripts used in the Makefile pipeline for data extraction, NLP tagging, and merging.
- `input_lemmasets/`: Manually verified or external list inputs used for analysis.
- `cache/`: Temporary caching for intermediate intensive tasks.

## The Data Pipeline

The pipeline processes multiple raw data sources and standardizes them into a single `unified_lemmas.tsv`. It follows these general steps:

1. **Source Extraction**: Raw data from dictionaries (CEDICT, Moedict, Wiktionary) and corpora (Intercorp, Leipzig) is parsed into standardized interim TSV files.
2. **NLP Tagging (Leipzig & Intercorp)**: Both the Leipzig and Intercorp corpora are processed and run through the `Trankit` NLP pipeline to generate POS tags and frequency counts.
3. **Merging**: Interim TSV files are merged into `unified_lemmas.tsv`.
4. **Filtering & Confidence Building**: The merged file is filtered based on substring anomalies, bad morphs, and length constraints. A "Confidence List" is created based on words appearing in multiple sources.
5. **Treebank POS Extraction**: Generates reference POS lists from Chinese Treebank (CTB) and Universal Dependencies GSD.
6. **Resource Signatures**: Final scripts append signatures indicating exactly which sources a lemma appears in.

## Data Artifacts

The project generates several intermediate and final data files.

### Standardized Source TSVs (`data/interim/`)
These files contain lemmas extracted from raw sources into a uniform schema (Lemma, Pinyin, POS, Definition, etc.):
- `cedict.tsv`: Data from CC-CEDICT.
- `moedict.tsv`: Data from Moedict (revised edition).
- `wiktionary.tsv`: Data from Wiktionary (extracted via `zh-extract.jsonl`).
- `leipzig.tsv`: Word frequencies and POS tags derived from the Leipzig Wikipedia corpus.
- `intercorp.tsv`: Word frequencies and POS tags derived from the Trankit-tagged Intercorp subtitles and books corpus.

### Unified & Filtered Datasets (`data/interim/` & `data/processed/`)
- `unified_lemmas.tsv`: The primary wide-schema table merging all sources.
- `any_corp_AND_any_dict.tsv`: The "Confidence List" – lemmas appearing in at least one corpus AND one dictionary.
- `bad_morphs.txt`: A list of potentially invalid morphological components identified during analysis.
- `filtered_unified_lemmas.tsv`: The unified dataset after removing noise and bad morphs.
- `final_lemmas_with_signature.tsv`: The final project output, including resource signatures (e.g., `cMiL`).

### Analysis & Reference (`data/processed/`)
- `3char_words_with_substrings.tsv`: Detailed analysis of 3-character words and their constituent parts.
- `treebank_pos_list.tsv`: Reference POS tags extracted from CTB and GSD treebanks.

## Makefile Targets

A unified `Makefile` orchestrates the entire pipeline.

### Main Targets
- `make all`: Initializes the environment, downloads/extracts raw data, and builds the unified lemma list.
- `make clean`: Removes all generated files in `data/interim/` and `data/processed/`.
- `make venv`: Sets up the Python virtual environment and installs dependencies.

### Leipzig Pipeline
- `make prepare-leipzig`: Extracts and cleans sentences from the raw Leipzig corpus.
- `make filter-leipzig`: Filters the cleaned Leipzig sentences.
- `make tag-leipzig`: Runs Trankit on the sentences to produce a CoNLL-U file.
- `make freq-leipzig`: Extracts Word/POS frequencies from the simplified CoNLL-U file (`leipzig_tagged_trankit_simplified.conllu`).

### Intercorp Pipeline
- `make split-subtitles`: Splits raw subtitles XML files into chunks.
- `make tag-intercorp`: Runs Trankit tagging on XML files to produce CoNLL-U chunks.
- `make combine-intercorp`: Combines individual CoNLL-U chunks into a single unified `intercorp_combined.conllu` file.
- `make freq-intercorp`: Extracts Word/POS frequencies from the simplified combined CoNLL-U file (`intercorp_combined_simplified.conllu`) to `intercorp_pos_frequencies.tsv`.


### Aggregation Pipeline
- `make build-unified`: Extracts all raw sources to standardized interim TSVs and merges them into `unified_lemmas.tsv`.
- `make extract-bad-morphs`: Generates a list of bad morphs by analyzing 3-character substrings against the confidence list.
- `make filter-unified`: Filters the `unified_lemmas.tsv` using the bad morphs list and other constraints.
- `make filter-score`: Filters the `filtered_unified_lemmas.tsv` based on computed relevance scores.
- `make append-signatures`: Appends a character signature (e.g. `cMiL`) denoting origin sources to generate the final TSV.
- `make treebank-pos`: Extracts and normalizes POS lists from the Chinese Treebank (CTB) and GSD treebanks.

## Scripts Overview

### Core Extraction & Merging (`scripts/`)
- `extract_source.py`: Parses specific raw datasets (cedict, wiktionary, etc.) into uniform TSV schemas.
- `merge_sources.py`: Merges individual standardized TSVs into a single, wide unified schema.
- `build_confidence_list.py`: Generates a high-confidence list of lemmas found in both a corpus and a dictionary.

### NLP & Corpus Processing (`scripts/`)
- `prepare_leipzig_sentences.py`: Cleans raw Leipzig corpus files by stripping metadata and formatting sentences.
- `filter_leipzig.py`: Filters cleaned sentences based on character set validation and length constraints.
- `run_trankit.py`: Executes the Trankit pipeline (with GPU support) to perform POS tagging on text corpora.
- `run_trankit_intercorp.py`: Tagging script specifically tailored for streaming XML subtitles in the Intercorp corpus array.
- `extract_pos_frequencies.py`: Parses CoNLL-U files to extract frequencies grouped by Part-Of-Speech.
- `split_subtitles.py`: Helper script to partition large XML files into chunks.
- `combine_conllu.py`: Alphabetically merges CoNLL-U file chunks into a single combined CoNLL-U file.
- `combine_chunks.py`: Helper script to merge processed chunk CoNLL-U files.


### Filtering & Refinement (`filtering/` and `scripts/`)
- `substrings_of_3char_words.py`: Analyzes 3-character words in the confidence list to find frequent substrings.
- `extract_bad_morphs.py`: Identifies "bad morphs" from the substring analysis to help filter out noise.
- `filter_unified_tsv.py`: Applies the bad morph list to remove noisy or incorrect entries from the unified dataset.
- `filtering/filter_cedict_proposals.py`: Refines the dataset by applying specific filter-proposal lists from CEDICT (idioms, variants, etc.).
- `filtering/filter_pos_by_treebank.py`: Cross-references POS tags against treebank data to ensure validity.
- `filtering/filter_by_score.py`: Final scoring filter to keep only high-relevance lemmas.
- `filtering/append_resource_signature.py`: Calculates and appends a character signature (e.g. `cMiL`) denoting the origin sources of each lemma.

### Miscellaneous (`scripts/`)
- `extract_treebank_pos.py`: Extracts and normalizes POS lists from the Chinese Treebank (CTB) and GSD treebanks.
- `extract_used_in_morphs.py`: Extracts morphological relations from specialized CEDICT "used in" lists.

## Getting Started

1. Ensure you have Python installed.
2. Run `make venv` to install the requirements.
3. Run `make build-unified` or `make filter-unified` to generate the datasets.