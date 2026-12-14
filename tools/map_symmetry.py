"""Small deterministic grid symmetry helpers for the map editor."""


def _integer(value, name):
    if type(value) is not int:
        raise TypeError(name + " must be an integer")
    return value


def _shape(width, height, order):
    _integer(width, "width")
    _integer(height, "height")
    _integer(order, "order")
    if width <= 0 or height <= 0:
        raise ValueError("grid dimensions must be positive")
    if order not in (1, 2, 4):
        raise ValueError("order must be 1, 2, or 4")
    if order == 4 and width != height:
        raise ValueError("fourfold symmetry requires a square grid")


def orbit(x, y, width, height, order):
    """Return a cell and its unique clockwise rotations, starting at itself."""
    _integer(x, "x")
    _integer(y, "y")
    _shape(width, height, order)
    if not 0 <= x < width or not 0 <= y < height:
        raise ValueError("cell is outside the grid")
    if order == 1:
        return ((x, y),)
    if order == 2:
        opposite = (width - 1 - x, height - 1 - y)
        return ((x, y),) if opposite == (x, y) else ((x, y), opposite)
    points = []
    point = (x, y)
    for _ in range(order):
        if point not in points:
            points.append(point)
        point = (width - 1 - point[1], point[0])
    return tuple(points)


def _cells(cells, width, height, order):
    _shape(width, height, order)
    if type(cells) is not bytes:
        raise TypeError("cells must be bytes")
    if len(cells) != width * height:
        raise ValueError("cell buffer length must match grid dimensions")


def differences(cells, width, height, order=2):
    """List every linear index in a rotation orbit with unequal cell values."""
    _cells(cells, width, height, order)
    if order == 1:
        return []
    if order == 2:
        return [i for i, value in enumerate(cells) if value != cells[-1-i]]
    mismatched = set()
    visited = set()
    for index in range(len(cells)):
        if index in visited:
            continue
        x, y = index % width, index // width
        indices = tuple(py * width + px for px, py in orbit(x, y, width, height, order))
        visited.update(indices)
        if any(cells[item] != cells[indices[0]] for item in indices[1:]):
            mismatched.update(indices)
    return sorted(mismatched)


def symmetric_patch(cells, width, height, changes, order):
    """Apply cell edits to complete rotation orbits, rejecting conflicting edits."""
    _cells(cells, width, height, order)
    if not isinstance(changes, dict):
        raise TypeError("changes must be a dict")
    assignments = {}
    for index, value in changes.items():
        _integer(index, "change index")
        _integer(value, "change value")
        if not 0 <= index < len(cells):
            raise ValueError("change index is outside the grid")
        if value not in (0, 2):
            raise ValueError("change value must be 0 or 2")
        x, y = index % width, index // width
        for px, py in orbit(x, y, width, height, order):
            target = py * width + px
            previous = assignments.get(target)
            if previous is not None and previous != value:
                raise ValueError("conflicting edits in one symmetry orbit")
            assignments[target] = value
    result = bytearray(cells)
    for index, value in assignments.items():
        result[index] = value
    return bytes(result)
