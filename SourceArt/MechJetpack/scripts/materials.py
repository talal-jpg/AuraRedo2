"""Bake materials: one procedural 'worn mech paint' network per kit material slot,
baked to image textures (Diff / M / R / N / AO) that Unreal reads through M_MasterMech."""
import bpy
from scene import PAL, lin

SPEC = {  # metallic, roughness, wear amount, grime amount
    'paint': (0.30, 0.58, 1.0, 1.0), 'paint2': (0.45, 0.52, 0.8, 1.0), 'metal': (0.90, 0.36, 0.5, 0.8),
    'dark': (0.15, 0.72, 0.2, 0.6), 'brass': (1.00, 0.33, 0.4, 0.6), 'glow': (0.0, 0.40, 0.0, 0.0),
}


def wear_group():
    if 'JP_Wear' in bpy.data.node_groups:
        return bpy.data.node_groups['JP_Wear']
    g = bpy.data.node_groups.new('JP_Wear', 'ShaderNodeTree')
    I = g.interface
    for n, t in (('Base', 'NodeSocketColor'), ('Metal', 'NodeSocketFloat'), ('Rough', 'NodeSocketFloat'),
                 ('Wear', 'NodeSocketFloat'), ('Grime', 'NodeSocketFloat')):
        I.new_socket(n, in_out='INPUT', socket_type=t)
    for n, t in (('Color', 'NodeSocketColor'), ('Metallic', 'NodeSocketFloat'), ('Roughness', 'NodeSocketFloat'),
                 ('Normal', 'NodeSocketVector'), ('AO', 'NodeSocketFloat')):
        I.new_socket(n, in_out='OUTPUT', socket_type=t)
    N = g.nodes
    L = g.links
    gi = N.new('NodeGroupInput')
    go = N.new('NodeGroupOutput')
    tc = N.new('ShaderNodeTexCoord')
    geo = N.new('ShaderNodeNewGeometry')
    bev = N.new('ShaderNodeBevel'); bev.samples = 8; bev.inputs['Radius'].default_value = 0.0018
    # edge mask = 1 - dot(bevel normal, geometric normal)
    dot = N.new('ShaderNodeVectorMath'); dot.operation = 'DOT_PRODUCT'
    L.new(bev.outputs['Normal'], dot.inputs[0]); L.new(geo.outputs['Normal'], dot.inputs[1])
    inv = N.new('ShaderNodeMath'); inv.operation = 'SUBTRACT'; inv.inputs[0].default_value = 1.0
    L.new(dot.outputs['Value'], inv.inputs[1])
    edge = N.new('ShaderNodeMapRange'); edge.inputs['From Min'].default_value = 0.004
    edge.inputs['From Max'].default_value = 0.05
    L.new(inv.outputs[0], edge.inputs['Value'])
    # break-up noise for the wear
    nz = N.new('ShaderNodeTexNoise'); nz.inputs['Scale'].default_value = 90.0; nz.inputs['Detail'].default_value = 8
    nz.inputs['Roughness'].default_value = 0.65
    L.new(tc.outputs['Object'], nz.inputs['Vector'])
    nzr = N.new('ShaderNodeMapRange'); nzr.inputs['From Min'].default_value = 0.35; nzr.inputs['From Max'].default_value = 0.65
    L.new(nz.outputs['Fac'], nzr.inputs['Value'])
    wm = N.new('ShaderNodeMath'); wm.operation = 'MULTIPLY'
    L.new(edge.outputs['Result'], wm.inputs[0]); L.new(nzr.outputs['Result'], wm.inputs[1])
    wm2 = N.new('ShaderNodeMath'); wm2.operation = 'MULTIPLY'; wm2.use_clamp = True
    L.new(wm.outputs[0], wm2.inputs[0]); L.new(gi.outputs['Wear'], wm2.inputs[1])
    # scratches: stretched noise, thresholded
    mp = N.new('ShaderNodeMapping'); mp.inputs['Scale'].default_value = (1.0, 1.0, 9.0)
    L.new(tc.outputs['Object'], mp.inputs['Vector'])
    sc = N.new('ShaderNodeTexNoise'); sc.inputs['Scale'].default_value = 140.0; sc.inputs['Detail'].default_value = 2
    L.new(mp.outputs['Vector'], sc.inputs['Vector'])
    scr = N.new('ShaderNodeMapRange'); scr.inputs['From Min'].default_value = 0.70; scr.inputs['From Max'].default_value = 0.76
    L.new(sc.outputs['Fac'], scr.inputs['Value'])
    scm = N.new('ShaderNodeMath'); scm.operation = 'MULTIPLY'; scm.inputs[1].default_value = 0.6
    L.new(scr.outputs['Result'], scm.inputs[0])
    wsum = N.new('ShaderNodeMath'); wsum.operation = 'MAXIMUM'
    L.new(wm2.outputs[0], wsum.inputs[0]); L.new(scm.outputs[0], wsum.inputs[1])
    wear = N.new('ShaderNodeMath'); wear.operation = 'MULTIPLY'; wear.use_clamp = True
    L.new(wsum.outputs[0], wear.inputs[0]); L.new(gi.outputs['Wear'], wear.inputs[1])
    # cavity grime from AO + downward streaks
    ao = N.new('ShaderNodeAmbientOcclusion'); ao.samples = 16; ao.inputs['Distance'].default_value = 0.025
    aor = N.new('ShaderNodeMapRange'); aor.inputs['From Min'].default_value = 0.25; aor.inputs['From Max'].default_value = 1.0
    aor.inputs['To Min'].default_value = 1.0; aor.inputs['To Max'].default_value = 0.0
    L.new(ao.outputs['AO'], aor.inputs['Value'])
    mp2 = N.new('ShaderNodeMapping'); mp2.inputs['Scale'].default_value = (14.0, 14.0, 1.2)
    L.new(tc.outputs['Object'], mp2.inputs['Vector'])
    st = N.new('ShaderNodeTexNoise'); st.inputs['Scale'].default_value = 6.0; st.inputs['Detail'].default_value = 4
    L.new(mp2.outputs['Vector'], st.inputs['Vector'])
    str_ = N.new('ShaderNodeMapRange'); str_.inputs['From Min'].default_value = 0.45; str_.inputs['From Max'].default_value = 0.8
    str_.inputs['To Max'].default_value = 0.35
    L.new(st.outputs['Fac'], str_.inputs['Value'])
    gsum = N.new('ShaderNodeMath'); gsum.operation = 'ADD'; gsum.use_clamp = True
    L.new(aor.outputs['Result'], gsum.inputs[0]); L.new(str_.outputs['Result'], gsum.inputs[1])
    grime = N.new('ShaderNodeMath'); grime.operation = 'MULTIPLY'; grime.use_clamp = True
    L.new(gsum.outputs[0], grime.inputs[0]); L.new(gi.outputs['Grime'], grime.inputs[1])
    # large mottling on the paint
    mot = N.new('ShaderNodeTexNoise'); mot.inputs['Scale'].default_value = 7.0; mot.inputs['Detail'].default_value = 3
    L.new(tc.outputs['Object'], mot.inputs['Vector'])
    motr = N.new('ShaderNodeMapRange'); motr.inputs['To Min'].default_value = 0.82; motr.inputs['To Max'].default_value = 1.15
    L.new(mot.outputs['Fac'], motr.inputs['Value'])
    base = N.new('ShaderNodeMixRGB'); base.blend_type = 'MULTIPLY'; base.inputs['Fac'].default_value = 1.0
    L.new(gi.outputs['Base'], base.inputs[1]); L.new(motr.outputs['Result'], base.inputs[2])
    worn = N.new('ShaderNodeMixRGB'); worn.blend_type = 'MIX'
    worn.inputs[2].default_value = (0.32, 0.34, 0.34, 1)      # bare steel showing through
    L.new(wear.outputs[0], worn.inputs['Fac']); L.new(base.outputs[0], worn.inputs[1])
    dirty = N.new('ShaderNodeMixRGB'); dirty.blend_type = 'MIX'
    dirty.inputs[2].default_value = (0.012, 0.014, 0.012, 1)  # oily grime
    gr2 = N.new('ShaderNodeMath'); gr2.operation = 'MULTIPLY'; gr2.inputs[1].default_value = 0.7
    L.new(grime.outputs[0], gr2.inputs[0])
    L.new(gr2.outputs[0], dirty.inputs['Fac']); L.new(worn.outputs[0], dirty.inputs[1])
    L.new(dirty.outputs[0], go.inputs['Color'])
    # metallic / roughness
    met = N.new('ShaderNodeMapRange'); met.inputs['To Max'].default_value = 1.0
    L.new(wear.outputs[0], met.inputs['Value']); L.new(gi.outputs['Metal'], met.inputs['To Min'])
    L.new(met.outputs['Result'], go.inputs['Metallic'])
    r1 = N.new('ShaderNodeMapRange'); r1.inputs['To Max'].default_value = 0.30
    L.new(wear.outputs[0], r1.inputs['Value']); L.new(gi.outputs['Rough'], r1.inputs['To Min'])
    r2 = N.new('ShaderNodeMath'); r2.operation = 'MULTIPLY_ADD'; r2.inputs[1].default_value = 0.25; r2.use_clamp = True
    L.new(grime.outputs[0], r2.inputs[0]); L.new(r1.outputs['Result'], r2.inputs[2])
    L.new(r2.outputs[0], go.inputs['Roughness'])
    # normal: rounded edges (bevel) + fine surface bump + scratch bump
    bn = N.new('ShaderNodeTexNoise'); bn.inputs['Scale'].default_value = 260.0; bn.inputs['Detail'].default_value = 6
    L.new(tc.outputs['Object'], bn.inputs['Vector'])
    hsum = N.new('ShaderNodeMath'); hsum.operation = 'MULTIPLY_ADD'; hsum.inputs[1].default_value = -0.6
    L.new(scr.outputs['Result'], hsum.inputs[0]); L.new(bn.outputs['Fac'], hsum.inputs[2])
    bump = N.new('ShaderNodeBump'); bump.inputs['Strength'].default_value = 0.08; bump.inputs['Distance'].default_value = 0.0004
    L.new(hsum.outputs[0], bump.inputs['Height']); L.new(bev.outputs['Normal'], bump.inputs['Normal'])
    L.new(bump.outputs['Normal'], go.inputs['Normal'])
    L.new(ao.outputs['AO'], go.inputs['AO'])
    return g


def bake_mats():
    """One material per kit slot with the wear group, a Principled BSDF and an Emission for EMIT bakes."""
    g = wear_group()
    out = {}
    for k, c in PAL.items():
        m = bpy.data.materials.new('BK_' + k)
        m.use_nodes = True
        nt = m.node_tree
        N, L = nt.nodes, nt.links
        b = N['Principled BSDF']
        gn = N.new('ShaderNodeGroup'); gn.node_tree = g; gn.name = 'wear'
        gn.inputs['Base'].default_value = lin(c)
        mt, rg, wr, gm = SPEC[k]
        gn.inputs['Metal'].default_value = mt
        gn.inputs['Rough'].default_value = rg
        gn.inputs['Wear'].default_value = wr
        gn.inputs['Grime'].default_value = gm
        L.new(gn.outputs['Color'], b.inputs['Base Color'])
        L.new(gn.outputs['Metallic'], b.inputs['Metallic'])
        L.new(gn.outputs['Roughness'], b.inputs['Roughness'])
        L.new(gn.outputs['Normal'], b.inputs['Normal'])
        if k == 'glow':
            b.inputs['Emission Color'].default_value = lin(c)
            b.inputs['Emission Strength'].default_value = 10.0
        em = N.new('ShaderNodeEmission'); em.name = 'bake_emit'
        img = N.new('ShaderNodeTexImage'); img.name = 'bake_target'
        N.active = img
        out[k] = m
    return out


def set_pass(mats, which, image):
    """which: color | metal | rough | ao | normal | shade (normal render)."""
    for m in mats.values():
        nt = m.node_tree
        N, L = nt.nodes, nt.links
        o = N['Material Output']
        b = N['Principled BSDF']
        em = N['bake_emit']
        gn = N['wear']
        img = N['bake_target']
        img.image = image
        N.active = img
        for l in list(em.inputs['Color'].links):
            L.remove(l)
        if which == 'shade' or which == 'normal':
            L.new(b.outputs[0], o.inputs['Surface'])
            continue
        src = {'color': gn.outputs['Color'], 'metal': gn.outputs['Metallic'], 'rough': gn.outputs['Roughness'],
               'ao': gn.outputs['AO']}[which]
        L.new(src, em.inputs['Color'])
        L.new(em.outputs[0], o.inputs['Surface'])
