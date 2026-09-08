"""
Moedict Pinyin to CEDICT Numbered Pinyin Converter
Converts diacritic Pinyin notation (used in Moedict) to CEDICT-style numbered Pinyin.
Rule choices:
- Neutral tone notation: '5' (e.g. de5, zi5)
- ü notation: 'u:' after 'l' and 'n' (e.g. lu:4, nu:3) matching CEDICT conventions.
"""

import re

# Diacritic tone mapping to (base_vowel, tone_number)
DIACRITIC_MAP = {
    'ā': ('a', 1), 'á': ('a', 2), 'ǎ': ('a', 3), 'à': ('a', 4),
    'ē': ('e', 1), 'é': ('e', 2), 'ě': ('e', 3), 'è': ('e', 4),
    'ī': ('i', 1), 'í': ('i', 2), 'ǐ': ('i', 3), 'ì': ('i', 4),
    'ō': ('o', 1), 'ó': ('o', 2), 'ǒ': ('o', 3), 'ò': ('o', 4),
    'ū': ('u', 1), 'ú': ('u', 2), 'ǔ': ('u', 3), 'ù': ('u', 4),
    'ǖ': ('ü', 1), 'ǘ': ('ü', 2), 'ǚ': ('ü', 3), 'ǜ': ('ü', 4),
    'ü': ('ü', 5),
    'ê': ('e', 5), 'ê̄': ('e', 1), 'ế': ('e', 2), 'ê̌': ('e', 3), 'ề': ('e', 4),
    'm̀': ('m', 4),
    'n̄': ('n', 1), 'ń': ('n', 2), 'ň': ('n', 3), 'ǹ': ('n', 4),
}

def convert_syllable(syllable: str) -> str:
    """
    Convert a single Moedict pinyin syllable (e.g., 'zhuàng', '˙zi', 'lüè', 'de')
    into CEDICT-style numbered tone (e.g., 'zhuang4', 'zi5', 'lu:e4', 'de5').
    """
    if not syllable:
        return ""
    
    # Clean leading/trailing spaces or quotes
    syllable = syllable.strip()
    if not syllable:
        return ""

    # Check for Moedict neutral tone prefix '˙'
    is_neutral_prefixed = False
    if syllable.startswith('˙'):
        is_neutral_prefixed = True
        syllable = syllable[1:]

    tone = 5 if is_neutral_prefixed else None
    res_chars = []

    i = 0
    while i < len(syllable):
        ch = syllable[i]
        
        # Check two-char diacritics first (e.g. ê̄, ế, ê̌, ề, m̀, n̄)
        if i + 1 < len(syllable) and (ch + syllable[i+1]) in DIACRITIC_MAP:
            base_v, t = DIACRITIC_MAP[ch + syllable[i+1]]
            res_chars.append(base_v)
            tone = t
            i += 2
            continue

        if ch in DIACRITIC_MAP:
            base_v, t = DIACRITIC_MAP[ch]
            res_chars.append(base_v)
            if t != 5 or tone is None:
                tone = t
            i += 1
        else:
            res_chars.append(ch)
            i += 1

    syllable_base = "".join(res_chars)

    # Default un-accented syllables to tone 5 (neutral)
    if tone is None:
        tone = 5

    # Replace 'ü' with CEDICT convention 'u:' (or just 'u' after j, q, x, y if present)
    # E.g., lü -> lu:, nü -> nu:, ju -> ju, qu -> qu, xu -> xu, yu -> yu
    syllable_base = re.sub(r'([ln])ü', r'\1u:', syllable_base)
    syllable_base = re.sub(r'([jqxy])ü', r'\1u', syllable_base)
    syllable_base = syllable_base.replace('ü', 'u:')

    return f"{syllable_base}{tone}"


def convert_moedict_pinyin(pinyin_str: str) -> str:
    """
    Convert a full Moedict pinyin phrase (e.g., 'qī lüè', 'zhòu biē biē')
    into CEDICT-style space-separated numbered pinyin (e.g., 'qi1 lu:e4', 'zhou4 bie1 bie1').
    """
    if not pinyin_str:
        return ""
    
    # Remove parens or alternative notes if present, e.g., '(一)qī lüè'
    pinyin_str = re.sub(r'^\(.*?\)\s*', '', pinyin_str)
    
    # Split by spaces or slashes
    parts = pinyin_str.split()
    converted_parts = [convert_syllable(part) for part in parts if part]
    return format_syllable_spacing(" ".join(converted_parts))


def format_syllable_spacing(pinyin_str: str) -> str:
    """
    Ensure spaces exist between numbered Pinyin syllables (e.g. 'gong1zi1mao4' -> 'gong1 zi1 mao4').
    """
    if not pinyin_str:
        return ""
    # Insert space whenever a tone digit (1-5) is immediately followed by a letter (a-zA-Z)
    return re.sub(r'([1-5])([a-zA-Z])', r'\1 \2', pinyin_str)


def validate_pinyin_capitalization(pinyin_str: str, pos: str = "") -> str:
    """
    Validates and cleans Pinyin capitalization according to Sinemorph POS rules:
    - Capitalization is ONLY permitted for PROPN (or explicit proper noun readings).
    - Non-PROPN entries must be entirely lowercase.
    - Eliminates mid-word stray capitalization (e.g., 'you3 Shi3' -> 'you3 shi3').
    """
    if not pinyin_str:
        return ""

    if pinyin_str.startswith('[') and pinyin_str.endswith(']'):
        return pinyin_str

    readings = pinyin_str.split(" / ")
    cleaned_readings = []
    pos_upper = (pos or "").strip().upper()
    is_propn = "PROPN" in pos_upper or "PROP" in pos_upper

    for rd in readings:
        if rd.startswith('[') and rd.endswith(']'):
            if rd not in cleaned_readings:
                cleaned_readings.append(rd)
            continue

        syllables = rd.split()
        if not syllables:
            continue

        if not is_propn:
            rd_cleaned = rd.lower()
        else:
            # If PROPN, if first syllable is lowercase, lower the rest (no mid-word stray caps like 'di4 shi2 San1')
            if syllables[0][0].islower():
                rd_cleaned = rd.lower()
            else:
                rd_cleaned = rd

        if rd_cleaned not in cleaned_readings:
            cleaned_readings.append(rd_cleaned)

    return " / ".join(cleaned_readings)




R5_TONE_MAP = {
    "筋节儿": {"jier5": "jie2 r5"},
    "骨头儿": {"tour5": "tou2 r5"},
    "石头儿": {"tour5": "tou2 r5"},
    "瞧头儿": {"tour5": "tou2 r5"},
    "说头儿": {"tour5": "tou2 r5"},
    "活头儿": {"tour5": "tou2 r5"},
    "葫芦儿": {"lur5": "lu2 r5"},
    "毂辘儿": {"lur5": "lu4 r5"},
    "吃喝儿": {"her5": "he1 r5"},
    "磕碰儿": {"pengr5": "peng4 r5"},
    "玩玩儿": {"wanr5": "wan2 r5", "wan2 wan2 er2": "wan2 wan2 r5"},
    "骨朵儿": {"duor5": "duo1 r5"},
    "颜色儿": {"shair5": "shai3 r5"},
    "配搭儿": {"dar5": "da1 r5"},
    "蛐蛐儿罩子": {"qur5": "qu1 r5"},
    "疙渣儿": {"zhar5": "zha1 r5"},
    "瓤口儿": {"kour5": "kou3 r5"},
    "挨挨儿": {"air5": "ai1 r5"},
    "抓挠儿": {"naor5": "nao2 r5"},
    "嘎巴儿": {"bar5": "ba1 r5"},
    "嘎嘎儿": {"gar5": "ga1 r5"},
    "哈哈儿": {"har5": "ha1 r5"},
    "力巴儿": {"bar5": "ba1 r5"},
    "出溜儿": {"liur5": "liu1 r5"},
    "信行儿": {"xingr5": "xing2 r5"},
    "哥们儿": {"menr5": "men5 r5"},
    "娘们儿": {"menr5": "men5 r5"},
    "趿拉儿": {"lar5": "la1 r5"},
    "蝈蝈儿": {"guor5": "guo1 r5"},
    "蛐蛐儿": {"qur5": "qu1 r5"},
    "摆设儿": {"sher5": "she4 r5"},
    "熬头儿": {"tour5": "tou2 r5"},
    "拘挛儿": {"lu:anr5": "lu:an2 r5"},
    "扒头儿": {"tour5": "tou2 r5"},
    "丫巴儿": {"bar5": "ba1 r5"},
}

def clean_pinyin_formatting(pinyin_str: str, headword: str = "") -> str:
    """
    Cleans Pinyin formatting across dataset:
    1. Removes hyphens ('-') replacing them with spaces.
    2. Standardizes erization ('儿'):
       - Converts merged r1..r4 (e.g. zhur3 -> zhu3 r5, manr4 -> man4 r5)
       - Converts explicit r5 lost-tone cases (e.g. jin1 jier5 -> jin1 jie2 r5)
    3. Normalizes extra spaces.
    """
    if not pinyin_str:
        return ""

    readings = pinyin_str.split(" / ")
    cleaned_readings = []

    for rd in readings:
        rd = rd.strip()
        if not rd:
            continue
        if rd.startswith('[') and rd.endswith(']'):
            cleaned_readings.append(rd)
            continue

        # 1. Clean hyphens
        rd = rd.replace('-', ' ')

        # Check full reading in R5_TONE_MAP (e.g., 'wan2 wan2 er2' -> 'wan2 wan2 r5')
        if headword in R5_TONE_MAP and rd.lower() in R5_TONE_MAP[headword]:
            rd_final = format_syllable_spacing(R5_TONE_MAP[headword][rd.lower()])
            if rd_final not in cleaned_readings:
                cleaned_readings.append(rd_final)
            continue

        # 2. Syllable-by-syllable erization cleanup
        syllables = rd.split()
        new_sylls = []

        for s in syllables:
            s_clean = s.strip()
            if not s_clean:
                continue

            # Check explicit r5 cases first if headword matched
            if headword in R5_TONE_MAP and s_clean.lower() in R5_TONE_MAP[headword]:
                replacement = R5_TONE_MAP[headword][s_clean.lower()]
                new_sylls.extend(replacement.split())
                continue

            # Check merged r1..r4 cases e.g., zhur3 -> zhu3 r5, manr4 -> man4 r5, pir1 -> pi1 r5
            m = re.match(r'^([a-zA-Z:]+)r([1-4])$', s_clean)
            if m:
                base, tone = m.group(1), m.group(2)
                if base.lower() not in ['e', '']:
                    new_sylls.append(f"{base}{tone}")
                    new_sylls.append("r5")
                    continue

            new_sylls.append(s_clean)

        rd_final = format_syllable_spacing(" ".join(new_sylls))
        if rd_final not in cleaned_readings:
            cleaned_readings.append(rd_final)

    return " / ".join(cleaned_readings)


if __name__ == "__main__":
    import sys
    if hasattr(sys.stdout, 'reconfigure'):
        sys.stdout.reconfigure(encoding='utf-8')
    test_cases = [
        ("qī lüè", "", "qi1 lu:e4"),
        ("yuan2 zhi1-yuan2 wei4", "原汁原味", "yuan2 zhi1 yuan2 wei4"),
        ("jin1 jier5", "筋节儿", "jin1 jie2 r5"),
        ("zhur3", "主儿", "zhu3 r5"),
        ("man4 manr4", "慢慢儿", "man4 man4 r5"),
        ("mian4 pir1", "面坯儿", "mian4 pi1 r5"),
    ]
    print("Testing tone converter & clean_pinyin_formatting:")
    for inp_p, hw, expected in test_cases:
        if " " in inp_p and any(ord(c) > 128 for c in inp_p):
            res = convert_moedict_pinyin(inp_p)
        else:
            res = clean_pinyin_formatting(inp_p, hw)
        print(f"  '{hw}' ('{inp_p}') -> '{res}' (Expected: '{expected}')")
