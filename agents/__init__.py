"""Shared helpers for agent modules."""

import json
from pathlib import Path


def load_snapshots(paths):
    """Load snapshot JSON files, oldest first as supplied by the caller."""
    return [json.loads(Path(path).read_text()) for path in paths]


def print_json(value):
    """Print one JSON object for standalone agent runs."""
    print(json.dumps(value))
