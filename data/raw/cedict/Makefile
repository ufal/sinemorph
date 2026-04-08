OUTPUT=cedict.tsv

all: download filter stats

download:
	curl -fL --retry 3 --retry-delay 2 -o downloaded.zip 'https://cc-cedict.org/editor/editor_export_cedict.php?c=zip&v=0'
	unzip -o downloaded.zip
	
filter:
	cat cedict_ts.u8 | \
	perl -CSAD -ne 'next if /^#/; chomp; if (/^(\S+) (\S+) \[(.+)\] \/(.+)\//) {print "$$1\t$$2\t$$3\t$$4\n"} else {print "ERROR: $$_\n"}' | \
	perl -CSAD -nlE 'print if /^(\p{Unified_Ideograph})+\t/' > ${OUTPUT}
	

stats:
	bash ../../../scripts/first_column_stats.sh ${OUTPUT}

