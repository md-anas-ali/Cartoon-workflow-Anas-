import base64, datetime, os, pathlib, re, subprocess, sys
from openai import OpenAI
from playwright.sync_api import sync_playwright

W, H, FPS, SEC = 720, 1280, 24, 13
OUT = pathlib.Path("output"); OUT.mkdir(exist_ok=True)
HISTORY = pathlib.Path("stories.txt")

MASTER = """ART STYLE (follow exactly, in every shot):
- Flat warm cream background (#F7F1E1) with soft shading. A room or street is only a few thin lines and 1-3 simple props.
- Black hand-drawn ink lines with varying width and a slight deterministic wobble. Draw with curves (bezier), not plain circles and rectangles.
- Characters: large lumpy head (never a perfect circle), huge bulging pale-yellow eyes with small pupils, heavy eyelids and brows, big nose, very wide rubbery mouth with teeth and tongue, thin neck, noodle limbs with elbows and knees, black mitten hands, big oval feet. Pale greyish-cream skin, muted colours.
- Two characters who look clearly different from each other, plus one prop that drives the joke.
- Full body in wide shots is at least 40% of the frame height. In close-ups the face fills at least 70% of the width.
- NO text, captions, titles, speech bubbles or letters anywhere. The acting tells the story.

SHOT PLAN (13 seconds, hard cuts between shots):
 0.0-0.6   extreme close-up: screaming face, eyes squeezed, shake lines
 0.6-1.6   a troublemaker peeks in with an evil toothy grin
 1.6-3.5   wide shot: troublemaker bursts in and annoys the hero, who flails
 3.5-7.5   close-up calm moment: hero enjoys something, a slow smug smile grows (keep blinking, breathing, small eye moves)
 7.5-9.0   sudden disaster: shocked face close-up, things splash or fly
 9.0-10.0  wide shot: hero turns slowly, plotting revenge
 10.0-10.6 extreme close-up of the ruined prop
 10.6-11.5 troublemaker realises the danger
 11.5-13.0 side-view chase: both run with cycling legs, speed lines, hero almost catches the other on the last frame

MOTION: nothing is ever frozen. Use anticipation, squash and stretch, overshoot, and camera punch-ins and shakes.

SOUND: no speech. A matching effect for every action (scream, door creak, snicker, soft calm tune, big splat, record scratch, fast footsteps, chase music). Loud and dense, no long silence, exactly 13 seconds."""

RULES = f"""Return ONE complete HTML file in a ```html block. No external files or network.
One canvas of {W}x{H}. It MUST define:
 window.renderFrame(t)  - draws the whole frame at time t seconds (0..{SEC}); deterministic, no requestAnimationFrame, timers or Math.random.
 window.renderAudio()   - async; builds cartoon sound effects and music with OfflineAudioContext ({SEC}s) and returns the AudioBuffer from startRendering().
                          Do NOT make a WAV or base64 yourself.
First line inside <body>: an HTML comment  <!-- STORY: one sentence -->
{MASTER}"""

# Our own WAV encoder: model-written ones kept crashing or returning broken base64.
TO_WAV = """async () => {
    const buf = await window.renderAudio();
    if (!buf || !buf.getChannelData) throw new Error('renderAudio() must return the AudioBuffer from startRendering()');
    const ch = buf.numberOfChannels, n = buf.length, rate = buf.sampleRate, size = n * ch * 2;
    const v = new DataView(new ArrayBuffer(44 + size));
    const text = (at, s) => [...s].forEach((c, i) => v.setUint8(at + i, c.charCodeAt(0)));
    text(0, 'RIFF'); v.setUint32(4, 36 + size, true); text(8, 'WAVEfmt ');
    v.setUint32(16, 16, true); v.setUint16(20, 1, true); v.setUint16(22, ch, true);
    v.setUint32(24, rate, true); v.setUint32(28, rate * ch * 2, true);
    v.setUint16(32, ch * 2, true); v.setUint16(34, 16, true); text(36, 'data'); v.setUint32(40, size, true);
    const data = [...Array(ch).keys()].map(c => buf.getChannelData(c));
    for (let i = 0, at = 44; i < n; i++)
        for (let c = 0; c < ch; c++, at += 2)
            v.setInt16(at, Math.max(-1, Math.min(1, data[c][i] || 0)) * 32767, true);
    return await new Promise(done => {
        const r = new FileReader();
        r.onload = () => done(r.result.split(',')[1]);
        r.readAsDataURL(new Blob([v.buffer]));
    });
}"""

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
    for i in range(count):                       # includes the first and the last frame
        f = files[round(i * (len(files) - 1) / (count - 1))]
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
        wav.write_bytes(base64.b64decode(page.evaluate(TO_WAV)))
        browser.close()
    video = OUT / f"{name}.mp4"
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-framerate", str(FPS),
        "-i", str(frames / "%04d.png"), "-i", str(wav), "-c:v", "libx264",
        "-pix_fmt", "yuv420p", "-af", "loudnorm=I=-15:TP=-1.5,apad",   # loud, and never shorter than the video
        "-ar", "48000", "-c:a", "aac", "-shortest", str(video)], check=True)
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
The place, characters, prop and joke must be new each time. Follow the ART STYLE and SHOT PLAN below.
Must differ from these earlier stories:\n{old[-3000:]}\n{RULES}"""])
    html, _ = render_with_repair(client, html, "draft")

    print("Pass 2: review and fix")
    html2 = ask(client, [
        *frame_images("draft"),
        f"""You are a strict director. These are frames from your video, in time order. Check story clarity,
opening hook, comedy, every ART STYLE rule and every SHOT PLAN time range (never remove the scream opening or the chase), faces, limbs, motion, timing, camera, background, colour,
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
