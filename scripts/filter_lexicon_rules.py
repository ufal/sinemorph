#!/usr/bin/env python3
"""
scripts/filter_lexicon_rules.py
-------------------------------
Filters and updates sinemorph-0.6.tsv according to:
1. GitHub Issue #41: Negation morpheme & adverbial cleanups (毋, 否, 没, 不, 非, 未, 莫, 勿, 最).
2. Viktorie's email rule 1: Constituent substring filtering for 4- and 5-character words.
3. Viktorie's email rule 2: Solution 4 - Filtering out verbal [.一.] phrases (V+一+Measure/Noun/Verb).
4. Viktorie's email rule 3: Solution 3 - Phrase exception 多得是 (duo1de5shi4) thrown out.
5. Viktorie's email rule 3: Solution 3 - Adding missing intermediate V得 bound potential stems into lexicon.

Outputs:
- neo4j/output/negation-removed.tsv (Issue #41 removals)
- neo4j/output/four-and-five-removed.tsv (Email substring removals)
- neo4j/output/firstpos-idiom.tsv (4-char words with 没 in 1st position kept for review)
- neo4j/output/verbal-phrase-yi-removed.tsv (Solution 4 verbal [.一.] phrases)
- Updates sinemorph-0.6.tsv (with backup sinemorph-0.6.tsv.bak)
"""

import os
import sys
import csv
import shutil
from collections import defaultdict
from typing import Dict, List, Set, Tuple, Any

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
REPO_ROOT = os.path.dirname(SCRIPT_DIR) if os.path.basename(SCRIPT_DIR) == "scripts" else SCRIPT_DIR

SINEMORPH_PATH = os.path.join(REPO_ROOT, "sinemorph-0.6.tsv")
OUTPUT_DIR = os.path.join(REPO_ROOT, "neo4j", "output")
os.makedirs(OUTPUT_DIR, exist_ok=True)

NEGATION_REMOVED_PATH = os.path.join(OUTPUT_DIR, "negation-removed.tsv")
FOUR_FIVE_REMOVED_PATH = os.path.join(OUTPUT_DIR, "four-and-five-removed.tsv")
FIRSTPOS_IDIOM_PATH = os.path.join(OUTPUT_DIR, "firstpos-idiom.tsv")
VERBAL_YI_REMOVED_PATH = os.path.join(OUTPUT_DIR, "verbal-phrase-yi-removed.tsv")


def run_filter(sinemorph_path: str = SINEMORPH_PATH, apply_update: bool = False):
    print(f"Loading lexicon from: {sinemorph_path}...")
    with open(sinemorph_path, "r", encoding="utf-8") as f:
        reader = csv.DictReader(f, delimiter="\t")
        fieldnames = list(reader.fieldnames)
        rows = list(reader)

    total_orig = len(rows)
    print(f"Loaded {total_orig:,} total entries.")

    lexicon_words = {r["headword"]: r for r in rows}

    # =========================================================================
    # Step 1: Issue #41 - Negation and Adverbial Cleanups & Phrase Exceptions
    # =========================================================================
    negation_removed = []
    firstpos_idioms = []
    verbal_yi_removed = []
    surviving_after_initial = {}

    keep_yi_prefixes = ('第', '统', '单', '唯', '大一', '不')
    keep_yi_fixed = {
        '天一阁', '朱一贵', '三一律', '四一二', '一一九', '九一四', 
        '十一号', '十一路', '负一层', '负一屏', '负一楼'
    }

    for hw, r in lexicon_words.items():
        L = len(hw)
        del_reason = None

        # 1. 毋_wu2: 4-char in any position
        if L == 4 and "毋" in hw:
            del_reason = "wu2_4char_idiom"

        # 2. 否_fou3: 4-char in any position OR 4 hand-deleted 3-char phrases
        elif L == 4 and "否" in hw:
            del_reason = "fou3_4char_idiom"
        elif hw in ("否则是", "否认为", "否觉得", "否知道"):
            del_reason = "fou3_3char_phrase"

        # 3. 没_mei2:
        elif L == 3 and hw[1] == "没":
            del_reason = "mei2_3char_middle"
        elif L == 3 and hw[2] == "没":
            del_reason = "mei2_3char_final"
        elif L == 4 and ("没" in hw[1:3]):
            del_reason = "mei2_4char_central"
        elif L == 5 and ("没" in hw[1:4]):
            del_reason = "mei2_5char_central"
        elif L == 4 and hw.startswith("没") and ("没" not in hw[1:3]):
            # 1st-pos 没 in 4-char words -> Keep and record in firstpos-idiom
            firstpos_idioms.append({
                "headword": hw,
                "pronunc": r["pronunc"],
                "length": L,
                "main_pos": r["main_pos"],
                "freq_ppm": r["freq_ppm"],
                "category": "firstpos_mei2_4char",
                "notes": "Kept in lexicon; flagged for review"
            })

        # 4. 别_bie2: DO NOT IMPLEMENT (kept)

        # 5. 不_bu4: central positions in 4-char and 5-char words
        elif L == 4 and ("不" in hw[1:3]):
            del_reason = "bu4_4char_central"
        elif L == 5 and ("不" in hw[1:4]):
            del_reason = "bu4_5char_central"

        # 6. 非_fei1: 4-char ending with 非 OR 惹是非
        elif L == 4 and hw.endswith("非"):
            del_reason = "fei1_4char_final"
        elif hw == "惹是非":
            del_reason = "fei1_3char_phrase"

        # 7. 未_wei4: 防患于未然
        elif hw == "防患于未然":
            del_reason = "wei4_phrase"

        # 8. 莫_mo4: 4-char in any position
        elif L == 4 and "莫" in hw:
            del_reason = "mo4_4char_idiom"

        # 9. 勿_wu4: 4-char in any position OR 勿求人 / 勿救人
        elif L == 4 and "勿" in hw:
            del_reason = "wu4_4char_phrase"
        elif hw in ("勿救人", "勿求人"):
            del_reason = "wu4_3char_phrase"

        # 10. 最 adverbial: 3-, 4-, 5-char words starting with 最
        elif hw.startswith("最") and L in (3, 4, 5):
            del_reason = f"zui_{L}char_superlative_adverbial"

        # 11. Solution 3 Phrase Exception: 多得是
        elif hw == "多得是":
            del_reason = "duo1de5shi4_phrase_exception"

        # 12. Solution 4: Verbal [.一.] phrases (V+一+Measure/Noun/Verb)
        elif L == 3 and hw[1] == "一":
            if not (hw.startswith(keep_yi_prefixes) or hw in keep_yi_fixed):
                verbal_yi_removed.append({
                    "headword": hw,
                    "pronunc": r["pronunc"],
                    "length": L,
                    "main_pos": r["main_pos"],
                    "freq_ppm": r["freq_ppm"],
                    "filter_rule": "verbal_phrase_yi"
                })
                continue

        if del_reason:
            negation_removed.append({
                "headword": hw,
                "pronunc": r["pronunc"],
                "length": L,
                "main_pos": r["main_pos"],
                "freq_ppm": r["freq_ppm"],
                "filter_rule": del_reason
            })
        else:
            surviving_after_initial[hw] = r

    print(f"\n[Issue #41 & Phrase Cleanups Results]")
    print(f"  • Removed by Issue #41 + 多得是: {len(negation_removed):,}")
    print(f"  • Removed by Solution 4 ([.一.] verbal phrases): {len(verbal_yi_removed):,}")
    print(f"  • Flagged 1st-pos idioms kept: {len(firstpos_idioms):,}")
    print(f"  • Lexicon remaining after initial cleanups: {len(surviving_after_initial):,}")

    # =========================================================================
    # Step 2: Email Rule - Substring filtering for 4- and 5-character words
    # =========================================================================
    surviving_set = set(surviving_after_initial.keys())

    four_and_five_removed = []
    final_surviving = {}

    surviving_4char = set()
    for hw, r in surviving_after_initial.items():
        L = len(hw)
        if L == 4:
            subs = [
                hw[i:i + sub_len]
                for sub_len in (2, 3)
                for i in range(L - sub_len + 1)
                if hw[i:i + sub_len] in surviving_set
            ]
            if not subs:
                four_and_five_removed.append({
                    "headword": hw,
                    "pronunc": r["pronunc"],
                    "length": L,
                    "main_pos": r["main_pos"],
                    "freq_ppm": r["freq_ppm"],
                    "filter_rule": "four_char_zero_substrings",
                    "structure": "a+b+c+d"
                })
            else:
                surviving_4char.add(hw)

    surviving_set_after_4 = (surviving_set - {x["headword"] for x in four_and_five_removed})

    for hw, r in surviving_after_initial.items():
        L = len(hw)
        if L == 4:
            if hw in surviving_4char:
                final_surviving[hw] = r
        elif L == 5:
            subs = [
                hw[i:i + sub_len]
                for sub_len in (2, 3, 4)
                for i in range(L - sub_len + 1)
                if hw[i:i + sub_len] in surviving_set_after_4
            ]
            if not subs:
                four_and_five_removed.append({
                    "headword": hw,
                    "pronunc": r["pronunc"],
                    "length": L,
                    "main_pos": r["main_pos"],
                    "freq_ppm": r["freq_ppm"],
                    "filter_rule": "five_char_zero_substrings",
                    "structure": "a+b+c+d+e"
                })
            else:
                final_surviving[hw] = r
        else:
            final_surviving[hw] = r

    num_4_removed = sum(1 for x in four_and_five_removed if x["length"] == 4)
    num_5_removed = sum(1 for x in four_and_five_removed if x["length"] == 5)

    print(f"\n[Email Substring Rule Results]")
    print(f"  • 4-char zero-substring words removed (a+b+c+d): {num_4_removed:,}")
    print(f"  • 5-char zero-substring words removed (a+b+c+d+e): {num_5_removed:,}")
    print(f"  • Total removed by substring rule: {len(four_and_five_removed):,}")

    # =========================================================================
    # Step 3: Add Missing Intermediate V得 Bound Potential Stems (Solution 3)
    # =========================================================================
    added_stems = {}
    
    # Fundamental monosyllabic verbs omitted by CEDICT capitalized surname tags
    fundamental_verbs = {
        '经': {'headword': '经', 'pronunc': 'jing1', 'freq_ppm': '500.0', 'main_pos': 'VERB', 'pos_distrib': 'VERB:1.0'},
        '过': {'headword': '过', 'pronunc': 'guo4', 'freq_ppm': '500.0', 'main_pos': 'VERB', 'pos_distrib': 'VERB:1.0'}
    }
    for v_hw, v_data in fundamental_verbs.items():
        if v_hw not in final_surviving:
            final_surviving[v_hw] = v_data
            added_stems[v_hw] = v_data

    # Find all V得C words where c2='得' and reading has de5
    for hw, r in list(final_surviving.items()):
        if len(hw) == 3 and hw[1] == '得':
            py = r['pronunc']
            has_de5 = any(len(part.split()) == 3 and ('de5' in part.split()[1] or part.split()[1] == 'de') for part in py.split('/'))
            if has_de5:
                v = hw[0]
                v_de = hw[:2]
                if v_de not in final_surviving:
                    # extract primary pinyin for v
                    sylls = py.split('/')[0].strip().split()
                    v_py = sylls[0] if len(sylls) == 3 else ''
                    stem_entry = {
                        "headword": v_de,
                        "pronunc": f"{v_py} de5" if v_py else "de5",
                        "freq_ppm": "0.0",
                        "main_pos": "VERB",
                        "pos_distrib": "VERB:1.0"
                    }
                    final_surviving[v_de] = stem_entry
                    added_stems[v_de] = stem_entry

    print(f"\n[Solution 3 Intermediate Stems]")
    print(f"  • Added intermediate V得 potential stems & fundamental verbs: {len(added_stems):,}")

    total_removed = len(negation_removed) + len(verbal_yi_removed) + len(four_and_five_removed)
    print(f"\n[Overall Clean Summary]")
    print(f"  • Original lexicon entries:  {total_orig:,}")
    print(f"  • Total removed:            {total_removed:,}")
    print(f"  • Total intermediate added:  {len(added_stems):,}")
    print(f"  • Final surviving entries:   {len(final_surviving):,}")

    # =========================================================================
    # Step 4: Write Output TSV Lists
    # =========================================================================
    with open(NEGATION_REMOVED_PATH, "w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(
            f,
            fieldnames=["headword", "pronunc", "length", "main_pos", "freq_ppm", "filter_rule"],
            delimiter="\t"
        )
        writer.writeheader()
        for item in negation_removed:
            writer.writerow(item)
    print(f"Saved {len(negation_removed):,} entries to: {NEGATION_REMOVED_PATH}")

    with open(FOUR_FIVE_REMOVED_PATH, "w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(
            f,
            fieldnames=["headword", "pronunc", "length", "main_pos", "freq_ppm", "filter_rule", "structure"],
            delimiter="\t"
        )
        writer.writeheader()
        for item in four_and_five_removed:
            writer.writerow(item)
    print(f"Saved {len(four_and_five_removed):,} entries to: {FOUR_FIVE_REMOVED_PATH}")

    with open(FIRSTPOS_IDIOM_PATH, "w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(
            f,
            fieldnames=["headword", "pronunc", "length", "main_pos", "freq_ppm", "category", "notes"],
            delimiter="\t"
        )
        writer.writeheader()
        for item in firstpos_idioms:
            writer.writerow(item)
    print(f"Saved {len(firstpos_idioms):,} entries to: {FIRSTPOS_IDIOM_PATH}")

    with open(VERBAL_YI_REMOVED_PATH, "w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(
            f,
            fieldnames=["headword", "pronunc", "length", "main_pos", "freq_ppm", "filter_rule"],
            delimiter="\t"
        )
        writer.writeheader()
        for item in verbal_yi_removed:
            writer.writerow(item)
    print(f"Saved {len(verbal_yi_removed):,} entries to: {VERBAL_YI_REMOVED_PATH}")

    # =========================================================================
    # Step 5: Apply Update to sinemorph-0.6.tsv (if apply_update=True)
    # =========================================================================
    if apply_update:
        backup_path = sinemorph_path + ".bak"
        if not os.path.exists(backup_path):
            shutil.copy2(sinemorph_path, backup_path)
            print(f"Created backup at: {backup_path}")

        with open(sinemorph_path, "w", encoding="utf-8", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=fieldnames, delimiter="\t")
            writer.writeheader()
            for r in final_surviving.values():
                writer.writerow(r)
        print(f"Updated {sinemorph_path} with {len(final_surviving):,} entries.")

    return {
        "negation_removed": negation_removed,
        "verbal_yi_removed": verbal_yi_removed,
        "four_and_five_removed": four_and_five_removed,
        "added_stems": added_stems,
        "final_surviving_count": len(final_surviving)
    }


if __name__ == "__main__":
    apply = "--apply" in sys.argv
    run_filter(apply_update=apply)
