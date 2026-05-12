all: download

download:
	curl -fL --retry 3 --retry-delay 2 -o zh_gsd-ud-train.conllu 'https://github.com/UniversalDependencies/UD_Chinese-GSD/raw/master/zh_gsd-ud-train.conllu'
	curl -fL --retry 3 --retry-delay 2 -o zh_gsd-ud-dev.conllu 'https://github.com/UniversalDependencies/UD_Chinese-GSD/raw/master/zh_gsd-ud-dev.conllu'
	curl -fL --retry 3 --retry-delay 2 -o zh_gsd-ud-test.conllu 'https://github.com/UniversalDependencies/UD_Chinese-GSD/raw/master/zh_gsd-ud-test.conllu'

clean:
	python -c "import os; [os.remove(f) for f in ['zh_gsd-ud-train.conllu', 'zh_gsd-ud-dev.conllu', 'zh_gsd-ud-test.conllu'] if os.path.exists(f)]"

.PHONY: all download clean
