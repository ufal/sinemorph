#!/usr/bin/env python3
"""
Extract Word-to-Word Base Derivation & Compounding Pairs (Signal 1)
-------------------------------------------------------------------
Implements Signal 1 of Word Formation Structure parsing:
1. Decomposes multi-character words (3-char and 4-char) using:
   - Affix peeling (prefixes and suffixes)
   - Strictly bound morphemes catalog
   - Cranberry pair integrity protection
2. Categorizes the resulting morphological relationship:
   - 'derived_from': when the attached morpheme is an affix (prefix or suffix)
   - 'compound_of': when combining roots, bound roots, or cranberry units
3. Validates that the remaining base substring is a valid, free word in Sinemorph.
4. Performs exact Pinyin syllable slicing and alignment.
5. Connects to the umbrella parent node ('#AMBIGUOUS') if the base word has
   multiple base-letter pronunciations or multiple POS; otherwise connects
   to the specific pronunciation reading node.
6. Holds off on ambiguous ties (where both [AB] and [BC] are words and neither is bound).

Outputs:
- neo4j/output/word_base_derivations.tsv & .json
- neo4j/output/held_off_ambiguous_compounds.tsv (for Signal 2)

Usage:
  python neo4j/extract_word_derivation_pairs.py
"""

import os
import sys
import csv
import json
import re
from collections import defaultdict, Counter
from typing import Dict, List, Set, Tuple, Any, Optional

try:
    import opencc
    t2s = opencc.OpenCC('t2s')
    s2t = opencc.OpenCC('s2t')
except ImportError:
    t2s = None
    s2t = None

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
REPO_ROOT = os.path.dirname(SCRIPT_DIR)

SINEMORPH_PATH = os.path.join(REPO_ROOT, "sinemorph-0.6.tsv")
UNIFIED_BOUND_PATH = os.path.join(SCRIPT_DIR, "output", "unified_bound_morphemes.tsv")
CRANBERRY_PAIRS_PATH = os.path.join(SCRIPT_DIR, "output", "cranberry_pairs.tsv")
SPLIT_REVIEW_PATH = os.path.join(SCRIPT_DIR, "output", "split_ambiguous_words_review.tsv")
SPLIT_POS_REVIEW_PATH = os.path.join(SCRIPT_DIR, "output", "split_pos_words_review.tsv")

OUTPUT_DERIVATIONS_TSV = os.path.join(SCRIPT_DIR, "output", "word_base_derivations.tsv")
OUTPUT_DERIVATIONS_JSON = os.path.join(SCRIPT_DIR, "output", "word_base_derivations.json")
OUTPUT_HELD_OFF_TSV = os.path.join(SCRIPT_DIR, "output", "held_off_ambiguous_compounds.tsv")
OUTPUT_AMBIGUOUS_CONSTRUCTION_TSV = os.path.join(SCRIPT_DIR, "output", "word_ambiguous_construction.tsv")

# Linguistic Affixes (centralized in affix_config, configurable via .env)
try:
    from affix_config import PREFIXES, INFIXES, DERIVATIONAL_SUFFIXES, GRAMMATICAL_SUFFIXES, ALL_SUFFIXES, ALL_AFFIX_SUFFIXES
except ImportError:
    _neo4j_dir = os.path.dirname(os.path.abspath(__file__))
    if _neo4j_dir not in sys.path:
        sys.path.insert(0, _neo4j_dir)
    from affix_config import PREFIXES, INFIXES, DERIVATIONAL_SUFFIXES, GRAMMATICAL_SUFFIXES, ALL_SUFFIXES, ALL_AFFIX_SUFFIXES


def get_base_letters(pinyin_str: str) -> str:
    """Extracts base letter syllables by removing tone digits 1-5."""
    return ' '.join(re.sub(r'[1-5]', '', w).lower() for w in pinyin_str.split())


def is_valid_suffix(char: str, syll: str) -> bool:
    """
    Validates whether a character behaves as a derivational/grammatical suffix,
    enforcing tone constraints.
    - '子', '头', '儿', and '巴' are only affixes when pronounced with neutral tone
      (ending in '5', e.g. zi5, tou5, r5, ba5). Full tones indicate free roots /
      compounding morphemes (e.g. 电子, 回头, 女儿, 大巴).
    """
    if char not in ALL_AFFIX_SUFFIXES:
        return False
    if char in ('子', '头', '儿', '巴'):
        return syll.endswith('5')
    return True


def load_lexicon() -> Dict[str, Dict[str, Any]]:
    """Loads Sinemorph 0.6 lexicon entries indexed by headword."""
    print("Loading Sinemorph lexicon...")
    lexicon = {}
    with open(SINEMORPH_PATH, 'r', encoding='utf-8') as f:
        reader = csv.DictReader(f, delimiter='\t')
        for r in reader:
            hw = r['headword']
            pinyin = r['pronunc']
            # Exclude syntactic phrases ending with question particle 吗 / 嗎 (e.g. 不是吗, 不香吗, 约吗)
            if len(hw) > 1 and (hw.endswith('吗') or hw.endswith('嗎')):
                if any(part.endswith('ma5') or part.endswith(' ma') for part in pinyin.split('/')):
                    continue
            readings = [p.strip() for p in pinyin.split('/') if p.strip()]
            lexicon[hw] = {
                'headword': hw,
                'pronunc': pinyin,
                'readings': readings,
                'primary_reading': readings[0] if readings else '',
                'main_pos': r.get('main_pos', ''),
                'pos_distrib': r.get('pos_distrib', '')
            }
    print(f"Loaded {len(lexicon):,} lexicon entries.")
    return lexicon


def load_reference_data() -> Tuple[Dict[str, List[Dict[str, str]]], Set[str], Set[str], Set[str]]:
    """Loads phonetic splits, POS umbrella parents, strictly bound morphemes, and cranberry pairs."""
    phonetic_splits: Dict[str, List[Dict[str, str]]] = {}
    if os.path.exists(SPLIT_REVIEW_PATH):
        with open(SPLIT_REVIEW_PATH, 'r', encoding='utf-8') as f:
            for r in csv.DictReader(f, delimiter='\t'):
                hw = r['headword']
                if hw not in phonetic_splits:
                    phonetic_splits[hw] = []
                phonetic_splits[hw].append({
                    'child_word_id': r['child_word_id'],
                    'child_pinyin': r['child_pinyin']
                })
    print(f"Loaded {len(phonetic_splits):,} phonetic ambiguous headwords.")

    pos_parents = set()
    if os.path.exists(SPLIT_POS_REVIEW_PATH):
        with open(SPLIT_POS_REVIEW_PATH, 'r', encoding='utf-8') as f:
            for r in csv.DictReader(f, delimiter='\t'):
                pos_parents.add(r['headword'])
    print(f"Loaded {len(pos_parents):,} POS umbrella parent headwords.")

    strictly_bound = set()
    if os.path.exists(UNIFIED_BOUND_PATH):
        with open(UNIFIED_BOUND_PATH, 'r', encoding='utf-8') as f:
            for r in csv.DictReader(f, delimiter='\t'):
                if r['bound_type'] == 'strictly_bound':
                    strictly_bound.add(r['character_trad'])
                    strictly_bound.add(r['character_simp'])
    print(f"Loaded {len(strictly_bound):,} strictly bound morphemes.")

    cranberry_words = set()
    if os.path.exists(CRANBERRY_PAIRS_PATH):
        with open(CRANBERRY_PAIRS_PATH, 'r', encoding='utf-8') as f:
            for r in csv.DictReader(f, delimiter='\t'):
                cranberry_words.add(r['word_trad'])
                cranberry_words.add(r['word_simp'])

    if os.path.exists(UNIFIED_BOUND_PATH):
        with open(UNIFIED_BOUND_PATH, 'r', encoding='utf-8') as f:
            for r in csv.DictReader(f, delimiter='\t'):
                if r.get('bound_partner') or r.get('host_word_count') == '1':
                    for w in r.get('sample_host_words', '').split('|'):
                        w = w.strip()
                        if len(w) == 2:
                            cranberry_words.add(w)
                            if t2s:
                                cranberry_words.add(t2s.convert(w))
    print(f"Loaded {len(cranberry_words):,} multi-character bound host words.")

    return phonetic_splits, pos_parents, strictly_bound, cranberry_words


def match_phonetic_child(
    hw: str,
    pinyin: str,
    phonetic_splits: Dict[str, List[Dict[str, str]]]
) -> Optional[Tuple[str, str]]:
    """Matches an expected pinyin against the phonetic children of hw."""
    if hw not in phonetic_splits:
        return None
    children = phonetic_splits[hw]
    p_strip = pinyin.strip()
    p_base = get_base_letters(p_strip)

    # 1. Exact match
    for ch in children:
        ch_p = ch['child_pinyin']
        readings = [x.strip() for x in ch_p.split('/')]
        if any(r == p_strip for r in readings):
            return ch['child_word_id'], ch['child_pinyin']

    # 2. Base letters match (tone variants/sandhi/neutral tone)
    for ch in children:
        ch_p = ch['child_pinyin']
        readings = [x.strip() for x in ch_p.split('/')]
        if any(get_base_letters(r) == p_base for r in readings):
            return ch['child_word_id'], ch['child_pinyin']

    return None


def match_base_node(
    base_hw: str,
    expected_sub_pinyin: str,
    lexicon: Dict[str, Dict[str, Any]],
    phonetic_splits: Dict[str, List[Dict[str, str]]],
    pos_parents: Set[str]
) -> Tuple[Optional[str], Optional[str], bool]:
    """
    Finds the target :word node in Neo4j matching the base word and pinyin.
    Rule:
      1. If base_hw has phonetic splits (multiple pronunciations, e.g. 说 -> shuo1, shui4, yue4),
         match the specific child node whose reading matches expected_sub_pinyin.
         If matched, return (child_word_id, child_pinyin, False).
         Fallback to umbrella '{base_hw}_#AMBIGUOUS' only if reading cannot be matched.
      2. If base_hw is a POS-ambiguous umbrella parent, connect to '{base_hw}_#AMBIGUOUS'.
      3. Otherwise, match the specific :word node: '{base_hw}_{raw_pronunc}'.
    """
    if base_hw not in lexicon:
        return None, None, False

    base_entry = lexicon[base_hw]

    # Rule 1: Phonetic polyphones -> match specific pronunciation child
    if base_hw in phonetic_splits:
        match = match_phonetic_child(base_hw, expected_sub_pinyin, phonetic_splits)
        if match:
            return match[0], match[1], False
        # Fallback to parent umbrella node if reading is genuinely unresolved
        return f"{base_hw}_#AMBIGUOUS", "#AMBIGUOUS", True

    # Rule 2: POS-ambiguous words -> connect to POS umbrella parent
    if base_hw in pos_parents:
        return f"{base_hw}_#AMBIGUOUS", "#AMBIGUOUS", True

    # Rule 3: Regular word
    raw_pron = base_entry['pronunc']
    target_word_id = f"{base_hw}_{raw_pron}"
    return target_word_id, raw_pron, False


def _decompose_single_reading(
    hw: str,
    compound_word_id: str,
    primary_pinyin: str,
    sylls: List[str],
    entry: Dict[str, Any],
    lexicon: Dict[str, Dict[str, Any]],
    phonetic_splits: Dict[str, List[Dict[str, str]]],
    pos_parents: Set[str],
    strictly_bound: Set[str],
    cranberry_words: Set[str]
) -> Tuple[List[Dict[str, Any]], Optional[Dict[str, Any]]]:
    """Internal core decomposition logic for a single reading variant."""
    L = len(hw)
    results = []

    # =========================================================================
    # A0. 2-Character Words: Intermediate Potential Stems (V得 -> V) & Suffixation
    # =========================================================================
    if L == 2:
        if hw[1] == '得':
            v = hw[0]
            if v in lexicon:
                has_de5 = any(len(r.split()) == 2 and ('de5' in r.split()[1] or r.split()[1] == 'de') for r in entry['readings'])
                if has_de5:
                    node_id, pyn, is_parent = match_base_node(v, sylls[0], lexicon, phonetic_splits, pos_parents)
                    if node_id:
                        results.append({
                            "compound_headword": hw,
                            "compound_word_id": compound_word_id,
                            "compound_pinyin": primary_pinyin,
                            "relationship": "derived_from",
                            "base_headword": v,
                            "target_base_word_id": node_id,
                            "target_pinyin": pyn,
                            "is_parent_umbrella": is_parent,
                            "attached_morpheme": "得",
                            "morpheme_type": "infix",
                            "branching": "left",
                            "rule_reason": "potential_infix"
                        })
                        return results, None

        # 2-Character Suffix Peeling (skipping cranberry / monomorphemic pairs)
        c1, c2 = hw[0], hw[1]
        if hw not in cranberry_words and is_valid_suffix(c2, sylls[1]):
            if c1 in lexicon:
                node_id, pyn, is_parent = match_base_node(c1, sylls[0], lexicon, phonetic_splits, pos_parents)
                if node_id:
                    results.append({
                        "compound_headword": hw,
                        "compound_word_id": compound_word_id,
                        "compound_pinyin": primary_pinyin,
                        "relationship": "derived_from",
                        "base_headword": c1,
                        "target_base_word_id": node_id,
                        "target_base_label": "word",
                        "target_pinyin": pyn,
                        "is_parent_umbrella": is_parent,
                        "attached_morpheme": c2,
                        "morpheme_type": "suffix",
                        "branching": "left",
                        "rule_reason": "affix_suffix_len2"
                    })
                    return results, None
            else:
                results.append({
                    "compound_headword": hw,
                    "compound_word_id": compound_word_id,
                    "compound_pinyin": primary_pinyin,
                    "relationship": "derived_from",
                    "base_headword": c1,
                    "target_base_word_id": f"{c1}_{sylls[0]}",
                    "target_base_label": "morpheme",
                    "target_pinyin": sylls[0],
                    "is_parent_umbrella": False,
                    "attached_morpheme": c2,
                    "morpheme_type": "suffix",
                    "branching": "left",
                    "rule_reason": "affix_suffix_bound_len2"
                })
                return results, None
        return [], None

    # =========================================================================
    # A. 3-Character Words (Trigrams: ABC)
    # =========================================================================
    if L == 3:
        c1, c2, c3 = hw[0], hw[1], hw[2]
        ab, bc = hw[:2], hw[1:]
        sub_pinyin_ab = ' '.join(sylls[:2])
        sub_pinyin_bc = ' '.join(sylls[1:])

        in_ab = ab in lexicon
        in_bc = bc in lexicon

        # Solution 3: Potential Complement Pattern (V + 得_de5 + C -> V得)
        is_potential_de = (
            c2 == '得' and
            any(len(r.split()) == 3 and ('de5' in r.split()[1] or r.split()[1] == 'de') for r in entry['readings'])
        )
        if is_potential_de:
            # Invalidate false BC matches (e.g. 得过, 得起, 得出, 得来, 得了)
            in_bc = False
            if in_ab:
                node_id, pyn, is_parent = match_base_node(ab, sub_pinyin_ab, lexicon, phonetic_splits, pos_parents)
                if node_id:
                    results.append({
                        "compound_headword": hw,
                        "compound_word_id": compound_word_id,
                        "compound_pinyin": primary_pinyin,
                        "relationship": "derived_from",
                        "base_headword": ab,
                        "target_base_word_id": node_id,
                        "target_pinyin": pyn,
                        "is_parent_umbrella": is_parent,
                        "attached_morpheme": c3,
                        "morpheme_type": "complement",
                        "branching": "left",
                        "rule_reason": "potential_complement"
                    })
                    return results, None

        ab_is_multichar = ab in cranberry_words
        bc_is_multichar = bc in cranberry_words

        # Case 1A: Multi-character morpheme protection on [ab]
        # (e.g. 蜘蛛网, 咖啡厅 -> 蜘蛛/咖啡 are bound multi-char morphemes, cannot be split, must be [AB] + C)
        if in_ab and ab_is_multichar and not (in_bc and bc_is_multichar):
            node_id, pyn, is_parent = match_base_node(ab, sub_pinyin_ab, lexicon, phonetic_splits, pos_parents)
            if node_id:
                results.append({
                    "compound_headword": hw,
                    "compound_word_id": compound_word_id,
                    "compound_pinyin": primary_pinyin,
                    "relationship": "compound_of",
                    "base_headword": ab,
                    "target_base_word_id": node_id,
                    "target_pinyin": pyn,
                    "is_parent_umbrella": is_parent,
                    "attached_morpheme": c3,
                    "morpheme_type": "suffix" if is_valid_suffix(c3, sylls[2]) else ("bound_root" if c3 in strictly_bound else "root"),
                    "branching": "left",
                    "rule_reason": "multichar_protection_left"
                })
                return results, None

        # Case 1B: Multi-character morpheme protection on [bc]
        # (e.g. 碎[玻璃] -> 玻璃 is a bound multi-char morpheme, cannot be split, must be A + [BC])
        if in_bc and bc_is_multichar and not (in_ab and ab_is_multichar):
            node_id, pyn, is_parent = match_base_node(bc, sub_pinyin_bc, lexicon, phonetic_splits, pos_parents)
            if node_id:
                results.append({
                    "compound_headword": hw,
                    "compound_word_id": compound_word_id,
                    "compound_pinyin": primary_pinyin,
                    "relationship": "compound_of",
                    "base_headword": bc,
                    "target_base_word_id": node_id,
                    "target_pinyin": pyn,
                    "is_parent_umbrella": is_parent,
                    "attached_morpheme": c1,
                    "morpheme_type": "prefix" if c1 in PREFIXES else ("bound_root" if c1 in strictly_bound else "root"),
                    "branching": "right",
                    "rule_reason": "multichar_protection_right"
                })
                return results, None

        # Case 2: Suffix Affix on c3 (e.g. 人性化 -> [人性] + 化)
        if in_ab and is_valid_suffix(c3, sylls[2]) and not in_bc:
            node_id, pyn, is_parent = match_base_node(ab, sub_pinyin_ab, lexicon, phonetic_splits, pos_parents)
            if node_id:
                results.append({
                    "compound_headword": hw,
                    "compound_word_id": compound_word_id,
                    "compound_pinyin": primary_pinyin,
                    "relationship": "derived_from",
                    "base_headword": ab,
                    "target_base_word_id": node_id,
                    "target_pinyin": pyn,
                    "is_parent_umbrella": is_parent,
                    "attached_morpheme": c3,
                    "morpheme_type": "suffix",
                    "branching": "left",
                    "rule_reason": "affix_suffix"
                })
                return results, None

        # Case 3: Prefix Affix on c1 (e.g. 超声波 -> 超 + [声波])
        if in_bc and c1 in PREFIXES and not in_ab:
            node_id, pyn, is_parent = match_base_node(bc, sub_pinyin_bc, lexicon, phonetic_splits, pos_parents)
            if node_id:
                results.append({
                    "compound_headword": hw,
                    "compound_word_id": compound_word_id,
                    "compound_pinyin": primary_pinyin,
                    "relationship": "derived_from",
                    "base_headword": bc,
                    "target_base_word_id": node_id,
                    "target_pinyin": pyn,
                    "is_parent_umbrella": is_parent,
                    "attached_morpheme": c1,
                    "morpheme_type": "prefix",
                    "branching": "right",
                    "rule_reason": "affix_prefix"
                })
                return results, None

        # Case 4: BOTH [ab] and [bc] are in lexicon! (Ambiguity)
        if in_ab and in_bc:
            c3_is_suffix = is_valid_suffix(c3, sylls[2])
            c1_is_prefix = c1 in PREFIXES

            # Solution 1, Step 2: Detect suffixed BC words
            # If c3 is '子' or '头' and BC is in lexicon, do not blindly peel c3 to force [AB] + c3
            if c3 in ('子', '头'):
                c3_is_suffix = False

            # Suffix priority vs Prefix
            if c3_is_suffix and not c1_is_prefix:
                node_id, pyn, is_parent = match_base_node(ab, sub_pinyin_ab, lexicon, phonetic_splits, pos_parents)
                if node_id:
                    results.append({
                        "compound_headword": hw,
                        "compound_word_id": compound_word_id,
                        "compound_pinyin": primary_pinyin,
                        "relationship": "derived_from",
                        "base_headword": ab,
                        "target_base_word_id": node_id,
                        "target_pinyin": pyn,
                        "is_parent_umbrella": is_parent,
                        "attached_morpheme": c3,
                        "morpheme_type": "suffix",
                        "branching": "left",
                        "rule_reason": "affix_suffix_over_word"
                    })
                    return results, None

            elif c1_is_prefix and not c3_is_suffix:
                node_id, pyn, is_parent = match_base_node(bc, sub_pinyin_bc, lexicon, phonetic_splits, pos_parents)
                if node_id:
                    results.append({
                        "compound_headword": hw,
                        "compound_word_id": compound_word_id,
                        "compound_pinyin": primary_pinyin,
                        "relationship": "derived_from",
                        "base_headword": bc,
                        "target_base_word_id": node_id,
                        "target_pinyin": pyn,
                        "is_parent_umbrella": is_parent,
                        "attached_morpheme": c1,
                        "morpheme_type": "prefix",
                        "branching": "right",
                        "rule_reason": "affix_prefix_over_word"
                    })
                    return results, None

            else:
                # Ambiguous tie: Hold off for Signal 2!
                return [], {
                    "headword": hw,
                    "pinyin": primary_pinyin,
                    "ab_candidate": ab,
                    "bc_candidate": bc,
                    "reason": "both_valid_words_tied"
                }

        # Case 5: Only [ab] is in lexicon
        if in_ab and not in_bc:
            is_affix = is_valid_suffix(c3, sylls[2])
            node_id, pyn, is_parent = match_base_node(ab, sub_pinyin_ab, lexicon, phonetic_splits, pos_parents)
            if node_id:
                results.append({
                    "compound_headword": hw,
                    "compound_word_id": compound_word_id,
                    "compound_pinyin": primary_pinyin,
                    "relationship": "derived_from" if is_affix else "compound_of",
                    "base_headword": ab,
                    "target_base_word_id": node_id,
                    "target_pinyin": pyn,
                    "is_parent_umbrella": is_parent,
                    "attached_morpheme": c3,
                    "morpheme_type": "suffix" if is_affix else ("bound_root" if c3 in strictly_bound else "root"),
                    "branching": "left",
                    "rule_reason": "only_ab_word"
                })
                return results, None

        # Case 6: Only [bc] is in lexicon
        if in_bc and not in_ab:
            is_affix = c1 in PREFIXES
            node_id, pyn, is_parent = match_base_node(bc, sub_pinyin_bc, lexicon, phonetic_splits, pos_parents)
            if node_id:
                results.append({
                    "compound_headword": hw,
                    "compound_word_id": compound_word_id,
                    "compound_pinyin": primary_pinyin,
                    "relationship": "derived_from" if is_affix else "compound_of",
                    "base_headword": bc,
                    "target_base_word_id": node_id,
                    "target_pinyin": pyn,
                    "is_parent_umbrella": is_parent,
                    "attached_morpheme": c1,
                    "morpheme_type": "prefix" if is_affix else ("bound_root" if c1 in strictly_bound else "root"),
                    "branching": "right",
                    "rule_reason": "only_bc_word"
                })
                return results, None

    # =========================================================================
    # B. 4-Character Words (Length 4 Affix Peeling)
    # =========================================================================
    elif L == 4:
        c1, c4 = hw[0], hw[-1]
        stem_left = hw[:-1]   # e.g. 半导体 in 半导体化
        stem_right = hw[1:]   # e.g. 十三届 in 第十三届

        # Solution 2, Step 1: Check 2+2 compound structure before 3+1 suffix peeling
        w1, w2 = hw[:2], hw[2:]
        is_2plus2 = (w1 in lexicon and w2 in lexicon)
        
        # Guard: If w1 and w2 exist in lexicon, or if w2 is an established suffixed noun ending in '子'/'头',
        # block 3+1 suffix peeling for nominal affixes ('子', '头')
        allow_suffix_peeling = is_valid_suffix(c4, sylls[-1]) and stem_left in lexicon
        if (is_2plus2 or (w2 in lexicon and c4 in ('子', '头'))) and c4 in ('子', '头'):
            allow_suffix_peeling = False

        # Suffix peeling on 4-char word
        if allow_suffix_peeling:
            sub_p = ' '.join(sylls[:-1])
            node_id, pyn, is_parent = match_base_node(stem_left, sub_p, lexicon, phonetic_splits, pos_parents)
            if node_id:
                results.append({
                    "compound_headword": hw,
                    "compound_word_id": compound_word_id,
                    "compound_pinyin": primary_pinyin,
                    "relationship": "derived_from",
                    "base_headword": stem_left,
                    "target_base_word_id": node_id,
                    "target_pinyin": pyn,
                    "is_parent_umbrella": is_parent,
                    "attached_morpheme": c4,
                    "morpheme_type": "suffix",
                    "branching": "left",
                    "rule_reason": "affix_suffix_len4"
                })
                return results, None

        # Prefix peeling on 4-char word
        if c1 in PREFIXES and stem_right in lexicon:
            sub_p = ' '.join(sylls[1:])
            node_id, pyn, is_parent = match_base_node(stem_right, sub_p, lexicon, phonetic_splits, pos_parents)
            if node_id:
                results.append({
                    "compound_headword": hw,
                    "compound_word_id": compound_word_id,
                    "compound_pinyin": primary_pinyin,
                    "relationship": "derived_from",
                    "base_headword": stem_right,
                    "target_base_word_id": node_id,
                    "target_pinyin": pyn,
                    "is_parent_umbrella": is_parent,
                    "attached_morpheme": c1,
                    "morpheme_type": "prefix",
                    "branching": "right",
                    "rule_reason": "affix_prefix_len4"
                })
                return results, None

    # =========================================================================
    # C. 5-Character Words (Length 5 Suffix Peeling)
    # =========================================================================
    elif L == 5:
        c5 = hw[-1]
        stem_left = hw[:-1]
        if is_valid_suffix(c5, sylls[-1]) and stem_left in lexicon:
            sub_p = ' '.join(sylls[:-1])
            node_id, pyn, is_parent = match_base_node(stem_left, sub_p, lexicon, phonetic_splits, pos_parents)
            if node_id:
                results.append({
                    "compound_headword": hw,
                    "compound_word_id": compound_word_id,
                    "compound_pinyin": primary_pinyin,
                    "relationship": "derived_from",
                    "base_headword": stem_left,
                    "target_base_word_id": node_id,
                    "target_pinyin": pyn,
                    "is_parent_umbrella": is_parent,
                    "attached_morpheme": c5,
                    "morpheme_type": "suffix",
                    "branching": "left",
                    "rule_reason": "affix_suffix_len5"
                })
                return results, None

    return results, None


def process_word(
    hw: str,
    entry: Dict[str, Any],
    lexicon: Dict[str, Dict[str, Any]],
    phonetic_splits: Dict[str, List[Dict[str, str]]],
    pos_parents: Set[str],
    strictly_bound: Set[str],
    cranberry_words: Set[str]
) -> Tuple[List[Dict[str, Any]], Optional[Dict[str, Any]]]:
    """Evaluates Signal 1 decomposition for a multi-character word across its phonetic variants."""
    L = len(hw)
    if L < 2:
        return [], None

    # Determine evaluation variants:
    # If the word itself has phonetic splits (multiple pronunciations, e.g. 说服力, 垃圾桶),
    # evaluate decomposition for each phonetic child variant separately.
    if hw in phonetic_splits:
        eval_items = []
        for ch in phonetic_splits[hw]:
            p_canon = ch['child_pinyin'].split('/')[0].strip()
            eval_items.append((ch['child_word_id'], p_canon))
    else:
        compound_word_id = f"{hw}_#AMBIGUOUS" if hw in pos_parents else f"{hw}_{entry['pronunc']}"
        eval_items = [(compound_word_id, entry['primary_reading'])]

    all_results = []
    first_tie = None

    for comp_id, pinyin_str in eval_items:
        sylls = pinyin_str.split()
        if len(sylls) != L:
            continue
        res, tie = _decompose_single_reading(
            hw, comp_id, pinyin_str, sylls, entry, lexicon,
            phonetic_splits, pos_parents, strictly_bound, cranberry_words
        )
        if res:
            all_results.extend(res)
        if tie and not first_tie:
            first_tie = tie

    return all_results, first_tie


def main():
    print("=" * 80)
    print("EXTRACTING WORD-TO-WORD BASE DERIVATION & COMPOUNDING PAIRS (SIGNAL 1)")
    print("=" * 80)

    lexicon = load_lexicon()
    phonetic_splits, pos_parents, strictly_bound, cranberry_words = load_reference_data()

    all_pairs = []
    held_off_ties = []

    for hw, entry in lexicon.items():
        pairs, tie = process_word(
            hw, entry, lexicon, phonetic_splits, pos_parents, strictly_bound, cranberry_words
        )
        if pairs:
            all_pairs.extend(pairs)
        if tie:
            held_off_ties.append(tie)

    print("\n" + "=" * 80)
    print("EXTRACTION SUMMARY (SIGNAL 1)")
    print("=" * 80)
    print(f"Total Word-to-Word Relationships Extracted: {len(all_pairs):,}")

    rel_counts = Counter(p['relationship'] for p in all_pairs)
    print(f"  • Derivations ([:derived_from]): {rel_counts['derived_from']:,} (formed via affixes)")
    print(f"  • Compounds   ([:compound_of]):  {rel_counts['compound_of']:,} (formed via root/bound morphemes)")

    umbrella_connections = sum(1 for p in all_pairs if p['is_parent_umbrella'])
    print(f"  • Connections to Umbrella Parents (#AMBIGUOUS): {umbrella_connections:,}")
    print(f"  • Connections to Specific Reading Nodes:       {len(all_pairs) - umbrella_connections:,}")

    print(f"\nHeld-off Ambiguous Ties (Preserved for Signal 2): {len(held_off_ties):,}")

    # Save Output Datasets
    os.makedirs(os.path.dirname(OUTPUT_DERIVATIONS_TSV), exist_ok=True)

    for p in all_pairs:
        p.setdefault("target_base_label", "word")

    # 1. Base Derivations TSV & JSON
    fieldnames = [
        "compound_headword", "compound_word_id", "compound_pinyin",
        "relationship", "base_headword", "target_base_word_id", "target_base_label",
        "target_pinyin", "is_parent_umbrella", "attached_morpheme", "morpheme_type",
        "branching", "rule_reason"
    ]
    with open(OUTPUT_DERIVATIONS_TSV, "w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames, delimiter="\t")
        writer.writeheader()
        writer.writerows(all_pairs)

    with open(OUTPUT_DERIVATIONS_JSON, "w", encoding="utf-8") as f:
        json.dump(all_pairs, f, ensure_ascii=False, indent=2)

    # 2. Held-off Ties TSV
    with open(OUTPUT_HELD_OFF_TSV, "w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=["headword", "pinyin", "ab_candidate", "bc_candidate", "reason"], delimiter="\t")
        writer.writeheader()
        writer.writerows(held_off_ties)

    # 3. Ambiguous Construction Review TSV
    resolved_3char = {p["compound_headword"] for p in all_pairs if len(p["compound_headword"]) == 3}
    ambig_records = []
    for hw in lexicon.keys():
        L = len(hw)
        if L in (1, 2):
            is_ambig = False
            reason = "single_character_root" if L == 1 else "two_character_word"
        elif L == 3:
            if hw in resolved_3char:
                is_ambig = False
                reason = "resolved_base_derivation"
            else:
                is_ambig = True
                ab, bc = hw[:2], hw[1:]
                if ab in lexicon and bc in lexicon:
                    reason = "tied_candidates_both_exist"
                elif ab not in lexicon and bc not in lexicon:
                    reason = "unlisted_base_neither_exists"
                else:
                    reason = "unresolved_three_char"
        elif L in (4, 5):
            is_ambig = True
            reason = "four_character_compound" if L == 4 else "five_character_compound"
        else:
            is_ambig = True
            reason = f"{L}_character_compound"

        ambig_records.append({
            "headword": hw,
            "char_length": L,
            "ambiguous_construction": is_ambig,
            "reason": reason
        })

    with open(OUTPUT_AMBIGUOUS_CONSTRUCTION_TSV, "w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=["headword", "char_length", "ambiguous_construction", "reason"], delimiter="\t")
        writer.writeheader()
        writer.writerows(ambig_records)

    tot_amb = sum(1 for r in ambig_records if r["ambiguous_construction"])
    print(f"\nWrote Word Derivation Relationships to:\n  - {OUTPUT_DERIVATIONS_TSV}\n  - {OUTPUT_DERIVATIONS_JSON}")
    print(f"Wrote Held-off Ambiguous Ties to:\n  - {OUTPUT_HELD_OFF_TSV}")
    print(f"Wrote Word Ambiguous Construction to:\n  - {OUTPUT_AMBIGUOUS_CONSTRUCTION_TSV}")
    print(f"  • Ambiguous Construction (true):  {tot_amb:,} ({tot_amb / len(ambig_records) * 100:.1f}%)")
    print(f"  • Non-Ambiguous (false):         {len(ambig_records) - tot_amb:,} ({(len(ambig_records) - tot_amb) / len(ambig_records) * 100:.1f}%)")


if __name__ == "__main__":
    main()
