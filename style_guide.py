"""The written guide for one style, from github.com/doorlessai/stickman-video-director (MIT License)."""
import os, pathlib, subprocess

REPO = "https://github.com/doorlessai/stickman-video-director"
COMMIT = "a51dfdf12ddbdf48eae3a9bed0aaaccbf0b2bb88"
LIMIT = 30000       # characters: free chat models cannot take everything
GUIDES = {
    "A1": "a1-prompt-structure a1-a5-direction", "A2": "a1-a5-direction style-catalog",
    "A3": "prehistoric-dark-comedy", "A4": "cozy-storytelling", "A5": "historical-cartoon",
    "A6": "amber-noir", "A7": "a7-prompt-contract rubber-hose", "A8": "a8-summer-two-roles-prompts a8-production-guide",
    "A9": "a9-voxel-sandbox", "A10": "a10-paper-stop-motion",
    "B1": "b1-minimal-handdrawn", "B2": "b2-colorful-handdrawn", "B3": "b3-television b3-semantic-motion",
    "B4": "b4-survival-storytelling", "B5": "b5-character-explainer", "B6": "b6-dynamic-meme b6-art-direction",
    "B7": "b7-pixel-theater", "B8": "b8-greek-mythology", "B9": "b9-live-sketch", "B10": "b10-scene-storytelling",
}


def load(style):
    root = pathlib.Path(os.environ.get("RUNNER_TEMP", "/tmp")) / "stickman-skill"
    if not (root / "LICENSE").exists():
        for cmd in (["git", "init", "-q", str(root)],
                    ["git", "-C", str(root), "fetch", "-q", "--depth", "1", REPO, COMMIT],
                    ["git", "-C", str(root), "checkout", "-q", "FETCH_HEAD"]):
            subprocess.run(cmd, check=True)
    refs = root / "skills/directing-stickman-videos/references"
    names = GUIDES[style].split()
    share = LIMIT // len(names)
    print("style guide:", ", ".join(names), flush=True)
    return "\n\n".join((refs / f"{n}.md").read_text(encoding="utf-8")[:share] for n in names)
