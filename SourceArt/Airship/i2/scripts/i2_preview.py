"""Iteration 2 export, step 5: the round trip in pictures. Renders a fresh import of the exported FBX files with the
baked ink textures through a Blender copy of M_AirshipR3's graph (as_90 / r3_preview.py): colour = palette[round(UV1.x)],
rivet dots = lerp(colour, palette[bolt], G), ink line = 1 - smoothstep(w - px/2, w + px/2, d) with d decoded from R and
w = half of InkPxNear 2.2 px -> InkPxFar 1.2 px of the pixel size at the texel's depth. No Freestyle: every line in
these pictures comes from the textures. Shaded with the review renders' toon look so they compare 1:1 with the
Freestyle renders of the same cameras.
The outer outline of a plate is not in the textures: in Unreal MI_AirshipR3_Look draws it with the material silhouette
(HasSilhouette on: saturate(SilWidthPx x fade + 0.5 - (N.V)^2 / fwidth((N.V)^2)), no line where fwidth(N.V) < SilMinSlope,
none on thin parts (SilThinStart / SilThinEnd) or on the SilSkipMask slots 7 steel, 8 copper, 9 brass). --sil on (default)
adds the same formula as a post pass on a normal + depth + palette-index render (r3_preview.py's silhouette() with the v3
knobs), so a picture shows what the Unreal material draws. At --scale 1 every width is Unreal's at 1920 x 1080.

  EGL_PLATFORM=surfaceless python3 i2_preview.py -- [--out DIR] [--shots side,q34] [--scale 1] [--sil on] [--lod-m 0] [--lod-h 0]
"""
import sys, os, json, math, time, argparse
sys.dont_write_bytecode = True
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from i2_paths import REPO, WORK, OUT as OUT_DEFAULT, R3 as R3_SCRIPTS, I2_BLEND  # noqa: E402  (sys.path: R3, KIT, HERE)
import bpy
import numpy as np
from mathutils import Matrix
import r3_common as RC
import toon as T
import look_shots as LS

ap = argparse.ArgumentParser()
ap.add_argument('--out', default=OUT_DEFAULT)
ap.add_argument('--shots', default='side,q34,close_flank,close_pod,gantry_side,fan_close,bow_low,q34_belly')
ap.add_argument('--scale', type=float, default=1.0)
ap.add_argument('--lod-m', type=int, default=0)
ap.add_argument('--lod-h', type=int, default=0)
ap.add_argument('--ink-near', type=float, default=2.2)
ap.add_argument('--ink-far', type=float, default=1.2)
ap.add_argument('--far0', type=float, default=40.0)
ap.add_argument('--far1', type=float, default=120.0)
ap.add_argument('--tag', default='baked')
ap.add_argument('--samples', type=int, default=16)
ap.add_argument('--sil', default='on')                       # as_90 HasSilhouette on MI_AirshipR3_Look
ap.add_argument('--sil-px', type=float, default=1.4)         # SilWidthPx
ap.add_argument('--sil-fade', default='60,120')              # SilFadeStart, SilFadeEnd (m)
ap.add_argument('--sil-min-slope', type=float, default=0.02)  # SilMinSlope
ap.add_argument('--sil-thin', default='0.35,0.6')            # SilThinStart, SilThinEnd
ap.add_argument('--sil-skip', default='7,8,9')               # AS90_SIL_SKIP_SLOTS
A = ap.parse_args(sys.argv[sys.argv.index('--') + 1:] if '--' in sys.argv else [])
SIL = A.sil == 'on'
SIL_F0, SIL_F1 = (float(x) for x in A.sil_fade.split(','))
SIL_T0, SIL_T1 = (float(x) for x in A.sil_thin.split(','))
SIL_SKIP = set(int(x) for x in A.sil_skip.split(',') if x.strip())
OUT = A.out
FBXD, TEXD = os.path.join(OUT, 'fbx'), os.path.join(OUT, 'textures')
REND = os.path.join(OUT, 'renders')
os.makedirs(REND, exist_ok=True)
T0 = time.time()
bake = json.load(open(os.path.join(OUT, 'bake_report.json')))
DMAX, DNEG = bake['knobs']['dmax'], bake['knobs']['dneg']
man = json.load(open(os.path.join(OUT, 'manifest.json')))
PAL = np.array([p['linear'] for p in man['palette']], np.float32)

bpy.ops.wm.read_factory_settings(use_empty=True)
sc = bpy.context.scene
bpy.ops.import_scene.fbx(filepath=os.path.join(FBXD, 'SK_Airship.fbx' if not A.lod_m else 'SK_Airship_LOD%d.fbx' % A.lod_m))
bpy.ops.import_scene.fbx(filepath=os.path.join(FBXD, RC.HULLDET + ('.fbx' if not A.lod_h else '_LOD%d.fbx' % A.lod_h)))
for o in list(bpy.data.objects):
    if o.type == 'MESH':
        mw = o.matrix_world.copy()
        o.parent = None
        o.data.transform(mw)
        o.matrix_world = Matrix.Identity(4)
        for m in list(o.modifiers):
            o.modifiers.remove(m)
for o in list(bpy.data.objects):
    if o.type != 'MESH':
        bpy.data.objects.remove(o)


def load_tex(name):
    im = bpy.data.images.load(os.path.join(TEXD, name), check_existing=False)
    im.colorspace_settings.name = 'Non-Color'
    return im


TEX = {'hull': load_tex('T_AirshipR3_HullInk.png'), 'H': load_tex('T_AirshipR3_DetailInk_H.png'),
       'M': load_tex('T_AirshipR3_DetailInk_M.png'), 'P': load_tex('T_AirshipR3_PropsInk.png')}
pal_img = bpy.data.images.new('_i2_palette', 24, 1, float_buffer=True)
pal_img.colorspace_settings.name = 'Non-Color'
px = np.ones((1, 24, 4), np.float32); px[0, :, :3] = PAL
pal_img.pixels.foreach_set(px.ravel())
INK = RC.hex_lin(RC.INK_HEX)

# the line width group (as_90 R3InkLine v2: Unreal's PixelDepth * 2 tan(fov / 2) / ViewSize.x)
ng = bpy.data.node_groups.new('I2InkWidth', 'ShaderNodeTree')
ng.interface.new_socket(name='Dist01', in_out='INPUT', socket_type='NodeSocketFloat')
ng.interface.new_socket(name='Ink', in_out='OUTPUT', socket_type='NodeSocketFloat')
gi = ng.nodes.new('NodeGroupInput'); go = ng.nodes.new('NodeGroupOutput')


def gval(name, v):
    n_ = ng.nodes.new('ShaderNodeValue'); n_.name = name; n_.outputs[0].default_value = v
    return n_.outputs[0]


def gmath(op, a_, b_=None, clamp=False):
    n_ = ng.nodes.new('ShaderNodeMath'); n_.operation = op; n_.use_clamp = clamp
    for k_, x in enumerate((a_, b_)):
        if x is None:
            continue
        if isinstance(x, (int, float)):
            n_.inputs[k_].default_value = x
        else:
            ng.links.new(x, n_.inputs[k_])
    return n_.outputs[0]


depth = ng.nodes.new('ShaderNodeCameraData').outputs['View Z Depth']
pxs = gmath('ADD', gmath('MULTIPLY', depth, gval('KPX', 0.001)), gval('KC', 0.0))
fade = gmath('MULTIPLY', gmath('MULTIPLY', gmath('SUBTRACT', depth, A.far0), 1.0 / (A.far1 - A.far0), clamp=True), gval('FADEON', 1.0))
inkpx = gmath('ADD', gval('NEAR', A.ink_near * A.scale), gmath('MULTIPLY', fade, (A.ink_far - A.ink_near) * A.scale))
w0 = gmath('MAXIMUM', gmath('MULTIPLY', gmath('MULTIPLY', inkpx, 0.5), pxs), 0.002)
dd = gmath('SUBTRACT', gmath('MULTIPLY', gi.outputs['Dist01'], DMAX + DNEG), DNEG)
mr = ng.nodes.new('ShaderNodeMapRange'); mr.interpolation_type = 'SMOOTHSTEP'; mr.clamp = True
ng.links.new(dd, mr.inputs['Value'])
aa = gmath('MULTIPLY', pxs, 0.5)
w = gmath('MINIMUM', w0, gmath('SUBTRACT', DMAX, aa))
ng.links.new(gmath('SUBTRACT', w, aa), mr.inputs['From Min'])
ng.links.new(gmath('ADD', w, aa), mr.inputs['From Max'])
mr.inputs['To Min'].default_value = 1.0; mr.inputs['To Max'].default_value = 0.0
ng.links.new(gmath('MULTIPLY', mr.outputs['Result'], gmath('LESS_THAN', gi.outputs['Dist01'], 0.996)), go.inputs['Ink'])


def set_shot_ink(cam_, res_x):
    if cam_.data.type == 'ORTHO':
        ng.nodes['KPX'].outputs[0].default_value = 0.0
        ng.nodes['KC'].outputs[0].default_value = cam_.data.ortho_scale / res_x
        ng.nodes['FADEON'].outputs[0].default_value = 0.0
    else:
        ng.nodes['KPX'].outputs[0].default_value = cam_.data.sensor_width / cam_.data.lens / res_x
        ng.nodes['KC'].outputs[0].default_value = 0.0
        ng.nodes['FADEON'].outputs[0].default_value = 1.0


def ink_material(name, ink_img, ink_uv):
    m = bpy.data.materials.new(name); m.use_nodes = True
    nt = m.node_tree; nt.nodes.clear()
    L = nt.links.new
    out = nt.nodes.new('ShaderNodeOutputMaterial')

    def math_(op, a_, b_=None):
        n_ = nt.nodes.new('ShaderNodeMath'); n_.operation = op
        for k_, x in enumerate((a_, b_)):
            if x is None:
                continue
            if isinstance(x, (int, float)):
                n_.inputs[k_].default_value = x
            else:
                L(x, n_.inputs[k_])
        return n_.outputs[0]
    uvp = nt.nodes.new('ShaderNodeUVMap'); uvp.uv_map = RC.UV_PAL
    sxy = nt.nodes.new('ShaderNodeSeparateXYZ'); L(uvp.outputs[0], sxy.inputs[0])
    idx = math_('ROUND', sxy.outputs['X'])
    cxyz = nt.nodes.new('ShaderNodeCombineXYZ'); L(math_('DIVIDE', math_('ADD', idx, 0.5), 24.0), cxyz.inputs['X'])
    cxyz.inputs['Y'].default_value = 0.5
    pt = nt.nodes.new('ShaderNodeTexImage'); pt.image = pal_img; pt.interpolation = 'Closest'; pt.extension = 'EXTEND'
    L(cxyz.outputs[0], pt.inputs['Vector'])
    uvi = nt.nodes.new('ShaderNodeUVMap'); uvi.uv_map = ink_uv
    tx = nt.nodes.new('ShaderNodeTexImage'); tx.image = ink_img; tx.interpolation = 'Linear'; tx.extension = 'EXTEND'
    L(uvi.outputs[0], tx.inputs['Vector'])
    sep = nt.nodes.new('ShaderNodeSeparateColor'); L(tx.outputs['Color'], sep.inputs[0])
    bolt = nt.nodes.new('ShaderNodeRGB'); bolt.outputs[0].default_value = tuple(PAL[RC.SLOT['bolt']]) + (1.0,)
    mx = nt.nodes.new('ShaderNodeMix'); mx.data_type = 'RGBA'
    L(sep.outputs[1], mx.inputs['Factor']); L(pt.outputs['Color'], mx.inputs[6]); L(bolt.outputs[0], mx.inputs[7])
    gn = nt.nodes.new('ShaderNodeGroup'); gn.node_tree = ng
    L(sep.outputs[0], gn.inputs['Dist01'])
    # the review renders' toon shading (toon.toon_material), then the ink on top as Freestyle draws it
    dif = nt.nodes.new('ShaderNodeBsdfDiffuse'); dif.inputs['Color'].default_value = (1, 1, 1, 1)
    s2r = nt.nodes.new('ShaderNodeShaderToRGB'); L(dif.outputs[0], s2r.inputs[0])
    bw = nt.nodes.new('ShaderNodeRGBToBW'); L(s2r.outputs['Color'], bw.inputs[0])
    ramp = nt.nodes.new('ShaderNodeValToRGB'); ramp.color_ramp.interpolation = 'CONSTANT'
    el = ramp.color_ramp.elements
    el[0].position = 0.0; el[0].color = (0.40, 0.40, 0.46, 1)
    el[1].position = 0.12; el[1].color = (0.70, 0.70, 0.74, 1)
    e3 = el.new(0.45); e3.color = (1.0, 1.0, 1.0, 1)
    L(bw.outputs[0], ramp.inputs[0])
    mul = nt.nodes.new('ShaderNodeMix'); mul.data_type = 'RGBA'; mul.blend_type = 'MULTIPLY'
    mul.inputs['Factor'].default_value = 1.0
    L(mx.outputs[2], mul.inputs[6]); L(ramp.outputs['Color'], mul.inputs[7])
    ik = nt.nodes.new('ShaderNodeRGB'); ik.outputs[0].default_value = tuple(INK) + (1.0,)
    mx2 = nt.nodes.new('ShaderNodeMix'); mx2.data_type = 'RGBA'
    L(gn.outputs['Ink'], mx2.inputs['Factor']); L(mul.outputs[2], mx2.inputs[6]); L(ik.outputs[0], mx2.inputs[7])
    em = nt.nodes.new('ShaderNodeEmission'); L(mx2.outputs[2], em.inputs['Color'])
    L(em.outputs[0], out.inputs['Surface'])
    return m


MATS = {'hull': ink_material('I2_Hull', TEX['hull'], RC.UV_HULL_INK), 'P': ink_material('I2_Props', TEX['P'], RC.UV_INK),
        'M': ink_material('I2_Moving', TEX['M'], RC.UV_INK), 'H': ink_material('I2_HullDetail', TEX['H'], RC.UV_INK)}
n_obj = 0
for o in bpy.data.objects:
    n = o.name
    key = 'hull' if n == RC.HULL_OBJ else ('P' if n.startswith(RC.PROP_PREFIX) else
                                          ('M' if n.startswith(RC.MOVING) else ('H' if n.startswith(RC.HULLDET) else None)))
    assert key is not None, n
    o.data.materials.clear()
    o.data.materials.append(MATS[key])
    n_obj += 1
print('objects', n_obj, sorted(o.name for o in bpy.data.objects if not o.name.startswith(RC.PROP_PREFIX)), flush=True)
def data_material(name, kind):
    """nrm: the shading normal * 0.5 + 0.5; dep: (view Z depth m, object random, (palette index + 0.5) / 32);
    fid: the polygon index (face attribute i2_fid) in R"""
    m = bpy.data.materials.new(name); m.use_nodes = True
    nt = m.node_tree; nt.nodes.clear()
    L = nt.links.new
    out = nt.nodes.new('ShaderNodeOutputMaterial')
    em = nt.nodes.new('ShaderNodeEmission')
    if kind == 'nrm':
        geo = nt.nodes.new('ShaderNodeNewGeometry')
        vm = nt.nodes.new('ShaderNodeVectorMath'); vm.operation = 'MULTIPLY_ADD'
        L(geo.outputs['Normal'], vm.inputs[0]); vm.inputs[1].default_value = (0.5, 0.5, 0.5)
        vm.inputs[2].default_value = (0.5, 0.5, 0.5)
        L(vm.outputs[0], em.inputs['Color'])
    elif kind == 'fid':
        at = nt.nodes.new('ShaderNodeAttribute'); at.attribute_type = 'GEOMETRY'; at.attribute_name = 'i2_fid'
        cc = nt.nodes.new('ShaderNodeCombineColor'); L(at.outputs['Fac'], cc.inputs[0])
        L(cc.outputs[0], em.inputs['Color'])
    else:
        cd = nt.nodes.new('ShaderNodeCameraData'); oi = nt.nodes.new('ShaderNodeObjectInfo')
        uvp = nt.nodes.new('ShaderNodeUVMap'); uvp.uv_map = RC.UV_PAL
        sxy = nt.nodes.new('ShaderNodeSeparateXYZ'); L(uvp.outputs[0], sxy.inputs[0])
        rd = nt.nodes.new('ShaderNodeMath'); rd.operation = 'ROUND'; L(sxy.outputs['X'], rd.inputs[0])
        ad = nt.nodes.new('ShaderNodeMath'); ad.operation = 'MULTIPLY_ADD'; L(rd.outputs[0], ad.inputs[0])
        ad.inputs[1].default_value = 1.0 / 32.0; ad.inputs[2].default_value = 0.5 / 32.0
        cc = nt.nodes.new('ShaderNodeCombineColor')
        L(cd.outputs['View Z Depth'], cc.inputs[0]); L(oi.outputs['Random'], cc.inputs[1]); L(ad.outputs[0], cc.inputs[2])
        L(cc.outputs[0], em.inputs['Color'])
    L(em.outputs[0], out.inputs['Surface'])
    return m


LIT_MATS = {o.name: o.data.materials[0] for o in bpy.data.objects}
DATA_MATS = {'nrm': data_material('I2_nrm', 'nrm'), 'dep': data_material('I2_dep', 'dep'), 'fid': data_material('I2_fid', 'fid')}
for o in bpy.data.objects:                      # the polygon index, so derivatives stay inside a polygon (a GPU quad
    if o.type == 'MESH':                        # never reads the next triangle's normals)
        at_ = o.data.attributes.new('i2_fid', 'FLOAT', 'FACE')
        at_.data.foreach_set('value', np.arange(len(o.data.polygons), dtype=np.float32))


def use_pass(kind):
    for o in bpy.data.objects:
        if o.type != 'MESH':
            continue
        o.data.materials[0] = LIT_MATS[o.name] if kind == 'lit' else DATA_MATS[kind]


def render_exr(p, kind):
    use_pass(kind)
    try:
        sc.eevee.taa_render_samples = A.samples if kind == 'lit' else 1
    except Exception:
        pass
    sc.render.filter_size = 1.5 if kind == 'lit' else 0.01
    sc.render.film_transparent = kind != 'lit'
    sun_ = bpy.data.objects.get('PreviewSunToon')
    if sun_ is not None:
        sun_.hide_render = kind != 'lit'
    st = sc.render.image_settings
    st.file_format = 'OPEN_EXR'; st.color_mode = 'RGBA'; st.color_depth = '32'; st.exr_codec = 'ZIP'
    sc.render.filepath = p
    bpy.ops.render.render(write_still=True)
    im = bpy.data.images.load(p, check_existing=False)
    w_, h_ = im.size
    a = np.empty(w_ * h_ * 4, np.float32); im.pixels.foreach_get(a)
    bpy.data.images.remove(im)
    os.remove(p)
    return a.reshape(h_, w_, 4)[::-1]          # top row first


def view_dirs(cam_, w_, h_):
    """per pixel: unit vector from the surface toward the camera (Unreal's CameraVector), top row first"""
    Mw = np.array(cam_.matrix_world)[:3, :3]
    if cam_.data.type == 'ORTHO':
        d = np.broadcast_to(Mw @ np.array([0.0, 0.0, -1.0]), (h_, w_, 3))
    else:
        s_ = cam_.data.sensor_width / cam_.data.lens / w_
        xs = (np.arange(w_) - w_ / 2.0 + 0.5) * s_
        ys = (h_ / 2.0 - np.arange(h_) - 0.5) * s_
        X, Y = np.meshgrid(xs, ys)
        d = np.stack([X, Y, -np.ones_like(X)], -1) @ Mw.T
    d = d / np.linalg.norm(d, axis=-1, keepdims=True)
    return -d


def smoothstep(e0, e1, x):
    t_ = np.clip((x - e0) / max(e1 - e0, 1e-9), 0.0, 1.0)
    return t_ * t_ * (3.0 - 2.0 * t_)


def silhouette(nrm, dep, fid, cam_):
    """as_90 AS90_SIL_CODE (v3) on the passes: ink = saturate(SilWidthPx * f + 0.5 - q / fwidth(q)) * curv * thick *
    (1 - skip), q = (N.V)^2, f = 1 - smoothstep(SilFadeStart, SilFadeEnd, depth), curv = smoothstep(MinSlope / 2,
    MinSlope, fwidth(N.V)), thick = 1 - smoothstep(ThinStart, ThinEnd, fwidth(N.V)), skip = the slot's SilSkipMask bit.
    fwidth = |d/dx| + |d/dy| between pixels of the same polygon (same object and polygon, depth within 3 %, normals
    within 60 deg), one-sided where the other side is not: a GPU quad only ever reads its own triangle, so a normal
    split between two polygons draws no line in Unreal (r3_preview.py compared across polygons)"""
    h_, w_ = nrm.shape[:2]
    fg = nrm[:, :, 3] > 0.5
    N = nrm[:, :, :3].astype(np.float64) * 2.0 - 1.0
    N = N / np.maximum(np.linalg.norm(N, axis=-1, keepdims=True), 1e-6)
    ndv = np.abs((N * view_dirs(cam_, w_, h_)).sum(-1))
    q = ndv * ndv
    z = dep[:, :, 0].astype(np.float64); ob = dep[:, :, 1]; pf = fid[:, :, 0]
    slot = np.clip(np.round(dep[:, :, 2] * 32.0 - 0.5), 0, 23).astype(np.int64)

    def same(a, b):
        return fg[a] & fg[b] & (np.abs(ob[a] - ob[b]) < 1e-4) & (pf[a] == pf[b]) & \
            (np.abs(z[a] - z[b]) < 0.03 * np.maximum(z[a], 1e-3)) & ((N[a] * N[b]).sum(-1) > 0.5)

    def deriv(axis, v):
        if axis == 1:
            okf = same((slice(None), slice(0, -1)), (slice(None), slice(1, None)))
            df = v[:, 1:] - v[:, :-1]
            fwd = np.full((h_, w_), np.nan); fwd[:, :-1] = np.where(okf, df, np.nan)
            bwd = np.full((h_, w_), np.nan); bwd[:, 1:] = np.where(okf, df, np.nan)
        else:
            okf = same((slice(0, -1), slice(None)), (slice(1, None), slice(None)))
            df = v[1:, :] - v[:-1, :]
            fwd = np.full((h_, w_), np.nan); fwd[:-1, :] = np.where(okf, df, np.nan)
            bwd = np.full((h_, w_), np.nan); bwd[1:, :] = np.where(okf, df, np.nan)
        return np.abs(np.nan_to_num(np.where(np.isnan(fwd), bwd, fwd), nan=0.0))
    pxd = q / np.maximum(deriv(0, q) + deriv(1, q), 1e-6)
    dn = deriv(0, ndv) + deriv(1, ndv)
    curv = smoothstep(0.5 * A.sil_min_slope, A.sil_min_slope, dn) if A.sil_min_slope > 0 else 1.0
    thick = 1.0 - smoothstep(SIL_T0, max(SIL_T1, SIL_T0 + 0.001), dn)
    skip = np.isin(slot, sorted(SIL_SKIP))
    f = np.ones_like(z) if cam_.data.type == 'ORTHO' else 1.0 - smoothstep(SIL_F0, max(SIL_F1, SIL_F0 + 0.01), z)
    ink = np.clip(A.sil_px * A.scale * f + 0.5 - pxd, 0.0, 1.0) * curv * thick * (~skip) * fg * (f > 0)
    return ink.astype(np.float32)


def lin_to_srgb(x):
    x = np.clip(x, 0.0, 1.0)
    return np.where(x <= 0.0031308, 12.92 * x, 1.055 * np.power(x, 1.0 / 2.4) - 0.055)


T.toon_world(sc, A.samples)
sc.render.use_freestyle = False
from PIL import Image
report = dict(args=vars(A), shots={})
for shot in A.shots.split(','):
    T.set_shot(sc, shot, A.scale, shots=LS.SH)
    set_shot_ink(sc.camera, sc.render.resolution_x)
    t = time.time()
    tmp = os.path.join(REND, '_tmp_%s_%s' % (shot, A.tag))
    lit = render_exr(tmp + '_lit.exr', 'lit')[:, :, :3].astype(np.float64)
    rec = dict(size=[sc.render.resolution_x, sc.render.resolution_y])
    if SIL:
        nrm = render_exr(tmp + '_nrm.exr', 'nrm')
        dep = render_exr(tmp + '_dep.exr', 'dep')
        fid = render_exr(tmp + '_fid.exr', 'fid')
        ink = silhouette(nrm, dep, fid, sc.camera)[:, :, None]
        lit = lit * (1.0 - ink) + np.asarray(INK, np.float64)[None, None, :] * ink
        rec['silhouette_ink_px'] = int((ink[:, :, 0] > 0.5).sum())
    use_pass('lit')
    img = (lin_to_srgb(lit) * 255.0 + 0.5).astype(np.uint8)
    p = os.path.join(REND, '%s_%s.jpg' % (shot, A.tag))
    Image.fromarray(img).save(p, quality=92)
    rec['seconds'] = round(time.time() - t, 1)
    report['shots'][shot] = rec
    print('rendered', shot, rec, flush=True)
json.dump(report, open(os.path.join(REND, 'preview_%s.json' % A.tag), 'w'), indent=1)
print('total', round(time.time() - T0, 1))
sys.stdout.flush()
os._exit(0)
