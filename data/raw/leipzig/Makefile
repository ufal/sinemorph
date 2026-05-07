all: zho_wikipedia_2018_1M/zho_wikipedia_2018_1M-sentences.txt

zho_wikipedia_2018_1M.tar.gz:
	curl -fL --retry 3 --retry-delay 2 -O https://downloads.wortschatz-leipzig.de/corpora/zho_wikipedia_2018_1M.tar.gz

zho_wikipedia_2018_1M/zho_wikipedia_2018_1M-sentences.txt: zho_wikipedia_2018_1M.tar.gz
	tar -xzf zho_wikipedia_2018_1M.tar.gz
	$(PYTHON) -c "from pathlib import Path; Path(r'zho_wikipedia_2018_1M/zho_wikipedia_2018_1M-sentences.txt').touch()"

download: zho_wikipedia_2018_1M.tar.gz
unzip: zho_wikipedia_2018_1M/zho_wikipedia_2018_1M-sentences.txt

