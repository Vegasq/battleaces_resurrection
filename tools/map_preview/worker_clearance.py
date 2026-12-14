"""Scenery clearance for the active worker sites in a private map preview."""

DETAIL_GAP = 5.65
PALM_GAP = 7.4


def worker_distances(template):
    """Distance from each cell center to the nearest actual worker, in world units.

    Use the compiled positions so changing the start pair or moving a base
    also moves its clear area. Leave the simulation grid unchanged.
    """
    import numpy as np

    height, width = template.height, template.width
    rows, cols = np.indices((height, width))
    x = (cols + .5 - width / 2) * .5
    z = (rows + .5 - height / 2) * .5
    distance = np.full((height, width), np.inf)
    for obj in template.objects:
        for wx, wz in obj["workers"]:
            np.minimum(distance, np.hypot(x - wx, z - wz), out=distance)
    return distance


# Measured from the four HQ pad transforms at zero yaw in Test Grid.
# The second army's source layout is already rotated by 180 degrees.
HQ_PADS = ((1.77, 16.74, 6.770), (8.45, 14.55, 30.034),
           (13.57, 9.82, 54.346), (16.35, 3.42, 78.497))


def add_mounts(starts, quad):
    """Support the rear tabs where a custom coast ends beneath the frame.

    The stock resource model has its own rails and ore. These shallow,
    chamfered footings only cover the back of the bracket, outside the
    workers. Emit visual triangles through the scenery builder's quad callback.
    """
    from math import cos, radians, sin

    for army, (base_x, base_z, turn) in enumerate(starts[:2]):
        angle = radians(turn + 180 * army)
        for dx, dz, facing in HQ_PADS:
            x = base_x + dx * cos(angle) + dz * sin(angle)
            z = base_z - dx * sin(angle) + dz * cos(angle)
            c, s = cos(angle + radians(facing)), sin(angle + radians(facing))

            def at(u, v, height):
                return (x + c * u + s * v, height, z - s * u + c * v)

            # Keep a dark lip at the outside edge and the original metalwork
            # above both layers. Terrain is at 0.014 in the private scenes.
            for u, front, back, height, color in ((3.13, 3.32, 6.33, .024, "212833"),
                                                  (2.96, 3.41, 6.16, .034, "424754")):
                def tile(a, b, left, right):
                    quad(color, at(-a, left, height), at(-b, right, height),
                         at(b, right, height), at(a, left, height))

                tile(u - .56, u, front, front + .56)
                tile(u, u, front + .56, back - .55)
                tile(u, u - .55, back - .55, back)
