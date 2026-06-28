PYTHON ?= ../../venv/Scripts/python
SCRIPT := scripts/train_ml_scorer.py
SYNTH_SCRIPT := scripts/train_synthetic_ml_scorer.py
ANNOTATIONS := "../../data/raw/annotations/gold_standard_scores.csv"
SYNTH_SCORES := synthetic_scores_20k.csv
UNIFIED := ../../data/interim/unified_lemmas.tsv
TREEBANK := ../../data/processed/treebank_pos_list.tsv
OUTPUT := ml_scored_lemmas.tsv
SYNTH_OUTPUT := synthetic_ml_scored_lemmas.tsv
REPORT := ml_scoring_report.md
SYNTH_REPORT := synthetic_ml_scoring_report.md

all: score

score:
	$(PYTHON) $(SCRIPT) \
		--annotations $(ANNOTATIONS) \
		--unified $(UNIFIED) \
		--treebank $(TREEBANK) \
		--output $(OUTPUT) \
		--report $(REPORT)

score_synthetic:
	$(PYTHON) $(SYNTH_SCRIPT) \
		--synthetic_scores $(SYNTH_SCORES) \
		--unified $(UNIFIED) \
		--treebank $(TREEBANK) \
		--output $(SYNTH_OUTPUT) \
		--report $(SYNTH_REPORT)

clean:
	rm -f $(OUTPUT) $(SYNTH_OUTPUT)
