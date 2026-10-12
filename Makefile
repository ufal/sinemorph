# ==============================================================================
# Sinemorph Project Pipeline
# ==============================================================================
# This Makefile orchestrates the downloading, processing, parsing, and merging 
# of multiple Chinese dictionaries and corpora into a single unified TSV dataset.
# ==============================================================================

# SHELL := bash
PYTHON_SYSTEM := python3
VENV := venv

# Setup virtual environment paths
ifeq ($(OS),Windows_NT)
	VENV_BIN := $(CURDIR)/$(VENV)/Scripts
else
	VENV_BIN := $(CURDIR)/$(VENV)/bin
endif

# Use venv python if it exists, otherwise fallback to system python for venv creation
PYTHON := $(PYTHON_SYSTEM)
ifneq ("$(wildcard $(VENV_BIN)/python*)","")
	PYTHON := $(VENV_BIN)/python
endif

export VENV_BIN
export PYTHON

# ==============================================================================
# Directory Definitions
# ==============================================================================
DATA_RAW := data/raw
DATA_INTERIM := data/interim
DATA_PROCESSED := data/processed
SCRIPTS := scripts

# Shared corpora location (can be overridden)
SHARED_CORPORA_PATH ?= /lnet/work/projects/sinemorph/processed-corpora/
SHARED_LEIPZIG_CONLLU := $(SHARED_CORPORA_PATH)/leipzig/leipzig_tagged_trankit.conllu
SHARED_INTERCORP_CHUNKS := $(SHARED_CORPORA_PATH)/intercorp/chunks

# ==============================================================================
# File Definitions
# ==============================================================================
# Raw files to check
CEDICT := $(DATA_RAW)/cedict/cedict_ts.u8
INTERCORP := $(DATA_PROCESSED)/intercorp/intercorp_pos_frequencies.tsv
INTERCORP_CONLLU := $(DATA_PROCESSED)/intercorp/intercorp_combined.conllu
INTERCORP_CONLLU_REVERTED := $(DATA_PROCESSED)/intercorp/intercorp_combined_reverted.conllu
INTERCORP_CONLLU_SIMPLIFIED := $(DATA_PROCESSED)/intercorp/intercorp_combined_simplified.conllu
LEIPZIG := $(DATA_PROCESSED)/leipzig/leipzig_pos_frequencies.tsv
MOEDICT := $(DATA_RAW)/moedict/moedict.csv
WIKTIONARY := $(DATA_RAW)/wiktionary/zh-extract.jsonl
SINEMORPH_06 := sinemorph-0.6.tsv

# Interim and Processed outputs
UNIFIED_TSV := $(DATA_INTERIM)/unified_lemmas.tsv
UNIFIED_SIMP_TSV := $(DATA_INTERIM)/unified_lemmas_simp_only.tsv
SIGNATURE_SIMP_TSV := $(DATA_INTERIM)/unified_lemmas_simp_only_signature.tsv
BAD_MORPHS := $(DATA_INTERIM)/bad_morphs.txt
FILTERED_TSV := $(DATA_INTERIM)/filtered_unified_lemmas.tsv
CEDICT_FILTERED_TSV := $(DATA_INTERIM)/cedict_proposal_filtered_lemmas.tsv
TREEBANK_FILTERED_TSV := $(DATA_INTERIM)/treebank_filtered_lemmas.tsv
SCORE_FILTERED_TSV := $(DATA_INTERIM)/score_filtered_lemmas.tsv
SIGNATURE_TSV := $(DATA_PROCESSED)/final_lemmas_with_signature.tsv
ANALYSIS_3CHAR := $(DATA_PROCESSED)/3char_words_with_substrings.tsv
CONFIDENCE_LIST := $(DATA_INTERIM)/any_corp_AND_any_dict.tsv
TREEBANK_POS := $(DATA_PROCESSED)/treebank_pos_list.tsv

# CEDICT filter-proposal lists
CEDICT_PROPOSALS_DIR := $(DATA_RAW)/cedict/filter-proposals
CEDICT_PROPOSALS := \
	$(CEDICT_PROPOSALS_DIR)/grep-idiom.tsv \
	$(CEDICT_PROPOSALS_DIR)/grep-literary.tsv \
	$(CEDICT_PROPOSALS_DIR)/grep-numeral.tsv \
	$(CEDICT_PROPOSALS_DIR)/grep-used_in.tsv \
	$(CEDICT_PROPOSALS_DIR)/grep-variant.tsv

# ==============================================================================
# Main Targets
# ==============================================================================
all: init venv data-raw build-unified treebank-pos append-signatures extract-morphemes calculate-similarity generate-disambiguation run-morpheme-analysis

# Python virtual environment setup
$(VENV_BIN)/activate: requirements.txt
	$(PYTHON_SYSTEM) -c "import os, subprocess; subprocess.run(['$(PYTHON_SYSTEM)', '-m', 'venv', '$(VENV)'], check=True) if not os.path.exists('$(VENV)') else print('Venv exists')"
	$(VENV_BIN)/pip install -r requirements.txt
	$(PYTHON_SYSTEM) -c "from pathlib import Path; Path(r'$(VENV_BIN)/activate').touch()"

venv: $(VENV_BIN)/activate

# Download and set up raw data
data-raw: $(VENV_BIN)/activate
	$(MAKE) -C $(DATA_RAW)/cedict all
	$(MAKE) -C $(DATA_RAW)/moedict all
	$(MAKE) -C $(DATA_RAW)/leipzig all
	$(MAKE) -C $(DATA_RAW)/wiktionary all
	$(PYTHON_SYSTEM) -c "import os, subprocess; subprocess.run(['make', '-C', r'$(DATA_RAW)/ud_chinese_gsd', 'all']) if os.path.exists(r'$(DATA_RAW)/ud_chinese_gsd') else print('Warning: ud_chinese_gsd directory not found, skipping.')"

# ==============================================================================
# Pipeline Stage 1: Leipzig NLP Processing
# ==============================================================================
LEIPZIG_SENTENCES := $(DATA_RAW)/leipzig/zho_wikipedia_2018_1M/zho_wikipedia_2018_1M-sentences.txt
LEIPZIG_CLEAN := $(DATA_INTERIM)/leipzig/leipzig_clean_sentences.txt
LEIPZIG_FILTERED := $(DATA_INTERIM)/leipzig/leipzig_filtered.txt
LEIPZIG_CONLLU := $(DATA_PROCESSED)/leipzig/leipzig_tagged_trankit.conllu
LEIPZIG_CONLLU_REVERTED := $(DATA_PROCESSED)/leipzig/leipzig_tagged_trankit_reverted.conllu
LEIPZIG_CONLLU_SIMPLIFIED := $(DATA_PROCESSED)/leipzig/leipzig_tagged_trankit_simplified.conllu

$(LEIPZIG_CLEAN): $(LEIPZIG_SENTENCES)

	$(PYTHON_SYSTEM) -c "import os; os.makedirs('$(DATA_INTERIM)/leipzig', exist_ok=True)"
	$(PYTHON) $(SCRIPTS)/prepare_leipzig_sentences.py --input $(LEIPZIG_SENTENCES) --output $(LEIPZIG_CLEAN)

$(LEIPZIG_FILTERED): $(LEIPZIG_CLEAN)
	$(PYTHON) $(SCRIPTS)/filter_leipzig.py --input $(LEIPZIG_CLEAN) --output $(LEIPZIG_FILTERED)

ifeq (,$(wildcard $(LEIPZIG_CONLLU)))
$(LEIPZIG_CONLLU): $(LEIPZIG_FILTERED)
	$(PYTHON_SYSTEM) -c "import os; os.makedirs('$(DATA_PROCESSED)/leipzig', exist_ok=True)"
	$(PYTHON) $(SCRIPTS)/run_trankit.py --input $(LEIPZIG_FILTERED) --output $(LEIPZIG_CONLLU)
else
$(LEIPZIG_CONLLU):
	@echo "Leipzig CONLLU already exists. Skipping Trankit prerequisites."
endif

$(LEIPZIG_CONLLU_SIMPLIFIED) $(LEIPZIG_CONLLU_REVERTED): $(LEIPZIG_CONLLU)
	$(PYTHON) $(SCRIPTS)/revert_and_simplify_all.py

$(LEIPZIG): $(LEIPZIG_CONLLU_SIMPLIFIED)
	$(PYTHON) $(SCRIPTS)/extract_pos_frequencies.py $(LEIPZIG_CONLLU_SIMPLIFIED) $(LEIPZIG)

# Convenience Phony Targets
prepare-leipzig: $(LEIPZIG_CLEAN)
filter-leipzig: $(LEIPZIG_FILTERED)
tag-leipzig: $(LEIPZIG_CONLLU)
freq-leipzig: $(LEIPZIG)

# ==============================================================================
# Pipeline Stage 1.5: Intercorp NLP Processing
# ==============================================================================
INTERCORP_XML_DIR := $(DATA_RAW)/intercorp/corpus
INTERCORP_CONLLU_DIR := $(DATA_PROCESSED)/intercorp/chunks

# Split subtitles file into chunks of ~500k sentences at text boundaries
split-subtitles:
	$(PYTHON) $(SCRIPTS)/split_subtitles.py

# Run Trankit tagging on the 8 smaller files (skip if conllu already exists)
tag-intercorp:
	$(PYTHON_SYSTEM) -c "import os; os.makedirs('$(INTERCORP_CONLLU_DIR)', exist_ok=True)"
	$(PYTHON_SYSTEM) -c "import subprocess, os; \
		files = ['_SYNDICATE_2017.zh-00.xml', '_SYNDICATE_2018.zh-00.xml', '_SYNDICATE_2019.zh-00.xml', '_SYNDICATE_2020.zh-00.xml', '_SYNDICATE_2021.zh-00.xml', 'jen-ctyri_knihy.zh-00.xml', 'ju-dva_liangy_ryzoveho.zh-00.xml', 'su-manzelky_a_konkubin.zh-00.xml']; \
		for f in files; do \
			input_file = os.path.join(r'$(INTERCORP_XML_DIR)', f); \
			output_file = os.path.join(r'$(INTERCORP_CONLLU_DIR)', f.replace('.xml', '.conllu')); \
			if os.path.exists(output_file); then \
				print('Intercorp CONLLU already exists for {}: {}'.format(f, output_file)); \
			else: \
				print('Processing {}...'.format(f)); \
				subprocess.run(['$(PYTHON)', r'$(SCRIPTS)/run_trankit_intercorp.py', '--input', input_file, '--output', output_file], check=True); \
		done"

$(INTERCORP_CONLLU):
	$(PYTHON) $(SCRIPTS)/combine_conllu.py

# Combine all individual conllu files in data/processed/intercorp/ into a unified conllu
combine-intercorp: $(INTERCORP_CONLLU)

$(INTERCORP_CONLLU_SIMPLIFIED) $(INTERCORP_CONLLU_REVERTED): $(INTERCORP_CONLLU)
	$(PYTHON) $(SCRIPTS)/revert_and_simplify_all.py

$(INTERCORP): $(INTERCORP_CONLLU_SIMPLIFIED)
	$(PYTHON) $(SCRIPTS)/extract_pos_frequencies.py $(INTERCORP_CONLLU_SIMPLIFIED) $(INTERCORP)

freq-intercorp: $(INTERCORP)


# Helper target to ensure directories exist and optionally link to shared corpora
init:
	$(PYTHON_SYSTEM) -c "import os; os.makedirs('$(DATA_INTERIM)', exist_ok=True); os.makedirs('$(DATA_PROCESSED)', exist_ok=True)"
	# Check if shared corpora exist and create symlinks if they do
	@if [ -f "$(SHARED_LEIPZIG_CONLLU)" ] && [ -d "$(SHARED_INTERCORP_CHUNKS)" ]; then \
		echo "Shared corpora found at $(SHARED_CORPORA_PATH). Creating symlinks..."; \
		mkdir -p $(DATA_PROCESSED)/leipzig; \
		mkdir -p $(DATA_PROCESSED)/intercorp; \
		if [ ! -L $(DATA_PROCESSED)/leipzig/leipzig_tagged_trankit.conllu ] || [ ! -e $(DATA_PROCESSED)/leipzig/leipzig_tagged_trankit.conllu ]; then \
			ln -sf $(SHARED_LEIPZIG_CONLLU) $(DATA_PROCESSED)/leipzig/leipzig_tagged_trankit.conllu; \
		fi; \
		if [ ! -L $(DATA_PROCESSED)/intercorp/chunks ] || [ ! -e $(DATA_PROCESSED)/intercorp/chunks ]; then \
			ln -sf $(SHARED_INTERCORP_CHUNKS) $(DATA_PROCESSED)/intercorp/chunks; \
		fi; \
		echo "Symlinks created for Leipzig CONLLU and Intercorp chunks."; \
	else \
		echo "Shared corpora not found at $(SHARED_CORPORA_PATH). Using local processing."; \
	fi

# ==============================================================================
# Pipeline Stage 2: Unified Dataset Generation
# ==============================================================================
# Extract each source format into a standardized interim format
$(DATA_INTERIM)/cedict.tsv: $(CEDICT)
	$(PYTHON) $(SCRIPTS)/extract_cedict.py --input $(CEDICT) --output $@

$(DATA_INTERIM)/intercorp.tsv: $(INTERCORP)
	$(PYTHON) $(SCRIPTS)/extract_intercorp.py --input $(INTERCORP) --output $@

$(DATA_INTERIM)/leipzig.tsv: $(LEIPZIG)
	$(PYTHON) $(SCRIPTS)/extract_leipzig.py --input $(LEIPZIG) --output $@

$(DATA_INTERIM)/moedict.tsv: $(MOEDICT)
	$(PYTHON) $(SCRIPTS)/extract_moedict.py --input $(MOEDICT) --output $@

$(DATA_INTERIM)/wiktionary.tsv: $(WIKTIONARY)
	$(PYTHON) $(SCRIPTS)/extract_wiktionary.py --input $(WIKTIONARY) --output $@

# Build the wide unified lemmas file mapping all data sources
build-unified: $(DATA_INTERIM)/cedict.tsv $(DATA_INTERIM)/intercorp.tsv $(DATA_INTERIM)/leipzig.tsv $(DATA_INTERIM)/moedict.tsv $(DATA_INTERIM)/wiktionary.tsv
	$(PYTHON) $(SCRIPTS)/merge_sources.py \
		--output $(UNIFIED_TSV) \
		--cedict $(DATA_INTERIM)/cedict.tsv \
		--intercorp $(DATA_INTERIM)/intercorp.tsv \
		--leipzig $(DATA_INTERIM)/leipzig.tsv \
		--moedict $(DATA_INTERIM)/moedict.tsv \
		--wiktionary $(DATA_INTERIM)/wiktionary.tsv
	$(PYTHON) $(SCRIPTS)/merge_sources_simplified_only.py \
		--output $(UNIFIED_SIMP_TSV) \
		--cedict $(DATA_INTERIM)/cedict.tsv \
		--intercorp $(DATA_INTERIM)/intercorp.tsv \
		--leipzig $(DATA_INTERIM)/leipzig.tsv \
		--moedict $(DATA_INTERIM)/moedict.tsv \
		--wiktionary $(DATA_INTERIM)/wiktionary.tsv
	$(PYTHON) filtering/append_resource_signature.py \
		--input $(UNIFIED_SIMP_TSV) \
		--output $(SIGNATURE_SIMP_TSV)

# ==============================================================================
# Pipeline Stage 3: Filtering & Validation
# ==============================================================================
# Build Confidence List (Union of Corpora intersected with Intersection of Dictionaries)
$(CONFIDENCE_LIST): build-unified
	$(PYTHON) $(SCRIPTS)/build_confidence_list.py \
		$(DATA_INTERIM)/intercorp.tsv \
		$(DATA_INTERIM)/leipzig.tsv \
		$(DATA_INTERIM)/cedict.tsv \
		$(DATA_INTERIM)/moedict.tsv \
		$@

# Extract 3-character substrings for morphological analysis
threelettersubstrings: $(CONFIDENCE_LIST)
	$(PYTHON) $(SCRIPTS)/substrings_of_3char_words.py --input $(CONFIDENCE_LIST) --output $(ANALYSIS_3CHAR)

# Extract bad morphs from the manually annotated 3-character CSV file
extract-bad-morphs:
	$(PYTHON) $(SCRIPTS)/extract_bad_morphs.py --input "data/raw/error_morph_removal/Tříznaková slova a existence jejich podřetězců jako samostatných slov - new ann. for B..csv" --output $(BAD_MORPHS)

# Filter the unified TSV using bad morphs and baseline score validation
filter-unified: build-unified extract-bad-morphs
	$(PYTHON) $(SCRIPTS)/filter_unified_tsv.py --input $(UNIFIED_TSV) --output $(FILTERED_TSV) --filter-list $(BAD_MORPHS)

# Filter out words listed in the CEDICT filter proposals (idioms, variants, literary, etc.)
cedict-filter: filter-unified
	$(PYTHON) filtering/filter_cedict_proposals.py \
		--input $(FILTERED_TSV) \
		--output $(CEDICT_FILTERED_TSV) \
		--proposals $(CEDICT_PROPOSALS)

# Filter the POS using treebank list
treebank-filter: cedict-filter treebank-pos
	$(PYTHON) filtering/filter_pos_by_treebank.py \
		--treebank $(TREEBANK_POS) \
		--leipzig-freqs data/processed/leipzig/leipzig_pos_frequencies.tsv \
		--intercorp-freqs $(INTERCORP) \
		--input $(CEDICT_FILTERED_TSV) \
		--output $(TREEBANK_FILTERED_TSV)

# Filter the treebank-filtered TSV by calculated score
ml-synthetic: treebank-pos
	$(MAKE) -C filtering/ml_scoring score_synthetic

filter-score: treebank-filter ml-synthetic
	$(PYTHON) filtering/filter_by_score.py --input $(TREEBANK_FILTERED_TSV) --output $(SCORE_FILTERED_TSV) --top-k 50000

# Append final resource signature based on sources present
append-signatures:
	$(PYTHON) filtering/append_resource_signature.py --input $(SCORE_FILTERED_TSV) --output $(SIGNATURE_TSV)

# New filtering commands requested by user
filter-all: filter-score
	@echo "All filtering steps completed. Output written to $(SCORE_FILTERED_TSV)"

filter-except-score: treebank-filter
	@echo "Filtering completed (excluding score filter). Output written to $(TREEBANK_FILTERED_TSV)"

# Extract compound words where constituents also exist as 1-character words
extract-morphemes: ml-score
	$(MAKE) -C data/morphemes extract-morphemes

# Run ML Scorer
ml-score: append-signatures
	$(MAKE) -C filtering/ml_scoring score

# Calculate cosine similarities for used_in_morphs and compound_words
calculate-similarity: extract-morphemes
	$(MAKE) -C data/morphemes calculate-similarity

# Generate unified disambiguation dataset with semantic drift features
generate-disambiguation: calculate-similarity
	$(MAKE) -C data/morphemes generate-dataset

# Run statistical analysis and classification reports on morphemes
run-morpheme-analysis: generate-disambiguation
	$(MAKE) -C data/morphemes run-analysis


# ==============================================================================
# Pipeline Stage 4: Additional Datasets
# ==============================================================================
# Extract POS lists from Treebanks
treebank-pos:

	$(PYTHON) $(SCRIPTS)/extract_treebank_pos.py

# ==============================================================================
# Run Pinyin extraction & evaluation pipeline
pinyin:
	$(MAKE) -C pinyin_extraction all

# ==============================================================================
# Pipeline Stage 5: Release Datasets & Downstream Orchestration
# ==============================================================================
# Update sinemorph-0.6.tsv with newly calculated Leipzig and Intercorp frequencies
update-sinemorph $(SINEMORPH_06): $(LEIPZIG) $(INTERCORP)
	$(MAKE) -C pinyin_extraction update-frequencies

# Master target to run all downstream steps following corpus re-tagging
downstream: $(LEIPZIG) $(DATA_INTERIM)/leipzig.tsv build-unified threelettersubstrings treebank-filter update-sinemorph
	@echo "All downstream processing and sinemorph-0.6 update completed successfully."

# Ingest updated Sinemorph 0.6 dataset, frequencies, and ambiguities into Neo4j
update-neo4j: $(SINEMORPH_06)
	$(PYTHON) neo4j/import_words.py
	$(PYTHON) neo4j/split_ambiguous_words.py
	$(PYTHON) neo4j/split_pos_ambiguous_words.py
	$(PYTHON) neo4j/extract_word_derivation_pairs.py
	$(PYTHON) neo4j/connect_word_derivations.py
	$(PYTHON) neo4j/set_ambiguous_construction.py

# Generate Table 2 and the 8 appendix LaTeX tables for the paper
tables paper-tables: $(SINEMORPH_06) $(UNIFIED_TSV)
	$(PYTHON) scripts/compute_paper_tables.py

clean:
	$(PYTHON_SYSTEM) -c "import shutil, os; [shutil.rmtree(d, ignore_errors=True) for d in [r'$(DATA_INTERIM)', 'cache']]; os.makedirs(r'$(DATA_INTERIM)', exist_ok=True); os.makedirs(r'$(DATA_PROCESSED)', exist_ok=True)"

.PHONY: all data-raw init threelettersubstrings extract-bad-morphs filter-unified cedict-filter treebank-filter filter-score append-signatures filter-all filter-except-score extract-morphemes calculate-similarity clean build-unified prepare-leipzig filter-leipzig tag-leipzig freq-leipzig freq-intercorp treebank-pos split-subtitles tag-intercorp combine-intercorp calculate-coverage pinyin downstream update-sinemorph update-neo4j tables paper-tables

