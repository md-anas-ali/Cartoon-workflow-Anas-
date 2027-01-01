"""Fetch video metadata via YouTube Data API v3 and download Unlisted MP4 via yt-dlp (no YT_COOKIES needed)."""
import json, os, pathlib, subprocess, urllib.parse, urllib.request

OUT = pathlib.Path("output/downloads")
OUT.mkdir(parents=True, exist_ok=True)


def get_access_token():
    form = {
        "grant_type": "refresh_token",
        "client_id": os.environ["YT_CLIENT_ID"],
        "client_secret": os.environ["YT_CLIENT_SECRET"],
        "refresh_token": os.environ["YT_REFRESH_TOKEN"],
    }
    req = urllib.request.Request(
        "https://oauth2.googleapis.com/token",
        data=urllib.parse.urlencode(form).encode(),
    )
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.load(r)["access_token"]


def yt_api(path, token, **params):
    url = f"https://www.googleapis.com/youtube/v3/{path}?{urllib.parse.urlencode(params)}"
    req = urllib.request.Request(url, headers={"Authorization": f"Bearer {token}"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.load(r)


def find_video(token, name, tag):
    uploads = yt_api("channels", token, part="contentDetails", mine="true")["items"][0]["contentDetails"]["relatedPlaylists"]["uploads"]
    items = yt_api("playlistItems", token, part="snippet", playlistId=uploads, maxResults=50).get("items", [])
    for it in items:
        title = it["snippet"].get("title", "")
        if (tag and tag in title) or (name and name in title):
            vid = it["snippet"]["resourceId"]["videoId"]
            detail = yt_api("videos", token, part="snippet,status,contentDetails,statistics", id=vid)["items"][0]
            return vid, detail
    return None, None


def download_mp4(vid, out_path):
    cmd = [
        "yt-dlp",
        "-f", "mp4/best",
        "-o", str(out_path),
        f"https://www.youtube.com/watch?v={vid}",
    ]
    subprocess.run(cmd, check=True)
    return True


def main():
    name = os.getenv("VIDEO_NAME", "video-1").strip()
    tag = os.getenv("VIDEO_TAG", "").strip()
    if not all(os.getenv(k) for k in ("YT_CLIENT_ID", "YT_CLIENT_SECRET", "YT_REFRESH_TOKEN")):
        raise SystemExit("YT_CLIENT_ID, YT_CLIENT_SECRET, and YT_REFRESH_TOKEN secrets are required")
    token = get_access_token()
    vid, info = find_video(token, name, tag)
    if not vid:
        raise SystemExit(f"Video not found yet for name={name} tag={tag}")
    meta_path = OUT / f"{name}.json"
    meta_path.write_text(json.dumps(info, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"Saved metadata: {meta_path} (id={vid})", flush=True)
    mp4_path = OUT / f"{name}.mp4"
    download_mp4(vid, mp4_path)
    print(f"Downloaded video: {mp4_path}", flush=True)


if __name__ == "__main__":
    main()
