# Self-Contained Makefile for Chinese Morpheme Disambiguation & Semantic Drift Pipeline

# Executables
PYTHON = ../../venv/Scripts/python

# Paths
SCRIPTS = scripts
INPUT_TSV = ../processed/final_lemmas_with_signature.tsv
USED_IN_TSV = used_in_morphs.tsv
COMPOUND_TXT = compound_words.txt
COMPOUND_TSV = compound_words.tsv

OUTPUT_USED_IN_SIM = used_in_morphs_with_similarity.tsv
OUTPUT_COMPOUND_SIM = compound_words_with_similarity.tsv
OUTPUT_DISAMBIGUATION = morpheme_disambiguation_dataset.tsv

.PHONY: all extract-morphemes calculate-similarity generate-dataset run-analysis clean

all: extract-morphemes calculate-similarity generate-dataset run-analysis

# Step 1: Extract compound words where constituents also exist as 1-character words
extract-morphemes:
	@echo "=== Step 1: Extracting Morphemes ==="
	$(PYTHON) $(SCRIPTS)/extract_morphemes.py \
		--input $(INPUT_TSV) \
		--output-txt $(COMPOUND_TXT) \
		--output-tsv $(COMPOUND_TSV)

# Step 2: Calculate BERT embedding similarities (and split pipe-separated variants)
calculate-similarity:
	@echo "=== Step 2: Calculating Cosine Similarities ==="
	$(PYTHON) $(SCRIPTS)/calculate_cosine_similarity.py \
		--used-in $(USED_IN_TSV) \
		--compound-txt $(COMPOUND_TXT) \
		--output-used-in $(OUTPUT_USED_IN_SIM) \
		--output-compound $(OUTPUT_COMPOUND_SIM)

# Step 3: Generate unified disambiguation dataset with contextual drift & lexical measures
generate-dataset:
	@echo "=== Step 3: Generating Disambiguation Dataset ==="
	$(PYTHON) $(SCRIPTS)/generate_disambiguation_dataset.py \
		--used-in $(USED_IN_TSV) \
		--compound-txt $(COMPOUND_TXT) \
		--lemmas-tsv $(INPUT_TSV) \
		--output $(OUTPUT_DISAMBIGUATION)

# Step 4: Run statistical and classification modeling
run-analysis:
	@echo "=== Step 4: Running Statistical & Classification Analysis ==="
	$(PYTHON) $(SCRIPTS)/analyze_similarities.py
	$(PYTHON) $(SCRIPTS)/analyze_polysemy.py

# Utility: clean generated TSVs and temporary logs
clean:
	rm -f $(COMPOUND_TXT) $(COMPOUND_TSV) $(OUTPUT_USED_IN_SIM) $(OUTPUT_COMPOUND_SIM) $(OUTPUT_DISAMBIGUATION)
