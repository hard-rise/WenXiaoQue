"""Check the Git index, including files staged but absent from the working tree."""

import hashlib
import io
import json
import re
import subprocess
from pathlib import Path, PurePosixPath
from posixpath import normpath
from urllib.parse import unquote, urlsplit

ROOT = Path(__file__).resolve().parents[1]
TEMPLATES = {".env.example", ".env.cloud.example", ".env.deepseek.example"}
SENSITIVE = re.compile(
    rb"-----BEGIN (?:RSA |OPENSSH |EC |DSA |ENCRYPTED )?PRIVATE KEY-----"
    rb"|(?:sk-[A-Za-z0-9_-]{20,}|gh[pousr]_[A-Za-z0-9]{20,}|github_pat_\w{30,})"
)
BLOCKED = {"runtime", "backups", "node_modules", ".venv", ".ssh", ".aws", "__pycache__"}
SUFFIXES = (
    ".sql",
    ".sql.gz",
    ".dump",
    ".env",
    ".key",
    ".pem",
    ".pfx",
    ".eml",
    ".sqlite",
    ".sqlite3",
    ".log",
    ".cnf",
    ".zip",
    ".bak",
    ".db",
)


def git(*args):
    return subprocess.check_output(["git", *args], cwd=ROOT)


def check(files):
    for name, data in files.items():
        path = PurePosixPath(name.lower())
        if (
            BLOCKED.intersection(path.parts)
            or path.name.endswith(SUFFIXES)
            or path.name in {".npmrc", ".netrc", "admin-login.txt"}
            or (path.name.startswith(".env") and name not in TEMPLATES)
        ):
            yield name, "private or generated file"
        if SENSITIVE.search(data):
            yield name, "possible credential"
        if name in TEMPLATES:
            for line in data.decode("utf-8-sig").splitlines():
                key, _, value = line.partition("=")
                if key.endswith(("_PASSWORD", "_API_KEY", "_SECRET_KEY", "_RECIPIENT")):
                    if value and not value.startswith(("replace-", "change-", "your-")):
                        yield name, "unexpected value for " + key
        if name.endswith(".md") and not name.startswith("third_party/"):
            for href in re.findall(r"\]\(([^)\s]+)\)", data.decode("utf-8-sig")):
                u = urlsplit(href)
                if u.scheme or not u.path:
                    continue
                target = normpath(str(PurePosixPath(name).parent / unquote(u.path)))
                if target not in files and not any(s.startswith(target + "/") for s in files):
                    yield name, "missing link " + target

    vendor = "third_party/horizon/"
    manifest = json.loads(files[vendor + "UPSTREAM.json"])["sha256"]
    for name, digest in manifest.items():
        if hashlib.sha256(files.get(vendor + name, b"")).hexdigest() != digest:
            yield vendor + name, "upstream digest changed"


if __name__ == "__main__":
    files = {}
    objects = []
    for record in git("ls-files", "--stage", "-z").split(b"\0"):
        if not record:
            continue
        meta, filename = record.split(b"\t", 1)
        mode, oid, stage = meta.split()
        if stage != b"0" or mode not in (b"100644", b"100755"):
            raise SystemExit("Resolve conflicts or review non-regular files before release.")
        objects.append((filename.decode(), oid))
    payload = b"".join(oid + b"\n" for _, oid in objects)
    data = io.BytesIO(
        subprocess.check_output(["git", "cat-file", "--batch"], cwd=ROOT, input=payload)
    )
    for name, expected in objects:
        oid, kind, size = data.readline().split()
        if oid != expected or kind != b"blob":
            raise SystemExit("Unexpected object in index.")
        files[name] = data.read(int(size))
        if data.read(1) != b"\n":
            raise SystemExit("Incomplete object in index.")
    findings = list(check(files))
    for filename, problem in findings:
        print(filename, problem)
    if findings:
        raise SystemExit(1)
    print(f"Checked {len(files)} staged files, documentation links and Horizon checksums.")
