import sys
from trankit import Pipeline

p = Pipeline('traditional-chinese', gpu=False)
sentences = ["這是一句測試。", "第二句也是。"]

print("Testing list of sentences with is_sent=True:")
try:
    doc = p(sentences, is_sent=True)
    print("Success! Output type:", type(doc))
    print(doc)
except Exception as e:
    print(f"Failed with list of sentences: {e}")
