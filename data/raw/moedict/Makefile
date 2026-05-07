all: moedict.csv

dict_revised_1.xlsx:
	curl -fL --retry 3 --retry-delay 2 -O 'https://github.com/g0v/moedict-data/raw/refs/heads/master/dict_revised/dict_revised_1.xlsx'

moedict.csv: dict_revised_1.xlsx
	$(PYTHON) -c "import pandas as pd; pd.read_excel('dict_revised_1.xlsx').to_csv('moedict.csv', index=False, encoding='utf-8')"

download: dict_revised_1.xlsx


