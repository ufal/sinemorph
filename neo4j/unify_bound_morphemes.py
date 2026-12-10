#!/usr/bin/env python3
"""
Unify Bound Morphemes, Cranberry Pairs, and Abbreviations for Neo4j
-------------------------------------------------------------------
Integrates three distinct sources across Sinemorph:
1. MOEDICT Reference Pointers (neo4j/output/bound_morphs_moedict.tsv)
2. Viki's Manual Annotations (data/raw/error_morph_removal/Tříznaková slova...csv)
3. CC-CEDICT Gloss Annotations (data/morphemes/used_in_morphs.tsv)

Outputs:
- neo4j/output/unified_bound_morphemes.tsv & .json
- neo4j/output/cranberry_pairs.tsv & .json
- neo4j/output/abbreviation_pairs.tsv & .json

Usage:
  python neo4j/unify_bound_morphemes.py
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

MOEDICT_BOUND_PATH = os.path.join(SCRIPT_DIR, "output", "bound_morphs_moedict.tsv")
VIKI_ANNOTATION_PATH = os.path.join(
    REPO_ROOT, "data", "raw", "error_morph_removal",
    "Tříznaková slova a existence jejich podřetězců jako samostatných slov - new ann. for B..csv"
)
ABBREVIATIONS_CSV_PATH = os.path.join(REPO_ROOT, "data", "raw", "annotations", "abbreviations.csv")
CEDICT_BOUND_PATH = os.path.join(REPO_ROOT, "data", "morphemes", "used_in_morphs.tsv")
CEDICT_TS_PATH = os.path.join(REPO_ROOT, "data", "raw", "cedict", "cedict_ts.u8")
SINEMORPH_PATH = os.path.join(REPO_ROOT, "sinemorph-0.6.tsv")

OUTPUT_UNIFIED_TSV = os.path.join(SCRIPT_DIR, "output", "unified_bound_morphemes.tsv")
OUTPUT_UNIFIED_JSON = os.path.join(SCRIPT_DIR, "output", "unified_bound_morphemes.json")
OUTPUT_CRANBERRY_TSV = os.path.join(SCRIPT_DIR, "output", "cranberry_pairs.tsv")
OUTPUT_CRANBERRY_JSON = os.path.join(SCRIPT_DIR, "output", "cranberry_pairs.json")
OUTPUT_ABBREV_TSV = os.path.join(SCRIPT_DIR, "output", "abbreviation_pairs.tsv")
OUTPUT_ABBREV_JSON = os.path.join(SCRIPT_DIR, "output", "abbreviation_pairs.json")


def to_simp(text: str) -> str:
    return t2s.convert(text) if t2s and text else text


def to_trad(text: str) -> str:
    return s2t.convert(text) if s2t and text else text


def load_word_pinyin_lookup() -> Dict[str, Tuple[str, str, str]]:
    """Loads exact disyllabic Pinyin for words from MOEDICT, Sinemorph, and CEDICT."""
    lookup = {}

    # 1. MOEDICT associated word pinyin
    if os.path.exists(MOEDICT_BOUND_PATH):
        with open(MOEDICT_BOUND_PATH, "r", encoding="utf-8") as f:
            for r in csv.DictReader(f, delimiter="\t"):
                w = r.get("associated_word_trad", "").strip()
                py = r.get("associated_word_pinyin", "").strip()
                if w and py:
                    sylls = re.findall(r'[a-zA-ZüÜ:]+[1-5]?', py.replace('[', '').replace(']', ''))
                    if len(sylls) == 2:
                        lookup[w] = (sylls[0].lower(), sylls[1].lower(), f"{sylls[0].lower()} {sylls[1].lower()}")
                        lookup[to_simp(w)] = lookup[w]

    # 2. Sinemorph 0.6
    if os.path.exists(SINEMORPH_PATH):
        with open(SINEMORPH_PATH, "r", encoding="utf-8") as f:
            for r in csv.DictReader(f, delimiter="\t"):
                w = r.get("headword", "").strip()
                pron = r.get("pronunc", "").split(" / ")[0].strip()
                if w and pron and w not in lookup:
                    sylls = re.findall(r'[a-zA-ZüÜ:]+[1-5]?', pron)
                    if len(sylls) == 2:
                        lookup[w] = (sylls[0].lower(), sylls[1].lower(), f"{sylls[0].lower()} {sylls[1].lower()}")
                        lookup[to_simp(w)] = lookup[w]

    # 3. CC-CEDICT
    if os.path.exists(CEDICT_TS_PATH):
        with open(CEDICT_TS_PATH, "r", encoding="utf-8") as f:
            for line in f:
                if line.startswith("#"): continue
                m = re.match(r'^(\S+)\s+(\S+)\s+\[([^\]]+)\]', line)
                if m:
                    t, s_val, p = m.groups()
                    if t not in lookup or s_val not in lookup:
                        sylls = re.findall(r'[a-zA-ZüÜ:]+[1-5]?', p)
                        if len(sylls) == 2:
                            val = (sylls[0].lower(), sylls[1].lower(), f"{sylls[0].lower()} {sylls[1].lower()}")
                            if t not in lookup: lookup[t] = val
                            if s_val not in lookup: lookup[s_val] = val

    # 4. Manual classical fallsbacks
    manual = {
        '嶺巆': ('ling3', 'hong2', 'ling3 hong2'), '岭巆': ('ling3', 'hong2', 'ling3 hong2'),
        '葷粥': ('xun1', 'yu4', 'xun1 yu4'), '荤粥': ('xun1', 'yu4', 'xun1 yu4'),
        '鶆䴈': ('lai2', 'ao2', 'lai2 ao2'),
        '齱齵': ('zou1', 'yu2', 'zou1 yu2'),
        '鵖鴔': ('bi1', 'fu2', 'bi1 fu2'), '鵖𫛡': ('bi1', 'fu2', 'bi1 fu2'),
        '汫濙': ('jing3', 'ying2', 'jing3 ying2'),
        '磅礡': ('pang2', 'bo2', 'pang2 bo2'),
        '鏌鋣': ('mo4', 'ye2', 'mo4 ye2'), '镆铘': ('mo4', 'ye2', 'mo4 ye2'),
        '鷿鷈': ('pi4', 'ti2', 'pi4 ti2'), '𬸯鷈': ('pi4', 'ti2', 'pi4 ti2')
    }
    for k, v in manual.items():
        lookup[k] = v

    return lookup


def load_moedict_bound():
    """Stream 1: MOEDICT reference pointer bound morphemes."""
    entries = []
    word_to_morphs = defaultdict(set)

    if not os.path.exists(MOEDICT_BOUND_PATH):
        print(f"Warning: {MOEDICT_BOUND_PATH} not found.")
        return entries, word_to_morphs

    with open(MOEDICT_BOUND_PATH, "r", encoding="utf-8") as f:
        reader = csv.DictReader(f, delimiter="\t")
        for row in reader:
            ch_trad = row.get("character_trad", "").strip()
            ch_simp = row.get("character_simp", "").strip() or to_simp(ch_trad)
            pinyin = row.get("pinyin", "").strip()
            assoc_trad = row.get("associated_word_trad", "").strip()
            assoc_simp = row.get("associated_word_simp", "").strip() or to_simp(assoc_trad)

            if not ch_trad:
                continue

            entries.append({
                "char_trad": ch_trad,
                "char_simp": ch_simp,
                "pinyin": pinyin,
                "host_word_trad": assoc_trad,
                "host_word_simp": assoc_simp,
                "source": "moedict",
                "bound_type": "strictly_bound"
            })

            if len(assoc_trad) == 2 and ch_trad in assoc_trad:
                word_to_morphs[assoc_trad].add(ch_trad)

    print(f"Loaded {len(entries):,} MOEDICT bound morpheme references.")
    return entries, word_to_morphs


def load_cedict_bound():
    """Stream 2: CC-CEDICT definitional 'used in...' bound morphemes."""
    entries = []
    word_to_morphs = defaultdict(set)

    if not os.path.exists(CEDICT_BOUND_PATH):
        print(f"Warning: {CEDICT_BOUND_PATH} not found.")
        return entries, word_to_morphs

    with open(CEDICT_BOUND_PATH, "r", encoding="utf-8") as f:
        reader = csv.DictReader(f, delimiter="\t")
        for row in reader:
            morph = row.get("morph", "").strip()
            wordforms = row.get("morpheme_wordforms", "").strip()
            if not morph:
                continue

            morph_trad = to_trad(morph)
            morph_simp = to_simp(morph)

            wf_list = [w.strip() for w in wordforms.split("|") if w.strip()]
            for wf in wf_list:
                wf_trad = to_trad(wf)
                wf_simp = to_simp(wf)

                entries.append({
                    "char_trad": morph_trad,
                    "char_simp": morph_simp,
                    "pinyin": "",
                    "host_word_trad": wf_trad,
                    "host_word_simp": wf_simp,
                    "source": "cedict",
                    "bound_type": "strictly_bound"
                })

                if len(wf_trad) == 2 and morph_trad in wf_trad:
                    word_to_morphs[wf_trad].add(morph_trad)

    print(f"Loaded {len(entries):,} CEDICT 'used in' bound morpheme references.")
    return entries, word_to_morphs


def load_viki_annotations():
    """Stream 3: Viki's manual 3-character compound annotations."""
    entries = []
    abbrev_pairs = []

    if not os.path.exists(VIKI_ANNOTATION_PATH):
        print(f"Warning: {VIKI_ANNOTATION_PATH} not found.")
        return entries, abbrev_pairs

    with open(VIKI_ANNOTATION_PATH, "r", encoding="utf-8") as f:
        reader = csv.reader(f)
        for row in reader:
            if not row or len(row) < 10:
                continue

            compound = row[0].strip()
            chars = [row[1].strip(), row[2].strip(), row[3].strip()]
            anns = [row[7].strip().lower(), row[8].strip().lower(), row[9].strip().lower()]
            structure = row[12].strip() if len(row) > 12 else ""
            expansion_raw = row[13].strip() if len(row) > 13 else ""

            # Check individual characters
            for idx, (c, a) in enumerate(zip(chars, anns)):
                if not c:
                    continue
                c_trad = to_trad(c)
                c_simp = to_simp(c)

                if a == "b":
                    entries.append({
                        "char_trad": c_trad,
                        "char_simp": c_simp,
                        "pinyin": "",
                        "host_word_trad": to_trad(compound),
                        "host_word_simp": to_simp(compound),
                        "source": "viki",
                        "bound_type": "strictly_bound",
                        "structure": structure
                    })
                elif a == "bf":
                    entries.append({
                        "char_trad": c_trad,
                        "char_simp": c_simp,
                        "pinyin": "",
                        "host_word_trad": to_trad(compound),
                        "host_word_simp": to_simp(compound),
                        "source": "viki",
                        "bound_type": "contextual_bound",
                        "structure": structure
                    })

            # Check abbreviations
            if expansion_raw and expansion_raw != "more possibilities":
                # Parse expansion syntax: e.g. 世/界+博/覽+會 -> full: 世界博覽會
                parts = [p.replace("/", "").strip() for p in expansion_raw.split("+") if p.strip()]
                full_trad = "".join(parts)
                full_simp = to_simp(full_trad)
                abbr_trad = to_trad(compound)
                abbr_simp = to_simp(compound)

                abbrev_pairs.append({
                    "abbr_trad": abbr_trad,
                    "abbr_simp": abbr_simp,
                    "full_trad": full_trad,
                    "full_simp": full_simp,
                    "components_trad": parts,
                    "components_simp": [to_simp(p) for p in parts],
                    "structure": structure,
                    "source_raw": expansion_raw
                })

    print(f"Loaded {len(entries):,} Viki bound character occurrences.")
    print(f"Loaded {len(abbrev_pairs):,} abbreviation expansion pairs from Viki.")
    return entries, abbrev_pairs


def load_curated_abbreviations() -> List[Dict[str, Any]]:
    """Loads curated Simplified/Traditional abbreviation pairs from data/raw/annotations/abbreviations.csv."""
    abbrev_pairs: List[Dict[str, Any]] = []
    if not os.path.exists(ABBREVIATIONS_CSV_PATH):
        return abbrev_pairs

    with open(ABBREVIATIONS_CSV_PATH, "r", encoding="utf-8-sig") as f:
        for row in csv.DictReader(f):
            abbr_trad = (row.get("abbr_trad") or "").strip()
            exp_trad = (row.get("expansion_trad") or "").strip()
            abbr_simp = (row.get("abbr_simp") or "").strip()
            exp_simp = (row.get("expansion_simp") or "").strip()
            if not abbr_simp or not exp_simp:
                continue

            parts_simp = [p.replace("/", "").strip() for p in re.split(r"[+，,]", exp_simp) if p.strip()]
            full_simp = "，".join(parts_simp) if ("，" in exp_simp or "," in exp_simp) else "".join(parts_simp)

            if exp_trad and exp_trad.lower() != "more possibilities":
                parts_trad = [p.replace("/", "").strip() for p in re.split(r"[+，,]", exp_trad) if p.strip()]
                full_trad = "，".join(parts_trad) if ("，" in exp_trad or "," in exp_trad) else "".join(parts_trad)
            else:
                parts_trad = [to_trad(p) for p in parts_simp]
                full_trad = to_trad(full_simp)

            abbrev_pairs.append({
                "abbr_trad": abbr_trad or to_trad(abbr_simp),
                "abbr_simp": abbr_simp,
                "full_trad": full_trad,
                "full_simp": full_simp,
                "components_trad": parts_trad,
                "components_simp": parts_simp,
                "structure": "",
                "source_raw": exp_simp
            })

    print(f"Loaded {len(abbrev_pairs):,} curated simplified abbreviation pairs from {ABBREVIATIONS_CSV_PATH}.")
    return abbrev_pairs


def main():
    print("=" * 80)
    print("UNIFYING BOUND MORPHEMES, CRANBERRY PAIRS, AND ABBREVIATIONS FOR NEO4J")
    print("=" * 80)

    # 1. Load streams
    moe_entries, moe_pairs = load_moedict_bound()
    ced_entries, ced_pairs = load_cedict_bound()
    viki_entries, viki_abbrev_pairs = load_viki_annotations()
    curated_abbrev_pairs = load_curated_abbreviations()
    abbrev_pairs = curated_abbrev_pairs if curated_abbrev_pairs else viki_abbrev_pairs

    # 2. Extract Cranberry Pairs (Disyllabic monomorphemic 连绵词)
    # A cranberry pair is a 2-character word where BOTH characters are bound
    combined_pairs = defaultdict(set)
    for w, chars in moe_pairs.items():
        combined_pairs[w].update(chars)
    for w, chars in ced_pairs.items():
        combined_pairs[w].update(chars)

    pinyin_lookup = load_word_pinyin_lookup()

    cranberry_records = []
    cranberry_morph_partners = {} # char -> partner

    for w_trad, chars in combined_pairs.items():
        if len(w_trad) == 2 and len(chars) >= 2:
            c1_trad = w_trad[0]
            c2_trad = w_trad[1]
            c1_simp = to_simp(c1_trad)
            c2_simp = to_simp(c2_trad)
            w_simp = to_simp(w_trad)

            sources = []
            if w_trad in moe_pairs and len(moe_pairs[w_trad]) >= 2:
                sources.append("moedict")
            if w_trad in ced_pairs and len(ced_pairs[w_trad]) >= 2:
                sources.append("cedict")

            p1, p2, word_py = pinyin_lookup.get(w_trad) or pinyin_lookup.get(w_simp) or ("", "", "")
            cran_id = f"{w_trad}_{word_py}" if word_py else f"{w_trad}_unknown"

            cranberry_records.append({
                "word_trad": w_trad,
                "word_simp": w_simp,
                "word_pinyin": word_py,
                "cranberry_morpheme_id": cran_id,
                "char1_trad": c1_trad,
                "char1_simp": c1_simp,
                "pinyin1": p1,
                "base1": re.sub(r'[1-5]', '', p1).lower() if p1 else "",
                "char2_trad": c2_trad,
                "char2_simp": c2_simp,
                "pinyin2": p2,
                "base2": re.sub(r'[1-5]', '', p2).lower() if p2 else "",
                "sources": "|".join(sources) or "moedict|cedict"
            })

            cranberry_morph_partners[c1_trad] = (c2_trad, w_trad)
            cranberry_morph_partners[c2_trad] = (c1_trad, w_trad)

    print(f"\nExtracted {len(cranberry_records):,} validated Cranberry pairs (连绵词).")

    # 3. Consolidate Bound Morpheme Catalog
    # Aggregate across all entries by character
    morph_data = defaultdict(lambda: {
        "char_trad": "",
        "char_simp": "",
        "pinyins": set(),
        "bound_types": set(),
        "sources": set(),
        "host_words": set(),
        "bound_partner_trad": "",
        "bound_word_trad": ""
    })

    all_raw_entries = moe_entries + ced_entries + viki_entries

    for item in all_raw_entries:
        ct = item["char_trad"]
        cs = item["char_simp"]
        if not ct:
            continue

        d = morph_data[ct]
        d["char_trad"] = ct
        d["char_simp"] = cs
        if item.get("pinyin"):
            d["pinyins"].add(item["pinyin"])
        if item.get("bound_type"):
            d["bound_types"].add(item["bound_type"])
        if item.get("source"):
            d["sources"].add(item["source"])
        if item.get("host_word_trad"):
            d["host_words"].add(item["host_word_trad"])

        if ct in cranberry_morph_partners:
            partner, host_w = cranberry_morph_partners[ct]
            d["bound_partner_trad"] = partner
            d["bound_word_trad"] = host_w

    # Determine consolidated bound_type:
    # If strictly_bound in MOEDICT/CEDICT or Viki 'b' -> strictly_bound
    # If only in Viki 'bf' and not in MOEDICT/CEDICT -> contextual_bound
    unified_morph_rows = []
    for ct, d in sorted(morph_data.items()):
        # Classification
        if "strictly_bound" in d["bound_types"]:
            final_bound_type = "strictly_bound"
        elif "contextual_bound" in d["bound_types"]:
            final_bound_type = "contextual_bound"
        else:
            final_bound_type = "strictly_bound"

        unified_morph_rows.append({
            "character_trad": ct,
            "character_simp": d["char_simp"],
            "pinyin": " / ".join(sorted(d["pinyins"])) if d["pinyins"] else "",
            "bound_type": final_bound_type,
            "sources": "|".join(sorted(d["sources"])),
            "bound_partner": d["bound_partner_trad"],
            "bound_host_word": d["bound_word_trad"],
            "host_word_count": len(d["host_words"]),
            "sample_host_words": " | ".join(sorted(list(d["host_words"]))[:5])
        })

    print(f"Total Unique Bound Morphemes cataloged: {len(unified_morph_rows):,}")
    b_counts = Counter(r["bound_type"] for r in unified_morph_rows)
    print(f"  - Strictly Bound (b):    {b_counts['strictly_bound']:,}")
    print(f"  - Contextual Bound (bf):  {b_counts['contextual_bound']:,}")
    paired_count = sum(1 for r in unified_morph_rows if r['bound_partner'])
    print(f"  - Multi-char Bound Components: {paired_count:,}")

    # 4. Save Outputs
    os.makedirs(os.path.dirname(OUTPUT_UNIFIED_TSV), exist_ok=True)

    # 4A. Unified Bound Morphemes TSV & JSON
    with open(OUTPUT_UNIFIED_TSV, "w", encoding="utf-8", newline="") as f:
        fieldnames = [
            "character_trad", "character_simp", "pinyin", "bound_type", "sources",
            "bound_partner", "bound_host_word", "host_word_count", "sample_host_words"
        ]
        writer = csv.DictWriter(f, fieldnames=fieldnames, delimiter="\t")
        writer.writeheader()
        writer.writerows(unified_morph_rows)

    with open(OUTPUT_UNIFIED_JSON, "w", encoding="utf-8") as f:
        json.dump(unified_morph_rows, f, ensure_ascii=False, indent=2)


    print(f"\nWrote Unified Bound Morphemes to:\n  - {OUTPUT_UNIFIED_TSV}\n  - {OUTPUT_UNIFIED_JSON}")

    # 4B. Cranberry Pairs TSV & JSON
    with open(OUTPUT_CRANBERRY_TSV, "w", encoding="utf-8", newline="") as f:
        fieldnames = [
            "word_trad", "word_simp", "word_pinyin", "cranberry_morpheme_id",
            "char1_trad", "char1_simp", "pinyin1", "base1",
            "char2_trad", "char2_simp", "pinyin2", "base2", "sources"
        ]
        writer = csv.DictWriter(f, fieldnames=fieldnames, delimiter="\t")
        writer.writeheader()
        writer.writerows(cranberry_records)

    with open(OUTPUT_CRANBERRY_JSON, "w", encoding="utf-8") as f:
        json.dump(cranberry_records, f, ensure_ascii=False, indent=2)

    print(f"\nWrote Cranberry Pairs to:\n  - {OUTPUT_CRANBERRY_TSV}\n  - {OUTPUT_CRANBERRY_JSON}")

    # 4C. Abbreviation Pairs TSV & JSON
    with open(OUTPUT_ABBREV_TSV, "w", encoding="utf-8", newline="") as f:
        fieldnames = ["abbr_trad", "abbr_simp", "full_trad", "full_simp", "structure", "components", "source_raw"]
        writer = csv.DictWriter(f, fieldnames=fieldnames, delimiter="\t")
        writer.writeheader()
        for ab in abbrev_pairs:
            writer.writerow({
                "abbr_trad": ab["abbr_trad"],
                "abbr_simp": ab["abbr_simp"],
                "full_trad": ab["full_trad"],
                "full_simp": ab["full_simp"],
                "structure": ab["structure"],
                "components": " + ".join(ab["components_simp"]),
                "source_raw": ab["source_raw"]
            })

    with open(OUTPUT_ABBREV_JSON, "w", encoding="utf-8") as f:
        json.dump(abbrev_pairs, f, ensure_ascii=False, indent=2)

    print(f"\nWrote Abbreviation Pairs to:\n  - {OUTPUT_ABBREV_TSV}\n  - {OUTPUT_ABBREV_JSON}")

    print("\n" + "=" * 80)
    print("STEP 1 COMPLETE: All bound morphemes, cranberry pairs, and abbreviations ready for Neo4j!")
    print("=" * 80)


if __name__ == "__main__":
    main()
