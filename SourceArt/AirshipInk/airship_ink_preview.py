# Airship ink look - draws the finished ship without Unreal, with the same shader code and textures the game uses.
#
# The Custom node bodies in airship_ink_look.py are compiled as they are, fed with the texture files, the ship's own ink
# lines (SourceArt/Airship/textures/i2) and the meshes, and shown through the enemy look's copy of StartupMap's light, colour
# grading and tone curve (enemy_ink_preview.py). Needs numpy, scipy, opencv and moderngl, and airship_ink_mesh.py run before.
#
#   python airship_ink_preview.py [--look yellow_rust] [--views start,q34] [--out FOLDER] [Setting=value ...]
#   python airship_ink_preview.py --solve       works out airship_ink_colors.json from the screen colours of the looks
#
# What it leaves out: cast shadows, fog, bloom, Lumen, temporal upsampling and texture compression.
import json
import math
import os

import numpy as np

import airship_ink_look as K
import airship_ink_mesh as M
import airship_ink_paint as T
import enemy_ink_bake as B
import enemy_ink_preview as E

HERE = os.path.dirname(os.path.abspath(__file__))
COLORS = os.path.join(HERE, "airship_ink_colors.json")
INK = dict(hull="T_AirshipR3_HullInk", detail="T_AirshipR3_DetailInk_H", moving="T_AirshipR3_DetailInk_M", props="T_AirshipR3_PropsInk")
# camera, target, horizontal field of view, where the moon stands (degrees). Metres, bow at +X, port side at +Y
VIEWS = dict(
    start=((4.0, -48.0, -15.0), (6.0, 0.0, 0.5), 62.0, -75), q34=((-28.0, -36.0, 17.0), (3.0, 0.0, 0.0), 58.0, -100), mid=((-10.0, -26.0, 5.5), (4.0, -2.0, 0.2), 74.0, -85),
    fan=((-34.0, -26.0, 7.0), (-14.0, -7.0, 1.0), 46.0, -110), belly=((10.0, -20.0, -26.0), (4.0, 0.0, -1.0), 62.0, -75), deck=((-13.0, 2.2, 6.2), (6.0, -0.6, 3.6), 78.0, -60),
    helm=((-12.4, 1.95, 4.95), (0.0, 1.95, 4.9), 90.0, 20), chase=((-72.0, 0.0, 15.0), (0.0, 0.0, 0.0), 60.0, 150), bow=((56.0, -34.0, 12.0), (8.0, 0.0, 1.0), 52.0, -40),
    shade=((4.0, -48.0, -15.0), (6.0, 0.0, 0.5), 62.0, 100), far=((10.0, -120.0, 6.0), (5.0, 0.0, 0.0), 62.0, -60), turret=((14.5, -4.6, 9.3), (22.0, -1.6, 7.6), 62.0, -120))


# ---------------------------------------------------------------------------------------------------------------------
# Colours

def solve(screen_hex):
    """Material colour that shows as screen_hex in StartupMap, and the error (CIE76) that is left. Starts from paler colours too: where
    the shader's saturation boost cuts a channel off at zero there is no slope to follow."""
    from scipy.optimize import least_squares
    want = np.array([int(screen_hex[i:i + 2], 16) for i in (1, 3, 5)]) / 255.0
    goal, base, best = E.lab(want), E.to_linear(want), None
    for pale in (0.0, 0.45, 0.8):
        for gain in (0.7, 1.3, 2.6, 4.0):
            x0 = np.log(np.clip((base * (1 - pale) + base.mean() * pale) * gain, 2e-4, 1.5))
            r = least_squares(lambda x: np.concatenate([E.lab(E.on_screen(np.exp(x))) - goal, 0.01 * (x - x0)]), x0, bounds=(np.log(1e-5), np.log(4.0)), max_nfev=60)
            err = float(np.linalg.norm(E.lab(E.on_screen(np.exp(r.x))) - goal))
            best = (np.exp(r.x), err) if best is None or err < best[1] else best
            if best[1] < 0.5:
                return best
        if best[1] < 1.0:
            return best
    return best


def screen_color(look, zone, tone):
    return K.LOOKS[look][zone] if tone is None else K.LOOKS[look][zone][tone]


def solve_all():
    out, known = {}, {}
    for look in K.LOOKS:
        out[look] = {}
        for name, zone, tone in K.color_names():
            h = screen_color(look, zone, tone)
            if h not in known:
                known[h] = solve(h)
                if known[h][1] > 3.0:
                    print("%s %s: %s can only be reached to within %.1f dE" % (look, name, h, known[h][1]))
            out[look][name] = [float("%.4g" % v) for v in known[h][0]]
    rows = ",\n".join('"%s": {\n%s\n}' % (look, ",\n".join('  "%s": %s' % (k, json.dumps(v)) for k, v in c.items())) for look, c in out.items())
    with open(COLORS, "w") as f:
        f.write("{\n%s\n}\n" % rows)
    print("%d looks, %d colours each, %d different ones: %s" % (len(out), len(K.color_names()), len(known), COLORS))


def settings(look, **over):
    """All material parameters of a look: colours and numbers."""
    with open(COLORS) as f:
        out = {k: tuple(v) for k, v in json.load(f)[look].items()}
    out.update({s[0]: s[1] for s in K.SCALARS})
    out.update(K.OWN[look])
    unknown = [k for k in over if k not in out]
    if unknown:
        raise SystemExit("no such setting: " + ", ".join(unknown))
    out.update(over)
    return out


# ---------------------------------------------------------------------------------------------------------------------
# Drawing

VERTEX = E.HLSL_TO_GLSL + """
in vec3 p; in vec3 n; in vec4 t; in vec4 uv;
uniform mat4 M; out vec3 vp; out vec3 vn; out vec4 vt; out vec4 vuv;
void main() { vp = p; vn = n; vt = t; vuv = uv; gl_Position = M * vec4(p, 1.0); }
"""
PARAMETERS = [(name, "float3") for name, _, _ in K.color_names()] + [(s[0], "float") for s in K.SCALARS]


def call(name, **given):
    """GLSL call of a Custom node: inputs that are not given read the material parameter of the same name, as in Unreal."""
    known = {n for n, _ in PARAMETERS}
    args = []
    for a, _ in K.CODE[name][1]:
        if a not in given and a not in known:
            raise KeyError("%s: nothing to feed input %s" % (name, a))
        args.append(given.get(a, a))
    return "%s(%s)" % (name, ", ".join(args))


def functions():
    return "".join("%s %s(%s) {%s\n}\n" % (ret, n, ", ".join("%s %s" % (t, a) for a, t in inputs), body) for n, (ret, inputs, body) in K.CODE.items())


def pick(tone):
    return call("ShipPick", Zone="zone", **{"C%d" % i: K.parameter_name(z, tone) for i, z in enumerate(K.ZONES)})


PIXEL = E.HLSL_TO_GLSL + functions() + "".join("uniform %s %s;\n" % (t, n) for n, t in PARAMETERS) + """
in vec3 vp; in vec3 vn; in vec4 vt; in vec4 vuv;
layout(location = 0) out vec4 lit; layout(location = 1) out vec4 lift;
uniform vec3 Eye; uniform vec2 View; uniform float Tan; uniform vec3 Moon; uniform vec3 Axis; uniform float HasDots;
uniform sampler2D InkTex; uniform sampler2D PaintTex; uniform sampler2D LightTex; uniform sampler2D ShadeTex;
void main() {
  float zone = ShipZone(vuv.z);
  vec4 ink = texture(InkTex, vuv.xy), paint = texture(PaintTex, vuv.xy), light = texture(LightTex, vuv.xy), shade = texture(ShadeTex, vuv.xy);
  vec3 V = normalize(Eye - vp), L = InkLight(Moon, vec3(0.4, 0.2, 0.8)), R = normalize(vn);
  float depth = dot(vp - Eye, Axis) * 100.0;
  vec3 m = ShipNormal(light), T = normalize(vt.xyz - R * dot(vt.xyz, R));
  vec3 N = normalize(T * m.x + cross(R, T) * vt.w * m.y + R * m.z) * (gl_FrontFacing ? 1.0 : -1.0);   // as Unreal does on the back of two sided surfaces
  vec3 c = """ + call("ShipSurface", Zone="zone", Paint="paint", Light="light", Shade="shade", N="N", V="V", L="L", **{"C%d" % i: pick(t) for i, t in enumerate(K.TONES)}) + """;
  c = """ + call("ShipInk", Color="c", Slot="vuv.z", Zone="zone", Ink="ink.r", Dots="ink.g * HasDots", Strokes="paint.r", N="N", Round="vn", V="V", L="L",
                 PixelDepth="depth", TanHalfFov="vec2(Tan, Tan * View.y / View.x)", ViewSize="View") + """;
  lit = vec4(c * LitMix, 1); lift = vec4(""" + call("InkLift", C="c") + """, 1);
}
"""


class Ship:
    def __init__(self, work=M.WORK, textures=os.path.join(HERE, "Textures"), ink=None, width=1600, height=900, supersample=2):
        import cv2
        import moderngl
        self.gl, self.ctx = moderngl, moderngl.create_standalone_context(backend="egl")
        self.size, self.big = (width, height), (width * supersample, height * supersample)
        color = [self.ctx.renderbuffer(self.big, 4, samples=4, dtype="f2") for _ in range(2)]
        self.ms = self.ctx.framebuffer(color, self.ctx.depth_renderbuffer(self.big, samples=4))
        self.fb = self.ctx.framebuffer([self.ctx.renderbuffer(self.big, 4, dtype="f2") for _ in range(2)])
        self.prog = self.ctx.program(vertex_shader=VERTEX, fragment_shader=PIXEL)
        ink = ink or os.path.join(os.path.dirname(HERE), "Airship", "textures", "i2")
        self.parts = {}
        for name in M.PAGES:
            g = M.load_page(work, name)
            t, sign = B.corner_tangents(g["V"], g["F"], g["N"], g["uv0"])   # the engine builds tangents from the first UV set
            slot = np.stack([g["slot"], np.zeros(len(g["F"]))], 1)
            data = np.concatenate([g["V"][g["F"]], g["N"], t, np.repeat(sign[:, None, None], 3, 1), g["uv"], np.repeat(slot[:, None], 3, 1)], -1)
            vao = self.ctx.vertex_array(self.prog, [(self.ctx.buffer(data.astype(np.float32).tobytes()), "3f 3f 4f 4f", "p", "n", "t", "uv")])
            lines = cv2.imread(os.path.join(ink, INK[name] + ".png"))
            if lines is None:
                raise SystemExit("the ship's ink texture %s is not in %s" % (INK[name], ink))
            painted = T.load(textures, name)
            pages = [cv2.cvtColor(lines, cv2.COLOR_BGR2RGB)[::-1]] + [painted[k] for k in T.KINDS]
            self.parts[name] = (vao, [self._texture(p) for p in pages])

    def _texture(self, image):
        t = self.ctx.texture((image.shape[1], image.shape[0]), image.shape[2], np.ascontiguousarray(image).tobytes())
        t.build_mipmaps()
        t.filter = (self.gl.LINEAR_MIPMAP_LINEAR, self.gl.LINEAR)
        t.anisotropy = 8.0
        return t

    def _set(self, name, value):
        if name in self.prog:
            self.prog[name].value = value

    def picture(self, eye, target, fov_deg, moon_azimuth, parameters, background):
        """The ship from a camera as a screen picture, sRGB 0..1."""
        import cv2
        ctx, (w, h) = self.ctx, self.big
        eye, target = np.array(eye, float), np.array(target, float)
        z = (eye - target) / np.linalg.norm(eye - target)
        x = np.cross((0, 0, 1), z)
        x /= np.linalg.norm(x)
        R = np.eye(4)
        R[0, :3], R[1, :3], R[2, :3] = x, np.cross(z, x), z
        R[:3, 3] = -R[:3, :3] @ eye
        tan, near, far = math.tan(math.radians(fov_deg) / 2), 0.2, 2000.0
        P = np.zeros((4, 4))
        P[0, 0], P[1, 1] = 1 / tan, w / h / tan
        P[2, 2], P[2, 3], P[3, 2] = -(far + near) / (far - near), -2 * far * near / (far - near), -1.0
        self.ms.use()
        ctx.enable(self.gl.DEPTH_TEST)
        self.ms.clear(0, 0, 0, 0, depth=1.0)
        self.prog["M"].write((P @ R).T.astype("f4").tobytes())
        for k, v in dict(Eye=tuple(eye), Axis=tuple(-z), View=(float(w), float(h)), Tan=tan, Moon=tuple(E.moon_from(moon_azimuth)),
                         InkTex=0, PaintTex=1, LightTex=2, ShadeTex=3, **parameters).items():
            self._set(k, v)
        for name, (vao, pages) in self.parts.items():
            self._set("HasDots", 0.0 if name == "props" else 1.0)
            (ctx.disable if name == "hull" else ctx.enable)(self.gl.CULL_FACE)   # the hull is two sided
            for i, page in enumerate(pages):
                page.use(i)
            vao.render()
        ctx.copy_framebuffer(self.fb, self.ms)
        lit, lift = (np.frombuffer(self.fb.read(components=4, attachment=i, dtype="f2"), np.float16).reshape(h, w, 4)[::-1].astype(np.float32) for i in (0, 1))
        cover = np.clip(lift[..., 3:], 0, 1)
        scene = lit[..., :3] * E.LEVEL_LIGHT.astype(np.float32) + lift[..., :3] * (E.LIFT_ON_SCREEN / 0.95)
        out = E.display_fast(scene / np.maximum(cover, 1e-3)) * cover + cv2.resize(background, self.big) * (1 - cover)
        return cv2.resize(out.astype(np.float32), self.size, interpolation=cv2.INTER_AREA)


def main():
    p = M.arguments("draws the finished ship")
    p.add_argument("--solve", action="store_true", help="work out airship_ink_colors.json")
    p.add_argument("--look", default=K.WINNER, help=", ".join(K.LOOKS))
    p.add_argument("--views", default="start,q34,mid,deck", help=", ".join(VIEWS))
    p.add_argument("--textures", default=os.path.join(HERE, "Textures"))
    p.add_argument("--ink", help="folder of the ship's own ink textures")
    p.add_argument("--out", default=os.path.join(HERE, "Previews"))
    p.add_argument("settings", nargs="*", help="Setting=value")
    a = p.parse_args()
    if a.solve:
        return solve_all()
    ship, sky = Ship(a.work, a.textures, a.ink), E.sky(1600, 900)
    over = {k: float(v) for k, v in (s.split("=") for s in a.settings)}
    os.makedirs(a.out, exist_ok=True)
    for look in a.look.split(","):
        for view in a.views.split(","):
            path = os.path.join(a.out, "%s_%s.jpg" % (look, view))
            E.write(path, ship.picture(*VIEWS[view], settings(look, **over), sky))
            print(path, flush=True)


if __name__ == "__main__":
    main()
