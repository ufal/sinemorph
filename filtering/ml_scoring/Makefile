PYTHON ?= ../../venv/Scripts/python
SCRIPT := scripts/train_ml_scorer.py
ANNOTATIONS := "../../data/raw/annotations/gold_standard_scores.csv"
UNIFIED := ../../data/interim/unified_lemmas.tsv
TREEBANK := ../../data/processed/treebank_pos_list.tsv
OUTPUT := ml_scored_lemmas.tsv
REPORT := ml_scoring_report.md

all: score

score:
	$(PYTHON) $(SCRIPT) \
		--annotations $(ANNOTATIONS) \
		--unified $(UNIFIED) \
		--treebank $(TREEBANK) \
		--output $(OUTPUT) \
		--report $(REPORT)

clean:
	rm -f $(OUTPUT)
