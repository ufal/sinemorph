OUTPUT=leipzig.tsv
PYTHON ?= python

all: download unzip convert

download:
	curl -fL --retry 3 --retry-delay 2 -O https://downloads.wortschatz-leipzig.de/corpora/zho_wikipedia_2018_1M.tar.gz

unzip:
	tar -xzf zho_wikipedia_2018_1M.tar.gz

convert:
	cat zho_wikipedia_2018_1M/zho_wikipedia_2018_1M-words.txt | cut -f2,3 | perl -CSAD -nlE 'print if /^(\p{Unified_Ideograph})+\t/' | perl -ne 'print if /\t\d\d+$$/' | $(PYTHON) ../../../scripts/prepend_column_in_traditional_chars.py  > $(OUTPUT)
