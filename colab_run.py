#!/usr/bin/env python3
"""Make the clips of output/story.json on a Colab GPU, logged in the same way as MicroFlow (stdlib only).

Secrets: COLAB_CLIENT_ID, COLAB_CLIENT_SECRET, COLAB_REFRESH_TOKEN. Optional: COLAB_ACCELERATOR (e.g. T4).
`python colab_run.py --cleanup` deletes this run's runtime.
"""
import subprocess
import base64, json, os, pathlib, shutil, signal, sys, time, urllib.error, urllib.parse, urllib.request, uuid

HOST = "https://colaboratory.googleapis.com"
RUNTIME = f"runtimes/cartoon-{os.environ.get('GITHUB_RUN_ID', 'local')}-{os.environ.get('GITHUB_RUN_ATTEMPT', '1')}"
FILES = ["colab_render.py", "video_api.py", "voice.py", "model_cache.py", "release_sync.py",
         "output/story.json"]
PASS_ENV = ["VIDEO_STYLE", "LANGUAGE", "VOICE", "CLIPS", "SEED", "STEPS", "FAST", "ONLY", "GITHUB_REPOSITORY"]
BASE_RUNTIME = RUNTIME
OUT = pathlib.Path("output"); PARTS = OUT / "parts"
ATTEMPTS = 3
MAX_SECONDS = 4 * 3600
_token = {"value": "", "until": 0.0}
_account = 0                        # which line of COLAB_REFRESH_TOKEN is in use


def refresh_tokens():
    """COLAB_REFRESH_TOKEN: one token per line."""
    lines = os.environ.get("COLAB_REFRESH_TOKEN", "").splitlines()
    return list(dict.fromkeys(t.strip() for t in lines if t.strip()))


def use_account(n):
    global _account
    _account = n % max(len(refresh_tokens()), 1)
    _token.update(value="", until=0.0)


def login(start=0):
    """Log in with the first token that works, beginning at line `start`."""
    count = max(len(refresh_tokens()), 1)
    for k in range(count):
        use_account(start + k)
        try:
            token()
            log(f"Colab token {_account + 1} of {count}")
            return
        except (RuntimeError, OSError) as e:
            log(f"::warning::Colab token {_account + 1} cannot log in: {str(e)[:200]}")
    raise RuntimeError("No COLAB_REFRESH_TOKEN can log in")


def log(msg):
    print(msg, flush=True)


def send(method, url, headers, data=None, timeout=60):
    """(body bytes, response headers). HTTP errors carry the server's message."""
    req = urllib.request.Request(url, data=data, method=method, headers={"User-Agent": "cartoon-workflow", **headers})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.read(), r.headers
    except urllib.error.HTTPError as e:
        raise RuntimeError(f"{method} {url.split('?')[0]} -> HTTP {e.code}: {e.read()[:500].decode(errors='replace')}") from None


def token():
    """Short-lived access token from the refresh token."""
    if time.time() > _token["until"]:
        names = ["COLAB_CLIENT_ID", "COLAB_CLIENT_SECRET", "COLAB_REFRESH_TOKEN"]
        missing = [n for n in names if not os.environ.get(n, "").strip()]
        if missing:
            raise SystemExit("Add these repository secrets first: " + ", ".join(missing))
        form = {n[6:].lower(): os.environ[n].strip() for n in names}
        form["refresh_token"] = refresh_tokens()[_account]
        form["grant_type"] = "refresh_token"
        raw, _ = send("POST", "https://oauth2.googleapis.com/token",
                      {"Content-Type": "application/x-www-form-urlencoded"}, urllib.parse.urlencode(form).encode())
        reply = json.loads(raw)
        _token.update(value=reply["access_token"], until=time.time() + int(reply.get("expires_in", 3600)) - 120)
        print(f"::add-mask::{_token['value']}", flush=True)
    return _token["value"]


def api(method, path, body=None):
    headers = {"Authorization": f"Bearer {token()}", "Content-Type": "application/json"}
    raw, _ = send(method, f"{HOST}/v1beta/{path}", headers, json.dumps(body).encode() if body else None)
    return json.loads(raw or b"{}")


def messages(raw):
    """Every JSON message of a plain or event-stream reply."""
    text = raw.decode("utf-8", "replace")
    data = [line[5:].strip() for line in text.splitlines() if line.startswith("data:")]
    return [json.loads(d) for d in (data or [text]) if d.startswith("{")]


def mcp(method, params, session, timeout=660):
    headers = {"Authorization": f"Bearer {token()}", "Content-Type": "application/json",
               "Accept": "application/json, text/event-stream", **session}
    msg_id = str(uuid.uuid4())
    body = {"jsonrpc": "2.0", "id": msg_id, "method": method, "params": params}
    raw, reply_headers = send("POST", f"{HOST}/mcp", headers, json.dumps(body).encode(), timeout)
    if reply_headers.get("mcp-session-id"):
        session["Mcp-Session-Id"] = reply_headers["mcp-session-id"]
    for msg in messages(raw):              # progress notifications come first: take the answer to our id
        if msg.get("id") == msg_id:
            if "error" in msg:
                raise RuntimeError(json.dumps(msg["error"])[:600])
            return msg.get("result") or {}
    raise RuntimeError("UNAVAILABLE: the stream ended without an answer")


def execute(code):
    """Run code on the runtime and wait for it. A cut connection re-attaches to the same execution."""
    session = {}
    mcp("initialize", {"protocolVersion": "2025-03-26", "capabilities": {},
                       "clientInfo": {"name": "cartoon-workflow", "version": "1"}}, session)
    args = {"session": f"{RUNTIME}/sessions/render", "executionId": str(uuid.uuid4()), "code": code}
    end, failures = time.monotonic() + MAX_SECONDS, 0
    while time.monotonic() < end:
        try:
            result = mcp("tools/call", {"name": "execute_code", "arguments": args}, session)
            if result.get("isError"):
                raise RuntimeError(json.dumps(result)[:600])
        except (RuntimeError, OSError) as e:
            waiting = "DEADLINE_EXCEEDED" in str(e) or isinstance(e, TimeoutError)
            failures = 0 if waiting else failures + 1
            if not waiting and (failures >= 6 or not any(s in str(e) for s in ("UNAVAILABLE", "RESOURCE_EXHAUSTED", "reset", "timed out",
                                                            "HTTP 500", "HTTP 502", "HTTP 503", "HTTP 504"))):
                raise
            log("still running on Colab ..." if waiting else f"retrying: {str(e)[:200]}")
            time.sleep(15 * max(failures, 1))
            continue
        out = result.get("structuredContent")
        if out is None:
            out = json.loads(result["content"][0]["text"])
        log(out.get("stdout", "")[-6000:])
        if out.get("executionError"):
            err = out["executionError"]
            log(out.get("stderr", "")[-3000:])
            raise RuntimeError(f"Colab code failed: {err.get('name')}: {err.get('value')}")
        return out.get("stdout", "")
    raise RuntimeError("Colab did not finish in time")


def render(env, work="/content/cartoon", pause=60, on_done=None, deadline=None):
    """Start colab_render.py in the background and ask about it often: no request stays open for long."""
    execute(f"""import os, subprocess, sys
if not os.path.exists('{work}/render.log'):
    env = {{**os.environ, **{env!r}}}
    subprocess.Popen(['bash', '-c', '"$0" -u colab_render.py > render.log 2>&1; echo $? > render.code', sys.executable],
                     cwd='{work}', env=env, start_new_session=True)""")
    end = deadline or time.monotonic() + MAX_SECONDS
    while time.monotonic() < end:
        time.sleep(pause)
        out = execute(f"""import os
done = os.path.exists('{work}/render.code') and open('{work}/render.code').read().strip()
text = open('{work}/render.log', errors='replace').read() if os.path.exists('{work}/render.log') else ''
print('DONE', *[f[:-5] for f in sorted(os.listdir('{work}')) if f.endswith('.done')])
print('STATUS', done or 'running')
last = [x for x in text.splitlines() if x.strip()][-1:]
print(text[-6000:] if done else '\\n'.join(last))""")
        if on_done:
            on_done(out.split("DONE", 1)[-1].split("\n", 1)[0].split())
        status = out.split("STATUS ", 1)[-1].split()[0]
        if status != "running":
            if status != "0":
                raise RuntimeError("colab_render.py failed, see the log above")
            return
    raise RuntimeError("Colab did not finish in time")


def save_clips(ready, saved):
    """Copy each finished clip to GitHub at once, so that a lost GPU does not lose it."""
    for n in range(len(saved) + 1, ready + 1):
        local = f"output/clip{n}.mp4"
        try:
            download(f"content/cartoon/clip{n}.mp4", local)
        except Exception as e:
            log(f"clip {n} not copied yet: {str(e)[:200]}")      # tried again at the next check
            return
        saved.append(local)
        log(f"clip {n} saved")


def join(saved, final="output/final.mp4"):
    listing = pathlib.Path(final).with_name("list.txt")
    listing.write_text("".join(f"file '{pathlib.Path(c).name}'\n" for c in saved))
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "concat", "-i", str(listing), "-c", "copy", final], check=True)


def concat(clips, final):
    listing = PARTS / "list.txt"
    listing.write_text("".join(f"file '{c.name}'\n" for c in clips))
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "concat", "-i", str(listing), "-c", "copy", str(final)], check=True)


def collect(names):
    """Copy every new clip and video to GitHub at once, so that a lost GPU does not lose it."""
    for name in names:
        local = (PARTS if "clip" in name else OUT) / f"{name}.mp4"
        if local.exists():
            continue
        tmp = local.with_suffix(".tmp")
        try:
            download(f"content/cartoon/{name}.mp4", tmp)
        except Exception as e:
            log(f"{name} not copied yet: {str(e)[:200]}")        # tried again at the next check
            continue
        tmp.replace(local)                                       # never keep half a file
        log(f"{name} saved")


def batch(stories):
    """All videos of output/stories.json. A lost runtime is replaced and only the missing clips are made."""
    PARTS.mkdir(parents=True, exist_ok=True)
    deadline = time.monotonic() + 60 * int(os.environ.get("MAX_MINUTES") or 310)
    everything = range(1, len(stories) + 1)

    def missing():
        return [i for i in everything if not (OUT / f"video{i}.mp4").exists()]

    try:
        account = 0
        for attempt in range(1, attempts() + 1):
            if not missing() or time.monotonic() > deadline - 600:
                break
            global RUNTIME
            RUNTIME = f"{BASE_RUNTIME}-{attempt}"
            log(f"attempt {attempt}: {len(missing())} video(s) to make")
            try:
                login(account)
                account = _account
                create_runtime()
                execute("import os; os.makedirs('/content/cartoon', exist_ok=True)")
                for path in [*FILES, "output/stories.json"]:
                    upload(path)
                for i in missing():                              # clips saved from an earlier runtime
                    for clip in sorted(PARTS.glob(f"v{i}_clip*.mp4")):
                        upload(clip)
                        marker = clip.with_suffix(".done")
                        marker.touch()
                        upload(marker)
                env = {n: os.environ[n] for n in PASS_ENV if os.environ.get(n)}
                env["LANGUAGE"] = os.environ.get("LANGUAGE") or "bn"
                env["ONLY"] = ",".join(map(str, missing()))
                render(env, on_done=collect, deadline=deadline)
            except Exception as e:
                log(f"::warning::attempt {attempt} stopped: {str(e)[:300]}")
                account += 1                                     # the next token takes over
                time.sleep(60)
            finally:
                delete_runtime()
    finally:
        for i in missing():                                      # keep what a half-made video has
            clips = sorted(PARTS.glob(f"v{i}_clip*.mp4"))
            if clips:
                concat(clips, OUT / f"video{i}_partial.mp4")
        made = len(stories) - len(missing())
        log(f"{made} of {len(stories)} videos complete")
    if missing():
        log(f"::warning::not complete: video {', '.join(map(str, missing()))}")
    if not any(OUT.glob("video*.mp4")):
        raise SystemExit("No video was made")


def attempts():
    return max(ATTEMPTS, len(refresh_tokens()))          # every token gets a turn


def create_runtime():
    specs = [s["key"] for s in api("GET", "runtimespecs").get("runtimeSpecs", [])
             if s.get("eligible") and s.get("key", {}).get("accelerator") not in (None, "", "NONE")
             and s["key"].get("variant") != "VARIANT_TPU"]
    if not specs:
        raise RuntimeError("This Google account has no eligible Colab GPU right now")
    want = (os.environ.get("COLAB_ACCELERATOR") or "T4").strip().upper()
    spec = min(specs, key=lambda s: s["accelerator"].upper() != want)     # wanted GPU first, else any
    log(f"creating {RUNTIME} ({spec['accelerator']})")
    op = api("POST", f"runtimes?runtimeId={RUNTIME.split('/')[1]}", {"runtimeSpec": spec})
    end = time.time() + 600
    while op.get("name", "").startswith("operations/") and not op.get("done"):
        if time.time() > end:
            raise RuntimeError("Colab did not assign a GPU in 10 minutes")
        time.sleep(5)
        op = api("GET", op["name"])
    if op.get("error"):
        raise RuntimeError(f"runtime was not created: {op['error']}")


def delete_runtime():
    try:
        api("DELETE", RUNTIME)
        log(f"deleted {RUNTIME}")
    except Exception as e:
        log(f"could not delete {RUNTIME} (fine if it is already gone): {str(e)[:200]}")


def proxy():
    info = api("GET", RUNTIME)["connectionInfo"]           # the token lives about an hour: ask each time
    return info["url"].rstrip("/"), {"X-Colab-Runtime-Proxy-Token": info["token"]}


def upload(path):
    url, headers = proxy()
    body = {"type": "file", "format": "base64", "content": base64.b64encode(pathlib.Path(path).read_bytes()).decode()}
    send("PUT", f"{url}/api/contents/content/cartoon/{pathlib.Path(path).name}",
         {**headers, "Content-Type": "application/json"}, json.dumps(body).encode(), 120)


def download(remote, local):
    url, headers = proxy()
    req = urllib.request.Request(f"{url}/files/{remote}", headers=headers)
    with urllib.request.urlopen(req, timeout=300) as r, open(local, "wb") as f:
        shutil.copyfileobj(r, f)


def main():
    global RUNTIME
    if "--cleanup" in sys.argv:
        for n in range(max(len(refresh_tokens()), 1)):           # a runtime belongs to one account
            use_account(n)
            for RUNTIME in [BASE_RUNTIME, *(f"{BASE_RUNTIME}-{a}" for a in range(1, attempts() + 1))]:
                try:
                    delete_runtime()
                except Exception as e:
                    log(str(e)[:200])
        return
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(1))     # a cancelled run still releases the GPU
    login()                                                    # no working token stops here
    if (OUT / "stories.json").exists():
        return batch(json.loads((OUT / "stories.json").read_text(encoding="utf-8")))
    saved, complete = [], False
    try:
        create_runtime()
        execute("import os; os.makedirs('/content/cartoon', exist_ok=True)")
        for path in FILES:
            upload(path)
        env = {n: os.environ[n] for n in PASS_ENV if os.environ.get(n)}
        env["LANGUAGE"] = os.environ.get("LANGUAGE") or "bn"     # Colab's own LANGUAGE is en_US
        log("rendering on Colab (the first step downloads more than 20 GB of model files)")
        def on_done(names):
            ready = 0
            while f"clip{ready + 1}" in names:
                ready += 1
            save_clips(ready, saved)

        render(env, on_done=on_done)
        download("content/cartoon/final.mp4", "output/final.mp4")
        log("saved output/final.mp4")
        complete = True
    except Exception as e:
        if not saved:
            raise
        log(f"::warning::The run stopped early: {str(e)[:300]}")
    finally:
        delete_runtime()
        if saved and not complete:
            join(saved)
            log(f"::warning::output/final.mp4 is made from the {len(saved)} finished clip(s) only")


if __name__ == "__main__":
    main()
