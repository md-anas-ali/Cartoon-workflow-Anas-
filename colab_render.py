"""Runs ON the Colab GPU: story.json -> LTX-Video 0.9.6 (or Wan 2.1) clips -> voice -> final.mp4 (same steps as cartoon_colab.ipynb)."""
import gc, json, os, pathlib, shutil, subprocess, sys

subprocess.run([sys.executable, "-m", "pip", "-q", "install", "diffusers==0.43.0", "bitsandbytes", "accelerate", "peft",
                "sentencepiece", "ftfy", "imageio", "imageio-ffmpeg", "edge-tts==7.4.3"], check=True)
if not shutil.which("ffmpeg"):
    if shutil.which("apt-get") and (os.geteuid() == 0 or shutil.which("sudo")):      # Colab, Lightning
        sudo = "" if os.geteuid() == 0 else "sudo "
        subprocess.run(f"{sudo}apt-get -qq update && {sudo}apt-get -qq install -y ffmpeg fonts-dejavu-core > /dev/null",
                       shell=True, check=True)
    else:                                                                            # Studio Lab: no root
        subprocess.run(["conda", "install", "-y", "-q", "--prefix", sys.prefix, "-c", "conda-forge",
                        "ffmpeg", "fonts-conda-forge"], check=True)

import numpy as np
import torch
from diffusers import (AutoencoderKLLTXVideo, AutoencoderKLWan, FlowMatchEulerDiscreteScheduler, LTXConditionPipeline,
                       LTXPipeline, LTXVideoTransformer3DModel, UniPCMultistepScheduler, WanPipeline)
from diffusers.utils import export_to_video
from transformers import BitsAndBytesConfig, T5EncoderModel, UMT5EncoderModel

from video_api import STYLES, style_name, vertical
from voice import add_voice

assert torch.cuda.is_available(), "no GPU on this runtime"
LTX = (os.environ.get("VIDEO_MODEL") or "ltx").strip().lower() != "wan"      # VIDEO_MODEL=wan: the old model
if LTX:                                      # LTX-Video 2B 0.9.6 distilled, text to video
    MODEL_ID = "Lightricks/LTX-Video"        # text model and tokenizer
    from model_cache import LTX_WEIGHTS
    LTX_FILE, CONFIG = f"https://huggingface.co/{MODEL_ID}/blob/main/{LTX_WEIGHTS}", {}
    LTX_TIMESTEPS = [1000, 993.7, 987.5, 981.2, 975, 909.4, 725, 421.9]        # the 8 steps it was distilled for
    TextPipeline, MAX_TOKENS, FPS = LTXPipeline, 256, 24
else:
    MODEL_ID = "Wan-AI/Wan2.1-T2V-1.3B-Diffusers"
    TextPipeline, MAX_TOKENS, FPS = WanPipeline, 512, 16
try:                                        # the saved copy in the GitHub Release first
    from model_cache import restore
    saved = os.environ.get("WAN_DIR") or "/content/wan"
    saved += "" if not LTX else "-ltx"
    restore(saved)
    MODEL_ID = saved
    if LTX:
        LTX_FILE, CONFIG = os.path.join(saved, LTX_WEIGHTS), {"config": saved}
except Exception as e:
    print(f"release copy not used ({e}), downloading from Hugging Face", flush=True)
NEGATIVE = "blurry, low quality, distorted, deformed hands, extra limbs, text, subtitles, watermark, static image"
SEED = int(os.environ.get("SEED") or 42)
FAST = os.environ.get("FAST") != "0"       # speed LoRA (CausVid): few steps, no guidance

# jobs: (file name prefix, final file, seed, story). stories.json = many videos, story.json = one.
if os.path.exists("stories.json"):
    stories = json.loads(pathlib.Path("stories.json").read_text(encoding="utf-8"))
    only = {int(x) for x in (os.environ.get("ONLY") or "").split(",") if x}
    jobs = [(f"v{i}_", f"video{i}.mp4", SEED + i - 1, st) for i, st in enumerate(stories, 1) if not only or i in only]
else:
    jobs = [("", "final.mp4", SEED, json.loads(pathlib.Path("story.json").read_text(encoding="utf-8")))]
count = int(os.environ.get("CLIPS") or 4)


def ready(name):                             # a clip from an earlier runtime is not made again
    return os.path.exists(f"{name}.done") and os.path.exists(f"{name}.mp4")


def prompts_of(story):
    base = f"{STYLES[style_name()]}. {story.get('look', '')} Characters: {story.get('characters', '')}. Place: {story.get('setting', '')}."
    return [f"{base} Action: {s} Characters stay in the center. No text." for s in story["scenes"][:count]]


print("loading the text model", flush=True)
text_encoder = (T5EncoderModel if LTX else UMT5EncoderModel).from_pretrained(MODEL_ID, subfolder="text_encoder",
    quantization_config=BitsAndBytesConfig(load_in_8bit=True), torch_dtype=torch.float16, device_map={"": 0})
encoder = TextPipeline.from_pretrained(MODEL_ID, text_encoder=text_encoder, transformer=None, vae=None)
embeds = {}                                  # all prompts of all videos, so the text model loads only once
with torch.no_grad():
    for prefix, _, _, story in jobs:
        for n, p in enumerate(prompts_of(story), 1):
            if ready(f"{prefix}clip{n}"):
                continue
            if LTX:                          # distilled: no guidance, so no negative prompt
                pos, mask, _, _ = encoder.encode_prompt(p, do_classifier_free_guidance=False,
                                                        max_sequence_length=MAX_TOKENS, device="cuda")
                pos, extra = pos.to(torch.bfloat16), mask
            else:
                pos, extra = encoder.encode_prompt(p, NEGATIVE, max_sequence_length=MAX_TOKENS, device="cuda")
            assert torch.isfinite(pos).all(), "prompt encoding gave NaN"
            embeds[prefix, n] = (pos.cpu(), extra.cpu())
del encoder, text_encoder
gc.collect(); torch.cuda.empty_cache()

print("loading the video model", flush=True)
if LTX:
    transformer = LTXVideoTransformer3DModel.from_single_file(
        LTX_FILE, torch_dtype=torch.bfloat16, **(dict(CONFIG, subfolder="transformer") if CONFIG else {}))
    vae = AutoencoderKLLTXVideo.from_single_file(
        LTX_FILE, torch_dtype=torch.bfloat16, **(dict(CONFIG, subfolder="vae") if CONFIG else {}))
    pipe = LTXConditionPipeline(scheduler=FlowMatchEulerDiscreteScheduler(stochastic_sampling=True), vae=vae,
                                transformer=transformer, text_encoder=None, tokenizer=None)
    FAST, STEPS = False, len(LTX_TIMESTEPS)
else:
    vae = AutoencoderKLWan.from_pretrained(MODEL_ID, subfolder="vae", torch_dtype=torch.float32)
    pipe = WanPipeline.from_pretrained(MODEL_ID, vae=vae, text_encoder=None, torch_dtype=torch.float16)
    pipe.scheduler = UniPCMultistepScheduler.from_config(pipe.scheduler.config, flow_shift=3.0)
    if FAST:
        try:
            pipe.load_lora_weights("Kijai/WanVideo_comfy",
                                   weight_name="Wan21_CausVid_bidirect2_T2V_1_3B_lora_rank32.safetensors")
        except Exception as e:
            print(f"speed LoRA not loaded ({e}), using the slow way", flush=True)
            FAST = False
    if FAST:
        pipe.scheduler = UniPCMultistepScheduler.from_config(pipe.scheduler.config, flow_shift=8.0)
    STEPS = int(os.environ.get("STEPS") or (8 if FAST else 30))
print(f"model={'ltx' if LTX else 'wan'} fast={FAST} steps={STEPS}", flush=True)
# The 1.3B video model fits on a 15 GB GPU: keeping it there saves a move for every clip.
if torch.cuda.get_device_properties(0).total_memory > 12e9:
    pipe.to("cuda")
else:
    pipe.enable_model_cpu_offload()
pipe.vae.enable_tiling()


def make_video(prefix, final, seed, story):
    scenes, lines = story["scenes"][:count], story["lines"][:count]
    total = min(len(scenes), len(lines))
    for n, line in enumerate(lines[:total], 1):
        name = f"{prefix}clip{n}"
        if ready(name):
            continue
        print(f"{final}: clip {n} of {total}", flush=True)
        pos, extra = (x.to("cuda") for x in embeds[prefix, n])
        generator = torch.Generator("cpu").manual_seed(seed)
        if LTX:
            frames = pipe(prompt_embeds=pos, prompt_attention_mask=extra, height=832, width=480, num_frames=121,
                          frame_rate=FPS, timesteps=LTX_TIMESTEPS, guidance_scale=1.0, decode_timestep=0.05,
                          decode_noise_scale=0.025, output_type="np", generator=generator).frames[0]
        else:
            frames = pipe(prompt_embeds=pos, negative_prompt_embeds=extra, height=832, width=480, num_frames=81,
                          guidance_scale=1.0 if FAST else 5.0, num_inference_steps=STEPS, generator=generator).frames[0]
        assert np.isfinite(frames).all(), "the video has NaN values, try another SEED"
        export_to_video(frames, f"{prefix}raw{n}.mp4", fps=FPS)
        vertical(f"{prefix}raw{n}.mp4", f"{prefix}silent{n}.mp4")
        add_voice(f"{prefix}silent{n}.mp4", str(line), f"{name}.mp4")
        pathlib.Path(f"{name}.done").touch()      # GitHub downloads this clip now
    pathlib.Path(f"{prefix}list.txt").write_text("".join(f"file '{prefix}clip{n}.mp4'\n" for n in range(1, total + 1)))
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "concat", "-i", f"{prefix}list.txt", "-c", "copy", final], check=True)
    pathlib.Path(final).with_suffix(".done").touch()
    print(f"{final} ready", flush=True)


failed = []
for job in jobs:
    try:
        make_video(*job)
    except Exception as e:                        # one bad video must not stop the others
        print(f"{job[1]} failed: {e}", flush=True)
        failed.append(job[1])
        gc.collect(); torch.cuda.empty_cache()
if failed:
    raise SystemExit("not made: " + ", ".join(failed))
