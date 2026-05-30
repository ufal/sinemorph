"""
Splits the massive _SUBTITLES.zh-00.xml file into smaller well-formed XML chunks.
Splits are made strictly at <text> tag boundaries to preserve source metadata and sentence contexts.
"""

import os
import xml.etree.ElementTree as ET
from html.entities import name2codepoint

def main():
    input_file = r"e:\sinemorph\data\raw\intercorp\corpus\_SUBTITLES.zh-00.xml"
    output_dir = r"e:\sinemorph\data\raw\intercorp\corpus\chunks"
    target_sentences = 500000

    if not os.path.exists(input_file):
        print(f"Error: Input file {input_file} not found.")
        return

    os.makedirs(output_dir, exist_ok=True)

    print(f"Splitting {input_file} into chunks of ~{target_sentences:,} sentences...")

    # Set up custom XML parser with all HTML entities pre-loaded
    parser = ET.XMLParser()
    for name, codepoint in name2codepoint.items():
        parser.entity[name] = chr(codepoint)

    # State tracking variables
    chunk_index = 0
    chunk_sentences = 0
    chunk_texts = []
    total_sentences = 0
    total_texts = 0

    def write_chunk(texts, index):
        out_path = os.path.join(output_dir, f"_SUBTITLES_part_{index:02d}.xml")
        print(f"Writing chunk {index} to {out_path} ({len(texts)} texts, {chunk_sentences:,} sentences)...")
        with open(out_path, "w", encoding="utf-8") as f:
            f.write('<?xml version="1.0" encoding="utf-8"?>\n')
            f.write(f'<doc id="_SUBTITLES_part_{index:02d}">\n')
            for text_str in texts:
                f.write(text_str)
                f.write("\n")
            f.write('</doc>\n')

    # Streaming parsing of XML using iterparse
    context = ET.iterparse(input_file, events=("start", "end"), parser=parser)
    root = None

    for event, elem in context:
        if event == "start":
            if root is None:
                root = elem
            continue

        # Process at the end of each <text> tag (fully populated with children)
        if event == "end" and (elem.tag == "text" or elem.tag.endswith("}text")):
            # Count <s> elements inside this <text>
            s_tags = elem.findall(".//s") + elem.findall(".//{*}s")
            s_count = len(s_tags)

            # If adding this would exceed target, write current chunk first (if not empty)
            if chunk_sentences + s_count > target_sentences and chunk_texts:
                write_chunk(chunk_texts, chunk_index)
                chunk_index += 1
                chunk_texts = []
                chunk_sentences = 0

            # Serialize <text> to string
            # We use encoding="utf-8" and decode to string
            text_str = ET.tostring(elem, encoding="utf-8").decode("utf-8")
            chunk_texts.append(text_str)
            chunk_sentences += s_count
            
            total_sentences += s_count
            total_texts += 1

            # Clear elements to free memory
            elem.clear()
            if root is not None:
                root.clear()

    # Write final chunk if there are any remaining texts
    if chunk_texts:
        write_chunk(chunk_texts, chunk_index)
        chunk_index += 1

    print("-" * 50)
    print(f"Done! Split {total_texts:,} texts and {total_sentences:,} sentences into {chunk_index} chunks.")

if __name__ == "__main__":
    main()
