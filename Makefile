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
INTERCORP := $(DATA_RAW)/intercorp/intercorp.tsv
LEIPZIG := $(DATA_RAW)/leipzig/leipzig.tsv
MOEDICT := $(DATA_RAW)/moedict/moedict.csv
WIKTIONARY := $(DATA_RAW)/wiktionary/zh-extract.jsonl
ANNOTATION := $(DATA_RAW)/error_morph_removal/Tříznaková slova a existence jejich podřetězců jako samostatných slov - THE annotation.tsv

# Interim outputs
UNIFIED_TSV := $(DATA_INTERIM)/unified_lemmas.tsv
MERGED_TSV := $(DATA_INTERIM)/merged_unified_lemmas.tsv
FILTER_MORPHS := $(DATA_INTERIM)/filter_morphs.txt
FILTERED_TSV := $(DATA_INTERIM)/filtered_unified_lemmas.tsv

all: init venv data-raw build-unified merge-unified extract-b-chars filter-unified intersections threelettersubstrings

venv:
	$(PYTHON_SYSTEM) -m venv $(VENV)
	$(VENV_BIN)/pip install -r requirements.txt

data-raw: venv
	$(MAKE) -C $(DATA_RAW)/cedict all
	$(MAKE) -C $(DATA_RAW)/moedict all
	$(MAKE) -C $(DATA_RAW)/leipzig all
	$(MAKE) -C $(DATA_RAW)/intercorp csv2tsv
	$(MAKE) -C $(DATA_RAW)/wiktionary all

init:
	$(PYTHON_SYSTEM) -c "import os; os.makedirs('$(DATA_INTERIM)', exist_ok=True); os.makedirs('$(DATA_PROCESSED)', exist_ok=True)"

# 1. Build unified lemmas
build-unified: init
	$(PYTHON) $(SCRIPTS)/build_unified_tsv.py \
		--output $(UNIFIED_TSV) \
		--cedict $(CEDICT) \
		--intercorp $(INTERCORP) \
		--leipzig $(LEIPZIG) \
		--moedict $(MOEDICT) \
		--wiktionary $(WIKTIONARY)

# 2. Merge duplicate rows
merge-unified: init build-unified
	$(PYTHON) $(SCRIPTS)/merge_rows.py --input $(UNIFIED_TSV) --output $(MERGED_TSV)

# 3. Extract problematic B characters
extract-b-chars: init
	$(PYTHON) $(SCRIPTS)/extract_b_chars.py --input "$(ANNOTATION)" --output $(FILTER_MORPHS)

# 4. Filter out bad rows from the unified TSV
filter-unified: init extract-b-chars build-unified
	$(PYTHON) $(SCRIPTS)/filter_unified_tsv.py --input $(UNIFIED_TSV) --output $(FILTERED_TSV) --filter-list $(FILTER_MORPHS)

# 5. Intersections steps
intersections: init
	wc -l $(DATA_RAW)/*/*tsv || true
	bash $(SCRIPTS)/intersect_1st_col.sh $(DATA_RAW)/cedict/cedict.tsv $(DATA_RAW)/moedict/moedict.tsv > $(DATA_INTERIM)/intersection-cedict-moedict.tsv
	bash $(SCRIPTS)/intersect_1st_col.sh $(DATA_RAW)/cedict/cedict.tsv $(DATA_RAW)/wiktionary/wiktionary.tsv > $(DATA_INTERIM)/intersection-cedict-wiktionary.tsv
	bash $(SCRIPTS)/intersect_1st_col.sh $(DATA_RAW)/moedict/moedict.tsv $(DATA_RAW)/wiktionary/wiktionary.tsv > $(DATA_INTERIM)/intersection-moedict-wiktionary.tsv
	bash $(SCRIPTS)/intersect_1st_col.sh $(DATA_INTERIM)/intersection-cedict-moedict.tsv $(DATA_RAW)/wiktionary/wiktionary.tsv > $(DATA_INTERIM)/intersection-all-dicts.tsv
	bash $(SCRIPTS)/intersect_1st_col.sh $(DATA_RAW)/intercorp/intercorp.tsv $(DATA_RAW)/leipzig/leipzig.tsv > $(DATA_INTERIM)/intersection-both-corpora.tsv
	bash $(SCRIPTS)/intersect_1st_col.sh $(DATA_INTERIM)/intersection-all-dicts.tsv $(DATA_INTERIM)/intersection-both-corpora.tsv > $(DATA_INTERIM)/intersection-all.tsv
	cat $(DATA_RAW)/intercorp/intercorp.tsv $(DATA_RAW)/leipzig/leipzig.tsv | cut -f1 | sort | uniq > $(DATA_INTERIM)/union-both-corpora.tsv
	bash $(SCRIPTS)/intersect_1st_col.sh $(DATA_RAW)/cedict/cedict.tsv $(DATA_RAW)/moedict/moedict.tsv | cut -f1 | sort | uniq > $(DATA_INTERIM)/union-both-dicts.tsv
	cat $(DATA_INTERIM)/union-both-corpora.tsv $(DATA_INTERIM)/union-both-dicts.tsv | sort | uniq -d > $(DATA_INTERIM)/any_corp_AND_any_dict.tsv
	wc -l $(DATA_INTERIM)/*tsv

# 6. Extract 3-character substrings
threelettersubstrings: intersections
	cat $(DATA_INTERIM)/any_corp_AND_any_dict.tsv | $(PYTHON) $(SCRIPTS)/substrings_of_3char_words.py > $(DATA_PROCESSED)/3char_words_with_substrings.tsv

clean:
	rm -rf $(DATA_INTERIM)/* $(DATA_PROCESSED)/*
