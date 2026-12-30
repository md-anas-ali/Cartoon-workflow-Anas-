#!/usr/bin/env python3
"""Make the clips of output/story.json on a Modal GPU: `modal run modal_run.py`.

Secrets: MODAL_TOKEN_ID, MODAL_TOKEN_SECRET. Optional variable: MODAL_GPU (default T4).
"""
import os, pathlib, subprocess, sys

import modal

GPU = os.environ.get("MODAL_GPU") or "T4"
app = modal.App("cartoon-gpu")
image = (modal.Image.debian_slim(python_version="3.11")
         .apt_install("ffmpeg", "fonts-dejavu-core")
         .pip_install("torch", "numpy", "transformers", "sentencepiece", "ftfy", "imageio", "imageio-ffmpeg")
         .env({"MODAL_GPU": GPU}))
if modal.is_local():
    from colab_run import FILES, PASS_ENV, join, log
    for path in FILES:
        image = image.add_local_file(path, f"/root/cartoon/{pathlib.Path(path).name}")
cache = modal.Volume.from_name("cartoon-model-cache", create_if_missing=True)   # model is downloaded once


@app.function(image=image, gpu=GPU, memory=16384, timeout=5 * 3600, volumes={"/cache": cache})
def render(env):
    """Return (exit code, {file name: bytes}), with the finished clips even if the render failed."""
    env = dict(os.environ, **env, HF_HOME="/cache/hf", WAN_DIR="/cache/wan")
    code = subprocess.run([sys.executable, "-u", "colab_render.py"], cwd="/root/cartoon", env=env).returncode
    cache.commit()
    found = pathlib.Path("/root/cartoon")
    return code, {p.name: p.read_bytes() for p in [*found.glob("clip*.mp4"), *found.glob("final.mp4")]}


@app.local_entrypoint()
def main():
    env = {n: os.environ[n] for n in PASS_ENV if os.environ.get(n)}
    env["LANGUAGE"] = os.environ.get("LANGUAGE") or "bn"
    code, files = render.remote(env)
    pathlib.Path("output").mkdir(exist_ok=True)
    for name, data in files.items():
        pathlib.Path("output", name).write_bytes(data)
    clips = sorted(f"output/{n}" for n in files if n.startswith("clip"))
    if "final.mp4" not in files:
        if not clips:
            raise SystemExit(f"colab_render.py failed (exit {code}) with no finished clip")
        join(clips)
        log(f"::warning::output/final.mp4 is made from the {len(clips)} finished clip(s) only")
    log("saved output/final.mp4")
