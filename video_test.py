"""One free test clip in the chosen style (A1..A10)."""
import pathlib
from video_api import STYLES, Keys, style_name, vertical

SCENE = ("A man tries to sleep at night while a huge buzzing mosquito circles him; he slaps his own face, "
         "jumps up furious. Big funny expressions. Characters stay in the center of the frame. No text.")

style = style_name()
out = pathlib.Path("output"); out.mkdir(exist_ok=True)
clip = Keys().make_clip(f"{STYLES[style]}. {SCENE}", out / f"{style}_original.mp4")
vertical(clip, out / f"{style}_vertical.mp4")
print("saved", out)
