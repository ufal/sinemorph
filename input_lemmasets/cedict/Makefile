OUTPUT=cedict.tsv

all: download filter stats

download:
	#wget -O downloaded.zip https://cc-cedict.org/editor/editor_export_cedict.php?c=zip&v=0
	unzip downloaded.zip
	
filter:
	cat cedict_ts.u8 | grep -vE '^#' | perl -ne 'chomp;if (/^(\S+) (\S+) \[(.+)\] \/(.+)\//) {print "$$1\t$$2\t$$3\t$$4\n"} else {print "ERROR: $$_\n"}' | perl -C -nlE 'print if /^(\p{Block: CJK}|\p{Block=CJKUnifiedIdeographsExtensionA}|\p{InCJKUnifiedIdeographsExtensionB})+\t/' > ${OUTPUT}
	

stats:
	../../bin/first_column_stats.sh ${OUTPUT}

