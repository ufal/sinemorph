import csv
import sys
import collections
import argparse

# Increase CSV structural limits
maxInt = sys.maxsize
while True:
    try:
        csv.field_size_limit(maxInt)
        break
    except OverflowError:
        maxInt = int(maxInt / 10)


def is_proper_noun_or_name(pos_str):
    if not pos_str:
        return False
    p = pos_str.lower()
    return "propn" in p or "name" in p


def merge_strings(s1, s2, col_name):
    if not s1:
        return s2
    if not s2:
        return s1
    if s1 == s2:
        return s1

    # Check if they are numbers.
    def parse_num(s):
        try:
            return float(s.replace(",", ""))
        except ValueError:
            return None

    n1 = parse_num(s1)
    n2 = parse_num(s2)

    if n1 is not None and n2 is not None:
        num = n1 + n2
        return str(int(num)) if num.is_integer() else str(num)

    sep = " / " if "meaning" in col_name else " | "

    # Try to deduplicate elements if they are separated by ' | ' or ' / '
    parts1 = []
    for p in s1.replace(" / ", " | ").split(" | "):
        p = p.strip()
        if p:
            parts1.append(p)

    parts2 = []
    for p in s2.replace(" / ", " | ").split(" | "):
        p = p.strip()
        if p:
            parts2.append(p)

    def normalize(p):
        p_n = p.lower()
        if col_name == "pinyin" or col_name == "bopomofo":
            p_n = p_n.replace(" ", "")
        return p_n

    seen = set(normalize(p) for p in parts1)
    to_add = []
    for p in parts2:
        norm_p = normalize(p)
        if norm_p not in seen:
            seen.add(norm_p)
            to_add.append(p)

    if not to_add:
        return s1

    return s1 + sep + sep.join(to_add)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--input", required=True)
    parser.add_argument("--output", required=True)
    args = parser.parse_args()

    input_file = args.input
    output_file = args.output

    groups = collections.OrderedDict()
    unmergeable_rows = []

    total_input = 0
    with open(input_file, "r", encoding="utf-8") as fin:
        reader = csv.DictReader(fin, delimiter="\t")
        headers = reader.fieldnames

        for row in reader:
            total_input += 1
            trad = row.get("traditional", "").strip()
            pinyin = row.get("pinyin", "").strip()
            pos = row.get("pos", "").strip()

            # 1. DO NOT merge a row if it has 'pos' proper noun or name.
            if is_proper_noun_or_name(pos):
                unmergeable_rows.append(row)
                continue

            # 2. DO NOT merge rows that have single character 'traditional' values if their 'pinyin' values are different.
            if len(trad) == 1:
                key = (trad, pinyin.replace(" ", "").lower())
            else:
                key = trad

            if key not in groups:
                # Need to use a copy so we don't mutate an underlying shared row though DictReader yields fresh dicts.
                groups[key] = row.copy()
            else:
                existing = groups[key]
                for col in headers:
                    if col == "traditional":
                        continue

                    v1 = existing.get(col, "").strip()
                    v2 = row.get(col, "").strip()

                    if v1 != v2:
                        existing[col] = merge_strings(v1, v2, col)

    with open(output_file, "w", encoding="utf-8", newline="") as fout:
        # Check if the inputs yielded some headers, otherwise fallback
        if not headers:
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

        writer = csv.DictWriter(fout, fieldnames=headers, delimiter="\t")
        writer.writeheader()

        for key, row in groups.items():
            writer.writerow(row)
        for row in unmergeable_rows:
            writer.writerow(row)

    total_output = len(groups) + len(unmergeable_rows)
    print(
        f"Merge completed! Original rows: {total_input}. Merged down to: {total_output} rows."
    )


if __name__ == "__main__":
    main()
