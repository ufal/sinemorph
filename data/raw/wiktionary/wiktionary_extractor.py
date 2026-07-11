import json
import csv

def create_modern_chinese_dict(input_jsonl, output_tsv):
    # Tags that indicate a non-modern or non-standard usage
    archaic_tags = {"Classical Chinese", "literary", "archaic", "obsolete", "historical"}

    with open(input_jsonl, 'r', encoding='utf-8') as infile, \
         open(output_tsv, 'w', encoding='utf-8', newline='') as outfile:

        writer = csv.writer(outfile, delimiter='\t')
        # No header row -- consistent with cedict.tsv

        for line in infile:
            data = json.loads(line)

            # 1. CRITICAL: Ensure the entry is actually Chinese
            if data.get('lang_code') != 'zh':
                continue

            # 2. Skip structural lines (like the "hard-redirect" in your first line)
            if 'word' not in data or 'pos' not in data or 'senses' not in data:
                continue

            word = data['word']
            pos = data['pos']
            senses = data['senses']
            sounds = data.get('sounds', [])

            # 3. Filter out Classical/Archaic Part of Speech usages
            modern_senses = [
                s for s in senses
                if not set(s.get('tags', [])).intersection(archaic_tags)
            ]
            if not modern_senses:
                continue

            # 4. Extract Mandarin pinyin (Standard Mandarin Hanyu Pinyin only)
            # Tags must include: "Mandarin", "Standard-Chinese", "Pinyin" and
            # NOT "Taiwan"
            pinyins = []
            for sound in sounds:
                tags = sound.get('tags', [])
                if tags and 'Mandarin' in tags and 'Standard-Chinese' in tags and 'Pinyin' in tags and 'Taiwan' not in tags:
                    if 'zh_pron' in sound:
                        pinyins.append(sound['zh_pron'])
                    elif 'pinyin' in sound:
                        pinyins.append(sound['pinyin'])
            pinyin_string = " | ".join(dict.fromkeys(pinyins)) if pinyins else "N/A"

            # 5. Collect English glosses from modern senses, joined like cedict definitions
            glosses = []
            for sense in modern_senses:
                for g in sense.get('glosses', []):
                    if g and g not in glosses:
                        glosses.append(g)
            definition = " / ".join(glosses) if glosses else "N/A"

            writer.writerow([word, pinyin_string, pos, definition])

create_modern_chinese_dict('zh-extract.jsonl', 'wiktionary.tsv')
