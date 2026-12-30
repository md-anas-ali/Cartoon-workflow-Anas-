#!/usr/bin/env python3
"""Make the clips of output/story.json on a Lightning AI GPU Studio.

Secrets: LIGHTNING_USER_ID, LIGHTNING_API_KEY.
Variables: LIGHTNING_TEAMSPACE (owner/teamspace), LIGHTNING_STUDIO, optional LIGHTNING_MACHINE (default T4).
The Studio must already exist. `python lightning_run.py --cleanup` stops it.
"""
import os, pathlib, shlex, signal, sys

from colab_run import FILES, PASS_ENV, join, log

REMOTE = "cartoon"


def studio():
    names = ["LIGHTNING_USER_ID", "LIGHTNING_API_KEY", "LIGHTNING_TEAMSPACE", "LIGHTNING_STUDIO"]
    missing = [n for n in names if not os.environ.get(n, "").strip()]
    if missing:
        raise SystemExit("Add these repository secrets/variables first: " + ", ".join(missing))
    from lightning_sdk import Studio
    return Studio(os.environ["LIGHTNING_STUDIO"].strip(), teamspace=os.environ["LIGHTNING_TEAMSPACE"].strip())


def main():
    box = studio()
    if "--cleanup" in sys.argv:
        return box.stop()
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(1))     # a cancelled run still stops the GPU
    env = {n: os.environ[n] for n in PASS_ENV if os.environ.get(n)}
    env["LANGUAGE"] = os.environ.get("LANGUAGE") or "bn"
    env["WAN_DIR"] = "/tmp/wan"
    exports = " ".join(f"{k}={shlex.quote(v)}" for k, v in env.items())
    machine = (os.environ.get("LIGHTNING_MACHINE") or "T4").strip().upper()
    saved, complete = [], False
    try:
        log(f"starting the Lightning Studio on {machine}")
        box.start(machine)
        box.run_with_exit_code(f"rm -rf {REMOTE} && mkdir -p {REMOTE}")
        box.run_with_exit_code("pip install -q torch numpy transformers sentencepiece ftfy imageio imageio-ffmpeg")
        for path in FILES:
            box.upload_file(path, f"{REMOTE}/{pathlib.Path(path).name}", progress_bar=False)
        log("rendering (the log appears when the render ends; the first run downloads over 20 GB)")
        out, code = box.run_with_exit_code(f"cd {REMOTE} && env {exports} python -u colab_render.py")
        log(out[-6000:])
        for n in range(1, int(os.environ.get("CLIPS") or 4) + 1):
            local = f"output/clip{n}.mp4"
            try:
                box.download_file(f"{REMOTE}/clip{n}.mp4", local)
            except Exception as e:
                log(f"clip {n} not available: {str(e)[:200]}")
                break
            saved.append(local)
        if code:
            raise RuntimeError(f"colab_render.py failed (exit {code})")
        box.download_file(f"{REMOTE}/final.mp4", "output/final.mp4")
        log("saved output/final.mp4")
        complete = True
    except Exception as e:
        if not saved:
            raise
        log(f"::warning::The run stopped early: {str(e)[:300]}")
    finally:
        box.stop()
        if saved and not complete:
            join(saved)
            log(f"::warning::output/final.mp4 is made from the {len(saved)} finished clip(s) only")


if __name__ == "__main__":
    main()
