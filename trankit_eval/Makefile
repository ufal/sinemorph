# why are we using a virtual environment?
# Virtual environments isolate project dependencies (like trankit and torch) 
# to avoid version conflicts and ensure reproducibility.

PYTHON_SYSTEM := python
VENV_PATH_ROOT := ..\venv\Scripts\python.exe
VENV_PATH_LOCAL := venv\Scripts\python.exe

# Detect environment
ifeq ($(OS),Windows_NT)
    # Check project root venv first, then local, then system
    ifneq ("$(wildcard $(VENV_PATH_ROOT))","")
        PYTHON := $(VENV_PATH_ROOT)
    else ifneq ("$(wildcard $(VENV_PATH_LOCAL))","")
        PYTHON := $(VENV_PATH_LOCAL)
    else
        PYTHON := $(PYTHON_SYSTEM)
    endif
else
    # Non-Windows logic
    VENV_PATH_ROOT_UNIX := ../venv/bin/python
    VENV_PATH_LOCAL_UNIX := venv/bin/python
    ifneq ("$(wildcard $(VENV_PATH_ROOT_UNIX))","")
        PYTHON := $(VENV_PATH_ROOT_UNIX)
    else ifneq ("$(wildcard $(VENV_PATH_LOCAL_UNIX))","")
        PYTHON := $(VENV_PATH_LOCAL_UNIX)
    else
        PYTHON := $(PYTHON_SYSTEM)
    endif
endif

# Files
PARSE_SCRIPT := parse_gsd.py
EVAL_SCRIPT := evaluate_gsd.py
GOLD_COMBINED := combined_gold.conllu
PRED_COMBINED := combined_pred.conllu
TEST_PRED := zh_gsd-ud-test-pred.conllu

.PHONY: all run clean venv parse eval

all: run

venv:
	$(PYTHON_SYSTEM) -m venv venv
	.\venv\Scripts\pip install -r requirements.txt

parse:
	$(PYTHON) $(PARSE_SCRIPT)

eval:
	$(PYTHON) $(EVAL_SCRIPT) -v

run: parse eval

clean:
	$(PYTHON_SYSTEM) -c "import os; [os.remove(f) for f in ['$(GOLD_COMBINED)', '$(PRED_COMBINED)', '$(TEST_PRED)'] if os.path.exists(f)]"
