"""Send 10 generated story prompts from output/stories.json to Android-emulator-anas via GitHub repository_dispatch."""
import json, os, pathlib, time, urllib.error, urllib.request


def build_prompt(story):
    look = (story.get("look") or "").strip()
    chars = (story.get("characters") or "").strip()
    setting = (story.get("setting") or "").strip()
    scenes = story.get("scenes") or []
    action = (scenes[0] if scenes else story.get("summary") or "").strip()
    parts = [p for p in (look, f"Characters: {chars}" if chars else "", f"Place: {setting}" if setting else "", f"Action: {action}" if action else "") if p]
    return " ".join(parts)[:1800]


def main():
    emu_repo = os.environ.get("EMU_REPO", "").strip()
    token = os.environ.get("EMU_REPO_TOKEN", "").strip()
    callback_repo = os.environ.get("GITHUB_REPOSITORY", "").strip()
    if not emu_repo or not token:
        raise SystemExit("EMU_REPO and EMU_REPO_TOKEN secrets/vars are required")

    stories_file = pathlib.Path("output/stories.json")
    if not stories_file.exists():
        raise SystemExit("output/stories.json not found; run production.py first")
    stories = json.loads(stories_file.read_text(encoding="utf-8"))
    if isinstance(stories, dict):
        stories = [stories]

    prompts = []
    for i, story in enumerate(stories[:10], start=1):
        prompts.append({
            "name": f"video-{i}",
            "prompt": build_prompt(story),
            "summary": story.get("summary", ""),
        })

    batch_id = f"batch-{int(time.time())}"
    payload = {
        "event_type": "run-video-batch",
        "client_payload": {
            "batch_id": batch_id,
            "callback_repo": callback_repo,
            "prompts": prompts,
        },
    }
    url = f"https://api.github.com/repos/{emu_repo}/dispatches"
    req = urllib.request.Request(
        url,
        data=json.dumps(payload).encode(),
        headers={
            "Authorization": f"Bearer {token}",
            "Accept": "application/vnd.github+json",
            "Content-Type": "application/json",
            "User-Agent": "cartoon-workflow-dispatch",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            print(f"Dispatched {len(prompts)} prompts ({batch_id}) to {emu_repo}: HTTP {r.status}", flush=True)
    except urllib.error.HTTPError as e:
        raise SystemExit(f"Dispatch failed ({e.code}): {e.read().decode(errors='replace')[:400]}")


if __name__ == "__main__":
    main()
