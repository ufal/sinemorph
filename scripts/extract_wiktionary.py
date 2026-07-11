import argparse
import json
from collections import defaultdict
from extract_utils import clean_list, clean_meaning, write_extracted_data
from opencc import OpenCC

def parse_wiktionary(input_path):
    t2s = OpenCC('t2s')
    headers = ["simplified", "traditional", "pinyin", "bopomofo", "pos", "meaning_en", "meaning_zh", "synonyms", "antonyms", "tags"]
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
                
                raw_simp = simp if simp else trad
                actual_simp = t2s.convert(raw_simp)
                actual_trad = trad if trad != actual_simp else ""

                pos = item.get("pos", "")
                
                pinyin = []
                bopo = []
                for sound in item.get("sounds", []):
                    tags = sound.get("tags", [])
                    if "Mandarin" in tags and "Standard-Chinese" in tags and "Pinyin" in tags and "Taiwan" not in tags and "zh_pron" in sound:
                        pinyin.append(sound["zh_pron"])
                    if "Mandarin" in tags and "Standard-Chinese" in tags and "Bopomofo" in tags and "Taiwan" not in tags and "zh_pron" in sound:
                        bopo.append(sound["zh_pron"])
                
                m_zh = []
                m_en = []
                w_tags = []
                for sense in item.get("senses", []):
                    for g in sense.get("glosses", []):
                        m_zh.append(g)
                    for t in sense.get("translations", []):
                        if t.get("lang_code") == "en":
                            m_en.append(t.get("word", ""))
                    for tg in sense.get("tags", []):
                        w_tags.append(tg)
                
                syn = [s.get("word", "") for s in item.get("synonyms", []) if s.get("word")]
                ant = [a.get("word", "") for a in item.get("antonyms", []) if a.get("word")]

                if pos == "soft-redirect" and "no-gloss" in w_tags:
                    continue

                data[actual_simp].append({
                    "simplified": actual_simp,
                    "traditional": actual_trad,
                    "pinyin": clean_list(pinyin),
                    "bopomofo": clean_list(bopo),
                    "pos": pos,
                    "meaning_en": clean_meaning(m_en),
                    "meaning_zh": clean_meaning(m_zh),
                    "synonyms": clean_list(syn),
                    "antonyms": clean_list(ant),
                    "tags": clean_list(w_tags)
                })
                if i % 500000 == 0 and i > 0:
                    print(f"  Processed {i} Wiktionary lines...")
    except FileNotFoundError:
        print(f"Warning: {input_path} not found.")
    return headers, data

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--input", required=True)
    parser.add_argument("--output", required=True)
    args = parser.parse_args()

    print(f"Extracting Wiktionary from {args.input}...")
    headers, data = parse_wiktionary(args.input)
    write_extracted_data(data, headers, args.output)
    print(f"Done! Extracted {len(data)} unique simplified lemmas to {args.output}")

if __name__ == "__main__":
    main()
