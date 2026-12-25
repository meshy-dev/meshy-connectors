"""Meshy's CLI skills, vendored from another repository, with a package's own changes.

vendor/<vendor>.json pins the release and records the sha256 of every vendored
file; scripts/sync_vendor.py writes both. For each skill in cli_skills.names,
every vendored file is taken as it is, except for:

  - the files cli_skills.omit leaves out;
  - the exact replacements in cli_skills.patches. Each must match once, so a new
    release that changes a patched passage stops the build until the patch is
    dropped or written again.

The skills are taken as written: no variables expand in them. assemble()
returns {skill: {path in the skill folder: bytes}} or raises ValueError with
every problem it found.
"""

import hashlib
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent
BASE = ROOT / "base"
VENDOR = ROOT / "vendor"

MAX_SKILL_LINES = 300
# A relative markdown link's target, without its #fragment.
LINK = re.compile(r"\]\(([^)#\s]+)(?:#[^)]*)?\)")
# An install of meshy-cli must name an exact version. `npm view meshy-cli@1` (a
# lookup) and the placeholder in `meshy-cli@VERSION` are not installs.
UNPINNED_CLI = re.compile(r"(?<!npm view )meshy-cli@(?!\d+\.\d+\.\d+(?![.\d])|VERSION\b)")
# A lower-case snake_case word, in backticks or not: the shape of the hosted
# tools' and most of their parameters' names. ASCII only, since the text around
# it can be Chinese.
TOOL_WORD = re.compile(r"(?<![A-Za-z0-9_])[a-z][a-z0-9]*(?:_[a-z0-9]+)+(?![A-Za-z0-9_])")
# A fenced code block holds shell commands, not the hosted tools' words.
FENCED = re.compile(r"^[ \t]*```.*?^[ \t]*```[ \t]*$", re.S | re.M)
# The reference about the hosted tools, and the section of SKILL.md that routes
# between them and the CLI: the words there are the hosted server's. Everywhere
# else they are the CLI's.
TOOLS = "references/tools.md"
ROUTING_SECTION = re.compile(r"^## How to run it\n(.*?)(?=^## |\Z)", re.S | re.M)


def sha256(data):
    return hashlib.sha256(data).hexdigest()


def assemble(spec, base=BASE, vendor=VENDOR):
    problems = []
    vendored = read_vendor(vendor, spec["vendor"], problems)
    skills = {}
    for name in spec["names"]:
        prefix = f"skills/{name}/"
        files = {p[len(prefix):]: d for p, d in vendored.items() if p.startswith(prefix)}
        if "SKILL.md" not in files:
            problems.append(f"vendor/{spec['vendor']}/ has no {prefix}SKILL.md")
            continue
        skills[name] = dict(sorted(files.items()))

    for path in spec["omit"]:
        if not [files.pop(path) for files in skills.values() if path in files]:
            problems.append(f"omit: no skill has a vendored {path}")
    apply_patches(skills, spec["patches"], problems)
    known = known_words(spec["hosted_tools"], base)
    for name, files in skills.items():
        problems.extend(check_skill(name, files, known))
    if problems:
        raise ValueError("cli_skills:\n  " + "\n  ".join(problems))
    return skills


def read_vendor(folder, vendor, problems):
    """Every vendored file, after checking it against the lock's sha256."""
    lock = json.loads((folder / f"{vendor}.json").read_text())
    root = folder / vendor
    on_disk = files_under(root)
    for path in sorted(set(on_disk) | set(lock["files"])):
        if path not in lock["files"]:
            problems.append(f"vendor/{vendor}/{path} is not in vendor/{vendor}.json")
        elif path not in on_disk:
            problems.append(f"vendor/{vendor}/{path} is missing")
        elif sha256(on_disk[path]) != lock["files"][path]:
            problems.append(f"vendor/{vendor}/{path} differs from {lock['tag']}: "
                            "edit it upstream and run scripts/sync_vendor.py, never here")
    return on_disk


def files_under(folder):
    if not folder.is_dir():
        return {}
    return {p.relative_to(folder).as_posix(): p.read_bytes() for p in sorted(folder.rglob("*"))
            if p.is_file() and not any(part.startswith(".") for part in p.relative_to(folder).parts)}


def apply_patches(skills, patches, problems):
    for patch in patches:
        path, old, new = patch["file"], patch["old"], patch["new"]
        hits = [name for name, files in skills.items() if path in files]
        if not hits:
            problems.append(f"patch: no skill has a vendored {path}")
        for name in hits:
            text = skills[name][path].decode()
            if text.count(old) != 1:
                problems.append(f"patch: {name}/{path} holds {old!r} {text.count(old)} times, not once")
                continue
            skills[name][path] = text.replace(old, new).encode()


def frontmatter(text):
    match = re.match(r"^---\n(.*?)\n---\n", text, re.S)
    fields = {}
    for line in match.group(1).split("\n") if match else []:
        key, _, value = line.partition(":")
        fields[key.strip()] = value.strip().strip('"')
    return fields


def check_skill(name, files, known):
    problems = []
    skill_md = files["SKILL.md"].decode()
    fields = frontmatter(skill_md)
    if fields.get("name") != name:
        problems.append(f"{name}/SKILL.md: frontmatter name is {fields.get('name')!r}")
    if not 1 <= len(fields.get("description", "")) <= 1024:
        problems.append(f"{name}/SKILL.md: the description needs 1 to 1024 characters")
    if len(fields.get("compatibility", "")) > 500:
        problems.append(f"{name}/SKILL.md: compatibility is over 500 characters")
    if skill_md.count("\n") > MAX_SKILL_LINES:
        problems.append(f"{name}/SKILL.md is over {MAX_SKILL_LINES} lines")

    markdown = {p: d.decode() for p, d in files.items() if p.endswith(".md")}
    linked_from_skill = set()
    for path, text in markdown.items():
        for target in LINK.findall(text):
            if re.match(r"[a-z]+:", target):
                continue
            resolved = _join(path, target)
            if resolved is None or resolved not in files:
                problems.append(f"{name}/{path}: link {target} does not resolve inside the skill")
            elif path == "SKILL.md":
                linked_from_skill.add(resolved)
        if UNPINNED_CLI.search(text):
            problems.append(f"{name}/{path}: installs meshy-cli without an exact version")
    for path in markdown:
        if path.startswith("references/") and path not in linked_from_skill:
            problems.append(f"{name}/{path} is not linked from SKILL.md")

    section = ROUTING_SECTION.search(skill_md)
    if section:
        problems.extend(f"{name}/SKILL.md: {problem}" for problem in unknown_words(section.group(1), known))
    else:
        problems.append(f"{name}/SKILL.md: no '## How to run it' section")
    if TOOLS in markdown:
        problems.extend(f"{name}/{TOOLS}: {problem}" for problem in unknown_words(markdown[TOOLS], known))
    else:
        problems.append(f"{name}/ has no {TOOLS}")
    return problems


def known_words(hosted_tools, base=BASE):
    """The words a text about the hosted tools may name: each tool, its parameters and the result words listed beside them."""
    tools = json.loads((base / hosted_tools["list"]).read_text())["tools"]
    return set(tools) | {p for params in tools.values() for p in params} | set(hosted_tools["other_words"])


def unknown_words(text, known):
    """A problem for each snake_case word in text, outside fenced code, that is not in known."""
    return [f"`{word}` is not a hosted tool, parameter or known result word"
            for word in sorted(set(TOOL_WORD.findall(FENCED.sub("", text))) - known)]


def _join(base, target):
    """The skill-relative path a link in base points at, or None if it leaves the skill."""
    parts = base.split("/")[:-1]
    for part in target.split("/"):
        if part == "..":
            if not parts:
                return None
            parts.pop()
        elif part not in ("", "."):
            parts.append(part)
    return "/".join(parts)
