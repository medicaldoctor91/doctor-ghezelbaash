"""Check, or explicitly compile, lossless encoded data delivery variants.

dist is the source. This helper never edits scientific bytes or seals a release.
Run with --write after an intentional source edit, then review and seal normally.
Use zopfli==0.4.3 when compiling the high-density discovery resources.
Verification decodes stored assets, so it does not require the original encoder.
"""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import re
import subprocess

if __package__:
    from .check_dist_dependencies import read_worker_literals
    from .encoded_variants import codec, replace_registry, validate_bindings
else:
    from check_dist_dependencies import read_worker_literals
    from encoded_variants import codec, replace_registry, validate_bindings


# Only selected immutable-by-content resources. The integrity manifest
# computes its own identity and must never acquire a circular dependency.
DISCOVERY = frozenset({
    "/graph.jsonld", "/graph.compact.jsonld", "/graph.ttl", "/provenance.jsonld",
    "/llms.txt", "/sitemap.xml", "/sbom.cdx.json",
    "/linkset.json", "/knowledge.xml", "/editorial-answer-map.json",
})


def needs_encoding(path, entry):
    return path in DISCOVERY or bool(re.match(r"^(?:text/csv|application/x-ndjson)(?:;|$)", entry["mediaType"]))


def encode(path, source, coding):
    if path in DISCOVERY and coding == "gzip":
        # The optional compiler dependency is not needed for CI or decoding.
        import zopfli.gzip
        return zopfli.gzip.compress(source, numiterations=5)
    return codec(source, coding, compress=True)


def compile_variants(root):
    worker = root / "_worker.js"
    code = worker.read_text()
    registry, _ = read_worker_literals(code)
    old_paths = {v["path"] for entry in registry.values() for v in entry.get("encodings", {}).values()}
    outputs = {}
    for path, entry in registry.items():
        if not needs_encoding(path, entry):
            # Drop the binding together with the now obsolete generated files.
            entry.pop("encodings", None)
            continue
        source = (root / path.lstrip("/")).read_bytes()
        digest = sha256(source).hexdigest()
        encodings = {}
        for coding in ("gzip", "br"):
            data = encode(path, source, coding)
            if codec(data, coding) != source:
                raise ValueError(f"Codec round-trip differs for {path}")
            encoded_sha = sha256(data).hexdigest()
            stem = re.sub(r"[^a-z0-9._-]", "-", path.lstrip("/").lower())
            name = f"/assets/encoded/{stem}-{coding}.{encoded_sha[:12]}.bin"
            encodings[coding] = dict(path=name, bytes=len(data), sha256=encoded_sha, sourceSha256=digest)
            outputs[name] = data
        entry.update(bytes=len(source), sha256=digest, encodings=encodings)
    # Validate the complete plan before any write. Decompression must match its
    # actual source, never just freshly reassigned sourceSha256 metadata.
    validate_bindings(registry, lambda path: outputs[path] if path in outputs else (root / path.lstrip("/")).read_bytes())
    for name, data in outputs.items():
        target = root / name.lstrip("/")
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
    worker.write_text(replace_registry(code, registry))
    for name in old_paths - outputs.keys():
        if re.fullmatch(r"/assets/encoded/[a-z0-9._-]+\.(?:[a-f0-9]{12})\.bin", name):
            (root / name.lstrip("/")).unlink(missing_ok=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("dist", type=Path, nargs="?", default=Path("dist"))
    parser.add_argument("--write", action="store_true", help="Explicitly recompile derived assets and their bindings")
    args = parser.parse_args()
    if args.write:
        compile_variants(args.dist)
    registry, _ = read_worker_literals((args.dist / "_worker.js").read_text())
    for path, entry in registry.items():
        if needs_encoding(path, entry) and "encodings" not in entry:
            raise ValueError(f"Missing encoded derivatives for {path}; run with --write explicitly")
    checked = validate_bindings(registry, lambda path: (args.dist / path.lstrip("/")).read_bytes())
    versions = subprocess.check_output(["node", "-p", "JSON.stringify({node:process.version,zlib:process.versions.zlib,brotli:process.versions.brotli})"], text=True)
    print(json.dumps({"status": "PASS", "written": args.write, "codec_runtime": json.loads(versions),
                      "variants": checked, "encoded_bytes": sum(v["bytes"] for v in checked)}, indent=2))


if __name__ == "__main__":
    main()
