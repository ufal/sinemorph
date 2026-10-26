#!/usr/bin/env python3
"""
Morphological Affix Configuration
---------------------------------
Centralized inventory of affixes for SineMorph.
Designates canonical simplified Chinese affixes based on linguistic specifications
(and COLING paper alignment), configurable via environment variables (.env).

Default Affix Inventory:
  - Prefixes: 第, 啊
  - Infixes: 得, 不 (polysemous / free roots)
  - Suffixes:
    - Derivational:
      - Polysemous / free roots (verbs): 子, 儿, 化, 性
      - Non-polysemous: 头, 巴, 者
    - Grammatical:
      - Polysemous / free roots (verbs): 了, 过
      - Non-polysemous: 着, 们
"""

import os
import sys
from typing import Set, Dict, Optional

# Default canonical simplified affix sets
DEFAULT_PREFIXES: Set[str] = {"第", "啊"}
DEFAULT_POLYSEMOUS_INFIXES: Set[str] = {"得", "不"}
DEFAULT_INFIXES: Set[str] = set(DEFAULT_POLYSEMOUS_INFIXES)

DEFAULT_POLYSEMOUS_DERIVATIONAL_SUFFIXES: Set[str] = {"子", "儿", "化", "性"}
DEFAULT_NONPOLYSEMOUS_DERIVATIONAL_SUFFIXES: Set[str] = {"头", "巴", "者"}
DEFAULT_DERIVATIONAL_SUFFIXES: Set[str] = (
    DEFAULT_POLYSEMOUS_DERIVATIONAL_SUFFIXES | DEFAULT_NONPOLYSEMOUS_DERIVATIONAL_SUFFIXES
)

DEFAULT_POLYSEMOUS_GRAMMATICAL_SUFFIXES: Set[str] = {"了", "过"}
DEFAULT_NONPOLYSEMOUS_GRAMMATICAL_SUFFIXES: Set[str] = {"着", "们"}
DEFAULT_GRAMMATICAL_SUFFIXES: Set[str] = (
    DEFAULT_POLYSEMOUS_GRAMMATICAL_SUFFIXES | DEFAULT_NONPOLYSEMOUS_GRAMMATICAL_SUFFIXES
)

DEFAULT_ALL_SUFFIXES: Set[str] = DEFAULT_DERIVATIONAL_SUFFIXES | DEFAULT_GRAMMATICAL_SUFFIXES


def _parse_char_set(val: Optional[str], default: Set[str]) -> Set[str]:
    """Parse comma- or whitespace-separated characters from env string."""
    if val is None or not val.strip():
        return set(default)
    cleaned = val.replace(',', ' ').split()
    return {c.strip() for c in cleaned if c.strip()}


def _load_env_files():
    """Attempt to load .env from neo4j/ or repo root without requiring python-dotenv."""
    current_dir = os.path.dirname(os.path.abspath(__file__))
    repo_root = os.path.dirname(current_dir)
    env_paths = [
        os.path.join(current_dir, ".env"),
        os.path.join(repo_root, ".env")
    ]

    try:
        from dotenv import load_dotenv
        for p in env_paths:
            if os.path.isfile(p):
                load_dotenv(p, override=False)
    except ImportError:
        pass

    # Fallback line-by-line parser for .env
    for p in env_paths:
        if os.path.isfile(p):
            try:
                with open(p, "r", encoding="utf-8") as f:
                    for line in f:
                        line = line.strip()
                        if line and not line.startswith("#") and "=" in line:
                            k, v = line.split("=", 1)
                            k, v = k.strip(), v.strip()
                            if k not in os.environ:
                                os.environ[k] = v
            except Exception:
                pass


_load_env_files()

# Load sets with .env overrides supported
POLYSEMOUS_DERIVATIONAL_SUFFIXES: Set[str] = _parse_char_set(
    os.environ.get("AFFIX_POLYSEMOUS_DERIVATIONAL_SUFFIXES"),
    DEFAULT_POLYSEMOUS_DERIVATIONAL_SUFFIXES
)
NONPOLYSEMOUS_DERIVATIONAL_SUFFIXES: Set[str] = _parse_char_set(
    os.environ.get("AFFIX_NONPOLYSEMOUS_DERIVATIONAL_SUFFIXES"),
    DEFAULT_NONPOLYSEMOUS_DERIVATIONAL_SUFFIXES
)

if "AFFIX_DERIVATIONAL_SUFFIXES" in os.environ:
    DERIVATIONAL_SUFFIXES: Set[str] = _parse_char_set(
        os.environ.get("AFFIX_DERIVATIONAL_SUFFIXES"),
        DEFAULT_DERIVATIONAL_SUFFIXES
    )
else:
    DERIVATIONAL_SUFFIXES = POLYSEMOUS_DERIVATIONAL_SUFFIXES | NONPOLYSEMOUS_DERIVATIONAL_SUFFIXES

POLYSEMOUS_GRAMMATICAL_SUFFIXES: Set[str] = _parse_char_set(
    os.environ.get("AFFIX_POLYSEMOUS_GRAMMATICAL_SUFFIXES"),
    DEFAULT_POLYSEMOUS_GRAMMATICAL_SUFFIXES
)
NONPOLYSEMOUS_GRAMMATICAL_SUFFIXES: Set[str] = _parse_char_set(
    os.environ.get("AFFIX_NONPOLYSEMOUS_GRAMMATICAL_SUFFIXES"),
    DEFAULT_NONPOLYSEMOUS_GRAMMATICAL_SUFFIXES
)

if "AFFIX_GRAMMATICAL_SUFFIXES" in os.environ:
    GRAMMATICAL_SUFFIXES: Set[str] = _parse_char_set(
        os.environ.get("AFFIX_GRAMMATICAL_SUFFIXES"),
        DEFAULT_GRAMMATICAL_SUFFIXES
    )
else:
    GRAMMATICAL_SUFFIXES = POLYSEMOUS_GRAMMATICAL_SUFFIXES | NONPOLYSEMOUS_GRAMMATICAL_SUFFIXES

ALL_SUFFIXES: Set[str] = DERIVATIONAL_SUFFIXES | GRAMMATICAL_SUFFIXES
ALL_AFFIX_SUFFIXES: Set[str] = ALL_SUFFIXES  # Alias for extract_word_derivation_pairs.py

POLYSEMOUS_INFIXES: Set[str] = _parse_char_set(
    os.environ.get("AFFIX_POLYSEMOUS_INFIXES"),
    DEFAULT_POLYSEMOUS_INFIXES
)
INFIXES: Set[str] = _parse_char_set(
    os.environ.get("AFFIX_INFIXES"),
    POLYSEMOUS_INFIXES
)

PREFIXES: Set[str] = _parse_char_set(
    os.environ.get("AFFIX_PREFIXES"),
    DEFAULT_PREFIXES
)

# Polysemy mapping lookup
POLYSEMY_MAP: Dict[str, bool] = {
    c: True for c in (POLYSEMOUS_DERIVATIONAL_SUFFIXES | POLYSEMOUS_GRAMMATICAL_SUFFIXES | POLYSEMOUS_INFIXES)
}
for c in (NONPOLYSEMOUS_DERIVATIONAL_SUFFIXES | NONPOLYSEMOUS_GRAMMATICAL_SUFFIXES | PREFIXES):
    if c not in POLYSEMY_MAP:
        POLYSEMY_MAP[c] = False
