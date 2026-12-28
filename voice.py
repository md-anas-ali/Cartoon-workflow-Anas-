"""Bangla or English voice for one clip: free Microsoft neural voice (edge-tts, no key), fitted to the clip length."""
import os, pathlib, subprocess, sys

# LANGUAGE -> (what the story writer is asked for, default voice)
LANGUAGES = {"bn": ("everyday Bangladeshi Bangla", "bn-BD-PradeepNeural"),
             "en": ("simple everyday English", "en-US-GuyNeural")}
LANGUAGE = (os.environ.get("LANGUAGE") or "bn").strip().lower()
if LANGUAGE not in LANGUAGES:
    raise SystemExit(f"LANGUAGE must be bn or en, not {LANGUAGE!r}")
SPOKEN, DEFAULT_VOICE = LANGUAGES[LANGUAGE]
VOICE = os.environ.get("VOICE") or ""
if not VOICE.startswith(LANGUAGE + "-"):      # a voice of the other language cannot read this text
    VOICE = DEFAULT_VOICE


def seconds(path):
    return float(subprocess.check_output(["ffprobe", "-v", "error", "-show_entries", "format=duration",
                                          "-of", "csv=p=0", str(path)], text=True))


def speak(text, path):
    subprocess.run([sys.executable, "-m", "edge_tts", "--voice", VOICE, "--text", text,
                    "--write-media", str(path)], check=True, timeout=120)


def add_voice(clip, text, dst):
    """Put the spoken line on the clip. If the voice fails, keep a silent track so clips can still be joined."""
    mp3 = pathlib.Path(dst).with_suffix(".mp3")
    length = seconds(clip)
    try:
        if not text.strip():
            raise RuntimeError("empty line")
        speak(text, mp3)
        speed = min(max(seconds(mp3) / (length - 0.2), 1.0), 2.0)    # speed up a long line, never slow down
        audio, sound = ["-i", str(mp3)], f"atempo={speed:.3f},apad"
    except Exception as e:
        print(f"voice failed: {e}", flush=True)
        audio, sound = ["-f", "lavfi", "-i", "anullsrc=r=44100:cl=stereo"], "anull"
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(clip), *audio, "-map", "0:v", "-map", "1:a",
                    "-c:v", "copy", "-af", sound, "-c:a", "aac", "-ar", "44100", "-ac", "2",
                    "-t", f"{length:.3f}", str(dst)], check=True)
