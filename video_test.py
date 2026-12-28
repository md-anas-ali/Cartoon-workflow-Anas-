"""One free 5-second test clip in the chosen style (A1..A10). Needs the NOVAI_API_KEY secret."""
import json, os, pathlib, subprocess, sys, time, urllib.error, urllib.request

BASE = os.environ.get("NOVAI_BASE_URL", "https://aiapi-pro.com/v1")
MODEL = "cogvideox-flash"

STYLES = {
    "A1": "black and white 2D stick figure animation, solid black lines, white background, one bold red prop",
    "A2": "clean modern pop 2D cartoon, round white-headed stick figure with a red beanie and yellow t-shirt, bright white 3D room",
    "A3": "textured hand-drawn prehistoric cartoon, cave people with expressive faces, campfire, muted earthy colors",
    "A4": "cozy 2D storytelling cartoon, round white-headed stick figure, soft sunny street, warm pastel colors",
    "A5": "flat historical Japanese cartoon, round-headed character in a kimono, wooden room with paper screens",
    "A6": "amber noir 2D animation, black round-headed stick figure in a red hoodie, strong perspective, orange rim light",
    "A7": "1930s rubber hose animation, noodle limbs, white gloves, faded ink and watercolor background",
    "A8": "hand-painted anime film scenery, blue sky and big clouds, thin stick figure with a round head and cap",
    "A9": "voxel block sandbox world, cube-headed stick figure, warm evening light",
    "A10": "paper craft stop motion, round paper-headed figure, handmade cardboard set, soft window light",
}
SCENE = ("A man tries to sleep at night while a huge buzzing mosquito circles him; he slaps his own face, "
         "jumps up furious. Big funny expressions. Characters stay in the center of the frame. No text.")


def call(method, path, key, body=None):
    req = urllib.request.Request(BASE + path, data=json.dumps(body).encode() if body else None, method=method,
                                 headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json",
                                          "User-Agent": "cartoon-workflow"})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            return json.loads(r.read())
    except urllib.error.HTTPError as e:
        sys.exit(f"{method} {path} failed: {e.code} {e.read()[:400].decode(errors='replace')}")


def main():
    style = (os.environ.get("VIDEO_STYLE") or "A1").strip().upper()
    if style not in STYLES:
        sys.exit(f"VIDEO_STYLE must be one of {', '.join(STYLES)}, not {style!r}")
    key = os.environ.get("NOVAI_API_KEY", "").strip()
    if not key:
        sys.exit("Add the NOVAI_API_KEY secret first (repo Settings, Secrets and variables, Actions)")

    print("style", style)
    job = call("POST", "/video/generations", key, {"model": MODEL, "prompt": f"{STYLES[style]}. {SCENE}", "duration": 5})
    job_id = job.get("id") or sys.exit(f"no job id: {job}")
    deadline = time.time() + 900
    while True:
        status = str(job.get("task_status") or job.get("status") or "").upper()
        print("status", status)
        if status in ("SUCCESS", "SUCCEEDED", "COMPLETED"):
            break
        if status not in ("PROCESSING", "QUEUED", "PENDING", "RUNNING", "IN_PROGRESS") or time.time() > deadline:
            sys.exit(f"video job did not finish: {job}")
        time.sleep(float(os.environ.get("POLL_SECONDS", "15")))   # the free tier limits requests
        job = call("GET", f"/video/generations/{job_id}?model={MODEL}", key)

    url = ((job.get("video_result") or [{}])[0].get("url") or job.get("video_url") or "")
    if not url.startswith(os.environ.get("URL_PREFIX", "https://")):
        sys.exit(f"no video URL: {job}")
    out = pathlib.Path("output"); out.mkdir(exist_ok=True)
    wide, tall = out / f"{style}_original.mp4", out / f"{style}_vertical.mp4"
    urllib.request.urlretrieve(url, wide)                          # no key is sent to the file host
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(wide), "-vf",
                    "scale=-2:1280,crop=720:1280", "-pix_fmt", "yuv420p", str(tall)], check=True)
    print("saved", wide, tall)


if __name__ == "__main__":
    main()
