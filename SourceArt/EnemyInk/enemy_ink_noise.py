# Enemy ink look - procedural noise used by the texture bake (numba, no Blender needed).
#
# The brush strokes, chips, veins and snow of the approved look were painted with Blender's noise and Voronoi nodes.
# These are the same functions in plain Python + numba, so the baked textures keep the look (and its thresholds) of the
# concept pictures. All of them take an (n, 3) float32 array of positions and return n values.

import numpy as np
from numba import njit, prange

_U32 = np.uint32


@njit(cache=True, inline="always")
def _rot(x, k):
    return _U32((x << _U32(k)) | (x >> _U32(32 - k)))


@njit(cache=True, inline="always")
def _hash3(x, y, z):
    """Bob Jenkins' lookup3 final mix over three integers."""
    a = b = c = _U32(0xDEADBEEF + (3 << 2) + 13)
    c = _U32(c + _U32(z))
    b = _U32(b + _U32(y))
    a = _U32(a + _U32(x))
    c = _U32(_U32(c ^ b) - _rot(b, 14))
    a = _U32(_U32(a ^ c) - _rot(c, 11))
    b = _U32(_U32(b ^ a) - _rot(a, 25))
    c = _U32(_U32(c ^ b) - _rot(b, 16))
    a = _U32(_U32(a ^ c) - _rot(c, 4))
    b = _U32(_U32(b ^ a) - _rot(a, 14))
    c = _U32(_U32(c ^ b) - _rot(b, 24))
    return c


@njit(cache=True, inline="always")
def _grad3(h, x, y, z):
    h = h & _U32(15)
    u = x if h < 8 else y
    vt = x if (h == 12 or h == 14) else z
    v = y if h < 4 else vt
    return (-u if h & _U32(1) else u) + (-v if h & _U32(2) else v)


@njit(cache=True, inline="always")
def _fade(t):
    return t * t * t * (t * (t * 6.0 - 15.0) + 10.0)


@njit(cache=True)
def _perlin3(x, y, z):
    fx, fy, fz = np.floor(x), np.floor(y), np.floor(z)
    ix, iy, iz = int(fx), int(fy), int(fz)
    x, y, z = x - fx, y - fy, z - fz
    u, v, w = _fade(x), _fade(y), _fade(z)
    r = 0.0
    for k in range(2):
        wk = w if k else 1.0 - w
        for j in range(2):
            wj = v if j else 1.0 - v
            for i in range(2):
                wi = u if i else 1.0 - u
                r += wk * wj * wi * _grad3(_hash3(ix + i, iy + j, iz + k), x - i, y - j, z - k)
    return 0.982 * r


@njit(cache=True)
def _fbm(x, y, z, octaves, rough):
    """0..1 fractal noise, the 'Noise Texture' node with Normalize on (detail = octaves - 1, lacunarity 2)."""
    scale, amp, total, norm = 1.0, 1.0, 0.0, 0.0
    for _ in range(octaves):
        total += amp * _perlin3(x * scale, y * scale, z * scale)
        norm += amp
        amp *= rough
        scale *= 2.0
    return 0.5 * total / norm + 0.5


@njit(cache=True, parallel=True)
def fbm(p, scale, octaves, rough):
    out = np.empty(len(p), np.float32)
    for i in prange(len(p)):
        out[i] = _fbm(p[i, 0] * scale, p[i, 1] * scale, p[i, 2] * scale, octaves, rough)
    return out


@njit(cache=True, parallel=True)
def warp(p, scale, amount):
    """p moved by up to amount along each axis, by a low frequency noise (the 'Color' output of the noise node)."""
    out = np.empty_like(p)
    for i in prange(len(p)):
        x, y, z = p[i, 0] * scale, p[i, 1] * scale, p[i, 2] * scale
        out[i, 0] = p[i, 0] + amount * _fbm(x, y, z, 3, 0.55)
        out[i, 1] = p[i, 1] + amount * _fbm(x + 137.2, y - 41.7, z + 19.3, 3, 0.55)
        out[i, 2] = p[i, 2] + amount * _fbm(x - 77.1, y + 211.9, z - 153.8, 3, 0.55)
    return out


@njit(cache=True, inline="always")
def _cell_point(cx, cy, cz):
    h = _hash3(cx, cy, cz)
    k = _hash3(cx + 911, cy - 357, cz + 73)
    m = _hash3(cx - 505, cy + 41, cz - 619)
    s = 1.0 / 4294967295.0
    return h * s, k * s, m * s


@njit(cache=True, parallel=True)
def voronoi_cell(p, scale):
    """A random 0..1 value per Voronoi cell (nearest feature point)."""
    out = np.empty(len(p), np.float32)
    for n in prange(len(p)):
        x, y, z = p[n, 0] * scale, p[n, 1] * scale, p[n, 2] * scale
        fx, fy, fz = np.floor(x), np.floor(y), np.floor(z)
        best, val = 1e9, 0.0
        for k in range(-1, 2):
            for j in range(-1, 2):
                for i in range(-1, 2):
                    cx, cy, cz = int(fx) + i, int(fy) + j, int(fz) + k
                    a, b, c = _cell_point(cx, cy, cz)
                    d = (cx + a - x) ** 2 + (cy + b - y) ** 2 + (cz + c - z) ** 2
                    if d < best:
                        best = d
                        val = _hash3(cx + 17, cy + 29, cz + 43) / 4294967295.0
        out[n] = val
    return out


@njit(cache=True, parallel=True)
def voronoi_edge(p, scale):
    """Distance to the border between Voronoi cells, in cell units: a web of cracks."""
    out = np.empty(len(p), np.float32)
    for n in prange(len(p)):
        x, y, z = p[n, 0] * scale, p[n, 1] * scale, p[n, 2] * scale
        ix, iy, iz = int(np.floor(x)), int(np.floor(y)), int(np.floor(z))
        best = 1e9
        vx = vy = vz = 0.0
        for k in range(-1, 2):
            for j in range(-1, 2):
                for i in range(-1, 2):
                    a, b, c = _cell_point(ix + i, iy + j, iz + k)
                    dx, dy, dz = ix + i + a - x, iy + j + b - y, iz + k + c - z
                    d = dx * dx + dy * dy + dz * dz
                    if d < best:
                        best = d
                        vx, vy, vz = dx, dy, dz
        edge = 1e9
        for k in range(-1, 2):
            for j in range(-1, 2):
                for i in range(-1, 2):
                    a, b, c = _cell_point(ix + i, iy + j, iz + k)
                    dx, dy, dz = ix + i + a - x, iy + j + b - y, iz + k + c - z
                    ex, ey, ez = dx - vx, dy - vy, dz - vz
                    q = ex * ex + ey * ey + ez * ez
                    if q > 1e-8:
                        q = 1.0 / np.sqrt(q)
                        e = 0.5 * ((dx + vx) * ex + (dy + vy) * ey + (dz + vz) * ez) * q
                        if e < edge:
                            edge = e
        out[n] = edge
    return out


def mapped(p, scale, rotation):
    """The Mapping node (type Point): scale per axis, then rotate by XYZ Euler angles in radians."""
    cx, cy, cz = np.cos(rotation)
    sx, sy, sz = np.sin(rotation)
    rx = np.array([[1, 0, 0], [0, cx, -sx], [0, sx, cx]])
    ry = np.array([[cy, 0, sy], [0, 1, 0], [-sy, 0, cy]])
    rz = np.array([[cz, -sz, 0], [sz, cz, 0], [0, 0, 1]])
    m = (rz @ ry @ rx @ np.diag(scale)).astype(np.float32)
    return (p @ m.T).astype(np.float32)
