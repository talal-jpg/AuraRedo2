# Airship ink look - colours, settings and shader code that paint and light the airship like the mech.
#
# Plain Python without imports, because the paint script, the offline preview (OpenGL) and the Unreal Editor
# (ue_airship_ink.py) all read it. The shader pieces in CODE are the bodies of Custom nodes. They only use what HLSL and
# GLSL have in common (the preview compiles the very same text), so keep them free of C style casts and matrices.

# ---------------------------------------------------------------------------------------------------------------------
# Colour zones. Every face of the ship already carries a palette slot (0 to 23) in its second UV set, made for M_AirshipR3.
# Here each slot belongs to a zone, and a zone has four painted tones instead of one flat colour.
SLOT_NAMES = ("paint_yellow", "paint_ochre", "paint_orange", "rust_red", "rust_dark", "dark_metal", "machinery", "steel", "copper", "brass", "bolt",
              "wood", "hull_paint", "deck", "recess", "glass", "keel_block", "prop_wood", "prop_metal", "prop_gun", "lamps", "spare", "spare", "spare")
SLOT_ZONE = ("hull", "hull2", "fan", "plate", "plate2", "frame", "machine", "steel", "pipe", "brass", "steel",
             "wood", "hull", "deck", "machine", "glow", "plate", "wood", "frame", "machine", "glow", "hull", "hull", "hull")
ZONES = ("hull", "hull2", "plate", "plate2", "fan", "frame", "machine", "steel", "pipe", "brass", "wood", "deck", "glow")
TONES = ("Shadow", "Mid", "Light", "High")

# The three looks, as their colours should appear ON SCREEN: shadow, middle, light, highlight. The matching material
# parameters are in airship_ink_colors.json, solved with airship_ink_preview.py --solve.
LOOKS = {
    # the winner: the ship keeps its own colours and gets the mech's paint and light
    "yellow_rust": dict(
        hull=("#46220f", "#8a5615", "#dda526", "#ecd369"), hull2=("#3c1d0f", "#714213", "#c08420", "#e6c05c"), plate=("#331315", "#66251a", "#a4432a", "#e0906a"),
        plate2=("#280f12", "#4c1c16", "#7e3223", "#c97a58"), fan=("#431a0e", "#8c3e11", "#d8701f", "#efae68"), frame=("#0e0c13", "#26222f", "#4a4556", "#a39eac"),
        machine=("#110f18", "#2e2b39", "#5a5666", "#b5b1bf"), steel=("#1c1a26", "#585566", "#a5a3b0", "#f3f1f6"), pipe=("#2a110c", "#703119", "#b8683a", "#eab488"),
        brass=("#33190a", "#8f5715", "#dc9c30", "#efd47e"), wood=("#251710", "#5a3b22", "#96703e", "#dcc28a"), deck=("#14131b", "#2d2c38", "#535162", "#918fa0"),
        glow=("#1a4c9c", "#2f7fe0", "#7cc4ff", "#e6fbff"), ink="#08060a", rim="#3f86c4"),
    # the mech's own colours: yellow-green armour, dark teal plates, black machinery
    "mech_paint": dict(
        hull=("#28310c", "#56650f", "#a5ae18", "#d2d968"), hull2=("#1f290c", "#404f0f", "#7f8b17", "#c3cc58"), plate=("#0d2628", "#1f4d49", "#3f8871", "#8fcfae"),
        plate2=("#0b1f27", "#183c41", "#2c625d", "#7ab8a4"), fan=("#2a320c", "#5d670f", "#b0b01a", "#d8d968"), frame=("#0a0f18", "#1a2433", "#36445a", "#8a99ae"),
        machine=("#0c121f", "#232f45", "#4b5b78", "#9fb0ca"), steel=("#161d2b", "#4a5772", "#9aa7bd", "#eef4ff"), pipe=("#0e1218", "#262e38", "#4b5763", "#9dabb7"),
        brass=("#2f180a", "#8a5414", "#d8962a", "#ecd07a"), wood=("#211a12", "#4c3c25", "#86703f", "#d6c388"), deck=("#0f151d", "#222d38", "#435260", "#8093a0"),
        glow=("#1a4c9c", "#2f7fe0", "#7cc4ff", "#e6fbff"), ink="#05070c", rim="#3f86c4"),
    # the mech's shields: clean dark teal and slate, yellow fans, amber pipes
    "shield_plates": dict(
        hull=("#0d272c", "#1f4d4e", "#3f8a82", "#a5d6c4"), hull2=("#0f2e32", "#255a55", "#4a9484", "#b0dfca"), plate=("#111926", "#27364a", "#4d627c", "#a9bccd"),
        plate2=("#0e141f", "#1f2b3c", "#3d4f64", "#9aaec0"), fan=("#2c300b", "#666611", "#b4ad1b", "#dcd768"), frame=("#080c12", "#161f2a", "#2e3c4b", "#7f8f9b"),
        machine=("#0c121f", "#232f45", "#4b5b78", "#9fb0ca"), steel=("#161d2b", "#4a5772", "#9aa7bd", "#eef4ff"), pipe=("#33190a", "#84500f", "#d8962a", "#ecd07a"),
        brass=("#2c300b", "#6b690f", "#c0b71c", "#e0da68"), wood=("#211a12", "#4c3c25", "#86703f", "#d6c388"), deck=("#0d1518", "#1f2d31", "#3d4f54", "#7b9094"),
        glow=("#1a4c9c", "#2f7fe0", "#7cc4ff", "#e6fbff"), ink="#04070b", rim="#3f86c4"),
}
WINNER = "yellow_rust"
# What differs between the looks apart from the colours: the winner is more worn, the shields have cleaner plates.
OWN = {
    "yellow_rust": {"ChipSize": 0.07, "EdgeWidth": 0.46},
    "mech_paint": {},
    "shield_plates": {"CutAmount": 0.35, "BlockAmount": 0.40, "EdgeWidth": 0.50},
}


def parameter_name(zone, tone):
    """'hull', 'Light' -> 'Hull_Light'"""
    return "%s_%s" % (zone[0].upper() + zone[1:], tone)


def color_names():
    """Every colour parameter: (name, zone, tone number), then the two single ones with None."""
    return [(parameter_name(z, t), z, i) for z in ZONES for i, t in enumerate(TONES)] + [("InkColor", "ink", None), ("RimColor", "rim", None)]


# ---------------------------------------------------------------------------------------------------------------------
# Settings: name, value, group, what it does. Lengths in cm. Widths in Px count in pixels of a picture 1080 pixels high.
SCALARS = (
    ("LightWrap", 0.30, "Light", "how far the light reaches around to the side away from the moon"),
    ("SkyFill", 0.30, "Light", "light from the sky: lifts what faces up out of the shadow, whatever the moon does"),
    ("BounceFill", 0.42, "Light", "light that comes back from the ice below: how readable the ship is from the ground"),
    ("SkyShade", 0.80, "Light", "how dark parts get that see little sky"),
    ("BandShadow", 0.17, "Light", "light level where shadow turns into the middle tone"),
    ("BandLight", 0.46, "Light", "light level where the middle tone turns into the light tone"),
    ("BandHigh", 0.80, "Light", "light level where the light tone turns into the highlight"),
    ("BandSoft", 0.018, "Light", "softness of those three borders"),
    ("HighAmount", 0.40, "Light", "strength of the highlight tone"),
    ("BrushAmount", 0.16, "Light", "how much the brush strokes break up the borders"),
    ("BlockAmount", 0.55, "Light", "how much neighbouring blocks differ: 0 = even light, higher = more of the mech's patchwork"),
    ("CutAmount", 1.0, "Paint", "the angular dark cuts and slots of the mech's armour"),
    ("ToneAmount", 0.35, "Paint", "brightness difference between blocks"),
    ("StrokeAmount", 0.55, "Paint", "dry brush strokes"),
    ("EdgeAmount", 0.95, "Paint", "worn, light brush strokes along the edges"),
    ("EdgeWidth", 0.42, "Paint", "how wide those strokes are, as a share of what the texture holds (0 to 1)"),
    ("ChipAmount", 0.9, "Paint", "paint chips, deck seams and grip bars"),
    ("ChipSize", 0.0, "Paint", "larger = more and bigger chips"),
    ("GapInk", 0.90, "Paint", "how black gaps between parts get"),
    ("GapStart", 0.50, "Paint", "openness below which a gap starts to turn black"),
    ("GapEnd", 0.30, "Paint", "openness below which it is black"),
    ("DeepShade", 0.75, "Paint", "how black surfaces get that see neither the moon nor the sky"),
    ("SkyRimAmount", 0.55, "Light", "cold sky light where a shaded surface turns away"),
    ("StripAmount", 1.0, "Glow", "the blue light strips along the hull, the gantry and the deck: 0 = none"),
    ("GlowAmount", 1.0, "Glow", "brightness of the strips, portholes, lamps and nozzles: above 1 they bloom"),
    ("InkDistMax", 12.0, "Ink", "cm from a line at which the ink texture is white: set by the bake of the ink textures, don't tune"),
    ("InkDistNeg", 2.0, "Ink", "cm behind a line at which it is black: set by that bake, don't tune"),
    ("InkPxNear", 4.0, "Ink", "width of the drawn lines close by, in pixels at 1080p"),
    ("InkPxFar", 1.7, "Ink", "and far away"),
    ("InkFarStart", 1500.0, "Ink", "distance where the lines start to thin"),
    ("InkFarEnd", 11000.0, "Ink", "and where they are thinnest"),
    ("InkMinHalfWidth", 0.3, "Ink", "thinnest half line on the surface"),
    ("InkMaxHalfWidth", 5.0, "Ink", "thickest half line on the surface"),
    ("SilWidthPx", 3.2, "Ink", "outline where a round surface turns away, in pixels at 1080p"),
    ("SilFadeStart", 9000.0, "Ink", "distance where that outline starts to fade"),
    ("SilFadeEnd", 20000.0, "Ink", "and where it is gone"),
    ("SilMinSlope", 0.02, "Ink", "no outline where the surface turns away more slowly than this: large, nearly flat areas seen edge-on"),
    ("SilThinStart", 0.35, "Ink", "no outline on parts only a few pixels thick: from here"),
    ("SilThinEnd", 0.60, "Ink", "to here"),
    ("SilSkipMask", 896.0, "Ink", "palette slots without that outline, one bit each: 896 = steel, copper and brass, the thin rails and pipes"),
    ("LitMix", 0.35, "Look", "share of the level's own light (shadows, muzzle flashes, lanterns)"),
    ("ShadeLift", 0.95, "Look", "share of the painted colour that holds in any light"),
    ("LiftSat", 1.4, "Look", "saturation of that share"),
    ("LiftLock", 1.0, "Look", "1 = that share looks the same whatever the exposure of the level"),
    ("Roughness", 0.9, "Look", ""),
    ("Specular", 0.3, "Look", ""),
)

# ---------------------------------------------------------------------------------------------------------------------
# Shader code. name: (return type, inputs, body). The types are for the preview and the checks; in Unreal inputs are untyped.
#
# Textures, one set per page (hull, hull detail, moving parts, props):
#   Ink    R distance to the nearest drawn line, G rivet heads                         (T_AirshipR3_*, as they are)
#   Paint  R brush strokes, G tone of the block, B chips, seams and grip bars (0.5 = edge), A worn edges
#   Light  RG normal of the light block, B angular dark cuts (0.5 = edge)
#   Shade  R openness of gaps, G share of the sky a point sees, B openness within 3 m, A light strips (0.5 = edge)
F1, F2, F3, F4 = "float", "float2", "float3", "float4"

_ZONE = "float i = clamp(round(Slot), 0.0, 23.0);\nfloat z = 0.0;\n" + "".join(
    "z = (i == %d.0) ? %d.0 : z;\n" % (i, ZONES.index(z)) for i, z in enumerate(SLOT_ZONE) if ZONES.index(z)) + "return z;"
_PICK = "float i = clamp(round(Zone), 0.0, %d.0);\nfloat3 c = C0;\n" % (len(ZONES) - 1) + "".join(
    "c = (i == %d.0) ? C%d : c;\n" % (k, k) for k in range(1, len(ZONES))) + "return c;"
_SETTINGS = [(s[0], F1) for s in SCALARS]


def _settings(*names):
    return [s for s in _SETTINGS if s[0] in names]


CODE = {
    # palette slot -> colour zone, and one of the zones' colours
    "ShipZone": (F1, [("Slot", F1)], _ZONE),
    "ShipPick": (F3, [("Zone", F1)] + [("C%d" % k, F3) for k in range(len(ZONES))], _PICK),

    # normal of the light block, in tangent space
    "ShipNormal": (F3, [("Light", F4)], """
float2 m = Light.rg * 2.0 - float2(1.0, 1.0);
return float3(m.x, m.y, sqrt(max(1.0 - dot(m, m), 0.04)));"""),

    # direction to the main light; a level without one gets a fixed light from above
    "InkLight": (F3, [("Main", F3), ("Fallback", F3)], """
float len = length(Main);
return len > 0.1 ? Main / len : normalize(Fallback);"""),

    # the painted and lit surface
    "ShipSurface": (F3, [("Zone", F1), ("Paint", F4), ("Light", F4), ("Shade", F4), ("N", F3), ("V", F3), ("L", F3), ("C0", F3), ("C1", F3), ("C2", F3),
                         ("C3", F3), ("Glow_Mid", F3), ("Glow_Light", F3), ("Glow_High", F3), ("InkColor", F3), ("RimColor", F3)] + _settings(
        "LightWrap", "SkyFill", "BounceFill", "SkyShade", "BandShadow", "BandLight", "BandHigh", "BandSoft", "HighAmount", "BrushAmount", "BlockAmount",
        "CutAmount", "ToneAmount", "StrokeAmount", "EdgeAmount", "EdgeWidth", "ChipAmount", "ChipSize", "GapInk", "GapStart", "GapEnd", "DeepShade",
        "SkyRimAmount", "StripAmount", "GlowAmount"), """
float3 n = normalize(N);
float3 v = normalize(V);
float3 l = L;
// lamps, portholes and nozzles: flat rings
float f = abs(dot(n, v));
float3 lamp = lerp(lerp(C1, C2, smoothstep(0.40, 0.44, f)), C3, smoothstep(0.78, 0.82, f)) * GlowAmount;

float strk = Paint.r;
float tone = Paint.g - 0.5;
float ao = Shade.r;
float sky = Shade.g;
float wide = Shade.b;

// light in hard bands on simple blocks: the moon, the sky, and what the ice below sends back
float ndl = dot(n, l);
float key = saturate((ndl + LightWrap) / (1.0 + LightWrap)) * lerp(1.0, smoothstep(0.05, 0.50, sky), SkyShade);
float fill = SkyFill * smoothstep(-0.30, 0.80, n.z) * smoothstep(0.05, 0.60, sky);
float3 under = normalize(float3(-l.x, -l.y, -0.70));
float bounce = BounceFill * (0.64 + 0.36 * smoothstep(0.15, 0.90, dot(n, under))) * smoothstep(0.10, 0.55, wide);
float k = max(key, max(fill, bounce));
k = k + ((strk - 0.5) * BrushAmount + tone * BlockAmount) * saturate(k * 3.0 + 0.10);
k = k * (1.0 - 0.62 * CutAmount * smoothstep(0.47, 0.53, Light.b));
float b1 = smoothstep(BandShadow - BandSoft, BandShadow + BandSoft, k);
float b2 = smoothstep(BandLight - BandSoft, BandLight + BandSoft, k);
float b3 = smoothstep(BandHigh - BandSoft, BandHigh + BandSoft, k);
float3 c = lerp(lerp(lerp(C0, C1, b1), C2, b2), C3, HighAmount * b3);

// blocks that see neither the moon nor the sky fall to ink
float deep = (1.0 - smoothstep(0.02, 0.06, k + tone * 0.10)) * (1.0 - smoothstep(0.15, 0.55, wide * 0.5 + sky * 0.5 + tone * 0.3));
c = lerp(c, InkColor, DeepShade * deep);

// dry brush: the neighbouring tone dragged across the block
float dry = smoothstep(0.575, 0.60, strk) * b1;
c = lerp(c, lerp(C2, C3, 0.35 * b2), 0.45 * dry * StrokeAmount);
dry = (1.0 - smoothstep(0.37, 0.395, strk)) * b2;
c = lerp(c, C1, 0.65 * dry * StrokeAmount);
c = c * (1.0 + tone * ToneAmount);

// gaps
float gap = 0.72 * (1.0 - smoothstep(GapStart - 0.05, GapStart + 0.05, ao + (strk - 0.5) * 0.25)) + 0.28 * (1.0 - smoothstep(GapEnd - 0.05, GapEnd + 0.05, ao));
c = lerp(c, InkColor, GapInk * gap);

// a cold rim of sky light on the shaded side
float turned = 1.0 - f + (strk - 0.5) * 0.3;
float rim = smoothstep(0.76, 0.80, turned) * smoothstep(-0.5, -0.2, n.z) * (1.0 - smoothstep(0.10, 0.45, ndl)) * smoothstep(0.0, 0.4, sky);
c = lerp(c, lerp(RimColor, C2, 0.45), 0.6 * rim * (1.0 - b2) * (1.0 - gap) * SkyRimAmount);

// worn edges, chips
float edge = smoothstep(0.93 - EdgeWidth, 1.05 - EdgeWidth, Paint.a) * smoothstep(0.40, 0.44, strk) * smoothstep(0.35, 0.65, ao);
c = lerp(c, lerp(C2, C3, b1), saturate(0.9 * edge * (0.25 + 0.75 * b1) * EdgeAmount));
c = lerp(c, lerp(InkColor, C0, 0.35), 0.9 * smoothstep(0.50 - ChipSize, 0.56 - ChipSize, Paint.b) * ChipAmount);

// light strips with a halo
c = lerp(c, Glow_Mid * GlowAmount, StripAmount * smoothstep(0.24, 0.30, Shade.a));
c = lerp(c, lerp(Glow_Light, Glow_High, smoothstep(0.62, 0.70, Shade.a)) * GlowAmount, StripAmount * smoothstep(0.46, 0.54, Shade.a));
return lerp(c, lamp, step(%d.5, Zone));""" % (ZONES.index("glow") - 1)),

    # rivet heads, drawn lines and the outline of round parts. The lines take a fixed share of the screen
    "ShipInk": (F3, [("Color", F3), ("Slot", F1), ("Zone", F1), ("Ink", F1), ("Dots", F1), ("Strokes", F1), ("N", F3), ("Round", F3), ("V", F3), ("L", F3),
                     ("Steel_Mid", F3), ("Steel_Light", F3), ("InkColor", F3), ("PixelDepth", F1), ("TanHalfFov", F2), ("ViewSize", F2)] + _settings(
        "InkDistMax", "InkDistNeg", "InkPxNear", "InkPxFar", "InkFarStart", "InkFarEnd", "InkMinHalfWidth", "InkMaxHalfWidth", "SilWidthPx",
        "SilFadeStart", "SilFadeEnd", "SilMinSlope", "SilThinStart", "SilThinEnd", "SilSkipMask"), """
float3 c = lerp(Color, lerp(Steel_Mid, Steel_Light, smoothstep(0.1, 0.3, dot(normalize(N), L))), saturate(Dots) * (1.0 - step(%d.5, Zone)));

// px is what a pixel covers on the surface (cm), size how many pixels one pixel at 1080p is
float px = PixelDepth * 2.0 * TanHalfFov.x / max(ViewSize.x, 1.0);
float size = ViewSize.y / 1080.0;
float far = saturate((PixelDepth - InkFarStart) / max(InkFarEnd - InkFarStart, 1.0));
float w = clamp(0.5 * lerp(InkPxNear, InkPxFar, far) * px * size, InkMinHalfWidth, InkMaxHalfWidth) * (0.80 + 0.40 * Strokes);
float aa = 0.5 * px;
w = min(w, InkDistMax - aa);
float d = Ink * (InkDistMax + InkDistNeg) - InkDistNeg;
float ln = (1.0 - smoothstep(w - aa, w + aa, d)) * step(Ink, 0.996);

// outline from the smooth normal: (N.V)^2 over its change per pixel is the distance to the silhouette in pixels
float ndv = abs(dot(normalize(Round), normalize(V)));
float q = ndv * ndv;
float pxd = q / max(fwidth(q), 0.000001);
float dn = fwidth(ndv) * size;
float fade = 1.0 - smoothstep(SilFadeStart, max(SilFadeEnd, SilFadeStart + 1.0), PixelDepth);
float skip = frac(floor(SilSkipMask / exp2(round(Slot))) * 0.5) * 2.0;
float sil = saturate(SilWidthPx * size * fade + 0.5 - pxd) * smoothstep(0.5 * SilMinSlope, SilMinSlope, dn)
          * (1.0 - smoothstep(SilThinStart, max(SilThinEnd, SilThinStart + 0.001), dn)) * step(0.001, fade) * (1.0 - skip);
return lerp(c, InkColor, saturate(max(ln, sil)));""" % (ZONES.index("glow") - 1)),

    # the part of the colour that holds in any light (emissive, before EyeAdaptationInverse); from M_AirshipR3
    "InkLift": (F3, [("C", F3), ("LiftSat", F1), ("ShadeLift", F1)], """
float y = dot(C, float3(0.2126, 0.7152, 0.0722));
return max(float3(y, y, y) + (C - float3(y, y, y)) * LiftSat, float3(0.0, 0.0, 0.0)) * ShadeLift;"""),
}
