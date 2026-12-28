"""Story agent -> story rating -> one clip per scene -> clip rating -> one joined vertical video."""
import base64, datetime, json, os, pathlib, re, subprocess
from openai import OpenAI
from video_api import STYLES, Keys, OutOfKeys, style_name, vertical

CLIPS = int(os.environ.get("CLIPS") or 4)          # most clips per video, about 5-6 seconds each
RETRIES = int(os.environ.get("RETRIES") or 0)      # extra video calls for low ratings, for the whole video
GOOD = 9
OUT = pathlib.Path("output"); HISTORY = pathlib.Path("stories.txt")


def ask(client, text, images=()):
    """JSON answer from the best free model, then the next best."""
    content = [{"type": "text", "text": text}] + [{"type": "image_url", "image_url": {"url": u}} for u in images]
    order = os.environ.get("VISION_MODELS" if images else "LLM_MODELS", "")
    for model in [m for m in order.split(",") if m][:4] + ["auto"]:
        try:
            r = client.chat.completions.create(model=model, max_tokens=4000,
                                               messages=[{"role": "user", "content": content}])
            reply = r.choices[0].message.content or ""
            return json.loads(re.search(r"\{.*\}", reply, re.S).group(0))
        except Exception as e:
            print(f"{model} failed: {str(e)[:200]}", flush=True)
    return None


def number(data, default=None):
    try:
        return float(data["score"])
    except (TypeError, KeyError, ValueError):
        return default


def write_story(client, style):
    old = HISTORY.read_text(encoding="utf-8")[-3000:] if HISTORY.exists() else ""
    best, best_score, notes = None, -1.0, ""
    for _ in range(3):
        story = ask(client, f"""Invent a NEW silent comedy about an ordinary person's everyday trouble in Bangladesh
(for example mosquitoes, the bathroom queue, a naughty friend). Different from these earlier stories:
{old}
{notes}
It is told in exactly {CLIPS} scene(s) of 5 seconds each. {"The one scene is a complete quick joke: the trouble, then a surprise punchline." if CLIPS == 1 else "Hook in scene 1, trouble grows, surprise punchline in the last scene."}
A video model sees each scene alone, so each scene has ONE simple physical action and at most two characters.
Reply with JSON only: {{"summary": "one sentence", "characters": "exact look and clothes of each character",
"setting": "the place", "scenes": ["English video prompt", ...]}}""")
        if not story or len(story.get("scenes") or []) < CLIPS or not story.get("summary"):
            continue
        review = ask(client, "You are a strict comedy editor. Rate this silent cartoon story out of 10 "
                     "(clear without words, funny, new, easy to animate). Reply with JSON only: "
                     f'{{"score": 0-10, "fix": "what to improve"}}\n{json.dumps(story)}')
        score = number(review, 0)
        print("story score", score, story["summary"], flush=True)
        if score > best_score:
            best, best_score = story, score
        if score >= GOOD:
            break
        notes = f"An editor said about your last try: {(review or {}).get('fix', '')}"
    if not best:
        raise SystemExit("No model returned a usable story")
    return best


def rate_clip(client, clip, scene):
    frames = []
    for i, at in enumerate((0.3, 1.8, 3.3, 4.6)):
        f = OUT / f"frame{i}.jpg"
        f.unlink(missing_ok=True)
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-ss", str(at), "-i", str(clip), "-frames:v", "1",
                        "-vf", "scale=360:-2", str(f)], check=True)
        if f.exists():
            frames.append("data:image/jpeg;base64," + base64.b64encode(f.read_bytes()).decode())
    data = ask(client, "These are frames of one cartoon clip, in order. Rate it out of 10 for matching the scene, "
               "clean bodies and faces, clear action and comedy. Reply with JSON only: "
               f'{{"score": 0-10, "fix": "what to change in the prompt"}}\nScene: {scene}', frames) if frames else None
    return number(data), (data or {}).get("fix", "")


def main():
    style = style_name()
    OUT.mkdir(exist_ok=True)
    client = OpenAI(base_url="http://127.0.0.1:3001/v1", api_key=os.environ["FREELLMAPI_KEY"], timeout=300)
    keys = Keys()
    story = write_story(client, style)
    (OUT / "story.json").write_text(json.dumps(story, indent=2, ensure_ascii=False), encoding="utf-8")
    base = f"{STYLES[style]}. Characters: {story.get('characters', '')}. Place: {story.get('setting', '')}."
    done, retries = [], RETRIES
    scenes = story["scenes"][:CLIPS]
    # Hook first, punchline second, then the middle: if calls run out, the joke still has both ends.
    order = list(dict.fromkeys([1, len(scenes), *range(2, len(scenes))]))
    for n in order:
        scene = scenes[n - 1]
        best, best_score, fix = None, -1.0, ""
        while True:
            raw = OUT / f"raw{n}_{retries}.mp4"
            try:
                keys.make_clip(f"{base} Action: {scene} {fix} Characters stay in the center. No text.", raw)
            except OutOfKeys as e:
                print(f"clip {n}: {e}", flush=True)
                break
            except (RuntimeError, OSError) as e:
                print(f"clip {n} failed: {e}", flush=True)
                break
            score, advice = rate_clip(client, raw, scene)
            print(f"clip {n} score {score}", flush=True)
            if (score if score is not None else 0) > best_score:
                best, best_score = raw, score or 0
            if score is None or score >= GOOD or retries <= 0:
                break
            retries, fix = retries - 1, advice
        if best:
            vertical(best, OUT / f"clip{n}.mp4")
            done.append(n)
        if not keys.keys:
            break
    if not done:
        raise SystemExit("No clip was made")
    (OUT / "list.txt").write_text("".join(f"file 'clip{n}.mp4'\n" for n in sorted(done)))
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "concat", "-i", str(OUT / "list.txt"),
                    "-c", "copy", str(OUT / "final.mp4")], check=True)
    print(f"final.mp4 made from {len(done)} of {len(scenes)} clips", flush=True)
    with HISTORY.open("a", encoding="utf-8") as f:
        f.write(f"{datetime.date.today()}: {story['summary']}\n")


if __name__ == "__main__":
    main()
