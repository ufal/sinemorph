"""
Runs Trankit POS tagging and parsing on the prepared Intercorp XML Chinese corpus.
Supports CPU and GPU execution, streaming XML parsing with HTML entity resolution,
space de-tokenization, and exports annotated CoNLL-U files preserving rich authorship and source metadata.
"""

import os
import re
import sys
import argparse
import xml.etree.ElementTree as ET
from html.entities import name2codepoint
import opencc
import torch
from tqdm import tqdm
from trankit import Pipeline
from trankit.utils.base_utils import trankit2conllu

def clean_spaces(text):
    """
    Removes space tokenization from Chinese characters,
    but preserves single spaces if they occur between English words or ASCII alphanumeric characters.
    """
    # Replace all consecutive whitespace with a single space first
    text = re.sub(r'\s+', ' ', text)
    
    def repl(match):
        left = match.string[match.start() - 1] if match.start() > 0 else ''
        right = match.string[match.end()] if match.end() < len(match.string) else ''
        # If space is between two ASCII alphanumeric characters, keep it
        if left.isalnum() and right.isalnum() and ord(left) < 128 and ord(right) < 128:
            return ' '
        return ''
        
    return re.sub(r' ', repl, text).strip()

import time

class ProgressTracker:
    def __init__(self, total, update_interval=500):
        self.total = total
        self.update_interval = update_interval
        self.count = 0
        self.start_time = time.time()
        
    def update(self, n=1):
        self.count += n
        if self.count % self.update_interval == 0 or self.count == self.total:
            self.display()
            
    def display(self):
        elapsed = time.time() - self.start_time
        speed = self.count / elapsed if elapsed > 0 else 0
        percent = (self.count / self.total) * 100 if self.total > 0 else 0
        
        # Calculate ETA
        remaining = self.total - self.count
        eta_seconds = remaining / speed if speed > 0 else 0
        
        # Format times
        elapsed_str = self.format_time(elapsed)
        eta_str = self.format_time(eta_seconds)
        
        # Construct clean ASCII progress bar
        bar_length = 30
        filled_length = int(round(bar_length * self.count / self.total)) if self.total > 0 else 0
        bar = '=' * filled_length + '>' + ' ' * (bar_length - filled_length - 1)
        if filled_length == bar_length:
            bar = '=' * bar_length
            
        print(f"[{bar}] {percent:5.1f}% | Processed: {self.count:,}/{self.total:,} | Speed: {speed:.1f} sent/s | Elapsed: {elapsed_str} | ETA: {eta_str} remaining", flush=True)

    @staticmethod
    def format_time(seconds):
        h = int(seconds // 3600)
        m = int((seconds % 3600) // 60)
        s = int(seconds % 60)
        return f"{h:02d}:{m:02d}:{s:02d}"

def main():
    parser = argparse.ArgumentParser(description="Run Trankit tagging on Intercorp XML files")
    parser.add_argument("--input", required=True, help="Input XML file")
    parser.add_argument("--output", required=True, help="Output CoNLL-U file")
    parser.add_argument("--gpu", action="store_true", default=None, help="Use GPU (overrides auto-detection)")
    parser.add_argument("--no-gpu", dest="gpu", action="store_false", help="Force CPU usage")
    parser.add_argument("--limit", type=int, default=None, help="Limit processing to first N sentences (useful for testing)")
    args = parser.parse_args()

    if not os.path.exists(args.input):
        print(f"Error: Input XML file {args.input} not found.")
        sys.exit(1)

    # Output directory setup
    output_dir = os.path.dirname(args.output)
    if output_dir:
        os.makedirs(output_dir, exist_ok=True)

    # Determine GPU usage
    use_gpu = args.gpu if args.gpu is not None else torch.cuda.is_available()
    device_name = "GPU" if use_gpu else "CPU"
    print(f"Running Trankit on {device_name} (use_gpu={use_gpu})")

    # Initialize Simplified-to-Traditional OpenCC converter
    s2t = opencc.OpenCC('s2t')

    # Initialize Trankit Traditional Chinese GSD Pipeline
    print("Loading Trankit Traditional Chinese Pipeline...")
    p = Pipeline('traditional-chinese', gpu=use_gpu)

    # Pre-load XML parser with all HTML entities to prevent crash on &nbsp; etc.
    xml_parser = ET.XMLParser()
    for name, codepoint in name2codepoint.items():
        xml_parser.entity[name] = chr(codepoint)

    # Count total sentences in XML for progress bar
    print("Calculating total sentences for progress estimation...")
    total_sentences = 0
    import re
    s_tag_pattern = re.compile(r'<([a-zA-Z0-9_]+:)?s\b')
    with open(args.input, "r", encoding="utf-8") as f:
        for line in f:
            total_sentences += len(s_tag_pattern.findall(line))
    
    if args.limit and args.limit < total_sentences:
        total_sentences = args.limit
        
    print(f"Found {total_sentences:,} sentences to process in the input chunk.")
    tracker = ProgressTracker(total=total_sentences, update_interval=500)

    print(f"Parsing XML and tagging sentences from {args.input}...")
    
    total_tagged = 0
    current_metadata = {}
    
    # We do a two-pass parser or simple streaming parser.
    # To show progress bar, we can count total sentences first, but we can also just show streaming updates.
    # For large subtitle chunks, streaming progress is very clean.
    
    with open(args.output, "w", encoding="utf-8") as outfile:
        try:
            context = ET.iterparse(args.input, events=("start", "end"), parser=xml_parser)
            root = None
            
            for event, elem in context:
                if event == "start":
                    if root is None:
                        root = elem
                    # Track current <text> element's metadata attributes
                    if elem.tag == "text" or elem.tag.endswith("}text"):
                        current_metadata = dict(elem.attrib)
                    continue

                if event == "end":
                    # Process completed sentence tag <s>
                    if elem.tag == "s" or elem.tag.endswith("}s"):
                        s_id = elem.get("id", "")
                        # Recursively extract text including child tags (like <hi>)
                        s_text = "".join(elem.itertext()).strip()
                        
                        if s_text:
                            # 1. Clean spaces
                            raw_simplified = clean_spaces(s_text)
                            
                            if raw_simplified:
                                # 2. Convert to Traditional Chinese for the GSD model
                                raw_traditional = s2t.convert(raw_simplified)
                                
                                # 3. Run Trankit tagging (bypass sentence splitter)
                                try:
                                    doc = p(raw_traditional, is_sent=True)
                                    conllu_block = trankit2conllu(doc)
                                except Exception as e:
                                    print(f"\nWarning: Trankit failed to parse sentence {s_id}: {e}")
                                    elem.clear()
                                    continue
                                
                                if conllu_block:
                                    # 4. Construct metadata comment lines
                                    comments = []
                                    comments.append(f"# sent_id = {s_id}")
                                    comments.append(f"# text = {raw_simplified}")
                                    comments.append(f"# text_traditional = {raw_traditional}")
                                    
                                    # Append text level attributes
                                    for key, val in current_metadata.items():
                                        if key != "id" and val:
                                            comments.append(f"# {key} = {val}")
                                            
                                    metadata_prefix = "\n".join(comments) + "\n"
                                    
                                    # 5. Write completed CoNLL-U block to output file
                                    outfile.write(metadata_prefix + conllu_block)
                                    
                                    total_tagged += 1
                                    tracker.update(1)

                        # Clear current element to free memory
                        elem.clear()
                        if root is not None:
                            root.clear()

                        # Check limit
                        if args.limit and total_tagged >= args.limit:
                            print(f"Reached sentence limit of {args.limit}. Stopping.")
                            break

                    elif elem.tag == "p" or elem.tag.endswith("}p"):
                        # Clear paragraph elements on end event to prevent memory bloat
                        elem.clear()
                        if root is not None:
                            root.clear()

        except Exception as e:
            print(f"\nError during streaming XML parse: {e}")
            sys.exit(1)

    print(f"\nDone! Successfully tagged {total_tagged} sentences and exported to {args.output}")

if __name__ == "__main__":
    main()
