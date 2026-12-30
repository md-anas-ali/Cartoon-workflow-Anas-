"""Story agent -> one clip per scene -> one joined vertical video."""
import datetime, json, os, pathlib, re, subprocess
from openai import OpenAI
from video_api import STYLES, Keys, OutOfKeys, style_name, vertical
import style_guide
from story_types import STORY_TYPES
from voice import SPOKEN, add_voice

CLIPS = int(os.environ.get("CLIPS") or 4)          # most clips per video, about 5-6 seconds each
OUT = pathlib.Path("output"); HISTORY = pathlib.Path("stories.txt")


def ask(client, text):
    """JSON answer from the best free model, then the next best."""
    order = os.environ.get("LLM_MODELS", "")
    for model in [m for m in order.split(",") if m][:4] + ["auto"]:
        try:
            r = client.chat.completions.create(model=model, max_tokens=4000,
                                               messages=[{"role": "user", "content": text}])
            reply = r.choices[0].message.content or ""
            return json.loads(re.search(r"\{.*\}", reply, re.S).group(0))
        except Exception as e:
            print(f"{model} failed: {str(e)[:200]}", flush=True)
    return None


def write_story(client, style):
    old = HISTORY.read_text(encoding="utf-8")[-3000:] if HISTORY.exists() else ""
    guide = style_guide.load(style)
    for _ in range(3):
        story = ask(client, f"""You are the script writer and director of the Stickman Video Director skill. Style: {style}.
Invent a NEW short story with a narrator. This style works best with: {STORY_TYPES[style]}.
Choose the topic, mood and ending that fit that. Use a Bangladeshi person or place when it suits the story; history and
mythology keep their own time and place. State only well-known facts and invent no numbers or quotes.
Different from these earlier stories:
{old}
Work in this order, silently:
1. Story arc: Hook, Setup, Escalation, Turn, Button (a visual ending that fits the mood). No lecture at the end.
2. Storyboard: for each scene decide the shot size, one visible action, the reaction on the face, the camera move and what
   carries over from the scene before (same clothes, props and place).
3. Check: each line adds to what the picture shows, and the story makes sense with the sound off.
4. Write each scene prompt from the storyboard: shot, character, action, reaction, camera.
The art style is: {STYLES[style]}. The STYLE GUIDE below is your main rulebook for story tone, drawing, character, acting
and camera. It was written for other tools: ignore its installing, commands, files, reference images, approvals, reviews,
spending, narration and duration rules. Nobody will approve a storyboard, so go straight to the final answer.
The number of scenes and the JSON format given here always win.
<STYLE GUIDE>
{guide}
</STYLE GUIDE>
It is told in exactly {CLIPS} scene(s) of 5 seconds each. {"The one scene is a complete mini story with a surprise or a meaningful ending." if CLIPS == 1 else "Hook in scene 1, the story builds, and the last scene pays it off."}
A video model sees each scene alone, so each scene has ONE simple physical action and at most two characters.
Reply with JSON only: {{"summary": "one sentence", "characters": "exact look and clothes of each character",
"setting": "the place", "look": "the drawing style from the guide in English, at most 50 words", "scenes": ["English video prompt", ...],
"lines": ["one spoken line, matching the mood, in {SPOKEN} for each scene, at most 9 words", ...]}}""")
        if story and len(story.get("scenes") or []) >= CLIPS and len(story.get("lines") or []) >= CLIPS and story.get("summary"):
            print("story:", story["summary"], flush=True)
            return story
    raise SystemExit("No model returned a usable story")


def remember(story):
    with HISTORY.open("a", encoding="utf-8") as f:
        f.write(f"{datetime.date.today()}: {story['summary']}\n")


def write_batch(client, style, videos):
    """Several different stories for one GPU session: output/stories.json."""
    stories = []
    for i in range(1, videos + 1):
        print(f"story {i} of {videos}", flush=True)
        try:
            story = write_story(client, style)
        except SystemExit as e:              # free models used up: make the videos we have stories for
            if not stories:
                raise
            print(f"::warning::only {len(stories)} stories: {e}", flush=True)
            break
        stories.append(story)
        remember(story)                      # the next story must be different from this one
    for name, data in (("stories.json", stories), ("story.json", stories[0])):
        (OUT / name).write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"{len(stories)} stories ready for Colab", flush=True)


def main():
    style = style_name()
    OUT.mkdir(exist_ok=True)
    client = OpenAI(base_url="http://127.0.0.1:3001/v1", api_key=os.environ["FREELLMAPI_KEY"], timeout=300)
    only = os.environ.get("STORY_ONLY") == "1"          # Colab makes the clips: no video key needed
    keys = None if only else Keys()
    videos = int(os.environ.get("VIDEOS") or 1)
    if only and videos > 1:
        return write_batch(client, style, videos)
    story = write_story(client, style)
    (OUT / "story.json").write_text(json.dumps(story, indent=2, ensure_ascii=False), encoding="utf-8")
    if only:
        remember(story)
        print("story.json ready for Colab", flush=True)
        return
    base = f"{STYLES[style]}. {story.get('look', '')} Characters: {story.get('characters', '')}. Place: {story.get('setting', '')}."
    done = []
    scenes = story["scenes"][:CLIPS]
    # Hook first, punchline second, then the middle: if calls run out, the joke still has both ends.
    order = list(dict.fromkeys([1, len(scenes), *range(2, len(scenes))]))
    for n in order:
        raw = OUT / f"raw{n}.mp4"
        try:
            keys.make_clip(f"{base} Action: {scenes[n - 1]} Characters stay in the center. No text.", raw)
        except (OutOfKeys, RuntimeError, OSError) as e:
            print(f"clip {n} failed: {e}", flush=True)
        else:
            vertical(raw, OUT / f"silent{n}.mp4")
            add_voice(OUT / f"silent{n}.mp4", str(story["lines"][n - 1]), OUT / f"clip{n}.mp4")
            done.append(n)
        if not keys.keys:
            break
    if not done:
        raise SystemExit("No clip was made")
    (OUT / "list.txt").write_text("".join(f"file 'clip{n}.mp4'\n" for n in sorted(done)))
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "concat", "-i", str(OUT / "list.txt"),
                    "-c", "copy", str(OUT / "final.mp4")], check=True)
    print(f"final.mp4 made from {len(done)} of {len(scenes)} clips", flush=True)
    remember(story)


if __name__ == "__main__":
    main()
