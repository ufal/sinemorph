import re
import csv
import sys
from collections import defaultdict

# Increase CSV structural limits
maxInt = sys.maxsize
while True:
    try:
        csv.field_size_limit(maxInt)
        break
    except OverflowError:
        maxInt = int(maxInt / 10)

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
    # Buckets for mergeable rows: (simp, pinyin_normalized) -> list of rows
    buckets = defaultdict(list)
    
    for row in rows:
        simp = row["simplified"]
        if is_proper_noun_or_name(row):
            unmergeable.append(row)
        else:
            # For extraction, we group by pinyin if it exists, otherwise just simp
            pinyin = normalize_pinyin(row.get("pinyin", ""))
            buckets[(simp, pinyin)].append(row)
    
    final_rows = unmergeable
    for (simp, pinyin), bucket_rows in buckets.items():
        if len(bucket_rows) == 1:
            final_rows.append(bucket_rows[0])
        else:
            # Merge rows in the same bucket
            merged = {h: "" for h in headers}
            merged["simplified"] = simp
            if "pinyin" in headers:
                merged["pinyin"] = bucket_rows[0].get("pinyin", "") # Keep first pinyin
            
            for r in bucket_rows:
                for h in headers:
                    if h in ["simplified", "pinyin"]:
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
                        parts1 = [p.strip() for p in v1.replace(" / ", " | ").split(" | ") if p.strip()]
                        parts2 = [p.strip() for p in v2.replace(" / ", " | ").split(" | ") if p.strip()]
                        seen = set(parts1)
                        to_add = [p for p in parts2 if p not in seen]
                        if to_add:
                            merged[h] = v1 + sep + sep.join(to_add)
            final_rows.append(merged)
            
    return final_rows

def write_extracted_data(data, headers, output_path):
    import csv
    import os
    if os.path.dirname(output_path):
        os.makedirs(os.path.dirname(output_path), exist_ok=True)
    with open(output_path, "w", encoding="utf-8", newline="") as fout:
        writer = csv.DictWriter(fout, fieldnames=headers, delimiter="\t")
        writer.writeheader()
        
        for simp in sorted(data.keys()):
            rows_to_write = group_and_merge_rows(data[simp], headers)
            for row in rows_to_write:
                writer.writerow(row)
