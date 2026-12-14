"""Strict, private map-project validation and application."""

import json
import re
import unicodedata

from tools.map_symmetry import orbit, symmetric_patch


_FINGERPRINT = re.compile(r"[0-9a-f]{64}\Z")
_FIELDS = {"version", "name", "fingerprint", "width", "height", "order", "runs"}
_MAX_BYTES = 2 * 1024 * 1024

# Stable v2 project IDs. The first seven match map_temple.materials().
# Neutral terrain keeps movement-only templates and v1 edits unambiguous.
TERRAIN = (
    ("Water", 0), ("Trees", 0), ("Walls", 0), ("Shrine", 0),
    ("Path", 2), ("Paving", 2), ("Grass", 2), ("Dunes", 2),
    ("Rocks", 0), ("Blocked", 0), ("Open", 2),
    ("Temple", 0), ("Palms", 0), ("Jungle", 0), ("Pillars", 0), ("Ruins", 0),
    ("Flagstone", 2), ("Reef", 0), ("Basalt", 0), ("Crystals", 0),
    ("Ferns", 2), ("Coral", 0), ("Moss", 0),
)


def _integer(value, label):
    if type(value) is not int:
        raise ValueError(label + " must be an integer")
    return value


def _object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate JSON key")
        result[key] = value
    return result


def _constant(_value):
    raise ValueError("nonstandard JSON constant")


def _border(index, width, height):
    x, y = index % width, index // width
    return x == 0 or y == 0 or x == width - 1 or y == height - 1


def apply_project(template, raw):
    """Validate a private project JSON document and return its revised body."""
    if type(raw) is not bytes:
        raise TypeError("project document must be bytes")
    if len(raw) > _MAX_BYTES:
        raise ValueError("project document exceeds 2 MiB")
    try:
        document = json.loads(raw.decode("utf-8"), object_pairs_hook=_object, parse_constant=_constant)
    except (UnicodeDecodeError, json.JSONDecodeError) as error:
        raise ValueError("invalid project JSON") from error
    if type(document) is not dict:
        raise ValueError("project fields do not match schema")
    version = _integer(document.get("version"), "version")
    if version not in (1, 2):
        raise ValueError("unsupported project version")
    fields = _FIELDS | {"brushOrder"} if version == 2 else _FIELDS
    if set(document) != fields:
        raise ValueError("project fields do not match schema")
    name = document["name"]
    if type(name) is not str or name != name.strip() or not 1 <= len(name) <= 64:
        raise ValueError("project name must be 1..64 stripped characters")
    if any(unicodedata.category(char) in ("Cc", "Cs") for char in name):
        raise ValueError("project name contains a control character")

    metadata = template.metadata()
    if not isinstance(metadata, dict):
        raise ValueError("template metadata is invalid")
    template_fingerprint = metadata.get("fingerprint")
    template_width = _integer(metadata.get("width"), "template width")
    template_height = _integer(metadata.get("height"), "template height")
    fingerprint = document["fingerprint"]
    if type(fingerprint) is not str or not _FINGERPRINT.fullmatch(fingerprint) or \
            type(template_fingerprint) is not str or not _FINGERPRINT.fullmatch(template_fingerprint) or \
            fingerprint != template_fingerprint:
        raise ValueError("project fingerprint does not match template")
    width = _integer(document["width"], "width")
    height = _integer(document["height"], "height")
    order = _integer(document["order"], "order")
    if width != template_width or height != template_height:
        raise ValueError("project dimensions do not match template")
    if width <= 0 or height <= 0 or order not in (1, 2, 4) or (order == 4 and width != height):
        raise ValueError("invalid project symmetry or dimensions")
    if version == 2:
        brush = _integer(document["brushOrder"], "brush order")
        if brush not in (1, 2, 4) or (brush == 4 and width != height) or order not in (1, brush):
            raise ValueError("invalid brush symmetry")

    cells = template.cells
    if type(cells) is not bytes or len(cells) != width * height:
        raise ValueError("template cell body does not match dimensions")
    runs = document["runs"]
    if type(runs) is not list:
        raise ValueError("runs must be an array")

    changes = {}
    previous_start = -1
    previous_end = -1
    aggregate = 0
    source_orbits = set()
    for run in runs:
        if type(run) is not list or len(run) != 3:
            raise ValueError("each run must contain index, count, and value")
        start, count, value = (_integer(run[0], "run index"),
                               _integer(run[1], "run count"),
                               _integer(run[2], "run value"))
        if start < 0 or count <= 0 or start + count > width * height:
            raise ValueError("run is outside the grid")
        if start <= previous_start or start < previous_end:
            raise ValueError("runs must be sorted and nonoverlapping")
        if start // width != (start + count - 1) // width:
            raise ValueError("a run cannot cross a row")
        if version == 2:
            if not 0 <= value < len(TERRAIN):
                raise ValueError("unknown terrain ID")
            value = TERRAIN[value][1]
        elif value not in (0, 2):
            raise ValueError("run values must be 0 or 2")
        aggregate += count
        if aggregate > width * height:
            raise ValueError("project edits exceed grid size")
        previous_start, previous_end = start, start + count
        for index in range(start, start + count):
            x, y = index % width, index // width
            orbit_indices = tuple(oy * width + ox for ox, oy in orbit(x, y, width, height, order))
            source = min(orbit_indices)
            if index != source:
                raise ValueError("run source is not the smallest index in its orbit")
            if source in source_orbits:
                raise ValueError("duplicate symmetry orbit")
            source_orbits.add(source)
            if any(_border(member, width, height) for member in orbit_indices):
                raise ValueError("project edits cannot change the outer border")
            changes[index] = value

    return symmetric_patch(cells, width, height, changes, order)
