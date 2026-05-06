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
2. **NLP Tagging (Leipzig)**: The Leipzig corpus is cleaned, filtered, and run through the `Trankit` NLP pipeline to generate POS tags and frequency counts.
3. **Merging**: Interim TSV files are merged into `unified_lemmas.tsv`.
4. **Filtering & Confidence Building**: The merged file is filtered based on substring anomalies, bad morphs, and length constraints. A "Confidence List" is created based on words appearing in multiple sources.
5. **Resource Signatures**: Final scripts append signatures indicating exactly which sources a lemma appears in.
6. **Treebank POS Extraction**: Generates reference POS lists from Chinese Treebank (CTB) and Universal Dependencies GSD.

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
- `make freq-leipzig`: Extracts Word/POS frequencies from the CoNLL-U file.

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

### NLP & Analysis (`scripts/`)
- `run_trankit.py`: Executes the Trankit pipeline (with GPU support) to perform POS tagging on text corpora.
- `extract_pos_frequencies.py`: Parses CoNLL-U files to extract frequencies grouped by Part-Of-Speech.
- `extract_treebank_pos.py`: Extracts and normalizes POS lists from the Chinese Treebank (CTB) and GSD treebanks.

### Filtering & Quality Control (`scripts/` and `filtering/`)
- `substrings_of_3char_words.py`: Analyzes 3-character words to find common potentially invalid morphological substrings.
- `extract_bad_morphs.py`: Parses the substring analysis to output a definitive list of bad morphs.
- `filter_unified_tsv.py`: Applies the bad morph list to remove noisy entries from the unified dataset.
- `filtering/append_resource_signature.py`: Calculates and appends a character signature denoting the origin sources of each lemma.

## Getting Started

1. Ensure you have Python installed.
2. Run `make venv` to install the requirements.
3. Run `make build-unified` or `make filter-unified` to generate the datasets.