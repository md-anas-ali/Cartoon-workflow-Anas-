#!/usr/bin/env python3
"""Run by hand in a SageMaker Studio Lab GPU terminal (existing accounts only).

  git clone <this repo> && cd <repo folder>
  # put story.json (from a `story` mode run) in this folder
  python studiolab_run.py
"""
import os, pathlib, subprocess, sys

here = pathlib.Path(__file__).resolve().parent
if not (here / "story.json").exists():
    raise SystemExit("story.json not found: run the workflow with mode `story`, then upload story.json here")
env = dict(os.environ, HF_HOME="/tmp/hf", WAN_DIR="/tmp/wan")      # model is too big for the 15 GB home
env["LANGUAGE"] = "bn" if env.get("LANGUAGE", "en_US").startswith("en_") else env["LANGUAGE"]
env.setdefault("GITHUB_REPOSITORY", "md-anas-ali/Cartoon-workflow-Anas-")
sys.exit(subprocess.run([sys.executable, "-u", "colab_render.py"], cwd=here, env=env).returncode)
