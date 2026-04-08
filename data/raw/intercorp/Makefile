PYTHON ?= python
csv2tsv:
	cat freqlists_downloaded_from_KonText/InterCorp_v16ud_100k.csv | sed 's/";"/\t/g;s/^"//;s/"$$//' | cut -f2-6 | perl -CSAD -nlE 'print if /^(\p{Han})+\t/' | $(PYTHON) ../../../scripts/prepend_column_in_traditional_chars.py > intercorp.tsv
