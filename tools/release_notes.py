"""Print the CHANGELOG.md section for one version, or list every version in it.

    python3 tools/release_notes.py v1.7.2 [link-base]   # section body; relative links get link-base
    python3 tools/release_notes.py --versions           # one version per line, newest first
"""
import re
import sys
from pathlib import Path

CHANGELOG = Path(__file__).resolve().parent.parent / "CHANGELOG.md"
HEADING = re.compile(r"^## (\d+\.\d+\.\d+)\b.*$", re.M)


def sections(text):
    marks = list(HEADING.finditer(text))
    return {m.group(1): text[m.end():marks[i + 1].start() if i + 1 < len(marks) else len(text)].strip()
            for i, m in enumerate(marks)}


def notes(version, text, base=""):
    body = sections(text).get(version.lstrip("vV"))
    if body is None:
        raise KeyError(f"{version} is not in CHANGELOG.md")
    body = re.sub(r"^### ", "## ", body, flags=re.M)
    if base:
        body = re.sub(r"\]\((?!https?:|#|mailto:)([^)]+)\)", lambda m: f"]({base}{m.group(1)})", body)
    return body


def main(argv):
    text = CHANGELOG.read_text(encoding="utf-8")
    if argv[:1] == ["--versions"]:
        print("\n".join(sections(text)))
    elif argv:
        print(notes(argv[0], text, argv[1] if len(argv) > 1 else ""))
    else:
        sys.exit(__doc__)


if __name__ == "__main__":
    main(sys.argv[1:])
