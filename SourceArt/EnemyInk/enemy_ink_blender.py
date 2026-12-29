# Enemy ink look - the Blender side: reads a mesh into plain arrays, and puts the finished look (UVs, light normals, zones,
# outline shell) back on it. Used by build_mech_sentinel.py and by the Burrower's build_burrower_ink.py.

import bpy
import numpy as np

import enemy_ink_geo as G
import enemy_ink_uv as U
from enemy_ink_build import Surface
from enemy_ink_look import ZONE_INDEX, ZONES

ZONE_ATTRIBUTE = "ink_zone"


def _get(items, name, count, kind):
    out = np.empty(count, kind)
    items.foreach_get(name, out)
    return out


def stamp(obj, zone, glow_slot=None):
    """Marks every face of the object with a zone; faces in material slot glow_slot become 'glow'."""
    me = obj.data
    value = np.full(len(me.polygons), ZONE_INDEX[zone], np.int32)
    if glow_slot is not None:
        value[_get(me.polygons, "material_index", len(me.polygons), np.int32) == glow_slot] = ZONE_INDEX["glow"]
    set_zones(obj, value)
    return obj


def set_zones(obj, value):
    me = obj.data
    layer = me.attributes.get(ZONE_ATTRIBUTE) or me.attributes.new(ZONE_ATTRIBUTE, "INT", "FACE")
    layer.data.foreach_set("value", np.asarray(value, np.int32))


def read(obj):
    """Surface (world space) and the triangles' polygons."""
    me = obj.data
    me.calc_loop_triangles()
    n = len(me.loop_triangles)
    V = _get(me.vertices, "co", len(me.vertices) * 3, np.float32).reshape(-1, 3)
    M = np.array(obj.matrix_world, np.float64)
    F = _get(me.loop_triangles, "vertices", n * 3, np.int32).reshape(-1, 3)
    loops = _get(me.loop_triangles, "loops", n * 3, np.int32).reshape(-1, 3)
    poly = _get(me.loop_triangles, "polygon_index", n, np.int32)
    N = _get(me.corner_normals, "vector", len(me.loops) * 3, np.float32).reshape(-1, 3)[loops]
    if not np.allclose(M, np.eye(4), atol=1e-7):
        V = (V @ M[:3, :3].T + M[:3, 3]).astype(np.float32)
        N = G.unit(N @ np.linalg.inv(M[:3, :3])).astype(np.float32)
    layer = me.attributes.get(ZONE_ATTRIBUTE)
    if layer is None:
        raise ValueError("%s has no %s attribute: stamp() its parts first" % (obj.name, ZONE_ATTRIBUTE))
    zone = _get(layer.data, "value", len(me.polygons), np.int32)[poly]
    return Surface(V, F, N, zone)


def uv(obj):
    """The first UV set per triangle corner, in the order of read()."""
    me = obj.data
    me.calc_loop_triangles()
    loops = _get(me.loop_triangles, "loops", len(me.loop_triangles) * 3, np.int32)
    return _get(me.uv_layers[0].uv, "vector", len(me.loops) * 2, np.float32).reshape(-1, 2)[loops].reshape(-1, 3, 2)


def load(path):
    """The mesh of an FBX as plain arrays: dict(name, V, F, N, uv0, uv1, slot, slots). Metres, whatever the file's unit."""
    before = set(bpy.data.objects)
    bpy.ops.import_scene.fbx(filepath=path)
    new = [o for o in bpy.data.objects if o not in before]
    obj = next(o for o in new if o.type == "MESH")
    bpy.context.view_layer.update()
    me = obj.data
    if me.attributes.get(ZONE_ATTRIBUTE) is None:
        me.attributes.new(ZONE_ATTRIBUTE, "INT", "FACE")
    s = read(obj)
    n = len(me.loop_triangles)
    loops = _get(me.loop_triangles, "loops", n * 3, np.int32)
    uvs = [_get(l.uv, "vector", len(me.loops) * 2, np.float32).reshape(-1, 2)[loops].reshape(-1, 3, 2) for l in me.uv_layers]
    slot = _get(me.loop_triangles, "material_index", n, np.int32)
    out = dict(name=obj.name, V=s.V, F=s.F, N=s.N, uv0=uvs[0], uv1=uvs[1], slot=slot, slots=[m.name.split(".")[0] for m in me.materials])
    for o in new:
        bpy.data.objects.remove(o, do_unlink=True)
    return out


def mesh(name, V, F, N, uv0, uv1, slot, materials):
    """A triangle mesh with two UV sets and its own corner normals."""
    me = bpy.data.meshes.new(name)
    n = len(F)
    me.vertices.add(len(V))
    me.vertices.foreach_set("co", np.asarray(V, np.float32).ravel())
    me.loops.add(n * 3)
    me.loops.foreach_set("vertex_index", np.asarray(F, np.int32).ravel())
    me.polygons.add(n)
    me.polygons.foreach_set("loop_start", np.arange(0, n * 3, 3, np.int32))
    for m in materials:
        me.materials.append(m)
    me.polygons.foreach_set("material_index", np.asarray(slot, np.int32))
    me.polygons.foreach_set("use_smooth", np.ones(n, bool))
    me.update(calc_edges=True)
    for layer_name, uv in (("UVMap", uv0), ("Zone", uv1)):
        layer = me.uv_layers.new(name=layer_name, do_init=False)
        layer.uv.foreach_set("vector", np.asarray(uv, np.float32).reshape(-1))
    me.uv_layers.active_index = 0
    me.normals_split_custom_set(np.asarray(N, np.float32).reshape(-1, 3))
    return me


def smooth_normals(V, F):
    """Normals per vertex, weighted by the angle of each triangle at that vertex."""
    e = [V[F[:, (k + 1) % 3]] - V[F[:, k]] for k in range(3)]
    n = G.unit(np.cross(e[0], -e[2]).astype(np.float64))
    out = np.zeros((len(V), 3))
    for k in range(3):
        a, b = G.unit(e[k].astype(np.float64)), G.unit(-e[k - 1].astype(np.float64))
        w = np.arccos(np.clip((a * b).sum(1), -1, 1))
        for i in range(3):
            out[:, i] += np.bincount(F[:, k], n[:, i] * w, len(V))
    return G.unit(out).astype(np.float32)


def shell(surface, push, share=0.25, smallest=0.0, skip=("bolt", "glow")):
    """The outline: a simplified, inside-out copy of the parts, push metres larger. Returns V, F, N (outward normals)."""
    V, F, _, zone = surface
    part = G.parts(F, len(V))
    lo = np.full((part.max() + 1, 3), np.inf)
    hi = -lo
    for k in range(3):
        np.minimum.at(lo, part, V[F[:, k]])
        np.maximum.at(hi, part, V[F[:, k]])
    size = np.linalg.norm(hi - lo, axis=1)
    keep = ~np.isin(zone, [ZONE_INDEX[n] for n in skip]) & (size[part] >= smallest)
    used, f = np.unique(F[keep], return_inverse=True)
    me = bpy.data.meshes.new("TMP_Shell")
    me.from_pydata(V[used].tolist(), [], f.reshape(-1, 3).tolist())
    ob = bpy.data.objects.new("TMP_Shell", me)
    bpy.context.scene.collection.objects.link(ob)
    if share < 1.0:
        mod = ob.modifiers.new("simplify", "DECIMATE")
        mod.ratio = share
        mod.use_collapse_triangulate = True
    done = bpy.data.meshes.new_from_object(ob.evaluated_get(bpy.context.evaluated_depsgraph_get()))
    done.calc_loop_triangles()
    sv = _get(done.vertices, "co", len(done.vertices) * 3, np.float32).reshape(-1, 3)
    sf = _get(done.loop_triangles, "vertices", len(done.loop_triangles) * 3, np.int32).reshape(-1, 3)
    bpy.data.objects.remove(ob, do_unlink=True)
    bpy.data.meshes.remove(me)
    bpy.data.meshes.remove(done)
    sf = sf[G.face_areas(sv, sf) > 1e-9]
    used, f = np.unique(sf, return_inverse=True)
    sv, sf = sv[used], f.reshape(-1, 3).astype(np.int32)
    n = smooth_normals(sv, sf)
    inside_out = sf[:, ::-1].copy()
    return sv + n * push, inside_out, n[inside_out]


def apply(obj, surface, uv0, uv1, normals, slot, materials, outline=None):
    """Replaces the object's mesh with the dressed one. outline = (V, F, N) of shell(), drawn with the last material."""
    V, F = surface.V, surface.F
    if outline is not None:
        sv, sf, sn = outline
        V, F = np.concatenate([V, sv]), np.concatenate([F, sf + len(V)])
        normals = np.concatenate([normals, sn])
        flat = np.zeros((len(sf), 3, 2), np.float32)
        uv0, uv1 = np.concatenate([uv0, flat + U.speck(1024)]), np.concatenate([uv1, flat])
        slot = np.concatenate([slot, np.full(len(sf), len(materials) - 1, np.int32)])
    old = obj.data
    name = old.name
    obj.data = mesh(name + "_ink", V, F, normals, uv0, uv1, slot, materials)
    if old.users == 0:
        bpy.data.meshes.remove(old)
    obj.data.name = name
    return obj


def triangles(obj, material_name):
    """Number of triangles in a material slot."""
    me = obj.data
    i = me.materials.find(material_name)
    return int((_get(me.polygons, "material_index", len(me.polygons), np.int32) == i).sum()) if i >= 0 else 0


__all__ = ["ZONES", "ZONE_ATTRIBUTE", "stamp", "set_zones", "read", "uv", "load", "mesh", "shell", "apply", "triangles", "smooth_normals"]
