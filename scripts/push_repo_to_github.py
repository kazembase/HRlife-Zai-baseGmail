#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Push the complete repo package (README + docs + extracted + reports + MANIFEST)
to github.com/kazembase/HRlife-Zai-baseGmail, branch `main`.

Uses the Git Data API (blobs -> tree -> commit -> ref), one commit per batch.
Binary files (docx/pdf) are pushed as base64 blobs — fine via the API.

Usage:
  GITHUB_TOKEN=<PAT with repo scope> python3 push_repo_to_github.py --dry-run
  GITHUB_TOKEN=<PAT with repo scope> python3 push_repo_to_github.py            # real run
  GITHUB_TOKEN=... python3 push_repo_to_github.py --only-verify
"""

import argparse, base64, json, os, sys, time, urllib.error, urllib.request

OWNER = "kazembase"
REPO = "HRlife-Zai-baseGmail"
BRANCH = "main"
SRC = "/home/z/my-project/download/repo_package"
BATCH_SIZE = 15
API = "https://api.github.com"
SKIP = {"MANIFEST.md5", ".git", "scripts"}  # scripts dir IS pushed; MANIFEST regenerated on target? push it too
PUSH_SCRIPT = True


def token_from_env():
    tok = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")
    if tok:
        return tok.strip()
    raise SystemExit("ERROR: no token. Set GITHUB_TOKEN=<PAT with repo scope> and re-run.")


def api_call(method, path, token, body=None, expected=(200, 201)):
    url = f"{API}{path}"
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=data, method=method)
    req.add_header("Authorization", f"Bearer {token}")
    req.add_header("Accept", "application/vnd.github+json")
    req.add_header("X-GitHub-Api-Version", "2022-11-28")
    if data:
        req.add_header("Content-Type", "application/json")
        req.add_header("User-Agent", "hr-repo-push")
    try:
        with urllib.request.urlopen(req, timeout=120) as r:
            raw = r.read()
            return r.status, (json.loads(raw) if raw else None)
    except urllib.error.HTTPError as e:
        raw = e.read()
        try:
            payload = json.loads(raw) if raw else None
        except json.JSONDecodeError:
            payload = raw.decode(errors="replace")
        if e.code not in expected:
            raise RuntimeError(f"HTTP {e.code} on {method} {path}: {payload}")
        return e.code, payload
    except urllib.error.URLError as e:
        raise RuntimeError(f"Network error on {method} {path}: {e}")


def with_retries(fn, tries=4, delay=2.0):
    last = None
    for i in range(tries):
        try:
            return fn()
        except RuntimeError as e:
            last = e
            wait = delay * (2 ** i)
            print(f"    retry {i+1}/{tries} after error: {str(e)[:160]} (sleep {wait:.0f}s)", flush=True)
            time.sleep(wait)
    raise last


def collect_files():
    """Return sorted list of relative paths to push."""
    out = []
    for root, dirs, files in os.walk(SRC):
        dirs[:] = [d for d in dirs if d not in (".git",)]
        for fn in files:
            rel = os.path.relpath(os.path.join(root, fn), SRC)
            out.append(rel)
    if not PUSH_SCRIPT:
        out = [r for r in out if not r.startswith("scripts/")]
    return sorted(out)


def preflight(token):
    status, repo = api_call("GET", f"/repos/{OWNER}/{REPO}", token, expected=(200, 404))
    if status == 404:
        raise SystemExit(
            f"ERROR: repo {OWNER}/{REPO} not accessible (404).\n"
            "Create it on GitHub (empty, no auto README) or check the token scope."
        )
    s, br = api_call("GET", f"/repos/{OWNER}/{REPO}/branches/{BRANCH}", token, expected=(200, 404))
    if s == 200:
        print(f"[preflight] repo OK; branch {BRANCH} -> {br['commit']['sha'][:10]}")
        return br["commit"]["sha"]
    print(f"[preflight] repo OK; branch {BRANCH} missing — will start from default branch or empty")
    s, repo2 = api_call("GET", f"/repos/{OWNER}/{REPO}", token)
    s, ref = api_call("GET", f"/repos/{OWNER}/{REPO}/git/ref/heads/{repo2['default_branch']}", token, expected=(200, 404))
    if s == 200:
        return ref["object"]["sha"]
    return None  # empty repo


def head_sha(token, fallback):
    s, ref = api_call("GET", f"/repos/{OWNER}/{REPO}/git/ref/heads/{BRANCH}", token, expected=(200, 404))
    if s == 200:
        return ref["object"]["sha"]
    return fallback  # first commit on this branch


def push_batch(token, num, items, parent):
    tree_items = []
    for rel in items:
        with open(os.path.join(SRC, rel), "rb") as f:
            raw = f.read()
        s, blob = with_retries(lambda raw=raw: api_call(
            "POST", f"/repos/{OWNER}/{REPO}/git/blobs", token,
            {"content": base64.b64encode(raw).decode(), "encoding": "base64"}))
        tree_items.append({"path": rel.replace(os.sep, "/"), "mode": "100644",
                           "type": "blob", "sha": blob["sha"]})
    s, commit_obj = api_call("GET", f"/repos/{OWNER}/{REPO}/git/commits/{parent}", token)
    s, tree = with_retries(lambda: api_call(
        "POST", f"/repos/{OWNER}/{REPO}/git/trees", token,
        {"base_tree": commit_obj["tree"]["sha"], "tree": tree_items}))
    a, b = os.path.basename(items[0]), os.path.basename(items[-1])
    msg = f"docs: HRLIFEIRAN review package batch {num} ({len(items)} files, {a}..{b})"
    s, new_commit = with_retries(lambda: api_call(
        "POST", f"/repos/{OWNER}/{REPO}/git/commits", token,
        {"message": msg, "tree": tree["sha"], "parents": [parent]}))
    # PATCH ref if branch exists; create it otherwise
    s, _ = api_call("PATCH", f"/repos/{OWNER}/{REPO}/git/refs/heads/{BRANCH}", token,
                    {"sha": new_commit["sha"], "force": False}, expected=(200,))
    print(f"[push] {msg} -> {new_commit['sha']}")
    time.sleep(1)


def create_first_commit(token, items):
    """Empty repo: create blob tree commit without parents, then create branch."""
    tree_items = []
    for rel in items:
        with open(os.path.join(SRC, rel), "rb") as f:
            raw = f.read()
        s, blob = api_call("POST", f"/repos/{OWNER}/{REPO}/git/blobs", token,
                           {"content": base64.b64encode(raw).decode(), "encoding": "base64"})
        tree_items.append({"path": rel.replace(os.sep, "/"), "mode": "100644",
                           "type": "blob", "sha": blob["sha"]})
    s, tree = api_call("POST", f"/repos/{OWNER}/{REPO}/git/trees", token, {"tree": tree_items})
    s, new_commit = api_call("POST", f"/repos/{OWNER}/{REPO}/git/commits", token,
                             {"message": "docs: HRLIFEIRAN review package (initial)",
                              "tree": tree["sha"]})
    s, _ = api_call("POST", f"/repos/{OWNER}/{REPO}/git/refs", token,
                    {"ref": f"refs/heads/{BRANCH}", "sha": new_commit["sha"]})
    print(f"[push] initial commit on empty repo -> {new_commit['sha']}")


def verify(token):
    entries = {}
    page = 1
    while True:
        s, listing = api_call("GET",
                              f"/repos/{OWNER}/{REPO}/git/trees/{BRANCH}?recursive=1&per_page=100&page={page}",
                              token, expected=(200, 404))
        if s != 200:
            break
        for e in listing.get("tree", []):
            if e["type"] == "blob":
                entries[e["path"]] = True
        if not listing.get("truncated", False):
            break
        page += 1
    return entries


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--only-verify", action="store_true")
    args = ap.parse_args()

    files = collect_files()
    total_bytes = sum(os.path.getsize(os.path.join(SRC, f)) for f in files)
    print(f"[stage] {len(files)} files, {total_bytes/1024:.0f} KB in {SRC}")
    assert "README.md" in files, "README.md missing from package"

    if args.dry_run:
        for i in range(0, len(files), BATCH_SIZE):
            b = files[i:i + BATCH_SIZE]
            print(f"[dry-run] batch {i//BATCH_SIZE+1}: {len(b)} files ({b[0]} .. {b[-1]})")
        print("[dry-run] OK — run with GITHUB_TOKEN to push.")
        return

    token = token_from_env()
    parent = preflight(token)

    if args.only_verify:
        entries = verify(token)
        local = {f.replace(os.sep, "/") for f in files}
        missing = local - set(entries)
        print(f"[verify] remote blobs: {len(entries)}, local: {len(local)}, missing: {len(missing)}")
        if missing:
            print(sorted(missing)[:20])
            sys.exit(1)
        print("[verify] PASS")
        return

    batches = [files[i:i + BATCH_SIZE] for i in range(0, len(files), BATCH_SIZE)]
    if parent is None:
        create_first_commit(token, batches[0])
        batches = batches[1:]
        parent = head_sha(token, None)
    for num, batch in enumerate(batches, 1):
        parent_now = head_sha(token, parent)
        push_batch(token, num, batch, parent_now)
        parent = parent_now

    entries = verify(token)
    local = {f.replace(os.sep, "/") for f in files}
    missing = local - set(entries)
    print(f"[verify] remote blobs: {len(entries)}, missing: {len(missing)}")
    if missing:
        print(sorted(missing)[:20])
        sys.exit(1)
    print(f"[verify] PASS: full package ({len(local)} files) is on github.com/{OWNER}/{REPO}@{BRANCH}")


if __name__ == "__main__":
    main()
