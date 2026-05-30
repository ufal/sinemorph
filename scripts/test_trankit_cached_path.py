import os
import sys

print("==================================================")
print("Diagnostic: Trankit Library Cache Verification")
print("==================================================")
print("CWD:", os.getcwd())

try:
    from trankit.adapter_transformers.file_utils import cached_path
    from trankit.adapter_transformers import XLMRobertaModel
    print("✅ OK: Imported Trankit adapter_transformers successfully.")
except Exception as e:
    print("❌ ERROR importing:", str(e))
    sys.exit(1)

cache_dir = "cache/trankit/xlm-roberta-base"
url = "https://huggingface.co/xlm-roberta-base/resolve/main/pytorch_model.bin"

print("\n--- Test 1: Running cached_path() directly ---")
try:
    resolved_path = cached_path(
        url,
        cache_dir=cache_dir,
        local_files_only=False
    )
    print("cached_path returned:", resolved_path)
    if resolved_path is None:
        print("❌ FAILED: cached_path returned None!")
    else:
        print("✅ SUCCESS: cached_path resolved to:", resolved_path)
except Exception as e:
    print("❌ ERROR in cached_path:", str(e))
    import traceback
    traceback.print_exc()

print("\n--- Test 2: Trying to load XLMRobertaModel ---")
try:
    model = XLMRobertaModel.from_pretrained(
        "xlm-roberta-base",
        cache_dir=cache_dir
    )
    print("✅ SUCCESS: Loaded XLMRobertaModel successfully!")
except Exception as e:
    print("❌ ERROR loading model:", str(e))
    import traceback
    traceback.print_exc()

print("==================================================")
