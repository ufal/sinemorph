#!/usr/bin/env python3
"""
Extract Polysyllabic Loanword / Transliteration Morphemes (音译单纯词)
====================================================================
Extracts phonemic transliterations and loanwords from CC-CEDICT and MoEDict (萌典).

Linguistic Background:
  In Chinese morphology, transliterated loanwords (e.g. 咖啡 coffee, 夸克 quark,
  沙发 sofa, 幽默 humor, 基因 gene, 雷达 radar, 巧克力 chocolate, 麦克风 microphone)
  are polysyllabic monomorphemic words (音译单纯词).
  Just like classical cranberry words (连绵词 like 玻璃, 橄榄), their constituent
  characters have no independent semantic meaning within the word.
  Treating them as indivisible multi-character root morphemes:
    1. Prevents false compositional decomposition into individual characters.
    2. Allows compound words (e.g. 底夸克 bottom quark, 咖啡馆 cafe, 沙发床 sofa bed)
       to cleanly attach to the loanword as an indivisible root.

Outputs:
  - neo4j/output/transliteration_pairs.tsv & .json:
      Disyllabic (2-character) transliteration pairs formatted identically to
      cranberry_pairs.tsv (char1, char2, pinyin1, pinyin2, etc.).
  - neo4j/output/all_transliterations.tsv & .json:
      Full transliteration catalog (lengths 2, 3, 4, 5 characters) with
      etymology, source language, and foreign terms.

Usage:
  python neo4j/extract_transliterations.py
  python neo4j/extract_transliterations.py --dry-run
  python neo4j/extract_transliterations.py --merge-with-cranberry
"""

import os
import sys
import re
import csv
import json
import argparse
from collections import defaultdict
from typing import Dict, List, Set, Tuple, Any, Optional

try:
    import opencc
    t2s = opencc.OpenCC('t2s')
    s2t = opencc.OpenCC('s2t')
except Exception:
    t2s = None
    s2t = None


def to_simp(text: str) -> str:
    return t2s.convert(text) if t2s and text else text


def to_trad(text: str) -> str:
    return s2t.convert(text) if s2t and text else text


SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
REPO_ROOT = os.path.dirname(SCRIPT_DIR) if os.path.basename(SCRIPT_DIR) == "neo4j" else SCRIPT_DIR

CEDICT_PATH = os.path.join(REPO_ROOT, "data", "raw", "cedict", "cedict_ts.u8")
MOEDICT_PATH = os.path.join(REPO_ROOT, "data", "raw", "moedict", "moedict.tsv")
SINEMORPH_PATH = os.path.join(REPO_ROOT, "sinemorph-0.6.tsv")
CRANBERRY_PATH = os.path.join(SCRIPT_DIR, "output", "cranberry_pairs.tsv")

OUTPUT_TRANSLIT_PAIRS_TSV = os.path.join(SCRIPT_DIR, "output", "transliteration_pairs.tsv")
OUTPUT_TRANSLIT_PAIRS_JSON = os.path.join(SCRIPT_DIR, "output", "transliteration_pairs.json")
OUTPUT_ALL_TRANSLIT_TSV = os.path.join(SCRIPT_DIR, "output", "all_transliterations.tsv")
OUTPUT_ALL_TRANSLIT_JSON = os.path.join(SCRIPT_DIR, "output", "all_transliterations.json")

# Meta-linguistic terms to exclude (false positives matching dictionary definitions)
EXCLUDED_WORDS = {
    '借詞', '借词', '外來詞', '外来词', '外來語', '外来语',
    '音譯', '音译', '譯音', '译音', '意譯', '意译',
    '假借', '六書', '六书', '諧音', '谐音', '翻譯', '翻译',
    '雙聲', '双声', '疊韻', '叠韵', '轉注', '转注', '指事', '象形', '會意', '会意', '形聲', '形声'
}


def is_all_cjk(s: str) -> bool:
    """Checks if a string consists entirely of CJK ideographs."""
    if not s:
        return False
    for c in s:
        code = ord(c)
        if not (
            0x4E00 <= code <= 0x9FFF or      # CJK Unified Ideographs
            0x3400 <= code <= 0x4DBF or      # CJK Extension A
            0x20000 <= code <= 0x2A6DF or    # CJK Extension B
            0x2A700 <= code <= 0x2B73F or    # CJK Extension C
            0xF900 <= code <= 0xFAFF         # CJK Compatibility Ideographs
        ):
            return False
    return True


def load_pinyin_lookup() -> Dict[str, List[str]]:
    """Builds a comprehensive lookup of syllable lists for Chinese words."""
    lookup: Dict[str, List[str]] = {}

    # 1. Sinemorph 0.6
    if os.path.exists(SINEMORPH_PATH):
        with open(SINEMORPH_PATH, "r", encoding="utf-8") as f:
            for r in csv.DictReader(f, delimiter="\t"):
                hw = r.get("headword", "").strip()
                pron = r.get("pronunc", "").split(" / ")[0].strip()
                if hw and pron:
                    sylls = re.findall(r'[a-zA-ZüÜ:]+[1-5]?', pron)
                    if len(sylls) >= 2:
                        lookup[hw] = [s.lower() for s in sylls]
                        lookup[to_trad(hw)] = [s.lower() for s in sylls]

    # 2. CC-CEDICT
    if os.path.exists(CEDICT_PATH):
        with open(CEDICT_PATH, "r", encoding="utf-8") as f:
            for line in f:
                if line.startswith("#"):
                    continue
                m = re.match(r'^(\S+)\s+(\S+)\s+\[+([^\]]+)\]+', line.strip())
                if m:
                    trad, simp, py = m.groups()
                    sylls = re.findall(r'[a-zA-ZüÜ:]+[1-5]?', py)
                    if len(sylls) >= 2:
                        syll_list = [s.lower() for s in sylls]
                        if trad not in lookup:
                            lookup[trad] = syll_list
                        if simp not in lookup:
                            lookup[simp] = syll_list

    return lookup


def extract_from_moedict() -> Dict[str, Dict[str, Any]]:
    """Extracts phonetic transliteration entries from MoEDict definitions."""
    results: Dict[str, Dict[str, Any]] = {}

    if not os.path.exists(MOEDICT_PATH):
        print(f"Warning: MoEDict not found at {MOEDICT_PATH}")
        return results

    moe_lang_re = re.compile(
        r'(?:為|係|乃|譯自|音譯自)?(?:英語|法語|德語|日語|俄語|梵語|胡語|西班牙語|拉丁語|外語|西語|日文|英文|滿語|蒙語|藏語|波斯語|阿拉伯語|義大利語|義語|希臘語|泰語|荷蘭語|葡萄牙語|突厥語|巴利語|馬來語|印尼語)[^。，；\n]*?(?:音譯|借詞|譯音|外來語|外來詞)'
    )
    moe_fallback_re = re.compile(r'\b(?:音譯自|譯自|外來語音譯|外語借詞|音譯詞)\b')

    with open(MOEDICT_PATH, "r", encoding="utf-8") as f:
        for line in f:
            parts = line.strip().split("\t")
            if len(parts) < 4:
                continue
            hw, uid, py, defn = parts[0], parts[1], parts[2], parts[3]
            L = len(hw)
            if L < 2 or L > 5 or not is_all_cjk(hw) or hw in EXCLUDED_WORDS:
                continue

            if moe_lang_re.search(defn) or moe_fallback_re.search(defn):
                lang_match = re.search(
                    r'(英語|法語|德語|日語|俄語|梵語|胡語|西班牙語|拉丁語|外語|西語|日文|英文|滿語|蒙語|藏語|波斯語|阿拉伯語|義大利語|希臘語|泰語|荷蘭語|葡萄牙語|突厥語|巴利語|馬來語)',
                    defn
                )
                lang = lang_match.group(1) if lang_match else "unknown"

                foreign_match = re.search(
                    r'(?:音譯自|為|譯自|英語|法語|德語|日語|俄語|梵語|阿拉伯語|拉丁語)([a-zA-Z\-\'\s]+)(?:的?音譯|借詞)',
                    defn
                )
                foreign_term = foreign_match.group(1).strip() if foreign_match else ""

                trad = hw
                simp = to_simp(hw)
                results[trad] = {
                    "word_trad": trad,
                    "word_simp": simp,
                    "char_length": L,
                    "source_lang": lang,
                    "foreign_term": foreign_term,
                    "moe_defn": defn.strip(),
                    "cedict_gloss": "",
                    "sources": ["moedict"]
                }

    print(f"Extracted {len(results):,} candidates from MoEDict.")
    return results


def extract_from_cedict(existing_results: Dict[str, Dict[str, Any]]) -> Dict[str, Dict[str, Any]]:
    """Extracts phonetic transliteration entries from CC-CEDICT glosses."""
    results = dict(existing_results)

    if not os.path.exists(CEDICT_PATH):
        print(f"Warning: CEDICT not found at {CEDICT_PATH}")
        return results

    cedict_re = re.compile(
        r'(\(loanword\b|\(loanword from\b|\(transliteration\b|transliteration of\b|transliterated from\b|\(phonetic loan\b|\(phonetic translation\b)',
        re.IGNORECASE
    )

    with open(CEDICT_PATH, "r", encoding="utf-8") as f:
        for line in f:
            if line.startswith("#"):
                continue
            m = re.match(r'^(\S+)\s+(\S+)\s+\[+([^\]]+)\]+\s+/(.*)/$', line.strip())
            if not m:
                continue
            trad, simp, pinyin, gloss = m.groups()
            L = len(simp)
            if L < 2 or L > 5 or not is_all_cjk(simp) or simp in EXCLUDED_WORDS or trad in EXCLUDED_WORDS:
                continue

            if cedict_re.search(gloss):
                lang_match = re.search(
                    r'\b(English|French|German|Japanese|Russian|Sanskrit|Spanish|Latin|Arabic|Persian|Italian|Greek|Portuguese|Dutch|Hindi|Tibetan|Mongolian)\b',
                    gloss,
                    re.IGNORECASE
                )
                lang = lang_match.group(1).capitalize() if lang_match else "unknown"

                foreign_match = re.search(
                    r'(?:loanword from|transliteration of)\s+(?:[a-zA-Z]+\s+)?["\']?([a-zA-Z\-\'\s]+)["\']?',
                    gloss,
                    re.IGNORECASE
                )
                foreign_term = foreign_match.group(1).strip() if foreign_match else ""

                if trad in results:
                    results[trad]["word_simp"] = simp
                    results[trad]["cedict_gloss"] = gloss
                    if foreign_term and not results[trad]["foreign_term"]:
                        results[trad]["foreign_term"] = foreign_term
                    if "cedict" not in results[trad]["sources"]:
                        results[trad]["sources"].append("cedict")
                elif simp in results:
                    results[simp]["word_simp"] = simp
                    results[simp]["cedict_gloss"] = gloss
                    if foreign_term and not results[simp]["foreign_term"]:
                        results[simp]["foreign_term"] = foreign_term
                    if "cedict" not in results[simp]["sources"]:
                        results[simp]["sources"].append("cedict")
                else:
                    results[trad] = {
                        "word_trad": trad,
                        "word_simp": simp,
                        "char_length": L,
                        "source_lang": lang,
                        "foreign_term": foreign_term,
                        "moe_defn": "",
                        "cedict_gloss": gloss,
                        "sources": ["cedict"]
                    }

    print(f"Total merged candidates after CEDICT: {len(results):,}.")
    return results


def resolve_syllables_and_filter(
    raw_results: Dict[str, Dict[str, Any]],
    pinyin_lookup: Dict[str, List[str]],
    existing_cranberry: Set[str]
) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    """
    Resolves exact syllable readings for each transliteration.
    Returns:
      1. disyllabic_pairs: 2-character words formatted identically to cranberry_pairs.tsv.
      2. all_translit: all words (lengths 2, 3, 4, 5) with component pinyins.
    """
    disyllabic_pairs: List[Dict[str, Any]] = []
    all_translit: List[Dict[str, Any]] = []

    for trad, item in raw_results.items():
        L = item["char_length"]
        simp = item["word_simp"]

        sylls = pinyin_lookup.get(trad) or pinyin_lookup.get(simp)
        if not sylls or len(sylls) < L:
            continue

        matched_sylls = sylls[:L]
        word_py = " ".join(matched_sylls)

        all_translit.append({
            "word_trad": trad,
            "word_simp": simp,
            "char_length": L,
            "word_pinyin": word_py,
            "components_trad": list(trad),
            "components_simp": list(simp),
            "components_pinyin": matched_sylls,
            "source_lang": item["source_lang"],
            "foreign_term": item["foreign_term"],
            "sources": "|".join(item["sources"]),
            "is_in_cranberry": trad in existing_cranberry or simp in existing_cranberry,
            "cedict_gloss": item["cedict_gloss"],
            "moe_defn": item["moe_defn"]
        })

        # Disyllabic formatting (length == 2)
        if L == 2:
            p1, p2 = matched_sylls[0], matched_sylls[1]
            c1_trad, c2_trad = trad[0], trad[1]
            c1_simp, c2_simp = simp[0], simp[1]
            disyllabic_pairs.append({
                "word_trad": trad,
                "word_simp": simp,
                "word_pinyin": word_py,
                "cranberry_morpheme_id": f"{trad}_{word_py}",
                "char1_trad": c1_trad,
                "char1_simp": c1_simp,
                "pinyin1": p1,
                "base1": re.sub(r'[1-5]', '', p1),
                "char2_trad": c2_trad,
                "char2_simp": c2_simp,
                "pinyin2": p2,
                "base2": re.sub(r'[1-5]', '', p2),
                "source_lang": item["source_lang"],
                "foreign_term": item["foreign_term"],
                "sources": "|".join(item["sources"]),
                "is_in_cranberry": trad in existing_cranberry or simp in existing_cranberry
            })

    return disyllabic_pairs, all_translit


def save_outputs(
    disyllabic_pairs: List[Dict[str, Any]],
    all_translit: List[Dict[str, Any]],
    output_dir: str,
    merge_with_cranberry: bool = False
):
    """Writes output TSV and JSON files."""
    os.makedirs(output_dir, exist_ok=True)

    # 1. Disyllabic Transliteration Pairs
    tsv_pairs = os.path.join(output_dir, "transliteration_pairs.tsv")
    json_pairs = os.path.join(output_dir, "transliteration_pairs.json")

    pair_fields = [
        "word_trad", "word_simp", "word_pinyin", "cranberry_morpheme_id",
        "char1_trad", "char1_simp", "pinyin1", "base1",
        "char2_trad", "char2_simp", "pinyin2", "base2",
        "source_lang", "foreign_term", "sources", "is_in_cranberry"
    ]

    with open(tsv_pairs, "w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=pair_fields, delimiter="\t")
        writer.writeheader()
        for r in disyllabic_pairs:
            writer.writerow(r)

    with open(json_pairs, "w", encoding="utf-8") as f:
        json.dump(disyllabic_pairs, f, ensure_ascii=False, indent=2)

    print(f"Saved {len(disyllabic_pairs):,} disyllabic transliterations to:")
    print(f"  • {tsv_pairs}")
    print(f"  • {json_pairs}")

    # 2. All Transliterations Catalog
    tsv_all = os.path.join(output_dir, "all_transliterations.tsv")
    json_all = os.path.join(output_dir, "all_transliterations.json")

    all_fields = [
        "word_trad", "word_simp", "char_length", "word_pinyin",
        "source_lang", "foreign_term", "sources", "is_in_cranberry",
        "cedict_gloss", "moe_defn"
    ]

    with open(tsv_all, "w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=all_fields, delimiter="\t")
        writer.writeheader()
        for r in all_translit:
            # write row with selected fields
            row_dict = {k: r.get(k, "") for k in all_fields}
            writer.writerow(row_dict)

    with open(json_all, "w", encoding="utf-8") as f:
        json.dump(all_translit, f, ensure_ascii=False, indent=2)

    print(f"Saved {len(all_translit):,} total transliterations (all lengths) to:")
    print(f"  • {tsv_all}")
    print(f"  • {json_all}")

    # 3. Optional: Merge into cranberry_pairs.tsv
    if merge_with_cranberry:
        cran_path = CRANBERRY_PATH
        existing_rows: List[Dict[str, Any]] = []
        existing_keys: Set[str] = set()

        cran_fields = [
            "word_trad", "word_simp", "word_pinyin", "cranberry_morpheme_id",
            "char1_trad", "char1_simp", "pinyin1", "base1",
            "char2_trad", "char2_simp", "pinyin2", "base2", "sources"
        ]

        if os.path.exists(cran_path):
            with open(cran_path, "r", encoding="utf-8") as f:
                for r in csv.DictReader(f, delimiter="\t"):
                    existing_rows.append(r)
                    existing_keys.add(r["word_trad"])
                    existing_keys.add(r["word_simp"])

        added_cnt = 0
        for p in disyllabic_pairs:
            if p["word_trad"] not in existing_keys and p["word_simp"] not in existing_keys:
                clean_row = {k: p.get(k, "") for k in cran_fields}
                existing_rows.append(clean_row)
                existing_keys.add(p["word_trad"])
                existing_keys.add(p["word_simp"])
                added_cnt += 1

        with open(cran_path, "w", encoding="utf-8", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=cran_fields, delimiter="\t")
            writer.writeheader()
            for r in existing_rows:
                writer.writerow(r)

        # Also write cranberry_pairs.json
        cran_json_path = os.path.join(output_dir, "cranberry_pairs.json")
        with open(cran_json_path, "w", encoding="utf-8") as f:
            json.dump(existing_rows, f, ensure_ascii=False, indent=2)

        print(f"\nMerged {added_cnt:,} new transliterations into cranberry_pairs.tsv:")
        print(f"  • Total entries in {cran_path}: {len(existing_rows):,}")


def main():
    parser = argparse.ArgumentParser(
        description="Extract Polysyllabic Loanword / Transliteration Morphemes (音译单纯词)"
    )
    parser.add_argument(
        "--output-dir",
        default=os.path.join(SCRIPT_DIR, "output"),
        help="Directory to write output TSV/JSON files (default: neo4j/output)"
    )
    parser.add_argument(
        "--merge-with-cranberry",
        action="store_true",
        help="Merge 2-character transliterations directly into neo4j/output/cranberry_pairs.tsv"
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Perform extraction and print statistics without writing files"
    )
    args = parser.parse_args()

    print("=" * 80)
    print("EXTRACTING POLYSYLLABIC TRANSLITERATION MORPHEMES (CEDICT + MOEDICT)")
    print("=" * 80)

    # 1. Load existing cranberry pairs for deduplication
    existing_cranberry: Set[str] = set()
    if os.path.exists(CRANBERRY_PATH):
        with open(CRANBERRY_PATH, "r", encoding="utf-8") as f:
            for r in csv.DictReader(f, delimiter="\t"):
                existing_cranberry.add(r["word_trad"])
                existing_cranberry.add(r["word_simp"])
    print(f"Loaded {len(existing_cranberry):,} existing cranberry words for cross-reference.")

    # 2. Load Pinyin lookup
    pinyin_lookup = load_pinyin_lookup()
    print(f"Loaded {len(pinyin_lookup):,} lexical pinyin entries.")

    # 3. Extract from MoEDict and CC-CEDICT
    raw_results = extract_from_moedict()
    raw_results = extract_from_cedict(raw_results)

    # 4. Resolve syllables and categorize
    disyllabic_pairs, all_translit = resolve_syllables_and_filter(
        raw_results, pinyin_lookup, existing_cranberry
    )

    by_len = defaultdict(int)
    for t in all_translit:
        by_len[t["char_length"]] += 1

    print("\nExtraction Summary by Word Length:")
    for l in sorted(by_len.keys()):
        print(f"  • Length {l}: {by_len[l]:,d} words")

    new_disyllabic = [d for d in disyllabic_pairs if not d["is_in_cranberry"]]
    print(f"\nDisyllabic Transliterations (length = 2): {len(disyllabic_pairs):,d}")
    print(f"  • Already in cranberry_pairs.tsv: {len(disyllabic_pairs) - len(new_disyllabic):,d}")
    print(f"  • Brand NEW disyllabic roots:    {len(new_disyllabic):,d}")

    # Top sample inspect
    print("\nSample Target Transliterations Extracted:")
    targets = ["咖啡", "夸克", "沙发", "幽默", "雷达", "基因", "雪茄", "吉普", "可乐", "巧克力", "马拉松"]
    for word in targets:
        match = next((t for t in all_translit if t["word_simp"] == word or t["word_trad"] == word), None)
        if match:
            print(f"  ✓ {word:4s} ({match['word_trad']:4s}) [{match['word_pinyin']:12s}]: {match['source_lang']:8s} {match['foreign_term']:15s} | {match['sources']}")
        else:
            print(f"  ✗ {word:4s} (not matched)")

    if args.dry_run:
        print("\n[Dry Run] No files written to disk.")
        return

    # 5. Save outputs
    print("\nWriting outputs...")
    save_outputs(
        disyllabic_pairs,
        all_translit,
        args.output_dir,
        merge_with_cranberry=args.merge_with_cranberry
    )
    print("\nDone!")


if __name__ == "__main__":
    main()
