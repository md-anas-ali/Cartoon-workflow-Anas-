"""Free clips (Agnes first, then CogVideoX-Flash) with many API keys: when one is used up, the next one takes over."""
import json, os, pathlib, re, subprocess, time, urllib.error, urllib.request

MODEL = "cogvideox-flash"
AGNES = os.environ.get("AGNES_BASE_URL", "https://apihub.agnes-ai.com")
NOVAI = os.environ.get("NOVAI_BASE_URL", "https://aiapi-pro.com/v1")
ZHIPU = os.environ.get("ZHIPU_BASE_URL", "https://open.bigmodel.cn/api/paas/v4")

# Short hand-written summaries of the A1..A10 styles listed in github.com/doorlessai/stickman-video-director
STYLES = {
    "A1": "black and white 2D stick figure animation, solid black lines, white background, one bold red prop",
    "A2": "clean modern pop 2D cartoon, round white-headed stick figure with a red beanie and yellow t-shirt, bright white 3D room",
    "A3": "textured hand-drawn prehistoric cartoon, cave people with expressive faces, campfire, muted earthy colors",
    "A4": "cozy 2D storytelling cartoon, round white-headed stick figure, soft sunny street, warm pastel colors",
    "A5": "flat historical cartoon, bold outlines, expressive faces, colorful period set",
    "A6": "amber noir 2D animation, black round-headed stick figure in a red hoodie, strong perspective, orange rim light",
    "A7": "1930s rubber hose animation, noodle limbs, white gloves, faded ink and watercolor background",
    "A8": "2D hand-painted anime film background, bright blue sky with big white clouds, green hills and grass, "
          "warm sunlight, rustic wooden buildings, every person is a stick figure with a big round cream-white head, "
          "dot eyes, thin black line arms and legs, blue cap, blue jacket and brown boots",
    "A9": "voxel block sandbox world, cube-headed stick figure, warm evening light",
    "A10": "paper craft stop motion, round paper-headed figure, handmade cardboard set, soft window light",
    "B1": "minimal hand-drawn line art, thin black stick figure with a white face, white paper with a light grid, few accent colors",
    "B2": "colorful hand-drawn 2D cartoon, stick figure, lively marker colors",
    "B3": "retro CRT television graphics, scanlines, glowing colors on a dark screen",
    "B4": "dark survival thriller illustration, stick figure with white gloves, strong shadows, tense lighting",
    "B5": "friendly avatar explainer cartoon, one presenter character beside simple illustrations on paper",
    "B6": "bouncy internet meme cartoon, exaggerated faces and poses, flat bright colors",
    "B7": "pixel art theater, retro video game characters and scenery",
    "B8": "Greek mythology illustration, classical temples, dramatic golden light",
    "B9": "whiteboard animation, black marker sketches drawn on a pure white board",
    "B10": "quiet slice of life cartoon, warm or dark cozy scenes, soft light",
}


class OutOfKeys(Exception):
    pass


class KeyUnusable(Exception):
    pass


def style_name():
    style = (os.environ.get("VIDEO_STYLE") or "A1").strip().upper()
    if style not in STYLES:
        raise SystemExit(f"VIDEO_STYLE must be one of {', '.join(STYLES)}, not {style!r}")
    return style


def load_keys():
    """AGNES_API_KEY(S) first, then NOVAI_API_KEYS / NOVAI_API_KEY, then ZHIPU_API_KEYS / ZHIPU_API_KEY. One key per line or comma."""
    keys = []
    for provider in ("agnes", "novai", "zhipu"):
        raw = ",".join(os.environ.get(f"{provider.upper()}_API_{n}", "") for n in ("KEYS", "KEY"))
        keys += [(provider, k) for k in dict.fromkeys(filter(None, re.split(r"[\s,;]+", raw)))]
    return keys


def call(method, url, key, body=None):
    req = urllib.request.Request(url, data=json.dumps(body).encode() if body else None, method=method,
                                 headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json",
                                          "User-Agent": "cartoon-workflow"})
    for attempt in range(1, 4):
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                return json.loads(r.read())
        except urllib.error.HTTPError as e:
            detail = e.read()[:300].decode(errors="replace")
            if e.code in (401, 402, 403) or (e.code == 429 and (attempt == 3 or "daily limit" in detail)):
                raise KeyUnusable(f"{e.code} {detail}")
            if e.code != 429 and e.code < 500:
                raise RuntimeError(f"{method} failed: {e.code} {detail}")
            error = f"{e.code} {detail}"
        except (urllib.error.URLError, TimeoutError) as e:
            error = str(e)
        if method == "POST" and not error.startswith("429"):     # the job may exist already: do not spend quota twice
            raise RuntimeError(f"POST failed: {error}")
        if attempt == 3:
            raise RuntimeError(f"{method} failed: {error}")
        print(f"retrying after: {error}", flush=True)
        time.sleep(float(os.environ.get("RETRY_SECONDS", "65")))


class Keys:
    def __init__(self):
        self.keys = load_keys()
        if not self.keys:
            raise SystemExit("Add the AGNES_API_KEY or NOVAI_API_KEYS secret first")
        print(f"{len(self.keys)} video key(s) loaded", flush=True)

    def make_clip(self, prompt, path):
        """Make one clip, moving to the next key when a key is rejected or out of quota."""
        while self.keys:
            provider, key = self.keys[0]
            try:
                return self._clip(provider, key, prompt, pathlib.Path(path))
            except KeyUnusable as e:
                self.keys.pop(0)
                print(f"a {provider} key is not usable now ({e}); {len(self.keys)} left", flush=True)
            except RuntimeError as e:
                if provider != "agnes" or len(self.keys) == 1:
                    raise
                self.keys.pop(0)                  # any Agnes trouble: go on with the backup
                print(f"agnes failed ({e}); using the next key", flush=True)
        raise OutOfKeys("every video key is used up or rejected")

    def _clip(self, provider, key, prompt, path):
        if provider == "agnes":                      # portrait, 121 frames at 24 fps = 5 seconds
            start = f"{AGNES}/v1/videos"
            body = {"model": "agnes-video-v2.0", "prompt": prompt, "width": 768, "height": 1152,
                    "num_frames": 121, "frame_rate": 24}
        elif provider == "zhipu":
            start = f"{ZHIPU}/videos/generations"
            body = {"model": MODEL, "prompt": prompt, "size": "720x1280", "with_audio": False}
        else:
            start = f"{NOVAI}/video/generations"
            body = {"model": MODEL, "prompt": prompt, "duration": 5, "ratio": "9:16"}
        job = call("POST", start, key, body)
        job_id = job.get("video_id") or job.get("id")
        if not job_id:
            raise RuntimeError(f"no job id: {job}")
        poll = f"{ZHIPU}/async-result/{job_id}" if provider == "zhipu" else f"{NOVAI}/video/generations/{job_id}?model={MODEL}"
        if provider == "agnes":
            poll = f"{AGNES}/agnesapi?video_id={job_id}"
        deadline = time.time() + 900
        wait = float(os.environ.get("FIRST_WAIT_SECONDS", "120"))     # ask rarely: each ask may count as a call
        while True:
            status = str(job.get("task_status") or job.get("status") or "").upper()
            print(provider, "status", status, flush=True)
            if status in ("SUCCESS", "SUCCEEDED", "COMPLETED"):
                break
            if status not in ("PROCESSING", "QUEUED", "PENDING", "RUNNING", "IN_PROGRESS") or time.time() > deadline:
                raise RuntimeError(f"video job did not finish: {job}")
            time.sleep(wait)
            wait = float(os.environ.get("POLL_SECONDS", "60"))
            job = call("GET", poll, key)
        url = (job.get("video_result") or [{}])[0].get("url") or job.get("video_url") or job.get("url") or job.get("remixed_from_video_id") or ""
        if not url.startswith(os.environ.get("URL_PREFIX", "https://")):
            raise RuntimeError(f"no video URL: {job}")
        urllib.request.urlretrieve(url, path)          # no key is sent to the file host
        return path


def vertical(src, dst):
    """720x1280, 30 fps, no sound, so that clips can be joined. The whole picture is kept: a wide clip
    sits in the middle, over a blurred and enlarged copy of itself."""
    graph = ("split[a][b];"
             "[a]scale=720:1280:force_original_aspect_ratio=increase,crop=720:1280,boxblur=20:2[bg];"
             "[b]scale=720:1280:force_original_aspect_ratio=decrease:force_divisible_by=2[fg];"
             "[bg][fg]overlay=(W-w)/2:(H-h)/2,setsar=1,fps=30,"
             "drawtext=font=DejaVu Sans:text='copyright by Anas Ali':fontsize=38:fontcolor=white:"
             "borderw=3:bordercolor=black@0.6:x=(w-text_w)/2:y=h-220")
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(src), "-an", "-filter_complex", graph,
                    "-c:v", "libx264", "-pix_fmt", "yuv420p", str(dst)], check=True)
