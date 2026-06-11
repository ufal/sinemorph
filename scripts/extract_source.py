"""
Parses specific raw datasets (cedict, wiktionary, etc.) into uniform TSV schemas.
"""

import os
import re
import csv
import json
import sys
import argparse
from collections import defaultdict
from opencc import OpenCC

# Increase CSV structural limits
maxInt = sys.maxsize
while True:
    try:
        csv.field_size_limit(maxInt)
        break
    except OverflowError:
        maxInt = int(maxInt / 10)

# Initialize OpenCC for Simplified to Traditional conversion
s2t = OpenCC('s2t')

def clean_list(l):
    seen = set()
    res = []
    for items in l:
        if isinstance(items, str):
            # Split by comma or traditional full-width comma
            for x in items.replace("，", ",").split(","):
                x = x.strip()
                if x and x not in seen:
                    res.append(x)
                    seen.add(x)
    return " | ".join(res)

def clean_meaning(l):
    seen = set()
    res = []
    for s in l:
        if not s:
            continue
        s = str(s).replace("\r", "").replace("\n", " ")
        s = re.sub(r"\s+", " ", s)
        s = s.strip()
        if s and s not in seen:
            res.append(s)
            seen.add(s)
    return " / ".join(res)

def normalize_pinyin(p):
    """Normalize pinyin for comparison (lowercase, no spaces, no tone marks/numbers/brackets)."""
    if not p: return ""
    p = p.lower().replace(" ", "")
    # Handle ü conversion
    p = p.replace("ü", "u").replace("v", "u")
    # Remove tone marks
    p = p.replace("ā", "a").replace("á", "a").replace("ǎ", "a").replace("à", "a")
    p = p.replace("ē", "e").replace("é", "e").replace("ě", "e").replace("è", "e")
    p = p.replace("ī", "i").replace("í", "i").replace("ǐ", "i").replace("ì", "i")
    p = p.replace("ō", "o").replace("ó", "o").replace("ǒ", "o").replace("ò", "o")
    p = p.replace("ū", "u").replace("ú", "u").replace("ǔ", "u").replace("ù", "u")
    # Remove everything that isn't a-z
    p = re.sub(r"[^a-z]", "", p)
    return p

def is_proper_noun_or_name(row):
    """Check if a row represents a proper noun or name."""
    # Check pos field if it exists
    pos = row.get("pos", "").lower()
    if "propn" in pos or "name" in pos or "surname" in pos or "地名" in pos or "人名" in pos or "專名" in pos:
        return True
    
    # Check meaning fields
    for h in ["meaning_en", "meaning_zh"]:
        val = row.get(h, "").lower()
        if "(name)" in val or "(surname)" in val or "(given name)" in val or "(place name)" in val:
            return True
            
    return False

def group_and_merge_rows(rows, headers):
    """Group rows by mergeability and return a list of merged/unmerged rows."""
    if not rows:
        return []
    
    # Rows that should NEVER be merged
    unmergeable = []
    # Buckets for mergeable rows: (trad, pinyin_normalized) -> list of rows
    buckets = defaultdict(list)
    
    for row in rows:
        trad = row["traditional"]
        if is_proper_noun_or_name(row):
            unmergeable.append(row)
        else:
            # For extraction, we group by pinyin if it exists, otherwise just trad
            pinyin = normalize_pinyin(row.get("pinyin", ""))
            buckets[(trad, pinyin)].append(row)
    
    final_rows = unmergeable
    for (trad, pinyin), bucket_rows in buckets.items():
        if len(bucket_rows) == 1:
            final_rows.append(bucket_rows[0])
        else:
            # Merge rows in the same bucket
            merged = {h: "" for h in headers}
            merged["traditional"] = trad
            if "pinyin" in headers:
                merged["pinyin"] = bucket_rows[0].get("pinyin", "") # Keep first pinyin
            
            for r in bucket_rows:
                for h in headers:
                    if h in ["traditional", "pinyin"]:
                        continue
                    v2 = r.get(h, "").strip()
                    if not v2:
                        continue
                        
                    if h == "freq":
                        v1 = merged[h]
                        freq1 = int(v1) if v1 and v1.isdigit() else 0
                        freq2 = int(v2) if v2 and v2.isdigit() else 0
                        merged[h] = str(freq1 + freq2)
                        continue

                    v1 = merged[h]
                    if not v1:
                        merged[h] = v2
                    elif v1 == v2:
                        continue
                    else:
                        sep = " / " if "meaning" in h else " | "
                        # Deduplicate while joining
                        parts1 = [p.strip() for p in v1.replace(" / ", " | ").split(" | ")]
                        parts2 = [p.strip() for p in v2.replace(" / ", " | ").split(" | ")]
                        seen = set(parts1)
                        to_add = [p for p in parts2 if p not in seen]
                        if to_add:
                            merged[h] = v1 + sep + sep.join(to_add)
            final_rows.append(merged)
            
    return final_rows

def parse_cedict(input_path):
    headers = ["traditional", "simplified", "pinyin", "meaning_en"]
    data = defaultdict(list)
    try:
        with open(input_path, "r", encoding="utf-8") as f:
            for line in f:
                if line.startswith("#"):
                    continue
                match = re.match(r"^(\S+)\s+(\S+)\s+\[(.*?)\]\s+/(.*)/", line)
                if match:
                    trad, simp, pinyin, meaning = match.groups()
                    data[trad].append({
                        "traditional": trad,
                        "simplified": simp if simp != trad else "",
                        "pinyin": pinyin,
                        "meaning_en": clean_meaning(meaning.split("/"))
                    })
    except FileNotFoundError:
        print(f"Warning: {input_path} not found.")
    return headers, data

def parse_intercorp(input_path):
    headers = ["traditional", "simplified", "pos", "freq"]
    data = defaultdict(list)
    try:
        with open(input_path, "r", encoding="utf-8") as f:
            # Skip the header
            next(f, None)
            for line in f:
                parts = line.strip().split("\t")
                if len(parts) >= 3:
                    # word, pos, count
                    simp = parts[0].strip()
                    pos = parts[1].strip()
                    freq = parts[2].strip()
                    
                    # Filter for Han characters and meaningful frequency
                    if not re.match(r"^[\u4e00-\u9fff]+$", simp):
                        continue
                    if not freq.isdigit() or int(freq) < 10:
                        continue
                        
                    trad = s2t.convert(simp)
                    data[trad].append({
                        "traditional": trad,
                        "simplified": simp if simp != trad else "",
                        "pos": f"{pos}:{freq}",
                        "freq": freq
                    })
    except FileNotFoundError:
        print(f"Warning: {input_path} not found.")
    return headers, data

def parse_leipzig(input_path):
    headers = ["traditional", "simplified", "pos", "freq"]
    data = defaultdict(list)
    try:
        with open(input_path, "r", encoding="utf-8") as f:
            # Skip the header
            next(f, None)
            for line in f:
                parts = line.strip().split("\t")
                if len(parts) >= 3:
                    # word, pos, count
                    simp = parts[0].strip()
                    pos = parts[1].strip()
                    freq = parts[2].strip()
                    
                    # Filter for Han characters and meaningful frequency
                    if not re.match(r"^[\u4e00-\u9fff]+$", simp):
                        continue
                    if not freq.isdigit() or int(freq) < 10:
                        continue
                        
                    trad = s2t.convert(simp)
                    data[trad].append({
                        "traditional": trad,
                        "simplified": simp if simp != trad else "",
                        "pos": f"{pos}:{freq}",
                        "freq": freq
                    })
    except FileNotFoundError:
        print(f"Warning: {input_path} not found.")
    return headers, data

def parse_moedict(input_path):
    headers = ["traditional", "pinyin", "bopomofo", "meaning_zh", "pos", "synonyms", "antonyms"]
    data = defaultdict(list)
    try:
        with open(input_path, "r", encoding="utf-8") as f:
            reader = csv.DictReader(f)
            for row in reader:
                trad = row.get("字詞名")
                if not trad:
                    continue
                
                pos = []
                m_zh = []
                meaning_str = row.get("釋義", "")
                if meaning_str:
                    m_zh.append(meaning_str)
                    pos_matches = re.findall(r"\[(.*?)\]", meaning_str)
                    if pos_matches:
                        pos.extend(pos_matches)

                data[trad].append({
                    "traditional": trad,
                    "pinyin": row.get("漢語拼音", ""),
                    "bopomofo": row.get("注音一式", ""),
                    "meaning_zh": clean_meaning(m_zh),
                    "pos": clean_list(pos),
                    "synonyms": row.get("相似詞", ""),
                    "antonyms": row.get("相反詞", "")
                })
    except FileNotFoundError:
        print(f"Warning: {input_path} not found.")
    return headers, data

def parse_wiktionary(input_path):
    headers = ["traditional", "simplified", "pinyin", "bopomofo", "pos", "meaning_en", "meaning_zh", "synonyms", "antonyms"]
    data = defaultdict(list)
    try:
        with open(input_path, "r", encoding="utf-8") as f:
            for i, line in enumerate(f):
                if '"lang_code": "zh"' not in line:
                    continue
                try:
                    item = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if item.get("lang_code") != "zh":
                    continue
                word = item.get("word")
                if not word:
                    continue
                
                trad = word
                simp = ""
                for form in item.get("forms", []):
                    tags = form.get("tags", [])
                    if "Simplified-Chinese" in tags:
                        simp = form.get("form", "")
                    elif "Traditional-Chinese" in tags:
                        trad = form.get("form", "")
                        simp = word
                if simp == trad:
                    simp = ""

                pos = item.get("pos", "")
                
                pinyin = []
                bopo = []
                for sound in item.get("sounds", []):
                    tags = sound.get("tags", [])
                    if "Mandarin" in tags and "Pinyin" in tags and "zh_pron" in sound:
                        pinyin.append(sound["zh_pron"])
                    if "Mandarin" in tags and "Bopomofo" in tags and "zh_pron" in sound:
                        bopo.append(sound["zh_pron"])
                
                m_zh = []
                m_en = []
                for sense in item.get("senses", []):
                    for g in sense.get("glosses", []):
                        m_zh.append(g)
                    for t in sense.get("translations", []):
                        if t.get("lang_code") == "en":
                            m_en.append(t.get("word", ""))
                
                syn = [s.get("word", "") for s in item.get("synonyms", []) if s.get("word")]
                ant = [a.get("word", "") for a in item.get("antonyms", []) if a.get("word")]

                data[trad].append({
                    "traditional": trad,
                    "simplified": simp,
                    "pinyin": clean_list(pinyin),
                    "bopomofo": clean_list(bopo),
                    "pos": pos,
                    "meaning_en": clean_meaning(m_en),
                    "meaning_zh": clean_meaning(m_zh),
                    "synonyms": clean_list(syn),
                    "antonyms": clean_list(ant)
                })
                if i % 500000 == 0 and i > 0:
                    print(f"  Processed {i} Wiktionary lines...")
    except FileNotFoundError:
        print(f"Warning: {input_path} not found.")
    return headers, data

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--source", required=True, choices=["cedict", "intercorp", "leipzig", "moedict", "wiktionary"])
    parser.add_argument("--input", required=True)
    parser.add_argument("--output", required=True)
    args = parser.parse_args()

    parsers = {
        "cedict": parse_cedict,
        "intercorp": parse_intercorp,
        "leipzig": parse_leipzig,
        "moedict": parse_moedict,
        "wiktionary": parse_wiktionary
    }

    print(f"Extracting {args.source} from {args.input}...")
    headers, data = parsers[args.source](args.input)

    with open(args.output, "w", encoding="utf-8", newline="") as fout:
        writer = csv.DictWriter(fout, fieldnames=headers, delimiter="\t")
        writer.writeheader()
        
        for trad in sorted(data.keys()):
            rows_to_write = group_and_merge_rows(data[trad], headers)
            for row in rows_to_write:
                writer.writerow(row)

    print(f"Done! Extracted {len(data)} unique lemmas to {args.output}")

if __name__ == "__main__":
    main()
