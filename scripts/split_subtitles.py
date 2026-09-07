"""
Splits the massive _SUBTITLES.zh-00.xml file into smaller well-formed XML chunks.
Splits are made strictly at <text> tag boundaries to preserve source metadata and sentence contexts.
"""

import os
import re

def main():
    input_file = r"e:\sinemorph\data\raw\intercorp\corpus\_SUBTITLES.zh-00.xml"
    output_dir = r"e:\sinemorph\data\raw\intercorp\corpus\chunks"
    target_sentences = 500000

    if not os.path.exists(input_file):
        print(f"Error: Input file {input_file} not found.")
        return

    os.makedirs(output_dir, exist_ok=True)

    print(f"Splitting {input_file} into chunks of ~{target_sentences:,} sentences...")

    # State tracking variables
    chunk_index = 0
    chunk_sentences = 0
    chunk_texts = []
    total_sentences = 0
    total_texts = 0

    def write_chunk(texts, index, sentences_in_chunk):
        out_path = os.path.join(output_dir, f"_SUBTITLES_part_{index:02d}.xml")
        print(f"Writing chunk {index} to {out_path} ({len(texts)} texts, {sentences_in_chunk:,} sentences)...")
        with open(out_path, "w", encoding="utf-8") as f:
            f.write('<?xml version="1.0" encoding="utf-8"?>\n')
            f.write(f'<doc id="_SUBTITLES_part_{index:02d}">\n')
            for text_str in texts:
                f.write(text_str)
                if not text_str.endswith("\n"):
                    f.write("\n")
            f.write('</doc>\n')

    # Read line-by-line to avoid strict XML parsing errors
    current_text_lines = []
    in_text = False
    text_s_count = 0

    with open(input_file, "r", encoding="utf-8") as infile:
        for line in infile:
            stripped = line.strip()
            
            # Check if this line starts a new <text> block
            if stripped.startswith("<text") or stripped.startswith("<{*}text"):
                in_text = True
                current_text_lines = [line]
                text_s_count = len(re.findall(r'<s\b', line))
                continue

            if in_text:
                current_text_lines.append(line)
                text_s_count += len(re.findall(r'<s\b', line))

                # Check if this line ends the <text> block
                if stripped.endswith("</text>") or stripped.endswith("</{*}text>"):
                    in_text = False
                    text_str = "".join(current_text_lines)

                    # If adding this would exceed target, write current chunk first (if not empty)
                    if chunk_sentences + text_s_count > target_sentences and chunk_texts:
                        write_chunk(chunk_texts, chunk_index, chunk_sentences)
                        chunk_index += 1
                        chunk_texts = []
                        chunk_sentences = 0

                    chunk_texts.append(text_str)
                    chunk_sentences += text_s_count
                    
                    total_sentences += text_s_count
                    total_texts += 1

    # Write final chunk if there are any remaining texts
    if chunk_texts:
        write_chunk(chunk_texts, chunk_index, chunk_sentences)
        chunk_index += 1

    print("-" * 50)
    print(f"Done! Split {total_texts:,} texts and {total_sentences:,} sentences into {chunk_index} chunks.")

if __name__ == "__main__":
    main()
