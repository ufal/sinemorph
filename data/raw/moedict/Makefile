OUTPUT=moedict.tsv
PYTHON ?= python

all: download filter stats

download:
	curl -fL --retry 3 --retry-delay 2 -O 'https://github.com/g0v/moedict-data/raw/refs/heads/master/dict_revised/dict_revised_1.xlsx'
#	python3 - <<'PY'
#	import pandas as pd
#	df = pd.read_excel('dict_revised_1.xlsx', sheet_name=0)
#	df.to_csv('moedict.csv', sep='\t', index=False, encoding='utf-8')
#	PY

#convert to CSV. Requires `pip install csvkit`
	$(VENV_BIN)/in2csv dict_revised_1.xlsx >moedict.csv

filter:
	cat moedict.csv | $(VENV_BIN)/csvcut -c 1,4,12,16,17 > moedict-min.csv
	$(PYTHON) ./remove_multiline_cells.py moedict-min.csv moedict-min.tmp
	cat moedict-min.tmp | grep -v '\.gif' > $(OUTPUT)


#> moedict-min.tsv

#	perl -CSAD -ne 'next if /^#/; chomp; if (/^(\S+) (\S+) \[(.+)\] \/(.+)\//) {print "$$1\t$$2\t$$3\t$$4\n"} else {print "ERROR: $$_\n"}' | \
#	perl -CSAD -nlE 'print if /^(\p{Han})+\t/' > ${OUTPUT}
#not yet working, moedict CSV has too many columns so far
stats:
	bash ../../../scripts/first_column_stats.sh ${OUTPUT}

