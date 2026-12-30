"""Runs ON the Colab GPU: story.json -> Wan 2.1 clips -> voice -> final.mp4 (same steps as cartoon_colab.ipynb)."""
import gc, json, os, pathlib, shutil, subprocess, sys

subprocess.run([sys.executable, "-m", "pip", "-q", "install", "diffusers==0.43.0", "bitsandbytes", "accelerate", "peft",
                "ftfy", "imageio", "imageio-ffmpeg", "edge-tts==7.4.3"], check=True)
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
from diffusers import AutoencoderKLWan, UniPCMultistepScheduler, WanPipeline
from diffusers.utils import export_to_video
from transformers import BitsAndBytesConfig, UMT5EncoderModel

from video_api import STYLES, style_name, vertical
from voice import add_voice

assert torch.cuda.is_available(), "no GPU on this runtime"
MODEL_ID = "Wan-AI/Wan2.1-T2V-1.3B-Diffusers"
try:                                        # the saved copy in the GitHub Release first
    from model_cache import restore
    wan = os.environ.get("WAN_DIR") or "/content/wan"
    restore(wan)
    MODEL_ID = wan
except Exception as e:
    print(f"release copy not used ({e}), downloading from Hugging Face", flush=True)
NEGATIVE = "blurry, low quality, distorted, deformed hands, extra limbs, text, subtitles, watermark, static image"
SEED = int(os.environ.get("SEED") or 42)
FAST = os.environ.get("FAST") != "0"       # speed LoRA (CausVid): few steps, no guidance

story = json.loads(pathlib.Path("story.json").read_text(encoding="utf-8"))
count = int(os.environ.get("CLIPS") or 4)
scenes, lines = story["scenes"][:count], story["lines"][:count]
base = f"{STYLES[style_name()]}. {story.get('look', '')} Characters: {story.get('characters', '')}. Place: {story.get('setting', '')}."
prompts = [f"{base} Action: {s} Characters stay in the center. No text." for s in scenes]

print("loading the text model", flush=True)
text_encoder = UMT5EncoderModel.from_pretrained(MODEL_ID, subfolder="text_encoder",
    quantization_config=BitsAndBytesConfig(load_in_8bit=True), torch_dtype=torch.float16, device_map={"": 0})
encoder = WanPipeline.from_pretrained(MODEL_ID, text_encoder=text_encoder, transformer=None, vae=None)
embeds = []
with torch.no_grad():
    for p in prompts:
        pos, neg = encoder.encode_prompt(p, NEGATIVE, max_sequence_length=512, device="cuda")
        assert torch.isfinite(pos).all(), "prompt encoding gave NaN"
        embeds.append((pos.cpu(), neg.cpu()))
del encoder, text_encoder
gc.collect(); torch.cuda.empty_cache()

print("loading the video model", flush=True)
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
print(f"fast={FAST} steps={STEPS}", flush=True)
pipe.enable_model_cpu_offload()
pipe.vae.enable_tiling()

for n, ((pos, neg), line) in enumerate(zip(embeds, lines), 1):
    print(f"clip {n} of {len(embeds)}", flush=True)
    frames = pipe(prompt_embeds=pos.to("cuda"), negative_prompt_embeds=neg.to("cuda"), height=832, width=480,
                  num_frames=81, guidance_scale=1.0 if FAST else 5.0, num_inference_steps=STEPS,
                  generator=torch.Generator("cpu").manual_seed(SEED)).frames[0]
    assert np.isfinite(frames).all(), "the video has NaN values, try another SEED"
    export_to_video(frames, f"raw{n}.mp4", fps=16)
    vertical(f"raw{n}.mp4", f"silent{n}.mp4")
    add_voice(f"silent{n}.mp4", str(line), f"clip{n}.mp4")
    pathlib.Path(f"clip{n}.done").touch()      # GitHub downloads this clip now

pathlib.Path("list.txt").write_text("".join(f"file 'clip{n}.mp4'\n" for n in range(1, len(embeds) + 1)))
subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "concat", "-i", "list.txt", "-c", "copy", "final.mp4"], check=True)
print("final.mp4 ready", flush=True)
