#!/usr/bin/env python3
"""Keep the video model (LTX; VIDEO_MODEL=wan: Wan) in this repo's GitHub Release (split below 2 GB, sha256 checked).

  python model_cache.py push          on GitHub Actions: Hugging Face -> Release, one file at a time
  python model_cache.py restore DIR   on Colab: Release -> DIR (public repo, no token)
"""
import hashlib, io, json, math, os, pathlib, sys, time, urllib.request
import release_sync as rs

LTX_WEIGHTS = "ltxv-2b-0.9.6-distilled-04-25.safetensors"
WAN = (os.environ.get("VIDEO_MODEL") or "ltx").strip().lower() == "wan"
TAG = "model-cache-v1" if WAN else "model-cache-v2"
# (Hugging Face repo, files or folders/ to keep)
SOURCES = [("Wan-AI/Wan2.1-T2V-1.3B-Diffusers",
            ("model_index.json", "scheduler/", "text_encoder/", "tokenizer/", "transformer/", "vae/"))] if WAN else [
    ("Lightricks/LTX-Video", ("model_index.json", "scheduler/", "text_encoder/", "tokenizer/", LTX_WEIGHTS)),
    ("Lightricks/LTX-Video-0.9.5", ("transformer/config.json", "vae/config.json"))]     # configs for LTX_WEIGHTS


def retry(job, tries=4):
    for n in range(tries):
        try:
            return job()
        except Exception as e:
            if n == tries - 1:
                raise
            rs.log(f"retry after: {e}")
            time.sleep(10 * (n + 1))


def fetch(url, path, mode="wb"):
    req = urllib.request.Request(url, headers={"User-Agent": "cartoon-workflow"})
    with urllib.request.urlopen(req, timeout=300) as r, open(path, mode) as f:
        while block := r.read(1 << 20):
            f.write(block)


def model_files():
    """{file: (repo, size)}"""
    files = {}
    for repo, keep in SOURCES:
        url = f"https://huggingface.co/api/models/{repo}/tree/main?recursive=true"
        tree = retry(lambda: json.load(urllib.request.urlopen(url, timeout=60)))
        for x in tree:
            p = x["path"]
            if x["type"] == "file" and any(p.startswith(k) if k.endswith("/") else p == k for k in keep):
                files[p] = (repo, x["size"])
    return files


def push():
    gh = rs.Gh()
    rel = gh.release(TAG, create=True)
    assets = {a["name"]: a for a in gh.assets(rel)}
    manifest = rs.load_manifest(gh, rel, assets)
    files = model_files()
    tmp = pathlib.Path(os.environ.get("RUNNER_TEMP", "/tmp")) / "model.bin"
    for key, (repo, size) in files.items():
        have = manifest["files"].get(key)
        if have and have["size"] == size and all(n in assets for n in have["parts"]):
            continue
        rs.log(f"{key} ({size / 1e6:.0f} MB)")
        retry(lambda: fetch(f"https://huggingface.co/{repo}/resolve/main/{key}", tmp))
        if tmp.stat().st_size != size:
            raise SystemExit(f"incomplete download: {key}")
        total = max(1, math.ceil(size / rs.CHUNK))
        names = [rs.asset_name(key, "", i, total) for i in range(total)]
        for i, name in enumerate(names):
            gh.upload(rel, name, tmp, i * rs.CHUNK, min(rs.CHUNK, size - i * rs.CHUNK), assets)
        manifest["files"][key] = {"size": size, "sha256": rs.sha256_file(tmp), "parts": names}
        rs.save_manifest(gh, rel, assets, manifest)      # a stopped run continues from here
        tmp.unlink()
    manifest["complete"] = sorted(files)
    rs.save_manifest(gh, rel, assets, manifest)
    rs.log("model is saved in the release")


def restore(dest):
    base = f"https://github.com/{os.environ['GITHUB_REPOSITORY']}/releases/download/{TAG}"
    dest = pathlib.Path(dest)
    dest.mkdir(parents=True, exist_ok=True)
    fetch(f"{base}/manifest.json", dest / "manifest.json")
    manifest = json.loads((dest / "manifest.json").read_text())
    if not manifest.get("complete"):
        raise RuntimeError("the release is not complete yet")
    for key in manifest["complete"]:
        info, out = manifest["files"][key], dest / key
        out.parent.mkdir(parents=True, exist_ok=True)
        if out.exists() and out.stat().st_size == info["size"]:     # kept from an earlier run
            continue
        part = out.with_name(out.name + ".part")
        rs.log(f"restoring {key}")
        def get():
            part.write_bytes(b"")
            for name in info["parts"]:
                fetch(f"{base}/{name}", part, "ab")
            if rs.sha256_file(part) != info["sha256"]:
                raise RuntimeError(f"bad checksum: {key}")
        retry(get)
        part.replace(out)


if __name__ == "__main__":
    push() if sys.argv[1] == "push" else restore(sys.argv[2])
