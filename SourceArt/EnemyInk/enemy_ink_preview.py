# Enemy ink look - renders the finished look without Unreal, with the same shader code and textures the game uses.
#
# The Custom node bodies in enemy_ink_look.py are compiled as they are (GLSL accepts them after a few #defines), fed with
# the baked textures and the mesh, lit by the match level's moon and sky, and shown through a copy of Unreal's filmic tone
# curve and that level's colour grading. It needs numpy, opencv and moderngl (software OpenGL is enough).
#
#   python enemy_ink_preview.py --solve      prints material colours that show as the wanted screen colours
#
# What it leaves out: cast shadows, fog, bloom, Lumen, temporal upsampling and texture compression.

import math
import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import enemy_ink_look as K  # noqa: E402

# ---------------------------------------------------------------------------------------------------------------------
# Unreal's display: PostProcessCombineLUTs (white point and expand gamut defaults, StartupMap's grading) and the filmic curve


def _m(*v):
    return np.array(v, np.float64).reshape(3, 3)


SRGB_TO_XYZ = _m(0.4123907993, 0.3575843394, 0.1804807884, 0.2126390059, 0.7151686788, 0.0721923154, 0.0193308187, 0.1191947798, 0.9505321522)
AP0_TO_XYZ = _m(0.9525523959, 0, 0.0000936786, 0.3439664498, 0.7281660966, -0.0721325464, 0, 0, 1.0088251844)
AP1_TO_XYZ = _m(0.6624541811, 0.1340042065, 0.1561876870, 0.2722287168, 0.6740817658, 0.0536895174, -0.0055746495, 0.0040607335, 1.0103391003)
D65_TO_D60 = _m(1.01303, 0.00610531, -0.014971, 0.00769823, 0.998165, -0.00503203, -0.00284131, 0.00468516, 0.924507)
WIDE_TO_XYZ = _m(0.5441691, 0.2395926, 0.1666943, 0.2394656, 0.7021530, 0.0583814, -0.0023439, 0.0361834, 1.0552183)
BLUE = _m(0.9404372683, -0.0183068787, 0.0778696104, 0.0083786969, 0.8286599939, 0.1629613092, 0.0005471261, -0.0008833746, 1.0003362486)
BLUE_BACK = _m(1.06318, 0.0233956, -0.0865726, -0.0106337, 1.20632, -0.19569, -0.000590887, 0.00105248, 0.999538)
XYZ_TO_AP1 = np.linalg.inv(AP1_TO_XYZ)
AP0_TO_AP1 = XYZ_TO_AP1 @ AP0_TO_XYZ
AP1_TO_AP0 = np.linalg.inv(AP0_TO_AP1)
SRGB_TO_AP1 = XYZ_TO_AP1 @ D65_TO_D60 @ SRGB_TO_XYZ
AP1_TO_SRGB = np.linalg.inv(SRGB_TO_AP1)
EXPAND = XYZ_TO_AP1 @ WIDE_TO_XYZ @ AP1_TO_SRGB
BLUE1, BLUE1_BACK = AP0_TO_AP1 @ BLUE @ AP1_TO_AP0, AP0_TO_AP1 @ BLUE_BACK @ AP1_TO_AP0
LUMA = np.array([0.2722287168, 0.6740817658, 0.0536895174])

# StartupMap's post process volume.
GRADING = dict(saturation=1.15, contrast=1.10, shadow_gain=(1.05, 0.85, 0.85), shadow_offset=(0.008, 0.013, 0.0275),
               highlight_gain=(1.45, 1.45, 1.38), highlight_saturation=0.72, shadow_max=0.09, highlight_min=0.12, highlight_max=0.42)
# Measured on the airship in StartupMap (20 colours, mean error 4.7 dE): how much of the emissive share arrives on screen,
# and the level's light on the lit share, both after exposure.
LIFT_ON_SCREEN = 0.76
LEVEL_LIGHT = np.array([0.090, 0.153, 0.302])


def _smooth(a, b, x):
    t = np.clip((x - a) / (b - a), 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


def _grade(w):
    g = GRADING
    y = (w * LUMA).sum(-1, keepdims=True)

    def correct(sat, gain, offset):
        c = np.maximum(0.0, y + (w - y) * sat)
        return (c / 0.18) ** g["contrast"] * 0.18 * np.array(gain) + np.array(offset)

    lo = 1.0 - _smooth(0.0, g["shadow_max"], y)
    hi = _smooth(g["highlight_min"], g["highlight_max"], y)
    s = g["saturation"]
    return (correct(s, g["shadow_gain"], g["shadow_offset"]) * lo + correct(s, (1, 1, 1), (0, 0, 0)) * (1.0 - lo - hi)
            + correct(s * g["highlight_saturation"], g["highlight_gain"], (0, 0, 0)) * hi)


def _filmic(c, slope=0.88, toe=0.55, shoulder=0.26, black=0.0, white=0.04):
    a = c @ AP1_TO_AP0.T
    hi, lo = a.max(-1), a.min(-1)
    sat = (np.maximum(hi, 1e-10) - np.maximum(lo, 1e-10)) / np.maximum(hi, 1e-2)
    r, g, b = a[..., 0], a[..., 1], a[..., 2]
    yc = (b + g + r + 1.75 * np.sqrt(np.maximum(b * (b - g) + g * (g - r) + r * (r - b), 0.0))) / 3.0
    x = (sat - 0.4) / 0.2
    s = 0.5 * (1.0 + np.sign(x) * (1.0 - np.maximum(1.0 - np.abs(0.5 * x), 0.0) ** 2))
    glow = np.where(yc <= 2 / 3 * 0.08, 0.05 * s, np.where(yc >= 0.16, 0.0, 0.05 * s * (0.08 / np.maximum(yc, 1e-9) - 0.5)))
    a = a * (1.0 + glow)[..., None]
    r, g, b = a[..., 0], a[..., 1], a[..., 2]
    hue = np.degrees(np.arctan2(math.sqrt(3.0) * (g - b), 2.0 * r - g - b))
    red = _smooth(0.0, 1.0, 1.0 - np.abs(2.0 * hue / 135.0)) ** 2
    a[..., 0] += red * sat * (0.03 - r) * (1.0 - 0.82)
    w = np.maximum(0.0, a @ AP0_TO_AP1.T)
    y = (w * LUMA).sum(-1, keepdims=True)
    w = y + (w - y) * 0.96
    ts, ss = 1.0 + black - toe, 1.0 + white - shoulder
    bt = (0.18 + black) / ts - 1.0
    toe_at = math.log10(0.18) - 0.5 * math.log((1.0 + bt) / (1.0 - bt)) * (ts / slope)
    line = (1.0 - toe) / slope - toe_at
    shoulder_at = shoulder / slope - line
    lc = np.log10(np.maximum(w, 1e-10))
    straight = slope * (lc + line)
    low = np.where(lc < toe_at, -black + 2.0 * ts / (1.0 + np.exp((-2.0 * slope / ts) * (lc - toe_at))), straight)
    high = np.where(lc > shoulder_at, (1.0 + white) - 2.0 * ss / (1.0 + np.exp((2.0 * slope / ss) * (lc - shoulder_at))), straight)
    t = np.clip((lc - toe_at) / (shoulder_at - toe_at), 0.0, 1.0)
    t = 1.0 - t if shoulder_at < toe_at else t
    o = low + (high - low) * (3.0 - 2.0 * t) * t * t
    y = (o * LUMA).sum(-1, keepdims=True)
    return np.maximum(0.0, y + (o - y) * 0.93)


def to_srgb(c):
    c = np.clip(c, 0.0, None)
    return np.where(c <= 0.0031308, 12.92 * c, 1.055 * np.maximum(c, 1e-9) ** (1.0 / 2.4) - 0.055)


def to_linear(s):
    s = np.asarray(s, np.float64)
    return np.where(s <= 0.04045, s / 12.92, ((s + 0.055) / 1.055) ** 2.4)


def display(scene):
    """Exposed scene-linear colour -> what StartupMap shows, sRGB 0..1."""
    a = np.maximum(np.asarray(scene, np.float64), 0.0) @ SRGB_TO_AP1.T
    y = (a * LUMA).sum(-1, keepdims=True)
    far = ((a / np.maximum(y, 1e-9) - 1.0) ** 2).sum(-1, keepdims=True)
    a = a + (a @ EXPAND.T - a) * (1.0 - 2.0 ** (-4.0 * far)) * (1.0 - 2.0 ** (-4.0 * y * y))
    a = _grade(a)
    a = _filmic(a + (a @ BLUE1.T - a) * 0.6)
    a = a + (a @ BLUE1_BACK.T - a) * 0.6
    return np.clip(to_srgb(np.maximum(0.0, a @ AP1_TO_SRGB.T)), 0.0, 1.0)


_lut = None


def display_fast(scene):
    """display() through a 48^3 table in log space, for whole pictures."""
    global _lut
    from scipy.ndimage import map_coordinates
    size, lo, hi = 48, -9.0, 5.0
    if _lut is None:
        axis = 2.0 ** np.linspace(lo, hi, size) - 2.0 ** lo
        grid = np.stack(np.meshgrid(axis, axis, axis, indexing="ij"), -1)
        _lut = display(grid).astype(np.float32)
    at = (np.log2(np.maximum(scene, 0.0) + 2.0 ** lo) - lo) / (hi - lo) * (size - 1)
    at = np.clip(np.moveaxis(np.asarray(at, np.float32), -1, 0), 0, size - 1)
    return np.stack([map_coordinates(_lut[..., k], at, order=1, mode="nearest") for k in range(3)], -1)


def lab(s):
    x = to_linear(s) @ SRGB_TO_XYZ.T / np.array([0.95047, 1.0, 1.08883])
    f = np.where(x > 0.008856, np.cbrt(x), 7.787 * x + 16.0 / 116.0)
    return np.stack([116.0 * f[..., 1] - 16.0, 500.0 * (f[..., 0] - f[..., 1]), 200.0 * (f[..., 1] - f[..., 2])], -1)


def on_screen(color, lit_mix=0.35, lift=0.95, saturation=1.4):
    """Screen colour of a material colour in StartupMap's average light."""
    c = np.asarray(color, np.float64)
    y = (c * np.array([0.2126, 0.7152, 0.0722])).sum(-1, keepdims=True)
    return display(LIFT_ON_SCREEN / 0.95 * lift * np.maximum(y + (c - y) * saturation, 0.0) + lit_mix * c * LEVEL_LIGHT / 1.0)


def solve(screen_hex, glow=False):
    """Material colour that shows as screen_hex in StartupMap, and the error (CIE76) that is left. glow: a pure light."""
    from scipy.optimize import least_squares
    look = dict(lit_mix=0.0, lift=1.0, saturation=1.0) if glow else {}
    want = np.array([int(screen_hex[i:i + 2], 16) for i in (1, 3, 5)]) / 255.0
    best = None
    for start in (1.0, 0.6, 1.6):
        x0 = np.log(np.clip(to_linear(want) * start, 1e-4, 1.5))
        r = least_squares(lambda x: np.concatenate([lab(on_screen(np.exp(x), **look)) - lab(want), 0.02 * (x - x0)]), x0,
                          bounds=(math.log(1e-5), math.log(4.0)))
        best = r if best is None or r.cost < best.cost else best
    c = np.exp(best.x)
    return c, float(np.linalg.norm(lab(on_screen(c, **look)) - lab(want)))


# ---------------------------------------------------------------------------------------------------------------------
# Drawing

MOON_TO_LIGHT = np.array([0.5732, 0.0200, 0.8192])  # StartupMap: pitch -55, yaw 178, in Blender's axes (Unreal's Y flipped)
HLSL_TO_GLSL = """#version 430
#define float2 vec2
#define float3 vec3
#define float4 vec4
#define lerp mix
#define frac fract
float saturate(float v) { return clamp(v, 0.0, 1.0); }
"""


def functions(*names):
    """The Custom nodes as GLSL functions."""
    out = []
    for n in names:
        ret, inputs, body = K.CODE[n]
        out.append("%s %s(%s) {%s\n}\n" % (ret, n, ", ".join("%s %s" % (t, a) for a, t in inputs), body))
    return "".join(out)


SHELL_INDEX = {s[0]: i for i, s in enumerate(K.SHELL_SCALARS)}
EXTRA = ("InkColor", "SkyRimColor", "SnowLitColor", "SnowShadeColor", "CrackColor", "CrackHaloColor", "HeatColor")
SCALAR_INDEX = {s[0]: i for i, s in enumerate(K.SCALARS)}


def call(name, **given):
    """GLSL call of a Custom node; inputs named like a parameter read that parameter, as in Unreal."""
    args = []
    for a, _ in K.CODE[name][1]:
        if a in given:
            args.append(given[a])
        elif a in SCALAR_INDEX:
            args.append("S[%d]" % SCALAR_INDEX[a])
        elif a in SHELL_INDEX:
            args.append("Shell[%d]" % SHELL_INDEX[a])
        elif a in EXTRA:
            args.append("Extra[%d]" % EXTRA.index(a))
        else:
            raise KeyError("%s: nothing to feed input %s" % (name, a))
    return "%s(%s)" % (name, ", ".join(args))


VERTEX = HLSL_TO_GLSL + """
in vec3 p; in vec3 n; in vec4 t; in vec4 uv;
uniform mat4 M; uniform vec3 Eye; uniform vec3 Axis; uniform vec2 View; uniform float Tan; uniform float Outline; uniform float Shell[8];
out vec3 vp; out vec3 vn; out vec4 vt; out vec4 vuv;
%s
void main() {
  vp = p; vn = n; vt = t; vuv = uv;
  float depth = dot(p - Eye, Axis) * 100.0;
  if (Outline > 0.5) vp += normalize(n) * 0.01 * %s;
  gl_Position = M * vec4(vp, 1.0);
}
""" % (functions("InkShellPush"), call("InkShellPush", PixelDepth="depth", TanHalfFov="vec2(Tan, Tan * View.y / View.x)", ViewSize="View"))

_STATE = {s[0]: s[1] for s in K.STATE_SCALARS}
BODY = HLSL_TO_GLSL + """
in vec3 vp; in vec3 vn; in vec4 vt; in vec4 vuv;
layout(location = 0) out vec4 lit; layout(location = 1) out vec4 lift;
uniform vec3 Eye; uniform vec2 View; uniform float Tan; uniform vec3 Moon; uniform vec3 Axis;
uniform sampler2D InkTex; uniform sampler2D PaintTex; uniform sampler2D LightTex; uniform sampler2D BrushTex;
uniform vec3 Pal[48]; uniform vec3 Extra[7]; uniform vec3 Lens[5]; uniform float S[64]; uniform float State[7]; uniform float UseTextures;
uniform float Outline; uniform float Time;
%s
void main() {
  float zone = round(vuv.z);
  vec3 V = normalize(Eye - vp);
  float depth = dot(vp - Eye, Axis) * 100.0;
  vec2 tan2 = vec2(Tan, Tan * View.y / View.x);
  vec3 N = normalize(vn);
  if (Outline > 0.5) { lit = vec4(0, 0, 0, 1); lift = vec4(InkLift(Extra[0], 1.4, 0.95), 1); return; }
  if (zone == 8.0) {
    vec4 tint = InkEyeTint(State[4], State[5], State[6], %s, %f);
    vec3 g = InkLens(vn, V, InkEyeLevel(State[0], State[3], Time) * %f, tint, Lens[0], Lens[1], Lens[2], Lens[3], Lens[4]);
    lit = vec4(0, 0, 0, 1); lift = vec4(g, 1); return;
  }
  vec4 ink = UseTextures > 0.5 ? texture(InkTex, vuv.xy) : InkPlainInk();
  vec4 paint = UseTextures > 0.5 ? texture(PaintTex, vuv.xy) : InkPlainPaint(vuv.w);
  if (UseTextures > 0.5) {
    vec3 m = texture(LightTex, vuv.xy).xyz * 2.0 - 1.0; m.y = -m.y; m.z = sqrt(max(1.0 - dot(m.xy, m.xy), 0.0));
    vec3 T = normalize(vt.xyz - N * dot(vt.xyz, N)); N = normalize(T * m.x + cross(N, T) * vt.w * m.y + N * m.z);
  }
  vec3 L = InkLight(Moon, vec3(0.4, 0.2, 0.8));
  int z = int(zone);
  vec3 c = %s;
  c = mix(c, Extra[0], %s);
  c = InkDamage(c, State[1], %f);
  vec3 b = InkBuffs(N, V, paint.r, State[2], State[4], State[5], State[6], %s, %f, %f);
  lit = vec4(c * %s, 1); lift = vec4(%s + b, 1);
}
""" % (functions("InkLight", "InkSurface", "InkSilhouette", "InkDamage", "InkBuffs", "InkLift", "InkPlainInk", "InkPlainPaint", "InkLens",
                 "InkEyeLevel", "InkEyeTint"),
       ", ".join("vec3(%f, %f, %f)" % c for _, c in K.EYE_BUFF_COLORS), _STATE["EyeBuffTint"], _STATE["EyeBrightness"],
       call("InkSurface", Zone="zone", Ink="ink", Paint="paint", N="N", V="V", L="L", Shadow="Pal[z * 4]", Mid="Pal[z * 4 + 1]", Light="Pal[z * 4 + 2]",
            High="Pal[z * 4 + 3]", PixelDepth="depth", TanHalfFov="tan2", ViewSize="View"),
       call("InkSilhouette", Zone="zone", N="vn", V="V", PixelDepth="depth"),
       _STATE["DamagedDarkness"], ", ".join("vec3(%f, %f, %f)" % c for _, c in K.BUFF_RIM_COLORS), _STATE["BuffRim"], _STATE["HitFlash"],
       "S[%d]" % SCALAR_INDEX["LitMix"], call("InkLift", C="c"))


RIBBON_VERTEX = """#version 430
in vec3 p; in vec3 n; in vec2 uv;
uniform mat4 M; out vec3 vp; out vec3 vn; out vec2 vuv;
void main() { vp = p; vn = n; vuv = uv; gl_Position = M * vec4(p, 1.0); }
"""
_TENTACLE = {s[0]: s[1] for s in K.TENTACLE_SCALARS}
RIBBON = HLSL_TO_GLSL + """
in vec3 vp; in vec3 vn; in vec2 vuv;
layout(location = 0) out vec4 lit; layout(location = 1) out vec4 lift;
uniform vec3 Eye; uniform vec2 View; uniform float Tan; uniform vec3 Moon; uniform vec3 Axis; uniform sampler2D InkTex;
uniform vec3 Pal[48]; uniform vec3 Extra[7]; uniform float S[64];
%s
void main() {
  vec3 V = normalize(Eye - vp);
  float depth = dot(vp - Eye, Axis) * 100.0;
  vec2 tan2 = vec2(Tan, Tan * View.y / View.x);
  vec3 L = InkLight(Moon, vec3(0.4, 0.2, 0.8));
  vec4 brush = texture(InkTex, InkBrushUV(vuv, %f, %f));
  vec3 c = %s;
  lit = vec4(c * %s, 1); lift = vec4(%s, 1);
}
""" % (functions("InkLight", "InkBrushUV", "InkTentacle", "InkLift"), _TENTACLE["Sleeves"], _TENTACLE["BrushSleeves"],
       call("InkTentacle", UV="vuv", Brush="brush", N="vn", V="V", L="L", Sleeves="%f" % _TENTACLE["Sleeves"],
            SleeveLength="%f" % _TENTACLE["SleeveLength"], PixelDepth="depth", TanHalfFov="tan2", ViewSize="View",
            SilWidthPx="%f" % _TENTACLE["TentacleSilPx"], SilFadeStart="%f" % _TENTACLE["TentacleSilFadeStart"],
            SilFadeEnd="%f" % _TENTACLE["TentacleSilFadeEnd"],
            **{"%s%d" % (letter, k): "Pal[%d]" % (4 * K.ZONE_INDEX[zone] + k) for letter, zone in (("A", "armor2"), ("B", "accent"), ("C", "bone")) for k in range(4)}),
       "S[%d]" % SCALAR_INDEX["LitMix"], call("InkLift", C="c"))


class Renderer:
    def __init__(self, width, height, supersample=2):
        import moderngl
        self.gl = moderngl
        self.ctx = moderngl.create_standalone_context(backend="egl")
        self.size = (width, height)
        self.big = (width * supersample, height * supersample)
        self.body = self.ctx.program(vertex_shader=VERTEX, fragment_shader=BODY)
        self.ribbon = self.ctx.program(vertex_shader=RIBBON_VERTEX, fragment_shader=RIBBON)
        color = [self.ctx.renderbuffer(self.big, 4, samples=4, dtype="f2") for _ in range(2)]
        self.ms = self.ctx.framebuffer(color, self.ctx.depth_renderbuffer(self.big, samples=4))
        self.out = [self.ctx.renderbuffer(self.big, 4, dtype="f2") for _ in range(2)]
        self.fb = self.ctx.framebuffer(self.out)
        self.meshes = []

    def _texture(self, image, mips=True):
        t = self.ctx.texture((image.shape[1], image.shape[0]), image.shape[2], np.ascontiguousarray(image).tobytes())
        t.build_mipmaps()
        t.filter = (self.gl.LINEAR_MIPMAP_LINEAR, self.gl.LINEAR)
        t.anisotropy = 8.0
        t.repeat_x = t.repeat_y = True
        return t

    def add(self, mesh, pages=None, outline_slot=None, settings=None):
        """A mesh as enemy_ink_blender.load() returns it. pages = dict(Ink, Paint, Light) as baked (first row V 0, green up)
        or none for the plain version. Triangles in outline_slot are the outline shell."""
        from enemy_ink_bake import corner_tangents
        V, F, N, uv0, uv1, slot = [mesh[k] for k in ("V", "F", "N", "uv0", "uv1", "slot")]
        t, sign = corner_tangents(V, F, N, uv0)
        data = np.concatenate([V[F], N, t, np.repeat(sign[:, None, None], 3, 1), uv0, uv1], -1).astype(np.float32)
        tex = {k: self._texture(v) for k, v in pages.items()} if pages else None
        for outline in (False, True):
            pick = (slot == outline_slot) == outline if outline_slot is not None else np.full(len(F), not outline)
            if pick.any():
                vao = self.ctx.vertex_array(self.body, [(self.ctx.buffer(data[pick].tobytes()), "3f 3f 4f 4f", "p", "n", "t", "uv")])
                self.meshes.append(dict(prog=self.body, vao=vao, tex=None if outline else tex, settings=settings or {}, outline=outline,
                                        group=mesh.get("name")))

    def add_ribbons(self, chains, brush, root=0.09, tip=0.0175, sides=20, steps=6, group=None):
        """Tentacles as smooth tapered tubes, like the Niagara ribbons: chains = lists of points."""
        P, N, U = [], [], []
        for chain in chains:
            q = np.asarray(chain, float)
            q = np.concatenate([[2 * q[0] - q[1]], q, [2 * q[-1] - q[-2]]])
            t = np.linspace(0, 1, steps, endpoint=False)[:, None]
            c = np.concatenate([0.5 * (2 * b + (e - a) * t + (2 * a - 5 * b + 4 * e - d) * t ** 2 + (3 * b - a - 3 * e + d) * t ** 3)
                                for a, b, e, d in zip(q[:-3], q[1:-2], q[2:-1], q[3:])] + [q[-2:-1]])
            along = np.concatenate([[0], np.cumsum(np.linalg.norm(np.diff(c, axis=0), axis=1))])
            along /= along[-1]
            tan = np.gradient(c, axis=0)
            tan /= np.linalg.norm(tan, axis=1, keepdims=True)
            side = np.cross(tan[0], [0.0, 0.0, 1.0] if abs(tan[0][2]) < 0.9 else [0.0, 1.0, 0.0])
            sides_ = []
            for d in tan:  # carry the frame along without twisting it
                side = side - d * (side @ d)
                side /= np.linalg.norm(side)
                sides_.append(side)
            s1 = np.array(sides_)
            s2 = np.cross(tan, s1)
            a = np.linspace(0, 2 * np.pi, sides + 1)
            n = s1[:, None] * np.cos(a)[None, :, None] + s2[:, None] * np.sin(a)[None, :, None]
            p = c[:, None] + n * (root + (tip - root) * along)[:, None, None]
            uv = np.stack(np.broadcast_arrays(along[:, None], np.linspace(0, 1, sides + 1)[None]), -1)
            i, j = np.meshgrid(np.arange(len(c) - 1), np.arange(sides), indexing="ij")
            i, j = i.ravel(), j.ravel()
            for tri in (((0, 0), (1, 0), (1, 1)), ((0, 0), (1, 1), (0, 1))):
                for out, src in ((P, p), (N, n), (U, uv)):
                    out.append(np.stack([src[i + a_, j + b_] for a_, b_ in tri], 1))
        P, N, U = [np.concatenate(v) for v in (P, N, U)]
        flip = (np.cross(P[:, 1] - P[:, 0], P[:, 2] - P[:, 0]) * N.mean(1)).sum(1) < 0
        for v in (P, N, U):
            v[flip] = v[flip][:, ::-1]
        data = np.concatenate([P, N, U], -1).astype(np.float32)
        vao = self.ctx.vertex_array(self.ribbon, [(self.ctx.buffer(data.tobytes()), "3f 3f 2f", "p", "n", "uv")])
        self.meshes.append(dict(prog=self.ribbon, vao=vao, tex=dict(Ink=self._texture(brush)), settings={}, outline=False, group=group))

    def _set(self, name, value):
        if name in self.prog:
            u = self.prog[name]
            if isinstance(value, list):  # the driver drops array elements the shader never reads
                value = (value + [value[-1]] * u.array_length)[:u.array_length]
            u.value = value

    def render(self, eye, target, fov_deg, creature="sentinel", moon=None, state=None, places=None, time=0.2):
        """Draws everything added so far. The field of view is horizontal, like Unreal's. places = {mesh name: [4x4 matrices]};
        meshes without an entry stand once at the origin. Returns (exposed scene colour, coverage) for picture()."""
        ctx, gl = self.ctx, self.gl
        eye, target = np.array(eye, float), np.array(target, float)
        w, h = self.big
        z = (eye - target) / np.linalg.norm(eye - target)
        x = np.cross([0.0, 0.0, 1.0], z)
        x /= np.linalg.norm(x)
        y = np.cross(z, x)
        R = np.eye(4)
        R[0, :3], R[1, :3], R[2, :3] = x, y, z
        R[:3, 3] = -R[:3, :3] @ eye
        tan = math.tan(math.radians(fov_deg) / 2.0)
        near, far = 0.05, 4000.0
        Pm = np.zeros((4, 4))
        Pm[0, 0], Pm[1, 1] = 1.0 / tan, w / h / tan
        Pm[2, 2], Pm[2, 3], Pm[3, 2] = -(far + near) / (far - near), -2.0 * far * near / (far - near), -1.0
        self.ms.use()
        ctx.enable(gl.DEPTH_TEST | gl.CULL_FACE)
        self.ms.clear(0, 0, 0, 0, depth=1.0)
        for mesh in self.meshes:
            self.prog = mesh["prog"]
            self._set("View", self.size_px())
            self._set("Tan", tan)
            self._set("Time", time)
            self._set("Pal", [tuple(c) for zone in K.ZONES for c in K.ZONE_COLORS[zone]])
            self._set("Extra", [tuple(K.EXTRA_COLORS[k]) for k in EXTRA])
            self._set("Lens", [tuple(c) for c in K.LENS_COLORS])
            self._set("State", list(state or (0.0, 1.0, 0.0, 0.0, 0.0, 0.0, 0.0)))
            for unit, name in enumerate(("InkTex", "PaintTex", "LightTex")):
                self._set(name, unit)
            values = [(s[2] if creature == "burrower" and s[2] is not None else s[1]) for s in K.SCALARS]
            for i, s in enumerate(K.SCALARS):
                values[i] = mesh["settings"].get(s[0], values[i])
            self._set("S", values)
            self._set("Shell", [(s[2] if creature == "burrower" and s[2] is not None else s[1]) for s in K.SHELL_SCALARS])
            self._set("UseTextures", 1.0 if mesh["tex"] else 0.0)
            self._set("Outline", 1.0 if mesh["outline"] else 0.0)
            for unit, key in enumerate(("Ink", "Paint", "Light")):
                if mesh["tex"] and key in mesh["tex"]:
                    mesh["tex"][key].use(unit)
            for T in (places or {}).get(mesh["group"], [np.eye(4)]):
                inv = np.linalg.inv(T)
                self.prog["M"].write((Pm @ R @ T).T.astype("f4").tobytes())
                e = inv @ np.append(eye, 1.0)
                self._set("Eye", tuple(e[:3]))
                self._set("Axis", tuple(inv[:3, :3] @ -z))
                m = MOON_TO_LIGHT if moon is None else np.array(moon) / np.linalg.norm(moon)
                self._set("Moon", tuple(T[:3, :3].T @ m))
                mesh["vao"].render()
        self.ctx.copy_framebuffer(self.fb, self.ms)
        parts = [np.frombuffer(self.fb.read(components=4, attachment=i, dtype="f2"), np.float16).reshape(h, w, 4)[::-1].astype(np.float32) for i in (0, 1)]
        lit, lift = parts
        cover = np.clip(lift[..., 3:], 0.0, 1.0)
        scene = lit[..., :3] * LEVEL_LIGHT.astype(np.float32) + lift[..., :3] * (LIFT_ON_SCREEN / 0.95)
        return scene, cover

    def size_px(self):
        return (float(self.size[0]), float(self.size[1]))

    def picture(self, scene, cover, background):
        """Anti-aliased screen picture over a background given as screen sRGB (colour or image)."""
        import cv2
        px = display_fast(scene / np.maximum(cover, 1e-3))
        bg = np.broadcast_to(np.asarray(background, np.float32), px.shape) if np.ndim(background) == 1 else cv2.resize(background, self.big)
        out = px * cover + bg * (1.0 - cover)
        return cv2.resize(out.astype(np.float32), self.size, interpolation=cv2.INTER_AREA)


# The sky of StartupMap from top to bottom, measured on a screenshot.
SKY = ((12, 108, 190), (2, 105, 180), (3, 107, 180), (3, 106, 181), (3, 106, 181), (0, 94, 168), (0, 77, 151), (1, 65, 136), (0, 64, 136),
       (0, 64, 135), (0, 63, 134))


def sky(width, height, seed=1, flakes=110):
    """StartupMap's sky with some snow in the air, as a backdrop."""
    import cv2
    rows = np.linspace(0, len(SKY) - 1, height)
    column = np.stack([np.interp(rows, np.arange(len(SKY)), np.array(SKY, float)[:, k]) for k in range(3)], 1) / 255.0
    out = np.repeat(column[:, None], width, 1).astype(np.float32)
    rng = np.random.default_rng(seed)
    snow = np.zeros((height, width), np.float32)
    for _ in range(flakes):
        x, y, r = rng.integers(0, width), rng.integers(0, height), height / 900.0 * rng.choice([1.5, 2.5, 4.0, 8.0], p=[0.5, 0.3, 0.15, 0.05])
        cv2.ellipse(snow, (int(x), int(y)), (max(1, int(2.2 * r)), max(1, int(r))), 20, 0, 360, float(0.75 if r < 4 else 0.35), -1, cv2.LINE_AA)
    snow = cv2.GaussianBlur(snow, (0, 0), height / 900.0)[..., None]
    return out * (1 - snow) + snow * np.array([0.82, 0.90, 1.0], np.float32)


def load_pages(folder, prefix):
    """The textures as the bake made them: first row V 0, green up."""
    import cv2
    out = {}
    for name in ("Ink", "Paint", "Light"):
        img = cv2.imread(os.path.join(folder, "%s_%s.png" % (prefix, name)), cv2.IMREAD_UNCHANGED)[::-1]
        img = cv2.cvtColor(img, cv2.COLOR_BGRA2RGBA if img.shape[-1] == 4 else cv2.COLOR_BGR2RGB)
        if name == "Light":
            img[..., 1] = 255 - img[..., 1]
        out[name] = img
    return out


def moon_from(azimuth):
    """Direction to StartupMap's moon, 55 degrees high, for a creature turned so that the light comes from azimuth (degrees,
    counted from where it looks, +X, towards its left side, +Y)."""
    a, e = math.radians(azimuth), math.radians(55.0)
    return np.array([math.cos(a) * math.cos(e), math.sin(a) * math.cos(e), math.sin(e)])


def lens_fov(millimetres):
    """Horizontal field of view of a lens on a 36 mm wide frame."""
    return math.degrees(2.0 * math.atan(18.0 / millimetres))


def write(path, picture):
    import cv2
    cv2.imwrite(path, np.clip(picture[..., ::-1] * 255.0 + 0.5, 0, 255).astype(np.uint8), [cv2.IMWRITE_JPEG_QUALITY, 93])


def main():
    if "--solve" in sys.argv:
        for zone in K.ZONES:
            for tone, screen in zip(K.TONES, K.SCREEN_COLORS[zone]):
                c, err = solve(screen)
                print("%-14s %s  (%.4f, %.4f, %.4f)  off by %.1f dE" % (K.parameter_name(zone, tone), screen, *c, err))
        for name, screen in list(K.SCREEN_EXTRA.items()) + [("Lens%d" % i, s) for i, s in enumerate(K.LENS_SCREEN)]:
            c, err = solve(screen, glow=name.startswith("Lens"))
            print("%-14s %s  (%.4f, %.4f, %.4f)  off by %.1f dE" % (name, screen, *c, err))
        return
    print(__doc__ or "use --solve")


if __name__ == "__main__":
    main()
