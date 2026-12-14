"""Reject ambiguous object members and non-JSON numeric constants before projection."""
import json


def unique_keys(pairs):
    obj = {}
    for key, value in pairs:
        if key in obj:
            raise ValueError(f"Duplicate JSON key: {key}")
        obj[key] = value
    return obj


def invalid_constant(value):
    raise ValueError(f"Non-JSON number: {value}")


def loads(raw):
    return json.loads(raw, object_pairs_hook=unique_keys, parse_constant=invalid_constant)
