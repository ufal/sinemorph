import sys
try:
    from trankit import Pipeline
    from trankit.utils.base_utils import trankit2conllu
except ImportError:
    print("Trankit not installed")
    sys.exit(1)

print("Initializing Trankit...")
p = Pipeline('traditional-chinese', gpu=False)

sentence = "這是一句測試。"
print(f"Running pipeline on: {sentence}")
try:
    doc = p(sentence, is_sent=True)
    conllu = trankit2conllu(doc)
    print("Success! Output CoNLL-U:")
    print(conllu)
except Exception as e:
    print(f"Error running pipeline: {e}")
