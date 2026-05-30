import os
import sys

print("==================================================")
print("Applying URL Patch to Cluster Trankit Virtualenv...")
print("==================================================")

# 1. Locate file_utils.py on the cluster
venv_path = sys.executable
site_packages_dir = None

for path in sys.path:
    if "site-packages" in path and "venv" in path:
        site_packages_dir = path
        break

if not site_packages_dir:
    # Fallback to standard venv location
    site_packages_dir = os.path.abspath("venv/lib/python3.10/site-packages")

file_utils_path = os.path.join(site_packages_dir, "trankit/adapter_transformers/file_utils.py")
print("Target File:", file_utils_path)

if not os.path.exists(file_utils_path):
    print("❌ ERROR: Could not locate file_utils.py at:", file_utils_path)
    sys.exit(1)

# 2. Read current content
with open(file_utils_path, "r", encoding="utf-8") as f:
    content = f.read()

# 3. Patch prefixes
print("\nChecking and patching legacy constants...")
patched = False

legacy_s3 = 'S3_BUCKET_PREFIX = "https://s3.amazonaws.com/models.huggingface.co/bert"'
modern_s3 = 'S3_BUCKET_PREFIX = "https://huggingface.co"'

legacy_cf = 'CLOUDFRONT_DISTRIB_PREFIX = "https://cdn.huggingface.co"'
modern_cf = 'CLOUDFRONT_DISTRIB_PREFIX = "https://huggingface.co"'

if legacy_s3 in content:
    content = content.replace(legacy_s3, modern_s3)
    print("✅ Patched S3_BUCKET_PREFIX.")
    patched = True
else:
    print("ℹ️ S3_BUCKET_PREFIX already patched or different.")

if legacy_cf in content:
    content = content.replace(legacy_cf, modern_cf)
    print("✅ Patched CLOUDFRONT_DISTRIB_PREFIX.")
    patched = True
else:
    print("ℹ️ CLOUDFRONT_DISTRIB_PREFIX already patched or different.")

# 4. Patch hf_bucket_url function definition
legacy_func = """def hf_bucket_url(model_id: str, filename: str, use_cdn=True) -> str:
    \"\"\"
    Resolve a model identifier, and a file name, to a HF-hosted url
    on either S3 or Cloudfront (a Content Delivery Network, or CDN).

    Cloudfront is replicated over the globe so downloads are way faster
    for the end user (and it also lowers our bandwidth costs). However, it
    is more aggressively cached by default, so may not always reflect the
    latest changes to the underlying file (default TTL is 24 hours).

    In terms of client-side caching from this library, even though
    Cloudfront relays the ETags from S3, using one or the other
    (or switching from one to the other) will affect caching: cached files
    are not shared between the two because the cached file's name contains
    a hash of the url.
    \"\"\"
    endpoint = CLOUDFRONT_DISTRIB_PREFIX if use_cdn else S3_BUCKET_PREFIX
    legacy_format = "/" not in model_id
    if legacy_format:
        return f"{endpoint}/{model_id}-{filename}"
    else:
        return f"{endpoint}/{model_id}/{filename}\""""

modern_func = """def hf_bucket_url(model_id: str, filename: str, use_cdn=True) -> str:
    \"\"\"
    Resolve a model identifier, and a file name, to a HF-hosted url
    on either S3 or Cloudfront (a Content Delivery Network, or CDN).

    Cloudfront is replicated over the globe so downloads are way faster
    for the end user (and it also lowers our bandwidth costs). However, it
    is more aggressively cached by default, so may not always reflect the
    latest changes to the underlying file (default TTL is 24 hours).

    In terms of client-side caching from this library, even though
    Cloudfront relays the ETags from S3, using one or the other
    (or switching from one to the other) will affect caching: cached files
    are not shared between the two because the cached file's name contains
    a hash of the url.
    \"\"\"
    endpoint = CLOUDFRONT_DISTRIB_PREFIX if use_cdn else S3_BUCKET_PREFIX
    return f"{endpoint}/{model_id}/resolve/main/{filename}\""""

# Standardize newlines for robust replacement
content_norm = content.replace("\r\n", "\n")
legacy_func_norm = legacy_func.replace("\r\n", "\n")
modern_func_norm = modern_func.replace("\r\n", "\n")

if legacy_func_norm in content_norm:
    content_norm = content_norm.replace(legacy_func_norm, modern_func_norm)
    # Convert back to system native line endings
    content = content_norm.replace("\n", os.linesep)
    print("✅ Patched hf_bucket_url function.")
    patched = True
else:
    print("ℹ️ hf_bucket_url already patched or legacy signature not found.")

# 5. Write back the patched file
if patched:
    with open(file_utils_path, "w", encoding="utf-8") as f:
        f.write(content)
    print("\n🎉 SUCCESS: Patches applied successfully! Virtualenv updated.")
else:
    print("\nℹ️ No patches needed. Virtualenv was already patched.")

print("==================================================")
