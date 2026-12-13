"""Validate byte-exact gzip/Brotli derivatives without rewriting their binding."""
from hashlib import sha256
import json
import re
import subprocess


def codec(data, coding, *, compress=False):
    """Use the already-required Node runtime; no additional codec dependency."""
    if coding not in ("gzip", "br"):
        raise ValueError(f"Unsupported content coding: {coding}")
    operation = ({"gzip": "gzipSync(data,{level:9,memLevel:9})",
                  "br": "brotliCompressSync(data,{params:{[constants.BROTLI_PARAM_MODE]:constants.BROTLI_MODE_TEXT,[constants.BROTLI_PARAM_QUALITY]:11,[constants.BROTLI_PARAM_LGWIN]:22,[constants.BROTLI_PARAM_SIZE_HINT]:data.length}})"}
                 if compress else {"gzip": "gunzipSync(data)", "br": "brotliDecompressSync(data)"})[coding]
    code = ("import {readFileSync} from 'node:fs';"
            "import {gzipSync,gunzipSync,brotliCompressSync,brotliDecompressSync,constants} from 'node:zlib';"
            "const data=readFileSync(0);process.stdout.write(" + operation + ");")
    result = subprocess.run(["node", "--input-type=module", "-e", code], input=data, capture_output=True)
    if result.returncode:
        raise ValueError(f"{coding} codec failed: {result.stderr.decode(errors='replace')[:1000]}")
    return result.stdout


def validate_bindings(registry, read):
    """read accepts an absolute URL path. Never repair stale derivative bytes."""
    checked = []
    for path, entry in registry.items():
        if "encodings" not in entry:
            continue
        encodings = entry["encodings"]
        if entry.get("runtimeIdentity") or not isinstance(encodings, dict) or set(encodings) != {"gzip", "br"}:
            raise ValueError(f"Invalid encoded variants for {path}")
        source = read(path)
        source_sha = sha256(source).hexdigest()
        if entry.get("sha256") != source_sha or entry.get("bytes") != len(source):
            raise ValueError(f"Stale encoded source binding for {path}; run tools/precompress.py --write explicitly")
        for coding, variant in encodings.items():
            if not isinstance(variant, dict) or set(variant) != {"path", "bytes", "sha256", "sourceSha256"}:
                raise ValueError(f"Incomplete encoded {coding} binding for {path}")
            digest = variant["sha256"]
            if not isinstance(digest, str) or not re.fullmatch(r"[a-f0-9]{64}", digest):
                raise ValueError(f"Invalid encoded SHA-256 for {path}")
            name = variant["path"]
            if not isinstance(name, str) or not re.fullmatch(r"/assets/encoded/[a-z0-9._-]+-" + coding + r"\." + digest[:12] + r"\.bin", name):
                raise ValueError(f"Invalid encoded path or fingerprint for {path}")
            if variant["sourceSha256"] != source_sha:
                raise ValueError(f"Stale encoded source binding for {path}; run tools/precompress.py --write explicitly")
            try:
                data = read(name)
            except (KeyError, FileNotFoundError) as error:
                raise ValueError(f"Missing encoded asset {name}") from error
            if type(variant["bytes"]) is not int or len(data) != variant["bytes"] or sha256(data).hexdigest() != digest:
                raise ValueError(f"Encoded size/hash differs for {name}")
            if codec(data, coding) != source:
                raise ValueError(f"Encoded {coding} does not decode to its exact source {path}")
            checked.append({"source": path, "coding": coding, **variant})
    return checked


def replace_registry(code, registry):
    marker = "export default createMediaRangeWorker("
    start = code.index(marker) + len(marker)
    start += len(code[start:]) - len(code[start:].lstrip())
    _, end = json.JSONDecoder().raw_decode(code, start)
    return code[:start] + json.dumps(registry, ensure_ascii=False, separators=(",", ":")) + code[end:]
