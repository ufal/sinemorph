# ==============================================================================
# Sinemorph Pinyin Extraction & Evaluation Pipeline Makefile
# ==============================================================================

PYTHON ?= python

# Inputs
INPUT_SINEMORPH := ../sinemorph-0.5.tsv
DATA_CEDICT := ../data/raw/cedict/cedict_ts.u8
DATA_MOEDICT := ../data/interim/moedict.tsv

# Directories
OUTPUT_DIR := output
SCRIPTS_DIR := scripts

# File Targets
CEDICT_DATASET := $(OUTPUT_DIR)/sinemorph_0.5_cedict.tsv
CEDICT_SAMPLES := $(OUTPUT_DIR)/cedict_eval_samples.tsv

MOEDICT_DATASET := $(OUTPUT_DIR)/sinemorph_0.5_moedict.tsv
MOEDICT_SAMPLES := $(OUTPUT_DIR)/moedict_eval_samples.tsv
BOTH_SAMPLES := $(OUTPUT_DIR)/both_dicts_eval_samples.tsv

LLM_DATASET := $(OUTPUT_DIR)/sinemorph_0.6_final.tsv
FINAL_ROOT_DATASET := ../sinemorph-0.6.tsv
LLM_PROMPTS := $(OUTPUT_DIR)/llm_prompts.jsonl
LLM_SAMPLES := $(OUTPUT_DIR)/llm_eval_samples.tsv
CATEGORIES_FILE := ChatGPT\ Acceptable\ Categories\ ABCDEF.txt
LLM_CACHE := $(OUTPUT_DIR)/llm_predictions_cache.json

.PHONY: all cedict sample-cedict moedict sample-moedict sample-both llm sample-llm phrase-filter pos-enrich update-frequencies prompts clean

# Run entire end-to-end pipeline
all: cedict sample-cedict moedict sample-moedict sample-both llm sample-llm pos-enrich
	@echo "=== Sinemorph Pinyin Extraction Pipeline Completed Successfully ==="

# Step 1: CEDICT Pinyin Extraction
cedict: $(CEDICT_DATASET)

$(CEDICT_DATASET): $(INPUT_SINEMORPH) $(DATA_CEDICT)
	$(PYTHON) $(SCRIPTS_DIR)/extract_cedict.py \
		--sinemorph $(INPUT_SINEMORPH) \
		--cedict $(DATA_CEDICT) \
		--output $(CEDICT_DATASET)

# Step 2: CEDICT Stratified Evaluation Sampling (200 words per length group, CEDICT only)
sample-cedict: $(CEDICT_SAMPLES)

$(CEDICT_SAMPLES): $(CEDICT_DATASET)
	$(PYTHON) $(SCRIPTS_DIR)/sample_eval.py \
		--input $(CEDICT_DATASET) \
		--output $(CEDICT_SAMPLES) \
		--stage CEDICT

# Step 3: Moedict Extraction & Polyphone Merging
moedict: $(MOEDICT_DATASET)

$(MOEDICT_DATASET): $(CEDICT_DATASET) $(DATA_MOEDICT)
	$(PYTHON) $(SCRIPTS_DIR)/extract_moedict.py \
		--cedict-dataset $(CEDICT_DATASET) \
		--moedict $(DATA_MOEDICT) \
		--output $(MOEDICT_DATASET)

# Step 4: Moedict Stratified Evaluation Sampling (Moedict only)
sample-moedict: $(MOEDICT_SAMPLES)

$(MOEDICT_SAMPLES): $(MOEDICT_DATASET)
	$(PYTHON) $(SCRIPTS_DIR)/sample_eval.py \
		--input $(MOEDICT_DATASET) \
		--output $(MOEDICT_SAMPLES) \
		--stage Moedict

# Step 4b: Both Dictionaries Overlap Evaluation Sampling
sample-both: $(BOTH_SAMPLES)

$(BOTH_SAMPLES): $(MOEDICT_DATASET)
	$(PYTHON) $(SCRIPTS_DIR)/sample_eval.py \
		--input $(MOEDICT_DATASET) \
		--output $(BOTH_SAMPLES) \
		--stage Both

# Step 5: Residual Headword Filtering, Sanitization & LLM Population
llm: $(LLM_DATASET)

$(LLM_DATASET): $(MOEDICT_DATASET) $(CATEGORIES_FILE) $(LLM_CACHE)
	$(PYTHON) $(SCRIPTS_DIR)/clean_pinyin_formatting_issues.py \
		--moedict $(MOEDICT_DATASET) \
		--categories "$(CATEGORIES_FILE)" \
		--cache $(LLM_CACHE) \
		--output $(LLM_DATASET)
	$(PYTHON) -c "import shutil; shutil.copy2(r'$(LLM_DATASET)', r'$(FINAL_ROOT_DATASET)')"

# Optional: Generate LLM Prompts jsonl
prompts: $(LLM_PROMPTS)

$(LLM_PROMPTS): $(MOEDICT_DATASET) $(DATA_CEDICT) $(DATA_MOEDICT)
	$(PYTHON) $(SCRIPTS_DIR)/llm_fallback.py \
		--input $(MOEDICT_DATASET) \
		--cedict $(DATA_CEDICT) \
		--moedict $(DATA_MOEDICT) \
		--output $(LLM_DATASET).tmp \
		--prompts $(LLM_PROMPTS)
	$(PYTHON) -c "import os; os.remove('$(LLM_DATASET).tmp') if os.path.exists('$(LLM_DATASET).tmp') else None"

# Step 6: LLM Evaluation Sampling
sample-llm: $(LLM_SAMPLES)

$(LLM_SAMPLES): $(LLM_DATASET)
	$(PYTHON) $(SCRIPTS_DIR)/sample_eval.py \
		--input $(LLM_DATASET) \
		--output $(LLM_SAMPLES) \
		--stage LLM

# Step 7: Phrase & Idiom Filter Extraction
phrase-filter:
	$(PYTHON) $(SCRIPTS_DIR)/extract_phrases_and_idioms.py

# Step 8: Universal Dependencies POS Enrichment & Phrase Sanitation
pos-enrich: phrase-filter
	$(PYTHON) $(SCRIPTS_DIR)/enrich_headword_pos.py --apply

# Step 9: Refresh Corpus Frequencies and UPOS from Re-parsed Treebanks
update-frequencies:
	$(PYTHON) $(SCRIPTS_DIR)/update_corpus_frequencies.py

clean:
	$(PYTHON) -c "import shutil, os; shutil.rmtree(r'$(OUTPUT_DIR)', ignore_errors=True)"
