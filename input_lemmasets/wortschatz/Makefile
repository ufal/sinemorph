all: download unzip convert

download:
	wget https://downloads.wortschatz-leipzig.de/corpora/zho_wikipedia_2018_1M.tar.gz

unzip:
	tar -xzf zho_wikipedia_2018_1M.tar.gz

convert:
	cat zho_wikipedia_2018_1M/zho_wikipedia_2018_1M-words.txt | perl -ne 'print if /\s\d\d+$$/' > wortschatz.tsv
