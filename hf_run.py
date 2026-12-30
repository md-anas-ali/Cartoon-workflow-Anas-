#!/usr/bin/env python3
"""Make the clips of output/story.json on a free Hugging Face ZeroGPU Space.

Secret: HF_TOKEN (write access), one token per line; the next one is used when one fails.
Optional: HF_SPACE (name, default cartoon-gpu), SEED, STEPS.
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


def connect(token):
    """Return (account name, client) with this account's Space ready."""
    api = HfApi(token=token)
    user = api.whoami()["name"]
    repo = f"{user}/{os.environ.get('HF_SPACE') or 'cartoon-gpu'}"
    deploy(api, repo)
    return user, Client(repo, token=token)


def main():
    lines = os.environ.get("HF_TOKEN", "").splitlines()
    tokens = list(dict.fromkeys(t.strip() for t in lines if t.strip()))   # one per line, no repeats
    if not tokens:
        raise SystemExit("Add the HF_TOKEN repository secret first")
    print(f"{len(tokens)} HF token(s) found", flush=True)
    story = json.loads((OUT / "story.json").read_text(encoding="utf-8"))
    count = int(os.environ.get("CLIPS") or 4)
    scenes, lines = story["scenes"][:count], story["lines"][:count]
    base = (f"{STYLES[style_name()]}. {story.get('look', '')} Characters: {story.get('characters', '')}. "
            f"Place: {story.get('setting', '')}.")
    done, client, used, t = [], None, set(), 0     # t = number of the token in use
    for n, (scene, line) in enumerate(zip(scenes, lines), 1):
        print(f"clip {n} of {len(scenes)}", flush=True)
        result = None
        while result is None and t < len(tokens):
            try:
                if client is None:
                    user, client = connect(tokens[t])
                    if user in used:                 # same account = same quota
                        print(f"token {t + 1}: same account as an earlier one, skipped", flush=True)
                        client, t = None, t + 1
                        continue
                    used.add(user)
                result = client.predict(f"{base} Action: {scene} Characters stay in the center. No text.",
                                        int(os.environ.get("SEED") or 42), int(os.environ.get("STEPS") or 0),
                                        api_name="/clip")
            except (Exception, SystemExit) as e:     # quota used up, bad token or broken Space
                print(f"::warning::token {t + 1} failed at clip {n}: {str(e)[:300]}", flush=True)
                client, t = None, t + 1
        if result is None:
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
