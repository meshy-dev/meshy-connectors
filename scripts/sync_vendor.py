#!/usr/bin/env python3
"""Vendor Meshy's CLI skills from meshy-3d-agent into vendor/meshy-3d-agent/.

That repository owns the skills: change them there, release it, then move the
pin here. vendor/meshy-3d-agent.json pins the release (repo, tag, the tag's
commit) and records the sha256 of every vendored file, so a hand edit under
vendor/ stops the build.

usage:
  scripts/sync_vendor.py                 copy from the pinned tag
  scripts/sync_vendor.py --tag vX.Y.Z    move the pin to another tag, then copy
  scripts/sync_vendor.py --from PATH     take the tag from a local meshy-3d-agent checkout
  scripts/sync_vendor.py --check         fail when vendor/ differs from the pinned tag
"""

import argparse
import hashlib
import io
import json
import shutil
import subprocess
import sys
import tarfile
import urllib.request
from pathlib import Path, PurePosixPath

ROOT = Path(__file__).resolve().parent.parent
LOCK = ROOT / "vendor" / "meshy-3d-agent.json"
VENDOR = ROOT / "vendor" / "meshy-3d-agent"


def fetch(repo, tag, checkout):
    """The tag as a tar archive, the commit git archive recorded in it, and the
    number of leading folders to drop (GitHub puts everything under one)."""
    if checkout:
        data = subprocess.run(["git", "-C", str(checkout), "archive", "--format=tar", tag],
                              check=True, capture_output=True).stdout
        archive, strip = tarfile.open(fileobj=io.BytesIO(data)), 0
    else:
        url = f"https://codeload.github.com/{repo}/tar.gz/refs/tags/{tag}"
        with urllib.request.urlopen(url, timeout=60) as response:
            archive, strip = tarfile.open(fileobj=io.BytesIO(response.read()), mode="r:gz"), 1
    commit = archive.pax_headers.get("comment", "")
    if len(commit) != 40:
        raise SystemExit(f"error: the archive of {tag} names no commit")
    return archive, commit, strip


def skill_files(archive, strip, paths):
    """Relative path -> bytes for every regular file under the pinned paths, dotfiles excluded."""
    files = {}
    for member in archive.getmembers():
        parts = PurePosixPath(member.name).parts[strip:]
        name = "/".join(parts)
        if not member.isfile() or not any(name.startswith(p + "/") for p in paths):
            continue
        if any(part.startswith(".") for part in parts):
            continue
        files[name] = archive.extractfile(member).read()
    for path in paths:
        if f"{path}/SKILL.md" not in files:
            raise SystemExit(f"error: the tag has no {path}/SKILL.md")
    return files


def sha256(data):
    return hashlib.sha256(data).hexdigest()


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--tag", help="move the pin to this tag")
    parser.add_argument("--from", dest="checkout", type=Path, help="a local meshy-3d-agent checkout that has the tag")
    parser.add_argument("--check", action="store_true", help="compare vendor/ with the pinned tag, write nothing")
    args = parser.parse_args(argv)
    if args.check and args.tag:
        parser.error("--check compares with the pinned tag; it takes no --tag")

    lock = json.loads(LOCK.read_text())
    tag = args.tag or lock["tag"]
    archive, commit, strip = fetch(lock["repo"], tag, args.checkout)
    files = skill_files(archive, strip, lock["paths"])

    if args.check:
        on_disk = {p.relative_to(VENDOR).as_posix(): p.read_bytes() for p in VENDOR.rglob("*") if p.is_file()}
        stale = [p for p in sorted(set(on_disk) | set(files)) if on_disk.get(p) != files.get(p)]
        if commit != lock["commit"]:
            stale.insert(0, f"(the lock says {lock['commit']}, {tag} is {commit})")
        if stale:
            print(f"vendor/meshy-3d-agent/ differs from {lock['repo']} {tag}:\n  " + "\n  ".join(stale), file=sys.stderr)
            print("run `python scripts/sync_vendor.py` and commit the result", file=sys.stderr)
            return 1
        print(f"vendor/meshy-3d-agent/ matches {lock['repo']} {tag} ({commit[:7]})")
        return 0

    shutil.rmtree(VENDOR, ignore_errors=True)
    for name, data in files.items():
        out = VENDOR / name
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_bytes(data)
    lock.update(tag=tag, commit=commit, files={name: sha256(data) for name, data in sorted(files.items())})
    LOCK.write_text(json.dumps(lock, indent=2) + "\n")
    print(f"vendored {len(files)} files from {lock['repo']} {tag} ({commit[:7]})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
