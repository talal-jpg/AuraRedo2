# Enemy ink look - colours, settings and shader code of the comic look shared by the sentinels and the Burrower.
#
# Plain Python without imports, because three very different programs read it: the texture bake (Blender's Python), the
# offline preview (OpenGL) and the Unreal Editor (ue_enemy_ink.py builds the materials from it).
#
# The shader pieces in CODE are the bodies of Custom nodes. They only use what HLSL and GLSL have in common (the preview
# compiles the very same text), so keep them free of C style casts, matrices and scalar-to-vector assignments.

# ---------------------------------------------------------------------------------------------------------------------
# Material zones. The number is stored per triangle in the second UV set (U = zone, V = a random value per part).
ZONES = ("armor", "armor2", "accent", "muscle", "steel", "rubber", "dark", "bolt", "glow", "quilt", "bone", "brass")
ZONE_INDEX = {name: i for i, name in enumerate(ZONES)}

# The approved picture's colours, as they should look ON SCREEN: shadow, middle, light, highlight.
TONES = ("Shadow", "Mid", "Light", "High")
SCREEN_COLORS = {
    "armor": ("#20071a", "#6e1228", "#c43431", "#ffb692"),   # crimson plates
    "armor2": ("#130d28", "#2c224e", "#5c4c8a", "#c4b6ee"),  # violet plates
    "accent": ("#3a1a12", "#9c4d17", "#e8992e", "#ffe9a0"),  # amber
    "muscle": ("#0d0a20", "#231c44", "#49407a", "#a7a3e0"),
    "steel": ("#1a1c33", "#4b5272", "#98a3c0", "#f1f6ff"),
    "rubber": ("#0b0a18", "#1c1a30", "#3a3757", "#8f8cbd"),
    "dark": ("#07060f", "#120e22", "#251e3e", "#6a60a0"),
    "bolt": ("#2a1a18", "#8a5a2c", "#e0b05c", "#fff2c0"),
    "glow": ("#5a0410", "#e0102a", "#ff5a3c", "#fff0c8"),
    "quilt": ("#0c0a24", "#1f1b4a", "#3f3a86", "#a9b4ff"),
    "bone": ("#3a2530", "#9c7a6e", "#ecd9b4", "#fffbe8"),
    "brass": ("#33190f", "#94521a", "#e8a33a", "#fff0b0"),
}
SCREEN_EXTRA = {"InkColor": "#07060f", "SkyRimColor": "#79c6f2", "SnowLitColor": "#f3f8ff", "SnowShadeColor": "#7fa6da",
                "CrackColor": "#ff6a3a", "CrackHaloColor": "#a00f24", "HeatColor": "#b81226"}

# The same colours as linear material parameters. The match level (StartupMap) has a blue moon and strong colour grading,
# so a colour typed in as is comes out wrong on screen. These were solved with enemy_ink_preview.py --solve, whose copy of
# Unreal's tone curve and of that level's grading was checked against screenshots of the airship.
ZONE_COLORS = {
    "armor": ((0.0365, 0.0033, 0.0053), (0.1727, 0.0097, 0.0365), (0.4963, 0.1161, 0.1065), (1.4115, 0.3258, 0.2319)),
    "armor2": ((0.0223, 0.0113, 0.0248), (0.0630, 0.0546, 0.0987), (0.1577, 0.1330, 0.2298), (0.4431, 0.3134, 1.1779)),
    "accent": ((0.0780, 0.0372, 0.0161), (0.2825, 0.1280, 0.0085), (0.7575, 0.2704, 0.0944), (2.1280, 0.9584, 0.1162)),
    "muscle": ((0.0154, 0.0048, 0.0117), (0.0479, 0.0420, 0.0779), (0.1219, 0.1095, 0.1900), (0.3266, 0.2896, 0.7705)),
    "steel": ((0.0360, 0.0371, 0.0510), (0.1316, 0.1391, 0.1819), (0.2921, 0.3180, 0.4381), (1.6745, 1.8480, 4.0000)),
    "rubber": ((0.0143, 0.0051, 0.0005), (0.0369, 0.0337, 0.0458), (0.0935, 0.0896, 0.1252), (0.2739, 0.2592, 0.4195)),
    "dark": ((0.0188, 0.0126, 0.0000), (0.0214, 0.0116, 0.0172), (0.0504, 0.0440, 0.0704), (0.1906, 0.1712, 0.2949)),
    "bolt": ((0.0546, 0.0346, 0.0189), (0.2633, 0.1616, 0.0983), (0.6881, 0.3382, 0.1471), (2.7383, 1.4345, 0.4788)),
    "glow": ((0.1377, 0.0224, 0.0014), (1.1768, 0.0082, 0.1023), (1.3808, 0.1099, 0.0455), (2.7469, 1.3536, 0.5311)),
    "quilt": ((0.0148, 0.0055, 0.0170), (0.0440, 0.0415, 0.0863), (0.1070, 0.1012, 0.2117), (0.1989, 0.0084, 2.7331)),
    "bone": ((0.0826, 0.0579, 0.0619), (0.3218, 0.2236, 0.1946), (1.0517, 0.6548, 0.3480), (4.0000, 2.8309, 1.1199)),
    "brass": ((0.0669, 0.0345, 0.0004), (0.2546, 0.1317, 0.0103), (0.7675, 0.2940, 0.1102), (2.4693, 1.2560, 0.0959)),
}
EXTRA_COLORS = {"InkColor": (0.0188, 0.0126, 0.0000), "SkyRimColor": (0.1324, 0.3868, 1.4135),
                "SnowLitColor": (1.8634, 2.1619, 4.0000), "SnowShadeColor": (0.2236, 0.3108, 0.6753),
                "CrackColor": (1.2767, 0.1393, 0.0427), "CrackHaloColor": (0.3359, 0.0075, 0.0585),
                "HeatColor": (0.4268, 0.0095, 0.0677)}


def parameter_name(zone, tone):
    """'armor', 'Light' -> 'Armor_Light'"""
    return "%s_%s" % (zone[0].upper() + zone[1:], tone)


# ---------------------------------------------------------------------------------------------------------------------
# Settings: name, default (sentinel head), Burrower value or None for the same, group, what it does. Lengths in cm. Line widths
# (...Px) count in pixels of a picture 1080 pixels high: a line takes the same share of the screen at every resolution.
SCALARS = (
    ("LightWrap", 0.40, None, "Light", "how far the light reaches around to the side away from the moon"),
    ("SkyFill", 0.34, None, "Light", "light from the sky: lifts what faces up out of the shadow, whatever the moon does"),
    ("BandShadow", 0.16, None, "Light", "light level where shadow turns into the middle tone"),
    ("BandLight", 0.52, None, "Light", "light level where the middle tone turns into the light tone"),
    ("BrushAmount", 1.0, None, "Light", "how much the brush strokes break up those borders"),
    ("SkyShade", 0.75, None, "Light", "how dark the parts under the body get"),
    ("SkyRimAmount", 0.6, None, "Light", "strength of the cold sky light on the side away from the moon"),
    ("HighlightAmount", 0.85, None, "Light", "strength of the hard highlights"),
    ("EdgeAmount", 1.0, None, "Paint", "worn, light brush strokes along the edges"),
    ("EdgeWidth", 0.38, None, "Paint", "how wide those strokes are, as a share of what the texture holds (0 to 1)"),
    ("StrokeAmount", 1.0, None, "Paint", "dry brush strokes across the plates"),
    ("ChipAmount", 1.0, None, "Paint", "paint chips"),
    ("ToneAmount", 1.0, None, "Paint", "brightness difference between parts"),
    ("GapInk", 0.78, None, "Paint", "how black deep gaps get"),
    ("CrackGlow", 1.0, 1.35, "Paint", "brightness of the glowing cracks"),
    ("HeatAmount", 0.55, 1.0, "Paint", "red heat in the deep gaps of the dark core: between the rotor's teeth, around the eyes"),
    ("CrackDark", 1.0, 0.0, "Paint", "cracks on the dark core too (1) or only on the quilted hide (0)"),
    ("SnowAmount", 1.0, None, "Snow", "0 = no snow"),
    ("SnowLine", 1.04, 0.80, "Snow", "lower = more snow on top"),
    ("InkDistMax", 1.19, 4.2, "Ink", "cm from a line at which the Ink texture is white: set by the bake, don't tune"),
    ("InkDistNeg", 0.255, 0.9, "Ink", "cm behind a line at which it is black: set by the bake, don't tune"),
    ("InkPxNear", 4.8, 6.0, "Ink", "width of the drawn lines close by, in pixels at 1080p"),
    ("InkPxFar", 1.2, 1.45, "Ink", "and far away"),
    ("InkFarStart", 1000.0, 3000.0, "Ink", "distance where the lines start to thin"),
    ("InkFarEnd", 4000.0, 12000.0, "Ink", "and where they are thinnest"),
    ("InkMinHalfWidth", 0.20, 0.95, "Ink", "thinnest half line on the surface: thinner than a texel of the Ink texture it breaks up into dashes"),
    ("InkMaxHalfWidth", 0.42, 1.4, "Ink", "thickest half line on the surface: keeps a far creature from turning black"),
    ("InkOpacity", 1.0, None, "Ink", ""),
    ("SilWidthPx", 1.6, 1.9, "Ink", "outline of hoses and muscles, in pixels at 1080p"),
    ("SilFadeStart", 1500.0, 6000.0, "Ink", "distance where that outline starts to fade"),
    ("SilFadeEnd", 4000.0, 12000.0, "Ink", "and where it is gone"),
    ("LitMix", 0.35, None, "Look", "share of the level's own light (shadows, muzzle flashes, lanterns)"),
    ("ShadeLift", 0.95, None, "Look", "share of the painted colour that holds in any light"),
    ("LiftSat", 1.4, None, "Look", ""),
    ("LiftLock", 1.0, None, "Look", ""),
    ("Roughness", 0.9, None, "Look", ""),
    ("Specular", 0.3, None, "Look", ""),
)

# The outline shell's own material: a slightly larger, inside-out copy of the body, drawn in flat ink.
SHELL_SCALARS = (
    ("ShellPx", 4.8, 5.4, "Outline", "width of the outer line, in pixels at 1080p"),
    ("ShellBuilt", 0.45, 1.6, "Outline", "cm the shell was modelled outside the body: set by the build, don't tune"),
    ("ShellMax", 2.2, 9.0, "Outline", "never wider than this (cm)"),
    ("ShellFadeStart", 2500.0, 9000.0, "Outline", "distance where the line starts to thin"),
    ("ShellFadeEnd", 7000.0, 25000.0, "Outline", "and where it is back to the modelled width"),
)

# The tentacle ribbon's own settings; everything else it shares with SCALARS.
TENTACLE_SCALARS = (
    ("Sleeves", 22.0, "Tentacle", "armoured sleeves along the ribbon: one per chain segment"),
    ("SleeveLength", 18.0, "Tentacle", "cm from one sleeve to the next"),
    ("BrushSleeves", 3.0, "Tentacle", "sleeves one repeat of the brush texture covers"),
    ("TentacleSilPx", 4.8, "Tentacle", "width of the outline, in pixels at 1080p"),
    ("TentacleSilFadeStart", 4000.0, "Tentacle", "distance where the outline starts to fade"),
    ("TentacleSilFadeEnd", 9000.0, "Tentacle", "and where it is gone"),
)

# Sentinel swarm state (PerInstanceCustomData, written by UMechSentinelVisualDataProcessor).
STATE_SCALARS = (
    ("DamagedDarkness", 0.45, "Swarm", "colour of a sentinel that is almost dead, as a share of the healthy one"),
    ("BuffRim", 1.3, "Swarm", "brightness of the coloured rim while a buff is active"),
    ("HitFlash", 4.0, "Swarm", "brightness of the white flash when it is hit"),
    ("EyeBuffTint", 0.85, "Swarm", "how far a buff turns the red of the eyes towards its own colour"),
    ("EyeBrightness", 1.0, "Eyes", "brightness of the lenses: higher gives more bloom"),
)
BUFF_RIM_COLORS = (("BuffArmorColor", (0.03, 0.22, 1.0)), ("BuffSpeedColor", (0.10, 0.85, 0.95)), ("BuffDamageColor", (1.0, 0.28, 0.01)))
EYE_BUFF_COLORS = (("EyeArmorColor", (0.10, 0.35, 1.0)), ("EyeSpeedColor", (0.35, 0.90, 1.0)), ("EyeDamageColor", (1.0, 0.45, 0.05)))

# ---------------------------------------------------------------------------------------------------------------------
# Shader code. name: (return type, inputs, body). Types are only for the preview; in Unreal the inputs are untyped.
F1, F2, F3, F4 = "float", "float2", "float3", "float4"

_PICK = "float i = clamp(round(Zone), 0.0, 11.0);\nfloat3 c = C0;\n" + "".join(
    "c = (i == %d.0) ? C%d : c;\n" % (k, k) for k in range(1, 12)) + "return c;"

CODE = {
    # one of the 12 zone colours
    "InkPick": (F3, [("Zone", F1)] + [("C%d" % k, F3) for k in range(12)], _PICK),

    # direction to the main light; a level without one gets a fixed light from above
    "InkLight": (F3, [("Main", F3), ("Fallback", F3)], """
float len = length(Main);
return len > 0.1 ? Main / len : normalize(Fallback);"""),

    # the painted, lit and inked surface
    "InkSurface": (F3, [("Zone", F1), ("Ink", F4), ("Paint", F4), ("N", F3), ("V", F3), ("L", F3), ("Shadow", F3), ("Mid", F3),
                        ("Light", F3), ("High", F3), ("InkColor", F3), ("SkyRimColor", F3), ("SnowLitColor", F3), ("SnowShadeColor", F3),
                        ("CrackColor", F3), ("CrackHaloColor", F3), ("HeatColor", F3), ("LightWrap", F1), ("SkyFill", F1), ("BandShadow", F1), ("BandLight", F1), ("BrushAmount", F1),
                        ("SkyShade", F1), ("SkyRimAmount", F1), ("HighlightAmount", F1), ("EdgeAmount", F1), ("EdgeWidth", F1), ("StrokeAmount", F1),
                        ("ChipAmount", F1), ("ToneAmount", F1), ("GapInk", F1), ("CrackGlow", F1), ("CrackDark", F1), ("HeatAmount", F1),
                        ("SnowAmount", F1), ("SnowLine", F1), ("PixelDepth", F1), ("TanHalfFov", F2), ("ViewSize", F2),
                        ("InkDistMax", F1), ("InkDistNeg", F1), ("InkPxNear", F1), ("InkPxFar", F1), ("InkFarStart", F1), ("InkFarEnd", F1),
                        ("InkMinHalfWidth", F1), ("InkMaxHalfWidth", F1), ("InkOpacity", F1)], """
float z = round(Zone);
float soft = (z == 3.0 || z == 5.0 || z == 9.0) ? 1.0 : 0.0;                              // muscle, rubber, quilt
float hard = (z == 0.0 || z == 1.0 || z == 2.0 || z == 4.0 || z == 10.0) ? 1.0 : 0.0;     // plates that chip
float cracked = (z == 9.0) ? 1.0 : ((z == 6.0) ? CrackDark : 0.0);
float edged = (z == 3.0 || z == 6.0 || z == 8.0) ? 0.0 : 1.0;
float strk = Paint.r;
float tone = Paint.g - 0.5;
float mark = Paint.b;
float ao = Ink.b;
float3 n = normalize(N);
float3 l = L;

// light in hard bands with a brushed border, from the simple shapes in the normal map
float key = saturate((dot(n, l) + LightWrap) / (1.0 + LightWrap)) * lerp(1.0, smoothstep(0.05, 0.45, Ink.a), SkyShade);
float fill = SkyFill * smoothstep(-0.45, 0.70, n.z) * smoothstep(0.05, 0.60, Ink.a);
float brush = ((strk - 0.5) * 0.50 + tone * 0.22) * lerp(1.0, 0.35, soft) * BrushAmount;
float k = max(key, fill);
k = k + brush * saturate(k * 3.0);
float lit1 = smoothstep(BandShadow - 0.02, BandShadow + 0.02, k);
float lit2 = smoothstep(BandLight - 0.02, BandLight + 0.02, k);
float3 c = lerp(lerp(Shadow, Mid, lit1), Light, lit2);

// dry brush: the neighbouring tone dragged across the plates
float dry = smoothstep(0.555, 0.60, strk) * (1.0 - soft) * lit1 * StrokeAmount;
c = lerp(c, lerp(Light, lerp(Light, High, 0.28), lit2), 0.42 * dry);
dry = (1.0 - smoothstep(0.36, 0.40, strk)) * (1.0 - soft) * lit2 * StrokeAmount;
c = lerp(c, Mid, 0.50 * dry);
c = c * (1.0 + 0.40 * tone * ToneAmount) * (0.90 + 0.16 * smoothstep(-0.6, 0.9, n.z));

// deep gaps go to ink
float gap = 1.0 - smoothstep(0.16, 0.50, ao);
c = lerp(c, InkColor, GapInk * gap);

// a cold kick of sky light where a shaded plane turns away from the camera
float3 v = normalize(V);
float turned = 1.0 - abs(dot(n, v)) + (strk - 0.5) * 0.30;
float rim = smoothstep(0.76, 0.80, turned) * smoothstep(-0.50, -0.20, n.z) * (1.0 - smoothstep(0.10, 0.45, dot(n, l))) * smoothstep(0.0, 0.4, Ink.a);
c = lerp(c, lerp(SkyRimColor, Light, 0.55), 0.55 * rim * (1.0 - lit2) * (1.0 - 0.8 * gap) * SkyRimAmount);

// hard highlights
float3 h = normalize(l + v);
float cut = (z == 4.0 || z == 7.0 || z == 11.0) ? 0.968 : ((z <= 2.0) ? 0.986 : 0.970);
float spec = smoothstep(cut - 0.004, cut + 0.004, saturate(dot(n, h)) + (strk - 0.5) * 0.05);
c = lerp(c, High, HighlightAmount * spec * lit1 * (1.0 - gap));

// worn edges: light strokes on lit edges, the light tone in the shade
float edge = smoothstep(0.93 - EdgeWidth, 1.07 - EdgeWidth, Ink.g) * smoothstep(0.36, 0.42, strk) * edged * smoothstep(0.35, 0.65, ao);
c = lerp(c, lerp(Light, High, lit1), saturate(0.88 * edge * (0.22 + 0.78 * lit1) * EdgeAmount));

// chips with a light lip
float lip = (1.0 - smoothstep(0.17, 0.25, mark)) * hard * lit1;
c = lerp(c, High, 0.6 * lip * ChipAmount);
c = lerp(c, InkColor, 0.9 * smoothstep(0.50, 0.58, mark) * hard * ChipAmount);

// glowing cracks
float wide = (z == 9.0) ? 0.022 : 0.0115;
float halo = (1.0 - smoothstep(wide * 3.6, wide * 4.0, mark * 0.25)) * cracked;
float core = (1.0 - smoothstep(wide * 0.8, wide * 1.2, mark * 0.25)) * cracked;
c = lerp(c, CrackHaloColor, 0.45 * halo * saturate(CrackGlow));
c = lerp(c, CrackColor * CrackGlow, core * saturate(CrackGlow));

// heat in the deep gaps of the dark core, in two flat steps
float heat = (z == 6.0) ? HeatAmount * (0.55 * (1.0 - smoothstep(0.36, 0.40, ao)) + 0.45 * (1.0 - smoothstep(0.20, 0.24, ao))) : 0.0;
c = lerp(c, HeatColor, smoothstep(0.30, 0.45, heat));
c = lerp(c, CrackColor, smoothstep(0.75, 0.90, heat));

// snow in two flat tones
float snow = smoothstep(SnowLine, SnowLine + 0.03, Paint.a * 2.5 - 1.0) * step(0.25, ao) * SnowAmount;
snow = (z == 8.0 || z == 10.0) ? 0.0 : snow;
c = lerp(c, lerp(SnowShadeColor, SnowLitColor, lit1), snow);

// ink lines: a fixed share of the screen, never wider on the surface than InkMaxHalfWidth, so far away they fade instead of
// clogging. px is what a pixel covers on the surface (cm), unit what it would cover at 1080p
float px = PixelDepth * 2.0 * TanHalfFov.x / max(ViewSize.x, 1.0);
float unit = px * ViewSize.y / 1080.0;
float far = saturate((PixelDepth - InkFarStart) / max(InkFarEnd - InkFarStart, 1.0));
float w = clamp(0.5 * lerp(InkPxNear, InkPxFar, far) * unit, InkMinHalfWidth, InkMaxHalfWidth) * (1.12 - 0.27 * lit2) * (0.80 + 0.40 * strk);
float d = Ink.r * (InkDistMax + InkDistNeg) - InkDistNeg;
float ln = saturate((w - d) / px + 0.5) - saturate((-w - d) / px + 0.5);
ln = ln * step(Ink.r, 0.985) * (1.0 - 0.85 * core);
return lerp(c, InkColor, saturate(ln * InkOpacity));"""),

    # outline of round, soft parts (hoses, muscles), where the surface turns away from the camera; from M_AirshipR3
    "InkSilhouette": (F1, [("Zone", F1), ("N", F3), ("V", F3), ("PixelDepth", F1), ("ViewSize", F2), ("SilWidthPx", F1), ("SilFadeStart", F1),
                           ("SilFadeEnd", F1)], """
float z = round(Zone);
float ndv = abs(dot(normalize(N), normalize(V)));
float q = ndv * ndv;
float pxd = q / max(fwidth(q), 0.000001);
float size = ViewSize.y / 1080.0;
float dn = fwidth(ndv) * size;
float curved = smoothstep(0.017, 0.033, dn) * (1.0 - smoothstep(0.60, 1.0, dn));
float f = 1.0 - smoothstep(SilFadeStart, max(SilFadeEnd, SilFadeStart + 1.0), PixelDepth);
float round_part = (z == 3.0 || z == 5.0 || z == 9.0) ? 1.0 : 0.0;
return saturate(SilWidthPx * size * f + 0.5 - pxd) * curved * round_part * step(0.001, f);"""),

    # sentinel swarm: health, hit flash and self-buffs. Returns the painted colour; the glow is a second node
    "InkDamage": (F3, [("Color", F3), ("Health", F1), ("Dark", F1)], "\nreturn Color * lerp(Dark, 1.0, saturate(Health));"),
    "InkBuffs": (F3, [("N", F3), ("V", F3), ("Strokes", F1), ("Flash", F1), ("Armor", F1), ("Speed", F1), ("Damage", F1), ("ArmorColor", F3),
                      ("SpeedColor", F3), ("DamageColor", F3), ("Intensity", F1), ("FlashLevel", F1)], """
// a hard-edged rim in the colour of the active buffs, brushed like the rest, on top of the white hit flash
float f = 1.0 - saturate(dot(normalize(N), normalize(V)));
float rim = 0.05 + 0.15 * smoothstep(0.38, 0.44, f + (Strokes - 0.5) * 0.3) + 0.80 * smoothstep(0.60, 0.66, f + (Strokes - 0.5) * 0.3);
float3 buff = Armor * ArmorColor + Speed * SpeedColor + Damage * DamageColor;
return buff * rim * Intensity + float3(Flash, Flash, Flash) * FlashLevel;"""),

    # the part of the colour that holds in any light (emissive, before EyeAdaptationInverse); from M_AirshipR3
    "InkLift": (F3, [("C", F3), ("LiftSat", F1), ("ShadeLift", F1)], """
float y = dot(C, float3(0.2126, 0.7152, 0.0722));
return max(float3(y, y, y) + (C - float3(y, y, y)) * LiftSat, float3(0.0, 0.0, 0.0)) * ShadeLift;"""),

    # surfaces without textures: no lines, no wear, flat paint in the tone of their part
    "InkPlainInk": (F4, [], "\nreturn float4(1.0, 0.0, 0.90, 1.0);"),
    "InkPlainPaint": (F4, [("Random", F1)], "\nreturn float4(0.5, Random, 0.45, 0.0);"),

    # colour the active buffs give the eyes (rgb) and how strongly (a)
    "InkEyeTint": (F4, [("Armor", F1), ("Speed", F1), ("Damage", F1), ("ArmorColor", F3), ("SpeedColor", F3), ("DamageColor", F3), ("Tint", F1)], """
float sum = Armor + Speed + Damage;
return float4((Armor * ArmorColor + Speed * SpeedColor + Damage * DamageColor) / max(sum, 0.0001), saturate(sum) * Tint);"""),

    # lenses and vents: flat rings around the point that looks at you
    "InkLens": (F3, [("N", F3), ("V", F3), ("Level", F1), ("Tint", F4), ("C0", F3), ("C1", F3), ("C2", F3), ("C3", F3), ("C4", F3)], """
float f = saturate(dot(normalize(N), normalize(V)));
float3 c = lerp(C0, C1, smoothstep(0.365, 0.395, f));
c = lerp(c, C2, smoothstep(0.645, 0.675, f));
c = lerp(c, C3, smoothstep(0.845, 0.875, f));
c = lerp(c, C4, smoothstep(0.940, 0.970, f));
// a buff recolours the glass but keeps the rings: same brightness steps, other hue
float y = max(c.r, max(c.g, c.b));
c = lerp(c, Tint.rgb * y, Tint.a);
return lerp(c * 0.10, c * Level, saturate(Level));"""),

    # how brightly the eyes burn: 0 seeking, 1 attacking, 2 stunned (flickers), 3 dead (off)
    "InkEyeLevel": (F1, [("State", F1), ("AttackGlow", F1), ("Time", F1)], """
float attacking = 1.0 - saturate(abs(State - 1.0));
float stunned = 1.0 - saturate(abs(State - 2.0));
float dead = saturate(State - 2.0);
float flicker = round(frac(Time * 9.0));
return (1.0 + 1.5 * attacking + 4.0 * AttackGlow) * lerp(1.0, flicker, stunned) * (1.0 - dead);"""),

    # where the repeating brush texture sits on the tentacle ribbon
    "InkBrushUV": (F2, [("UV", F2), ("Sleeves", F1), ("BrushSleeves", F1)], "\nreturn float2(UV.x * Sleeves / BrushSleeves, UV.y);"),

    # tentacle ribbon: U runs from root to tip, V around. Violet sleeves, every fifth one amber, ink in the grooves. The claw
    # at its end can be drawn with the same material: its mesh has U above 2
    "InkTentacle": (F3, [("UV", F2), ("Brush", F4), ("N", F3), ("V", F3), ("L", F3), ("Sleeves", F1), ("SleeveLength", F1), ("A0", F3), ("A1", F3),
                         ("A2", F3), ("A3", F3), ("B0", F3), ("B1", F3), ("B2", F3), ("B3", F3), ("C0", F3), ("C1", F3), ("C2", F3), ("C3", F3),
                         ("InkColor", F3), ("SkyRimColor", F3), ("SkyRimAmount", F1),
                         ("LightWrap", F1), ("SkyFill", F1), ("BandShadow", F1), ("BandLight", F1), ("PixelDepth", F1), ("TanHalfFov", F2),
                         ("ViewSize", F2), ("SilWidthPx", F1), ("SilFadeStart", F1), ("SilFadeEnd", F1)], """
float s = UV.x * Sleeves;
float id = floor(s);
float t = s - id;
float amber = (abs(id - 5.0 * floor(id / 5.0) - 2.0) < 0.5 && id < Sleeves - 1.5) ? 1.0 : 0.0;
float3 n = normalize(N);
float3 v = normalize(V);
float strk = Brush.r;
float tone = Brush.g - 0.5;
float claw = step(1.5, UV.x);
float3 shadow = lerp(lerp(A0, B0, amber), C0, claw);
float3 mid = lerp(lerp(A1, B1, amber), C1, claw);
float3 lite = lerp(lerp(A2, B2, amber), C2, claw);
float3 high = lerp(lerp(A3, B3, amber), C3, claw);
// the same light as on the body
float key = saturate((dot(n, L) + LightWrap) / (1.0 + LightWrap));
float k = max(key, SkyFill * smoothstep(-0.45, 0.70, n.z));
k = k + ((strk - 0.5) * 0.50 + tone * 0.22) * saturate(k * 3.0);
float lit1 = smoothstep(BandShadow - 0.02, BandShadow + 0.02, k);
float lit2 = smoothstep(BandLight - 0.02, BandLight + 0.02, k);
float3 c = lerp(lerp(shadow, mid, lit1), lite, lit2);
c = lerp(c, lerp(lite, lerp(lite, high, 0.28), lit2), 0.42 * smoothstep(0.555, 0.60, strk) * lit1);
c = lerp(c, mid, 0.50 * (1.0 - smoothstep(0.36, 0.40, strk)) * lit2);
c = c * (1.0 + 0.35 * (1.0 - claw) * (frac(sin(id * 12.9898) * 43758.5453) - 0.5));
float turned = 1.0 - abs(dot(n, v)) + (strk - 0.5) * 0.30;
float cold = smoothstep(0.76, 0.80, turned) * smoothstep(-0.50, -0.20, n.z) * (1.0 - smoothstep(0.10, 0.45, dot(n, L)));
c = lerp(c, lerp(SkyRimColor, lite, 0.55), 0.55 * cold * (1.0 - lit2) * SkyRimAmount);
// the flared rim at the end of every sleeve catches the light, the groove behind it is dark
float rim = smoothstep(0.76, 0.79, t) * (1.0 - smoothstep(0.88, 0.91, t)) * smoothstep(0.38, 0.44, strk) * (1.0 - claw);
c = lerp(c, lerp(lite, high, 0.6 * lit1), 0.75 * rim * (0.20 + 0.80 * lit1));
c = lerp(c, shadow, 0.55 * (1.0 - smoothstep(0.05, 0.12, t)) * (1.0 - claw));
// ink in the groove between two sleeves
float px = PixelDepth * 2.0 * TanHalfFov.x / max(ViewSize.x, 1.0);
float unit = px * ViewSize.y / 1080.0;
float d = min(t, 1.0 - t) * SleeveLength;
float w = clamp(1.3 * unit, 0.45, 1.3);
float ln = (saturate((w - d) / px + 0.5) - saturate((-w - d) / px + 0.5)) * (1.0 - claw);
// ink outline where the tube turns away. It leaves the middle of the tube free, however thin that is on screen
float ndv = abs(dot(n, v));
float q = ndv * ndv;
float fade = 1.0 - smoothstep(SilFadeStart, SilFadeEnd, PixelDepth);
float sil = saturate(SilWidthPx * ViewSize.y / 1080.0 * fade + 0.5 - q / max(fwidth(q), 0.000001)) * step(0.001, fade);
sil = sil * (1.0 - smoothstep(0.42, 0.58, q));
return lerp(c, InkColor, saturate(max(ln, sil)));"""),

    # outline shell: how far to push it out (cm) on top of the ShellBuilt cm it was modelled with
    "InkShellPush": (F1, [("PixelDepth", F1), ("TanHalfFov", F2), ("ViewSize", F2), ("ShellPx", F1), ("ShellBuilt", F1), ("ShellMax", F1),
                          ("ShellFadeStart", F1), ("ShellFadeEnd", F1)], """
float unit = PixelDepth * 2.0 * TanHalfFov.x / max(ViewSize.x, 1.0) * ViewSize.y / 1080.0;
float want = clamp(ShellPx * unit, ShellBuilt, ShellMax);
float fade = 1.0 - saturate((PixelDepth - ShellFadeStart) / max(ShellFadeEnd - ShellFadeStart, 1.0));
return (want - ShellBuilt) * fade;"""),
}

# ---------------------------------------------------------------------------------------------------------------------
# Colours of the lens rings from the edge to the centre, on screen and as parameters (see ZONE_COLORS).
LENS_SCREEN = ("#a50d20", "#d40f26", "#ff4030", "#ff9a5a", "#fff3d0")
LENS_COLORS = ((0.4530, 0.0064, 0.0514), (0.7297, 0.0077, 0.0630), (1.2938, 0.0426, 0.0415), (1.4733, 0.1627, 0.0343), (3.4576, 1.5221, 0.2100))
