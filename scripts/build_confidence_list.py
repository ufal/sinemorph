"""
Generates a high-confidence list of lemmas found in both a corpus and a dictionary.
"""

import sys

def get_first_col(filepath):
    seen = set()
    try:
        with open(filepath, "r", encoding="utf-8") as f:
            for line in f:
                parts = line.split("\t")
                if parts:
                    lemma = parts[0].strip()
                    if lemma:
                        seen.add(lemma)
    except FileNotFoundError:
        pass
    return seen

def main():
    if len(sys.argv) < 5:
        print("Usage: python build_confidence_list.py <intercorp> <leipzig> <cedict> <moedict> <output>")
        sys.exit(1)
    
    intercorp_file = sys.argv[1]
    leipzig_file = sys.argv[2]
    cedict_file = sys.argv[3]
    moedict_file = sys.argv[4]
    output_file = sys.argv[5]

    # Union of corpora
    corpora = get_first_col(intercorp_file) | get_first_col(leipzig_file)
    
    # Intersection of dictionaries
    dicts = get_first_col(cedict_file) & get_first_col(moedict_file)
    
    # Intersection of (Union of Corpora) and (Intersection of Dictionaries)
    confidence = corpora & dicts
    
    with open(output_file, "w", encoding="utf-8") as f:
        for lemma in sorted(list(confidence)):
            f.write(lemma + "\n")
    
    print(f"Confidence list built with {len(confidence)} lemmas.")

if __name__ == "__main__":
    main()
