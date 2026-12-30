#!/usr/bin/env python3
"""Every secret may hold several values, one per line. Line N of one secret goes with line N of the others.
A secret with only one line is shared by all accounts.

  python accounts.py NAME [NAME ...] -- command      try each account until the command succeeds
  python accounts.py --all NAME [NAME ...] -- command      run it for every account (cleanup)

A new secret added to this project later must be read through this file too.
"""
import os, signal, subprocess, sys


def accounts(*names):
    """[{name: value}], one dict for each account."""
    values = {n: [v.strip() for v in os.environ.get(n, "").splitlines() if v.strip()] for n in names}
    count = max((len(v) for v in values.values()), default=0)
    for name, v in values.items():
        if len(v) > 1 and len(v) != count:
            raise SystemExit(f"{name} has {len(v)} lines but another secret has {count}: give 1 line or {count}")
    return [{n: (v[i] if len(v) > 1 else "".join(v)) for n, v in values.items()} for i in range(count or 1)]


def main():
    args = sys.argv[1:]
    every = args[:1] == ["--all"]
    args = args[every:]
    names, command = args[:args.index("--")], args[args.index("--") + 1:]
    child = None

    def stop(signum, _):                        # a cancelled run: let the command stop its GPU, try no other
        if child:
            child.send_signal(signum)
            child.wait()
        sys.exit(1)
    signal.signal(signal.SIGTERM, stop)

    found, code = accounts(*names), 1
    for n, account in enumerate(found, 1):
        print(f"account {n} of {len(found)}", flush=True)
        child = subprocess.Popen(command, env={**os.environ, **account})
        result = child.wait()
        if every:
            continue
        if result == 0:
            return 0
        code = result
        print(f"::warning::account {n} failed (exit {result})", flush=True)
    return 0 if every else code


if __name__ == "__main__":
    sys.exit(main())
