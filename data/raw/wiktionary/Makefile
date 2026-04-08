INPUT = zh-extract.jsonl
OUTPUT = wiktionary.tsv
SCRIPT = wiktionary_extractor.py
URL = https://kaikki.org/dictionary/downloads/zh/zh-extract.jsonl

all: $(OUTPUT)

$(OUTPUT): $(INPUT) $(SCRIPT)
	$(PYTHON) $(SCRIPT)

$(INPUT):
	curl -L -o $(INPUT) $(URL)

clean:
	if exist $(OUTPUT) del $(OUTPUT)

distclean: clean
	if exist $(INPUT) del $(INPUT)

.PHONY: all clean distclean
