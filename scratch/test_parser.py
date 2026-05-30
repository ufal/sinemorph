import os
import xml.etree.ElementTree as ET
from html.entities import name2codepoint

corpus_dir = r"e:\sinemorph\data\raw\intercorp\corpus"
fname = "_SYNDICATE_2017.zh-00.xml"
fpath = os.path.join(corpus_dir, fname)

# Set up custom XML parser with all HTML entities pre-loaded
parser = ET.XMLParser()
for name, codepoint in name2codepoint.items():
    parser.entity[name] = chr(codepoint)

s_count = 0
try:
    context = ET.iterparse(fpath, events=("end",), parser=parser)
    for event, elem in context:
        if elem.tag == "s" or elem.tag.endswith("}s"):
            s_count += 1
        elem.clear()
    print(f"Success! Parsed {fname} and found {s_count} sentences.")
except Exception as e:
    print(f"Failed: {e}")
