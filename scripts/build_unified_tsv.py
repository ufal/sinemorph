import os
import re
import csv
import json
import sys
import argparse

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


def write_row(
    writer, trad, simp, pinyin, bopo, pos, m_en, m_zh, syn, ant, freq_i, freq_l, src
):
    writer.writerow(
        [
            trad,
            simp,
            clean_list(pinyin),
            clean_list(bopo),
            clean_list(pos),
            clean_meaning(m_en),
            clean_meaning(m_zh),
            clean_list(syn),
            clean_list(ant),
            freq_i,
            freq_l,
            src,
        ]
    )


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", required=True)
    parser.add_argument("--cedict", required=True)
    parser.add_argument("--intercorp", required=True)
    parser.add_argument("--leipzig", required=True)
    parser.add_argument("--moedict", required=True)
    parser.add_argument("--wiktionary", required=True)
    args = parser.parse_args()

    output_file = args.output
    with open(output_file, "w", encoding="utf-8", newline="") as fout:
        writer = csv.writer(fout, delimiter="\t")
        headers = [
            "traditional",
            "simplified",
            "pinyin",
            "bopomofo",
            "pos",
            "meaning_en",
            "meaning_zh",
            "synonyms",
            "antonyms",
            "freq_intercorp",
            "freq_leipzig",
            "source",
        ]
        writer.writerow(headers)

        print("Parsing CEDICT...")
        try:
            with open(args.cedict, "r", encoding="utf-8") as f:
                for line in f:
                    if line.startswith("#"):
                        continue
                    match = re.match(r"^(\S+)\s+(\S+)\s+\[(.*?)\]\s+/(.*)/", line)
                    if match:
                        trad, simp, pinyin, meaning = match.groups()
                        s = simp if simp != trad else ""
                        p = [pinyin] if pinyin else []
                        m_en = meaning.split("/")
                        write_row(
                            writer,
                            trad,
                            s,
                            p,
                            [],
                            [],
                            m_en,
                            [],
                            [],
                            [],
                            "",
                            "",
                            "cedict",
                        )
        except FileNotFoundError:
            print("Warning: cedict_ts.u8 not found.")

        print("Parsing Intercorp...")
        try:
            with open(args.intercorp, "r", encoding="utf-8") as f:
                for line in f:
                    parts = line.strip().split("\t")
                    if len(parts) >= 6:
                        trad, simp, lemma, pos, morph, freq = parts[:6]
                        s = simp if simp != trad else ""
                        write_row(
                            writer,
                            trad,
                            s,
                            [],
                            [],
                            [pos],
                            [],
                            [],
                            [],
                            [],
                            freq,
                            "",
                            "intercorp",
                        )
        except FileNotFoundError:
            print("Warning: intercorp.tsv not found.")

        print("Parsing Leipzig...")
        try:
            with open(args.leipzig, "r", encoding="utf-8") as f:
                for line in f:
                    parts = line.strip().split("\t")
                    if len(parts) >= 3:
                        trad, simp, freq = parts[:3]
                        s = simp if simp != trad else ""
                        write_row(
                            writer,
                            trad,
                            s,
                            [],
                            [],
                            [],
                            [],
                            [],
                            [],
                            [],
                            "",
                            freq,
                            "leipzig",
                        )
        except FileNotFoundError:
            print("Warning: leipzig.tsv not found.")

        print("Parsing Moedict...")
        try:
            with open(args.moedict, "r", encoding="utf-8") as f:
                reader = csv.DictReader(f)
                for row in reader:
                    trad = row.get("字詞名")
                    if not trad:
                        continue

                    pinyin = []
                    p = row.get("漢語拼音")
                    if p:
                        pinyin.append(p)

                    bopo = []
                    b = row.get("注音一式")
                    if b:
                        bopo.append(b)

                    m_zh = []
                    pos = []
                    meaning_str = row.get("釋義", "")
                    if meaning_str:
                        m_zh.append(meaning_str)
                        pos_matches = re.findall(r"\[(.*?)\]", meaning_str)
                        if pos_matches:
                            pos.extend(pos_matches)

                    syn = []
                    s = row.get("相似詞")
                    if s:
                        syn.append(s)

                    ant = []
                    a = row.get("相反詞")
                    if a:
                        ant.append(a)

                    write_row(
                        writer,
                        trad,
                        "",
                        pinyin,
                        bopo,
                        pos,
                        [],
                        m_zh,
                        syn,
                        ant,
                        "",
                        "",
                        "moedict",
                    )
        except FileNotFoundError:
            print("Warning: moedict.csv not found.")

        print("Parsing Wiktionary...")
        try:
            with open(args.wiktionary, "r", encoding="utf-8") as f:
                for i, line in enumerate(f):
                    if '"lang_code": "zh"' not in line:
                        continue
                    try:
                        data = json.loads(line)
                    except json.JSONDecodeError:
                        continue

                    if data.get("lang_code") != "zh":
                        continue

                    word = data.get("word")
                    if not word:
                        continue

                    trad = word
                    simp = ""
                    for form in data.get("forms", []):
                        tags = form.get("tags", [])
                        if "Simplified-Chinese" in tags:
                            simp = form.get("form", "")
                        elif "Traditional-Chinese" in tags:
                            trad = form.get("form", "")
                            simp = word

                    if not trad:
                        trad = word
                    if simp == trad:
                        simp = ""

                    pos = []
                    pos_val = data.get("pos")
                    if pos_val:
                        pos.append(pos_val)

                    pinyin = []
                    bopo = []
                    sounds = data.get("sounds", [])
                    for sound in sounds:
                        tags = sound.get("tags", [])
                        if (
                            "Mandarin" in tags
                            and "Pinyin" in tags
                            and "zh_pron" in sound
                        ):
                            pinyin.append(sound["zh_pron"])
                        if (
                            "Mandarin" in tags
                            and "Bopomofo" in tags
                            and "zh_pron" in sound
                        ):
                            bopo.append(sound["zh_pron"])

                    m_zh = []
                    m_en = []
                    senses = data.get("senses", [])
                    for sense in senses:
                        for g in sense.get("glosses", []):
                            m_zh.append(g)
                        for t in sense.get("translations", []):
                            if t.get("lang_code") == "en":
                                m_en.append(t.get("word", ""))

                    syn = []
                    for syn_item in data.get("synonyms", []):
                        w = syn_item.get("word")
                        if w:
                            syn.append(w)

                    ant = []
                    for ant_item in data.get("antonyms", []):
                        w = ant_item.get("word")
                        if w:
                            ant.append(w)

                    write_row(
                        writer,
                        trad,
                        simp,
                        pinyin,
                        bopo,
                        pos,
                        m_en,
                        m_zh,
                        syn,
                        ant,
                        "",
                        "",
                        "wiktionary",
                    )

                    if i % 500000 == 0 and i > 0:
                        print(f"  Processed {i} records from Wiktionary...")
        except FileNotFoundError:
            print("Warning: zh-extract.jsonl not found.")

    print("Done! Unified TSV created at " + output_file)


if __name__ == "__main__":
    main()
