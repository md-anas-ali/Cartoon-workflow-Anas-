#!/usr/bin/env python3
"""Make the clips of output/story.json on a free Hugging Face ZeroGPU Space.

Secret: HF_TOKEN (write access). Optional: HF_SPACE (name, default cartoon-gpu), SEED, STEPS.
"""
import json, os, pathlib, shutil, subprocess, time

from gradio_client import Client
from huggingface_hub import HfApi

from video_api import STYLES, style_name, vertical
from voice import add_voice

OUT = pathlib.Path("output")


def deploy(api, repo):
    """Create or update the Space, then wait until it runs."""
    api.create_repo(repo, repo_type="space", space_sdk="gradio", space_hardware="zero-a10g",
                    private=True, exist_ok=True)
    api.upload_folder(repo_id=repo, repo_type="space", folder_path="hf_space")
    time.sleep(30)                                   # let a new build start
    end, restarted = time.time() + 2400, False
    while time.time() < end:
        stage = str(api.get_space_runtime(repo).stage)
        print("Space:", stage, flush=True)
        if stage == "RUNNING":
            return
        if "ERROR" in stage:
            raise SystemExit(f"The Space failed, see its logs: https://huggingface.co/spaces/{repo}")
        if stage in ("SLEEPING", "PAUSED", "STOPPED") and not restarted:
            api.restart_space(repo)
            restarted = True
        time.sleep(30)
    raise SystemExit("The Space did not start in 40 minutes")


def main():
    lines = os.environ.get("HF_TOKEN", "").split()
    token = lines[0] if lines else ""           # one account only: the first line
    if not token:
        raise SystemExit("Add the HF_TOKEN repository secret first")
    api = HfApi(token=token)
    repo = f"{api.whoami()['name']}/{os.environ.get('HF_SPACE') or 'cartoon-gpu'}"
    story = json.loads((OUT / "story.json").read_text(encoding="utf-8"))
    count = int(os.environ.get("CLIPS") or 4)
    scenes, lines = story["scenes"][:count], story["lines"][:count]
    base = (f"{STYLES[style_name()]}. {story.get('look', '')} Characters: {story.get('characters', '')}. "
            f"Place: {story.get('setting', '')}.")
    deploy(api, repo)
    client = Client(repo, token=token)
    done = []
    for n, (scene, line) in enumerate(zip(scenes, lines), 1):
        print(f"clip {n} of {len(scenes)}", flush=True)
        try:
            result = client.predict(f"{base} Action: {scene} Characters stay in the center. No text.",
                                    int(os.environ.get("SEED") or 42), int(os.environ.get("STEPS") or 0),
                                    api_name="/clip")
        except Exception as e:                       # usually the daily GPU quota
            print(f"::warning::clip {n} failed: {str(e)[:300]}", flush=True)
            break
        shutil.copy(result["video"] if isinstance(result, dict) else result, OUT / f"raw{n}.mp4")
        vertical(OUT / f"raw{n}.mp4", OUT / f"silent{n}.mp4")
        add_voice(OUT / f"silent{n}.mp4", str(line), OUT / f"clip{n}.mp4")
        done.append(n)
    if not done:
        raise SystemExit("No clip was made")
    (OUT / "list.txt").write_text("".join(f"file 'clip{n}.mp4'\n" for n in done))
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "concat", "-i", str(OUT / "list.txt"),
                    "-c", "copy", str(OUT / "final.mp4")], check=True)
    print(f"final.mp4 made from {len(done)} of {len(scenes)} clips", flush=True)


if __name__ == "__main__":
    main()
