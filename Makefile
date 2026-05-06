SHELL := bash
PYTHON_SYSTEM := python
VENV := venv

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

# Directories
DATA_RAW := data/raw
DATA_INTERIM := data/interim
DATA_PROCESSED := data/processed
SCRIPTS := scripts

# Raw files to check
CEDICT := $(DATA_RAW)/cedict/cedict_ts.u8
INTERCORP := $(DATA_RAW)/intercorp/freqlists_downloaded_from_KonText/InterCorp_v16ud_100k.csv
LEIPZIG := $(DATA_PROCESSED)/leipzig/leipzig_pos_frequencies.tsv
MOEDICT := $(DATA_RAW)/moedict/moedict.csv
WIKTIONARY := $(DATA_RAW)/wiktionary/zh-extract.jsonl
# Interim outputs
UNIFIED_TSV := $(DATA_INTERIM)/unified_lemmas.tsv
BAD_MORPHS := $(DATA_INTERIM)/bad_morphs.txt
FILTERED_TSV := $(DATA_INTERIM)/filtered_unified_lemmas.tsv
ANALYSIS_3CHAR := $(DATA_PROCESSED)/3char_words_with_substrings.tsv
CONFIDENCE_LIST := $(DATA_INTERIM)/any_corp_AND_any_dict.tsv

all: init venv data-raw build-unified

$(VENV_BIN)/activate: requirements.txt
	$(PYTHON_SYSTEM) -c "import os, subprocess; subprocess.run(['$(PYTHON_SYSTEM)', '-m', 'venv', '$(VENV)'], check=True) if not os.path.exists('$(VENV)') else print('Venv exists')"
	$(VENV_BIN)/pip install -r requirements.txt
	touch $(VENV_BIN)/activate

venv: $(VENV_BIN)/activate

data-raw: $(VENV_BIN)/activate
	$(MAKE) -C $(DATA_RAW)/cedict all
	$(MAKE) -C $(DATA_RAW)/moedict all
	$(MAKE) -C $(DATA_RAW)/leipzig all
	$(MAKE) -C $(DATA_RAW)/wiktionary all

# Leipzig Pipeline
LEIPZIG_SENTENCES := $(DATA_RAW)/leipzig/zho_wikipedia_2018_1M/zho_wikipedia_2018_1M-sentences.txt
LEIPZIG_CLEAN := $(DATA_INTERIM)/leipzig/leipzig_clean_sentences.txt
LEIPZIG_FILTERED := $(DATA_INTERIM)/leipzig/leipzig_filtered.txt
LEIPZIG_CONLLU := $(DATA_PROCESSED)/leipzig/leipzig_tagged_trankit.conllu

prepare-leipzig: init venv
	$(PYTHON_SYSTEM) -c "import os; os.makedirs('$(DATA_INTERIM)/leipzig', exist_ok=True)"
	$(PYTHON) $(SCRIPTS)/prepare_leipzig_sentences.py --input $(LEIPZIG_SENTENCES) --output $(LEIPZIG_CLEAN)

filter-leipzig: prepare-leipzig
	$(PYTHON) $(SCRIPTS)/filter_leipzig.py --input $(LEIPZIG_CLEAN) --output $(LEIPZIG_FILTERED)

tag-leipzig: filter-leipzig
	$(PYTHON_SYSTEM) -c "import os; os.makedirs('$(DATA_PROCESSED)/leipzig', exist_ok=True)"
	$(PYTHON) $(SCRIPTS)/run_trankit.py --input $(LEIPZIG_FILTERED) --output $(LEIPZIG_CONLLU)

freq-leipzig: tag-leipzig
	$(PYTHON) $(SCRIPTS)/extract_pos_frequencies.py $(LEIPZIG_CONLLU) $(LEIPZIG)

init:
	$(PYTHON_SYSTEM) -c "import os; os.makedirs('$(DATA_INTERIM)', exist_ok=True); os.makedirs('$(DATA_PROCESSED)', exist_ok=True)"

# 1. Extract sources individually
$(DATA_INTERIM)/cedict.tsv: $(CEDICT) init
	$(PYTHON) $(SCRIPTS)/extract_source.py --source cedict --input $(CEDICT) --output $@

$(DATA_INTERIM)/intercorp.tsv: $(INTERCORP) init
	$(PYTHON) $(SCRIPTS)/extract_source.py --source intercorp --input $(INTERCORP) --output $@

$(DATA_INTERIM)/leipzig.tsv: $(LEIPZIG) init
	$(PYTHON) $(SCRIPTS)/extract_source.py --source leipzig --input $(LEIPZIG) --output $@

$(DATA_INTERIM)/moedict.tsv: $(MOEDICT) init
	$(PYTHON) $(SCRIPTS)/extract_source.py --source moedict --input $(MOEDICT) --output $@

$(DATA_INTERIM)/wiktionary.tsv: $(WIKTIONARY) init
	$(PYTHON) $(SCRIPTS)/extract_source.py --source wiktionary --input $(WIKTIONARY) --output $@

# 2. Build wide unified lemmas (with polyphone/proper noun protection)
build-unified: $(DATA_INTERIM)/cedict.tsv $(DATA_INTERIM)/intercorp.tsv $(DATA_INTERIM)/leipzig.tsv $(DATA_INTERIM)/moedict.tsv $(DATA_INTERIM)/wiktionary.tsv
	$(PYTHON) $(SCRIPTS)/merge_sources.py \
		--output $(UNIFIED_TSV) \
		--cedict $(DATA_INTERIM)/cedict.tsv \
		--intercorp $(DATA_INTERIM)/intercorp.tsv \
		--leipzig $(DATA_INTERIM)/leipzig.tsv \
		--moedict $(DATA_INTERIM)/moedict.tsv \
		--wiktionary $(DATA_INTERIM)/wiktionary.tsv

# 3. Build Confidence List (Union of Corpora intersected with Intersection of Dictionaries)
$(CONFIDENCE_LIST): build-unified
	$(PYTHON) $(SCRIPTS)/build_confidence_list.py \
		$(DATA_INTERIM)/intercorp.tsv \
		$(DATA_INTERIM)/leipzig.tsv \
		$(DATA_INTERIM)/cedict.tsv \
		$(DATA_INTERIM)/moedict.tsv \
		$@

# 4. Extract 3-character substrings for analysis
threelettersubstrings: $(CONFIDENCE_LIST)
	$(PYTHON) $(SCRIPTS)/substrings_of_3char_words.py < $(CONFIDENCE_LIST) > $(ANALYSIS_3CHAR)

# 5. Extract bad morphs from 3-character analysis
extract-bad-morphs: threelettersubstrings
	$(PYTHON) $(SCRIPTS)/extract_bad_morphs.py --input $(ANALYSIS_3CHAR) --output $(BAD_MORPHS)

# 6. Filter the unified TSV (Length < 6, CEDICT 'used in' check, and Bad Morphs list)
filter-unified: extract-bad-morphs
	$(PYTHON) $(SCRIPTS)/filter_unified_tsv.py --input $(UNIFIED_TSV) --output $(FILTERED_TSV) --filter-list $(BAD_MORPHS)

# Clean up
clean:
	rm -rf $(DATA_INTERIM)/* $(DATA_PROCESSED)/* cache/

.PHONY: all data-raw init threelettersubstrings extract-bad-morphs filter-unified clean build-unified
