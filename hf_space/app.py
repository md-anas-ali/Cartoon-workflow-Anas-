"""Runs on a Hugging Face ZeroGPU Space: one prompt -> one 5 second Wan 2.1 clip."""
import spaces                      # must be imported before torch
import gradio as gr
import torch
from diffusers import AutoencoderKLWan, UniPCMultistepScheduler, WanPipeline
from diffusers.utils import export_to_video

MODEL_ID = "Wan-AI/Wan2.1-T2V-1.3B-Diffusers"
NEGATIVE = "blurry, low quality, distorted, deformed hands, extra limbs, text, subtitles, watermark, static image"

vae = AutoencoderKLWan.from_pretrained(MODEL_ID, subfolder="vae", torch_dtype=torch.float32)
pipe = WanPipeline.from_pretrained(MODEL_ID, vae=vae, torch_dtype=torch.bfloat16)
fast, shift = True, 8.0
try:
    pipe.load_lora_weights("Kijai/WanVideo_comfy",
                           weight_name="Wan21_CausVid_bidirect2_T2V_1_3B_lora_rank32.safetensors")
except Exception as e:
    print(f"speed LoRA not loaded ({e}), using the slow way", flush=True)
    fast, shift = False, 3.0
pipe.scheduler = UniPCMultistepScheduler.from_config(pipe.scheduler.config, flow_shift=shift)
pipe.to("cuda")


@spaces.GPU(duration=60 if fast else 180)
def clip(prompt, seed, steps):
    frames = pipe(prompt=prompt, negative_prompt=NEGATIVE, height=832, width=480, num_frames=81,
                  guidance_scale=1.0 if fast else 5.0, num_inference_steps=int(steps) or (8 if fast else 30),
                  generator=torch.Generator("cpu").manual_seed(int(seed))).frames[0]
    export_to_video(frames, "/tmp/clip.mp4", fps=16)
    return "/tmp/clip.mp4"


gr.Interface(clip, [gr.Textbox(), gr.Number(42), gr.Number(0)], gr.Video(), api_name="clip").queue().launch()
