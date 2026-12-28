import base64, datetime, os, pathlib, re, subprocess, sys
from openai import OpenAI
from playwright.sync_api import sync_playwright

W, H, FPS, SEC = 720, 1280, 24, 13
OUT = pathlib.Path("output"); OUT.mkdir(exist_ok=True)
HISTORY = pathlib.Path("stories.txt")

RULES = f"""Return ONE complete HTML file in a ```html block. No external files or network.
One canvas of {W}x{H}. It MUST define:
 window.renderFrame(t)  - draws the whole frame at time t seconds (0..{SEC}); deterministic, no requestAnimationFrame, timers or Math.random.
 window.renderAudio()   - async; builds cartoon sound effects and music with OfflineAudioContext ({SEC}s), returns a base64 WAV string.
First line inside <body>: an HTML comment  <!-- STORY: one sentence -->"""

def ask(client, parts):
    content = [{"type": "text", "text": p} if isinstance(p, str) else p for p in parts]
    sees = any(p["type"] == "image_url" for p in content)
    order = os.environ.get("VISION_MODELS" if sees else "LLM_MODELS", "")
    for model in [m for m in order.split(",") if m] + ["auto", "auto"]:   # best first, then next best
        try:
            r = client.chat.completions.create(model=model, max_tokens=60000,
                messages=[{"role": "user", "content": content}])
        except Exception as e:
            print(f"{model} failed: {str(e)[:300]}")
            continue
        m = re.search(r"```html\s*(.*?)```", r.choices[0].message.content or "", re.S)
        if m:
            print("answered by", r.model)
            return m.group(1)
    sys.exit("The model returned no complete HTML")

def frame_images(name, count=16):
    """Evenly spaced frames, so the model can see the video."""
    files = sorted((OUT / f"{name}_frames").glob("*.png"))
    parts = []
    for f in files[::len(files) // count][:count]:
        data = base64.b64encode(f.read_bytes()).decode()
        parts.append(f"Frame at {int(f.stem) / FPS:.1f}s:")
        parts.append({"type": "image_url", "image_url": {"url": f"data:image/png;base64,{data}"}})
    return parts

def render(html, name):
    frames = OUT / f"{name}_frames"; frames.mkdir(exist_ok=True)
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(viewport={"width": W, "height": H})
        page.route("**/*", lambda route: route.abort())
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.set_content(html)
        if errors:
            raise RuntimeError(errors[0])
        for i in range(FPS * SEC):
            url = page.evaluate("t => { window.renderFrame(t); return document.querySelector('canvas').toDataURL('image/png') }", i / FPS)
            (frames / f"{i:04d}.png").write_bytes(base64.b64decode(url.split(",")[1]))
        wav = OUT / f"{name}.wav"
        wav.write_bytes(base64.b64decode(page.evaluate("window.renderAudio()")))
        browser.close()
    video = OUT / f"{name}.mp4"
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-framerate", str(FPS),
        "-i", str(frames / "%04d.png"), "-i", str(wav), "-c:v", "libx264",
        "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", str(video)], check=True)
    return video

def render_with_repair(client, html, name):
    for attempt in range(3):
        try:
            return html, render(html, name)
        except Exception as e:
            print(f"{name} attempt {attempt + 1} failed: {e}")
            if attempt == 2:
                raise
            html = ask(client, [f"This code failed with: {str(e)[:1500]}\nFix it.\n{RULES}\n\n{html}"])

def main():
    client = OpenAI(base_url="http://127.0.0.1:3001/v1",
                    api_key=os.environ["FREELLMAPI_KEY"], timeout=600)
    old = HISTORY.read_text(encoding="utf-8") if HISTORY.exists() else ""

    print("Pass 1: new story and video")
    html = ask(client, [f"""Invent a NEW funny cartoon story from daily life in Bangladesh.
Structure: screaming face close-up, calm moment, sudden disaster, chase.
Thick hand-drawn lines, huge expressive eyes and mouth, squash and stretch.
Must differ from these earlier stories:\n{old[-3000:]}\n{RULES}"""])
    html, _ = render_with_repair(client, html, "draft")

    print("Pass 2: review and fix")
    html2 = ask(client, [
        *frame_images("draft"),
        f"""You are a strict director. These are frames from your video, in time order. Check story clarity,
opening hook, comedy, faces, limbs, motion, timing, camera, background, colour,
sound effects in the code, ending, and anything cut off. Fix every weakness, keep what works,
and return the full improved code.\n{RULES}\n\nCURRENT CODE:\n{html}"""])
    try:
        html2, _ = render_with_repair(client, html2, "final")
    except Exception as e:
        sys.exit(f"Final render failed, draft is kept: {e}")

    (OUT / "final.html").write_text(html2, encoding="utf-8")
    story = re.search(r"STORY:\s*(.*?)\s*-->", html2)
    if story:
        with HISTORY.open("a", encoding="utf-8") as f:
            f.write(f"{datetime.date.today()}: {story.group(1)}\n")

if __name__ == "__main__":
    main()
