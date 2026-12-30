#!/usr/bin/env python3
"""Bootstrap a fresh FreeLLMAPI server on the runner (default http://localhost:8000, override: FREELLMAPI_URL / FREELLMAPI_BASE_URL).

1. Create the dashboard account (first-run /api/auth/setup, loopback only)
2. Add every provider key found in the environment / secrets
3. Read the unified API key and export it to later workflow steps
"""
import json
import os
import re
import secrets
import sys
import urllib.request
import urllib.error

from keycheck import BASES, key_ok

SMALL = re.compile(r"lite|(?<![a-z])mini(?!max)|nano|tiny|small|instant|guard|compound")


def next_best_first(rows, limit=8):
    """Best model first, then the next best in order. No keyless, disabled or small models."""
    usable = [r for r in rows if r.get("enabled") and r.get("keyCount", 0) > 0 and r.get("canonicalId")
              and not SMALL.search(r["canonicalId"].lower())]
    usable.sort(key=lambda r: (r.get("penalty", 0), r.get("intelligenceRank", 999), -r.get("keyCount", 0)))
    ids = list(dict.fromkeys(r["canonicalId"] for r in usable))[:limit]
    return ids

DEFAULT_GATEWAY = "http://127.0.0.1:3001/v1"


def gateway_root() -> str:
    """Dashboard/admin API root (no /v1). FREELLMAPI_URL wins; otherwise it is derived from FREELLMAPI_BASE_URL."""
    raw = (os.environ.get("FREELLMAPI_URL") or os.environ.get("FREELLMAPI_BASE_URL")
           or os.environ.get("ENGINE_GATEWAY_URL") or DEFAULT_GATEWAY).strip().rstrip("/")
    return raw[:-3] if raw.endswith("/v1") else raw


BASE = gateway_root()
EMAIL = "runner@localhost.dev"
PASSWORD = secrets.token_hex(16)

# secret-নামের প্রিফিক্স যেগুলো platform id এর সাথে হুবহু মেলে না
ALIASES = {"gemini": "google", "hf": "huggingface", "huggingface": "huggingface",
           "glm": "zhipu", "nim": "nvidia", "cf": "cloudflare", "co": "cohere"}
# key prefix -> platform (শুধু ALL_FREE_LLM_KEYS এ provider ছাড়া key দিলে)
PREFIX_TO_PLATFORM = [
    ("AIza", "google"), ("gsk_", "groq"), ("nvapi-", "nvidia"),
    ("sk-or-", "openrouter"), ("hf_", "huggingface"), ("csk-", "cerebras"),
]
SUFFIX_RE = re.compile(r"(_API)?_(KEYS?|TOKEN|SECRET)(_?\d+)?$|_API(_?\d+)?$|_\d+$")
SKIP = {"GITHUB_TOKEN", "GH_TOKEN", "MF_BUNDLE_KEY"}


def call(method, path, body=None, token=None):
    headers = {"Content-Type": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    req = urllib.request.Request(
        BASE + path,
        data=json.dumps(body).encode() if body is not None else None,
        headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return r.status, json.loads(r.read() or b"{}")
    except urllib.error.HTTPError as e:
        try:
            return e.code, json.loads(e.read() or b"{}")
        except Exception:
            return e.code, {}


def load_secrets():
    """সব repo secret (workflow এ SECRETS_JSON হিসেবে আসে) + সাধারণ env।"""
    merged = dict(os.environ)
    try:
        merged.update(json.loads(os.environ.get("SECRETS_JSON") or "{}"))
    except json.JSONDecodeError:
        pass
    return merged


def cloudflare_account(token):
    """The account id of a Cloudflare token, or "" when the token is not allowed to tell."""
    req = urllib.request.Request("https://api.cloudflare.com/client/v4/accounts",
                                 headers={"Authorization": f"Bearer {token}"})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return json.load(r)["result"][0]["id"]
    except Exception:
        return ""


def cloudflare_fits(account, token):
    """True when this token may use Workers AI of this account."""
    req = urllib.request.Request(f"https://api.cloudflare.com/client/v4/accounts/{account}/ai/models/search?per_page=1",
                                 headers={"Authorization": f"Bearer {token}"})
    try:
        with urllib.request.urlopen(req, timeout=30):
            return True
    except Exception:
        return False


def cloudflare_keys(env):
    """FreeLLMAPI wants "account_id:token". One token per line; account ids may be in any order."""
    def values(kind):
        """Every value of CLOUDFLARE_<kind>, CLOUDFLARE_<kind>_1, _5, ... in the order of the numbers."""
        names = [n for n in env if re.fullmatch(f"CLOUDFLARE_{kind}(_?\\d+)?", n)]
        names.sort(key=lambda n: int((re.findall(r"\d+$", n) or [0])[0]))
        return "\n".join(env[n] or "" for n in names)
    # an account id is 32 hex characters, so numbering such as "1." or "5)" and commas do not matter
    ids = list(dict.fromkeys(re.findall(r"(?<![0-9A-Za-z_-])[0-9a-f]{32}(?![0-9A-Za-z_-])", values("ACCOUNT_ID"))))
    raw = values("API_TOKEN") or values("API_KEY")
    tokens = list(dict.fromkeys(t for t in re.split(r"[\s,;]+", raw) if len(t) >= 20))
    out = []
    for i, token in enumerate(tokens):
        if ":" not in token:
            if len(ids) == 1 and len(tokens) == 1:
                account = ids[0]
            else:                                   # try every id: the lines need not be in the same order
                account = next((a for a in ids if cloudflare_fits(a, token)), "") or cloudflare_account(token)
            if not account:
                print(f"⚠️  cloudflare token {i + 1}: no account id fits it (check CLOUDFLARE_ACCOUNT_ID and the Workers AI permission)")
                continue
            token = f"{account}:{token}"
        out.append(("cloudflare", token))
    return out


def collect_keys(platforms):
    """যে secret এর নাম কোনো FreeLLMAPI platform এর সাথে মেলে, সেটাই auto যোগ হবে।
    FreeLLMAPI এ নতুন provider এলে (সার্ভার থেকেই তালিকা আনা হয়) কোড বদলাতে হবে না;
    শুধু <PLATFORM>_API_KEY নামে secret বানান।"""
    env = load_secrets()
    out, unmatched = [], []
    for name, val in env.items():
        val = (val or "").strip()
        if not val or name in SKIP:
            continue
        if name == "ALL_FREE_LLM_KEYS":
            for part in re.split(r"[,\n;]+", val):
                part = part.strip()
                if not part:
                    continue
                if "=" in part:                      # provider=key
                    plat, key = part.split("=", 1)
                    plat = plat.strip().lower()
                    out.append((ALIASES.get(plat, plat), key.strip()))
                else:
                    plat = next((p for pre, p in PREFIX_TO_PLATFORM if part.startswith(pre)), None)
                    if plat:
                        out.append((plat, part))
            continue
        if re.fullmatch(r"CLOUDFLARE_(ACCOUNT_ID|API_TOKEN|API_KEY)(_?\d+)?", name):
            continue                                  # নিচে আলাদাভাবে জোড়া লাগানো হয়
        if not re.search(r"(KEY|KEYS|TOKEN|SECRET)(_?\d+)?$", name):
            continue
        base = SUFFIX_RE.sub("", name).lower()
        plat = ALIASES.get(base, base)
        if plat in platforms:
            for key in re.split(r"[,\n;]+", val):
                if key.strip():
                    out.append((plat, key.strip()))
        else:
            unmatched.append(name)
    if "cloudflare" in platforms:
        out += cloudflare_keys(env)
    if unmatched:
        print("ℹ️  FreeLLMAPI তে নেই, তাই বাদ: " + ", ".join(sorted(unmatched)))
    return out


def main():
    status, resp = call("POST", "/api/auth/setup", {"email": EMAIL, "password": PASSWORD})
    if status == 409:                                # already set up -> login
        status, resp = call("POST", "/api/auth/login", {"email": EMAIL, "password": PASSWORD})
    if status not in (200, 201) or "token" not in resp:
        print(f"❌ dashboard login/setup failed: {status} {resp}")
        sys.exit(1)
    token = resp["token"]

    status, resp = call("GET", "/api/keys/providers", token=token)
    platforms = {p["platform"] for p in resp.get("providers", [])}
    print(f"FreeLLMAPI সমর্থন করে {len(platforms)} টি provider")

    added, seen = 0, {}
    check = {"google": "GEMINI_API_KEY", "groq": "GROQ_API_KEY", "cerebras": "CEREBRAS_API_KEY",
             "mistral": "MISTRAL_API_KEY", "openrouter": "OPENROUTER_API_KEY"}
    for platform, key in dict.fromkeys(collect_keys(platforms)):
        seen[platform] = number = seen.get(platform, 0) + 1
        name = check.get(platform)
        if name and not key_ok(name, BASES[name], key):
            print(f"⚠️  {platform}-{number}: wrong key, not used")
            continue
        # a label per key, otherwise a second key replaces the first
        status, resp = call("POST", "/api/keys", {"platform": platform, "key": key,
                                                  "label": f"{platform}-{number}"}, token)
        if status in (200, 201):
            added += 1
            print(f"✅ {platform} key added")
        else:
            print(f"⚠️  {platform} key rejected ({status}): {resp.get('error', {}).get('message', '')}")
    print(f"মোট {added} টি provider key যোগ হয়েছে।")
    if added == 0:
        print("❌ কোনো provider key নেই — অন্তত একটি secret (যেমন GROQ_API_KEY) সেট করুন।")
        sys.exit(1)

    status, resp = call("GET", "/api/settings/api-key", token=token)
    unified = resp.get("apiKey")
    if status != 200 or not unified:
        print(f"❌ unified key পাওয়া যায়নি: {status} {resp}")
        sys.exit(1)

    status, rows = call("GET", "/api/fallback", token=token)
    models = next_best_first(rows) if status == 200 and isinstance(rows, list) else []
    seeing = {r.get("canonicalId") for r in rows if r.get("supportsVision")} if models else set()
    vision = [m for m in models if m in seeing]
    print("model order:", " -> ".join(models) or "auto")

    gh_env = os.environ.get("GITHUB_ENV")
    if gh_env:
        print(f"::add-mask::{unified}")
        with open(gh_env, "a") as f:
            f.write(f"FREELLMAPI_KEY={unified}\n")
            f.write(f"LLM_MODELS={','.join(models)}\n")
            f.write(f"VISION_MODELS={','.join(vision)}\n")
    print("✅ FreeLLMAPI ready")


if __name__ == "__main__":
    main()
