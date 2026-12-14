"""Check the release measurements, or explicitly refresh only derived metadata.

No HTML, styles, clinical assertions, graph, routes or JavaScript logic are authored here.
New URLs and their registration are editorial decisions. Manifest membership is derived.
"""
import argparse
from base64 import b64encode
from datetime import date
from hashlib import sha256
import json
import mimetypes
from pathlib import Path
import re
from urllib.parse import urlsplit, unquote

from rdflib import Graph, Namespace
from rdflib.namespace import DCAT

if __package__:
    from . import strict_json
    from .check_dist_dependencies import read_worker_literals
    from .encoded_variants import validate_bindings
else:
    import strict_json
    from check_dist_dependencies import read_worker_literals
    from encoded_variants import validate_bindings

SITE = "https://www.ghezelbaash.ir"
SPDX = Namespace("http://spdx.org/rdf/terms#")
MANIFEST = "/integrity-manifest.json"
WORKER = "/_worker.js"


def encode(value, compact=False):
    opts = {"separators": (",", ":")} if compact else {"indent": 2}
    return json.dumps(value, ensure_ascii=False, **opts)


def inventory(root):
    if root.is_symlink() or not root.is_dir():
        raise ValueError("Expected a regular distribution directory")
    for f in sorted(root.rglob("*")):
        if f.is_symlink() or not (f.is_dir() or f.is_file()):
            raise ValueError(f"Unsafe distribution member: {f}")
        if f.is_file():
            yield "/" + f.relative_to(root).as_posix(), f.read_bytes()


def local(url):
    parts = urlsplit(url)
    if parts.netloc and (parts.scheme + "://" + parts.netloc) != SITE:
        return None
    return "/" + unquote(parts.path).lstrip("/")


def measured(data):
    return len(data), sha256(data).hexdigest()


def update_dcat(data, files):
    """Find distributions by RDF meaning. Preserve all other Turtle bytes."""
    graph = Graph().parse(data=data, format="turtle", publicID=SITE + "/dcat.ttl")
    for subject, link in graph.subject_objects(DCAT.downloadURL):
        path = local(str(link))
        if not path:
            continue
        size = graph.value(subject, DCAT.byteSize, any=False)
        checksum = graph.value(subject, SPDX.checksum, any=False)
        if size is None and checksum is None:
            if path not in ("/dcat.ttl", "/datapackage.json", "/croissant.json"):
                raise ValueError(f"Missing local DCAT measurements for {path}")
            continue
        if size is None or checksum is None or graph.value(checksum, SPDX.algorithm) != SPDX.checksumAlgorithm_sha256:
            raise ValueError(f"Incomplete DCAT measurements for {path}")
        current = graph.value(checksum, SPDX.checksumValue, any=False)
        length, digest = measured(files[path])
        if current is not None and str(current).lower() == digest and int(size) == length:
            continue
        # Avoid reserializing unrelated RDF. If this editor cannot identify the
        # exact operands, require a direct edit instead of guessing.
        rows = data.splitlines(keepends=True)
        indexes = [i for i, line in enumerate(rows) if b'dcat:downloadURL <' + str(link).encode() + b'>' in line]
        if len(indexes) != 1:
            raise ValueError(f"Edit DCAT size/digest manually for {path}")
        i = indexes[0]
        for pred, old, new in [("dcat:byteSize", str(size), length),
                               ("spdx:checksumValue", str(current), digest)]:
            token = f'{pred} "{old}"'.encode()
            if rows[i].count(token) != 1:
                raise ValueError(f"Edit {pred} in DCAT manually for {path}")
            rows[i] = rows[i].replace(token, f'{pred} "{new}"'.encode())
        data = b"".join(rows)
    return data


def plan(root):
    files = dict(inventory(root))
    updates = {}

    def stage(name, data):
        if data != files[name]:
            files[name] = updates[name] = data

    def put_json(name, obj):
        # Retain existing formatting if all values already match.
        if strict_json.loads(files[name]) != obj:
            compact = b'\n' not in files[name].strip()
            stage(name, (encode(obj, compact) + "\n").encode())

    files_before = strict_json.loads(files[MANIFEST])
    if files_before["algorithm"] != "sha256":
        raise ValueError("Unsupported manifest algorithm")
    origin = strict_json.loads(files["/release-provenance.json"])
    if origin["sourceMode"] != "direct-dist" or origin["artifactIdentity"] != MANIFEST:
        raise ValueError("Expected direct distribution provenance and a manifest reference")
    date.fromisoformat(origin["releaseDate"])
    if origin["doiPolicy"] != strict_json.loads(files["/doi-policy.json"]):
        raise ValueError("Resolve the scientific provenance difference before sealing")

    stage("/dcat.ttl", update_dcat(files["/dcat.ttl"], files))
    for name, key, locator in [("/datapackage.json", "resources", "path"),
                               ("/croissant.json", "distribution", "contentUrl")]:
        obj = strict_json.loads(files[name])
        for entry in obj[key]:
            path = local(entry[locator])
            if not path:
                continue
            if path == name or (name == "/datapackage.json" and path == "/croissant.json"):
                if any(k in entry for k in ("bytes", "hash", "contentSize", "sha256")):
                    raise ValueError(f"Circular distribution hash: {name} -> {path}")
                continue
            size, digest = measured(files[path])
            if key == "resources":
                entry.update(bytes=size, hash="sha256:" + digest)
            else:
                entry.update(sha256=digest, contentSize=f"{size} B")
        put_json(name, obj)

    name = "/content-digest-eligibility.json"
    eligibility = strict_json.loads(files[name])
    for path, entry in eligibility["eligible"].items():
        size, digest = measured(files[path])
        token = b64encode(bytes.fromhex(digest)).decode()
        entry.update(bytes=size, sha256=digest, contentDigest=f"sha-256=:{token}:")
    put_json(name, eligibility)
    origin["contentDigest"]["eligibleResources"] = len(eligibility["eligible"])
    put_json("/release-provenance.json", origin)

    code = files[WORKER].decode()
    registry, policy = read_worker_literals(code)
    # Sealing may refresh measurements, but cannot turn stale compressed bytes
    # into a valid derivative by silently assigning them a new source hash.
    validate_bindings(registry, files.__getitem__)
    if not registry.get(MANIFEST, {}).get("runtimeIdentity"):
        raise ValueError("The manifest needs runtime identity")
    changed = False
    for path, entry in registry.items():
        if entry.get("runtimeIdentity"):
            if "bytes" in entry or "sha256" in entry:
                raise ValueError(f"Fixed identity on runtime resource {path}")
            continue
        if path in (WORKER, MANIFEST):
            raise ValueError(f"Circular Worker registration: {path}")
        size, digest = measured(files[path])
        if (entry.get("bytes"), entry.get("sha256")) != (size, digest):
            changed = True
            entry.update(bytes=size, sha256=digest)
    if changed:
        marker = "export default createMediaRangeWorker("
        start = code.index(marker) + len(marker)
        start += len(code[start:]) - len(code[start:].lstrip())
        _, end = json.JSONDecoder().raw_decode(code, start)
        stage(WORKER, (code[:start] + encode(registry, True) + code[end:]).encode())

    old = files_before["files"]
    manifest = {}
    for path, data in files.items():
        if path == MANIFEST:
            continue
        entry = old.get(path, {}).copy()
        size, digest = measured(data)
        mime = registry.get(path, {}).get("mediaType") or mimetypes.guess_type(path)[0]
        entry.setdefault("mediaType", mime or "application/octet-stream")
        entry.update(bytes=size, sha256=digest)
        manifest[path] = entry
    put_json(MANIFEST, dict(files_before, releaseDate=origin["releaseDate"], files=manifest))
    return updates


def refresh(root):
    pending = plan(root)
    for name, data in pending.items():
        # Replace each file atomically, publishing the manifest last.
        target = root / name[1:]
        from tempfile import NamedTemporaryFile
        with NamedTemporaryFile(dir=target.parent, delete=False) as tmp:
            tmp.write(data)
        temp = Path(tmp.name)
        temp.chmod(target.stat().st_mode & 0o777)
        temp.replace(target)
    if plan(root):
        raise ValueError("Non-convergent measurements; inspect the dependency graph")
    return list(pending)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("dist", type=Path, nargs="?", default=Path("dist"))
    parser.add_argument("--write", action="store_true", help="Refresh measurements explicitly")
    args = parser.parse_args()
    changed = refresh(args.dist) if args.write else list(plan(args.dist))
    if changed and not args.write:
        parser.exit(1, "Stale measurements in " + ", ".join(changed) + "\n")
    print("Measurements consistent.", "Refreshed:", changed)
