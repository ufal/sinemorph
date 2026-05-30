import os
import xml.etree.ElementTree as ET

corpus_dir = r"e:\sinemorph\data\raw\intercorp\corpus"
files = [
    "_SUBTITLES.zh-00.xml",
    "_SYNDICATE_2017.zh-00.xml",
    "_SYNDICATE_2018.zh-00.xml",
    "_SYNDICATE_2019.zh-00.xml",
    "_SYNDICATE_2020.zh-00.xml",
    "_SYNDICATE_2021.zh-00.xml",
    "jen-ctyri_knihy.zh-00.xml",
    "ju-dva_liangy_ryzoveho.zh-00.xml",
    "su-manzelky_a_konkubin.zh-00.xml"
]

print("File Name | Size (MB) | Sentences", flush=True)
print("-" * 50, flush=True)

total_sentences = 0
for fname in files:
    fpath = os.path.join(corpus_dir, fname)
    if not os.path.exists(fpath):
        print(f"Skipping {fname} (not found)")
        continue
    
    size_mb = os.path.getsize(fpath) / (1024 * 1024)
    
    # Count sentences using ET.iterparse
    s_count = 0
    try:
        context = ET.iterparse(fpath, events=("end",))
        for event, elem in context:
            if elem.tag == "s" or elem.tag.endswith("}s"):
                s_count += 1
            # Clear element to free memory
            elem.clear()
    except Exception as e:
        print(f"Error parsing {fname}: {e}")
        continue
        
    print(f"{fname:<30} | {size_mb:>9.2f} | {s_count:,}", flush=True)
    total_sentences += s_count

print("-" * 50, flush=True)
print(f"Total Sentences across all files: {total_sentences:,}", flush=True)
