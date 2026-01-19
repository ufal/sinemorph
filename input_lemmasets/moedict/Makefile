OUTPUT=moedict.tsv

all: download filter stats

download:
	curl -fL --retry 3 --retry-delay 2 -O 'https://github.com/g0v/moedict-data/raw/refs/heads/master/dict_revised/dict_revised_1.xlsx'
#	python3 - <<'PY'
#	import pandas as pd
#	df = pd.read_excel('dict_revised_1.xlsx', sheet_name=0)
#	df.to_csv('moedict.u8', sep='\t', index=False, encoding='utf-8')
#	PY

#convert to CSV. Requires `pip install csvkit`
	in2csv dict_revised_1.xlsx >moedict.u8

filter:
	cat moedict.u8 | csvcut -c 1,4,12,16,17 > moedict-min.csv
	./remove_multiline_cells.py moedict-min.csv moedict-min.tsv
	cat moedict-min.tsv | grep -v '\.gif' > $(OUTPUT)


#> moedict-min.tsv

#	perl -CSAD -ne 'next if /^#/; chomp; if (/^(\S+) (\S+) \[(.+)\] \/(.+)\//) {print "$$1\t$$2\t$$3\t$$4\n"} else {print "ERROR: $$_\n"}' | \
#	perl -CSAD -nlE 'print if /^(\p{Han})+\t/' > ${OUTPUT}
#not yet working, moedict CSV has too many columns so far
stats:
	../../bin/first_column_stats.sh ${OUTPUT}

