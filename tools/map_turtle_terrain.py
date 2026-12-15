"""Survey the local reference once. Only this step needs Pillow, NumPy and SciPy."""
import argparse
from pathlib import Path
import struct
import zlib

from tools.map_editor import LANDMARKS, ROOT, reference_data
from tools.map_turtle import (PIVOT, SCALE, SIZE, actions_for, starting_objects, validate_paths)
from tools.verify_map_pathing import prepare_template

# Passage widths and control points in reference pixels. These are authored
# interpretations of the lanes, independent of the image's color thresholds.
ROUTES = (
    (27, [(153,64), (166,86), (177,107), (191,121), (207,143), (222,167)]),
    (25, [(311,397), (294,377), (267,359), (260,338), (250,317), (234,298)]),
    (23, [(47,166), (80,171), (107,184), (132,201), (159,207), (182,217)]),
    (23, [(403,291), (385,269), (354,259), (328,251), (286,238)]),
    (19, [(153,64), (125,79), (103,95), (85,115), (72,143), (47,166)]),
    (19, [(403,291), (390,315), (364,342), (345,359), (311,397)]),
    (20, [(163,81), (207,79), (234,67), (256,57), (296,57), (335,72), (384,68)]),
    (19, [(311,397), (276,377), (248,383), (225,390), (193,389), (169,380), (133,365), (79,385)]),
    (20, [(47,166), (54,217), (60,252), (77,283), (86,319), (79,385)]),
    (20, [(403,291), (392,239), (385,204), (371,172), (362,137), (367,98), (384,68)]),
    (20, [(333,119), (304,131), (288,151), (276,189)]),
    (20, [(124,344), (151,328), (171,305), (186,267)]),
    (24, [(136,240), (166,242), (203,235), (240,212), (283,208), (326,228)]),
    (24, [(227,144), (217,190), (209,232), (212,272), (230,319)]),
    (20, [(332,120), (360,101), (384,68)]), (20, [(124,344), (99,363), (79,385)]),
    (20, [(311,397), (326,417)]), (20, [(153,64), (136,43)]),
    (17, [(153,64), (184,87), (219,83), (244,99), (259,128)]),
    (17, [(311,397), (285,372), (234,353), (214,329), (194,309)])
)


def survey(grid, image):
    reference_data(image)
    try:
        import numpy as np
        from scipy import ndimage as ndi
        from PIL import Image
    except ImportError as exc:
        raise ValueError("Terrain generation requires Pillow, NumPy and SciPy") from exc

    with Image.open(image) as photo:
        rgb = np.asarray(photo.convert("RGB"), dtype=float)
    red, green, blue = ndi.gaussian_filter(rgb, (1.15, 1.15, 0)).transpose(2, 0, 1)
    water = (blue > red + 36) & (green < 62) & (blue > green + 25)
    lawn = (green > red + 2) & (green > blue + 4)
    sand = (red > blue + 22) & (green > blue + 8)
    z, x = (np.indices((SIZE, SIZE)) + 0.5 - SIZE / 2) * 0.5
    u, v = PIVOT[0] - x / SCALE, PIVOT[1] + z / SCALE
    outside = (u < 0) | (v < 0) | (u > 446) | (v > 446)

    def sample(mask):
        return ndi.map_coordinates(mask.astype(float), [v, u], order=1, mode="nearest")

    def soften(mask, sigma):
        return ndi.gaussian_filter(mask.astype(float), sigma)

    def segment(a, b):
        dx, dy = b[0] - a[0], b[1] - a[1]
        t = np.clip(((u-a[0])*dx + (v-a[1])*dy) / (dx*dx + dy*dy), 0, 1)
        return np.hypot(u-a[0]-t*dx, v-a[1]-t*dy)

    sea = (sample(water) > 0.48) | outside
    grass = (sample(lawn | sand) > 0.5) & ~outside
    # The markers in the image obscure terrain. Leave clearings under them.
    for i, (_, cx, cy) in enumerate(LANDMARKS):
        radius = 19 if i < 4 else 14 if i < 14 else 18
        cover = np.hypot(u-cx, v-cy) < radius
        grass[cover] = True
        sea[cover] = False
    grass = soften(grass, 2.9) > 0.46
    sea = soften(sea, 3) > 0.45

    passage = np.full(x.shape, 1e3)
    path = passage.copy()
    for width, points in ROUTES:
        for a, b in zip(points, points[1:]):
            distance = segment(a, b)
            passage = np.minimum(passage, distance - width / 2)
            path = np.minimum(path, distance)

    # Reserve all four sites on a single grid so the coast never changes
    # when switching armies. No objects or obstacles at unused gold sites.
    footprint = np.full(x.shape, 1e3)
    objects = []
    for pair in ("AC", "BD"):
        objects.extend(starting_objects(actions_for(grid, pair, LANDMARKS)))
    for obj in objects:
        bx, bz = obj["x"], obj["z"]
        radius = 9 if obj["kind"] == "core" else 6.5
        footprint = np.minimum(footprint, np.hypot(x-bx, z-bz) - radius)
        for wx, wz in obj["workers"]:
            # Leave a continuous work area from the HQ to each hardpoint.
            dx, dz = wx-bx, wz-bz
            t = np.clip(((x-bx)*dx + (z-bz)*dz) / (dx*dx + dz*dz), 0, 1)
            footprint = np.minimum(footprint, np.hypot(x-bx-t*dx, z-bz-t*dz) - 3.2)

    walk = soften(grass | (passage < 0) | (footprint < 0), 1.45) > 0.45
    walk |= (passage < -0.5) | (footprint < -0.2)
    # Only the three visible beacons have blocked footprints.
    for _, a, b in LANDMARKS[14:]:
        walk &= np.hypot(u-a, v-b) * SCALE > 3.3
    labels, _ = ndi.label(walk)
    center = labels[SIZE // 2, SIZE // 2]
    if not center:
        raise ValueError("The center route is blocked")
    walk = labels == center
    validate_paths((walk.astype("uint8") * 2).tobytes(), objects)
    sea[walk] = False
    sea = (soften(sea, 1.9) > 0.47) & ~walk

    def signed_distance(mask):
        return (ndi.distance_transform_edt(mask) - ndi.distance_transform_edt(~mask)) * 0.5

    return dict(walk=walk, shore=signed_distance(~sea), dry=signed_distance(walk),
                green=grass, sand=sample(sand), path=path, foot=footprint)


def terrain_file(grid, fields):
    body = (fields["walk"].astype("uint8") * 2).tobytes()
    raw = struct.pack("<II", SIZE, SIZE) + grid.header[8:] + body
    return struct.pack("<I", zlib.crc32(raw)) + raw


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--assets", type=Path, required=True)
    parser.add_argument("--reference", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    dest = args.output.resolve()
    if not dest.is_relative_to(ROOT / "local") or dest.is_relative_to(args.assets.resolve()):
        parser.error("Choose a new file under local/ outside the asset folder")
    template = prepare_template(args.assets.resolve())
    data = terrain_file(template, survey(template, args.reference))
    dest.parent.mkdir(parents=True, exist_ok=True)
    with dest.open("xb") as stream:
        stream.write(data)
    print(f"Terrain CRC32 {int.from_bytes(data[:4], 'little'):08x} written to {dest}")


if __name__ == "__main__":
    main()
