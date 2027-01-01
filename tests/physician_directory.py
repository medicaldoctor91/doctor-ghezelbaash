"""Bounds for the visible clinical directory, independent of the new payload.

The roster and the old page scopes are recorded outside dist. A new service
cannot authorize itself by appearing in the edition, inline, or in a heading.
This layer credits the physician. It never expands a signed answer or adds an
offer to an article. Keep the legacy Microdata graph independent of the new
JSON-LD links, including the historically sensitive filler page.
"""
import json
from pathlib import Path

from tools.pages import ORIGIN
from tools.relationships import HOME

BASE = json.loads(Path(__file__).with_name("fixtures").joinpath("physician-care.json").read_bytes())
OFFICE = HOME + "dr-saeed-ghezelbash-aesthetic-clinic-kermanshah"
CHANNEL = HOME + "in-person-clinic-service-channel"
THERAPY = HOME + "procedure-botulinum-toxin-chronic-migraine"
VISIT = HOME + "service-botulinum-toxin-chronic-migraine"
ROSTER = {ORIGIN + row["id"]: row for row in BASE["titles"]}
SURGERY = {ORIGIN + k for k in BASE["surgery"]}


def legacy(url):
    return {ORIGIN + k for k in BASE["prior"].get(url.removeprefix(ORIGIN), [])}


def directory(url):
    # The profile now covers the full clinical list, including child procedures.
    # The office also describes the separate service and channel for each title.
    if url in (HOME, OFFICE):
        return set(ROSTER)
    slug = url.removeprefix(ORIGIN)
    direct = {k for k, row in ROSTER.items() if row["url"].split("#")[0] == slug}
    return direct | {ORIGIN + k for k in BASE["related"].get(slug, [])}


def services(url):
    return {VISIT if k == THERAPY else k for k in directory(url)}
