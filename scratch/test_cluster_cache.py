import os
import sys
import fnmatch
from hashlib import sha256
from urllib.parse import urlparse

# 1. Print system info
print("==================================================")
print("Diagnostic: Trankit Cluster Cache Verification")
print("==================================================")
print("Current Working Directory:", os.getcwd())
print("Python Executable:       ", sys.executable)
print("Python Version:          ", sys.version)

# 2. Check cache directory
cache_dir = "cache/trankit/xlm-roberta-base"
abs_cache_dir = os.path.abspath(cache_dir)
print("\nExpected Cache Dir (Relative):", cache_dir)
print("Expected Cache Dir (Absolute):", abs_cache_dir)

if not os.path.exists(abs_cache_dir):
    print("❌ ERROR: Cache directory does NOT exist at this path!")
else:
    print("✅ OK: Cache directory exists.")
    try:
        files = os.listdir(abs_cache_dir)
        print(f"Files found in cache directory ({len(files)} items):")
        for f in sorted(files):
            size = os.path.getsize(os.path.join(abs_cache_dir, f))
            print(f" - {f} ({size / (1024*1024):.2f} MB)")
    except Exception as e:
        print("❌ ERROR listing directory:", str(e))

# 3. Simulate Trankit URL hashing
url = "https://huggingface.co/xlm-roberta-base/resolve/main/pytorch_model.bin"
url_bytes = url.encode("utf-8")
url_hash = sha256(url_bytes).hexdigest()
print("\nModel URL:               ", url)
print("Expected Model Hash (url_hash):", url_hash)

# 4. Search for matching files
if os.path.exists(abs_cache_dir):
    print("\nSimulating Trankit fnmatch pattern matching:")
    pattern = url_hash + ".*"
    print("Pattern:", pattern)
    try:
        files = os.listdir(abs_cache_dir)
        matching_files = [
            f for f in fnmatch.filter(files, pattern)
            if not f.endswith(".json") and not f.endswith(".lock")
        ]
        print("Matching files found:", matching_files)
        if len(matching_files) > 0:
            print("✅ SUCCESS: Found matching cached model weight file:", matching_files[-1])
        else:
            print("❌ FAILURE: No matching files found for pattern!")
    except Exception as e:
        print("❌ ERROR during pattern matching:", str(e))

print("==================================================")
