"""Estilo EDITOR-KINETIC (referência: motion do cartão Nomad, TikTok @ofernandorank).

Linguagem de editor: grade 120 BPM (beat = 0,5 s), planos curtos, punch-in no corte, jump cut,
whip pan com motion blur, flash + tremor no impacto, tipografia pesada gigante, campo cheio da cor
da marca alternando com preto, produto REAL recortado da foto girando em "3D", chips de UI pulando.
Custo de IA: zero (as plates k1-k3 são opcionais e podem ser reaproveitadas de outra peça).

Pasta da peça:
  kinetic.json            config (ver kinetic.example.json)
  ref/<foto fundo branco> foto real do produto (campo "product_photo")
  keyframes/k1-3.png      plates de ambiente (opcional; sem elas usa cards de cor)

uso: python kinetic.py <pasta> preview 0.9,2.4,4.2,5.9,7.4,8.6,10.2,11.3,14.5
     python kinetic.py <pasta>            -> kinetic.mp4 + capa_kinetic.jpg (1080x1920, 30 fps, 15 s)
"""
import json, math, os, random, sys
import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont
from scipy import ndimage as ndi
import imageio_ffmpeg

W, H, FPS = 1080, 1920, 30
OUTRO = 14.5          # início do encerramento com logo (padrão em todos os vídeos)
DUR = 16.5            # 14,5–16,5 s: logo da marca
ENGINE = os.path.dirname(os.path.abspath(__file__))
BEAT = 0.5


# ---------------- utilidades ----------------
def hexrgb(h):
    h = h.lstrip("#")
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))


def clamp(x, a=0.0, b=1.0):
    return max(a, min(b, x))


def out_cubic(x):
    x = clamp(x)
    return 1 - (1 - x) ** 3


def out_back(x, s=1.9):
    x = clamp(x) - 1
    return x * x * ((s + 1) * x + s) + 1


def out_expo(x):
    x = clamp(x)
    return 1 if x >= 1 else 1 - 2 ** (-10 * x)


def font(name, size, var=None):
    f = ImageFont.truetype(os.path.join(ENGINE, "fonts", name), int(size))
    if var:
        f.set_variation_by_name(var)
    return f


def heavy(size):
    return font("Montserrat.ttf", size, "Black")


def bold(size):
    return font("Montserrat.ttf", size, "Bold")


_word_cache = {}


def word(txt, size, color, stroke=0, stroke_col=None, f=heavy):
    key = (txt, size, color, stroke, stroke_col, f.__name__)
    if key in _word_cache:
        return _word_cache[key]
    fo = f(size)
    l, t, r, b = fo.getbbox(txt, stroke_width=stroke)
    im = Image.new("RGBA", (r - l + 8, b - t + 8), (0, 0, 0, 0))
    ImageDraw.Draw(im).text((4 - l, 4 - t), txt, font=fo, fill=color if not stroke else (0, 0, 0, 0),
                            stroke_width=stroke, stroke_fill=stroke_col)
    _word_cache[key] = im
    return im


def paste(base, im, cx, cy, scale=1.0, alpha=1.0):
    if scale <= 0.01 or alpha <= 0.01:
        return base
    if abs(scale - 1) > 1e-3:
        im = im.resize((max(1, int(im.width * scale)), max(1, int(im.height * scale))), Image.BICUBIC)
    if alpha < 0.999:
        im = im.copy()
        im.putalpha(im.getchannel("A").point(lambda v: int(v * alpha)))
    base.alpha_composite(im, (int(cx - im.width / 2), int(cy - im.height / 2))) if _inside(base, im, cx, cy) \
        else _paste_clip(base, im, int(cx - im.width / 2), int(cy - im.height / 2))
    return base


def _inside(base, im, cx, cy):
    x, y = int(cx - im.width / 2), int(cy - im.height / 2)
    return x >= 0 and y >= 0 and x + im.width <= base.width and y + im.height <= base.height


def _paste_clip(base, im, x, y):
    layer = Image.new("RGBA", base.size, (0, 0, 0, 0))
    layer.paste(im, (x, y), im)
    base.alpha_composite(layer)


def solid(rgb):
    return Image.new("RGBA", (W, H), (*rgb, 255))


def cover(im):
    r = max(W / im.width, H / im.height)
    im = im.resize((round(im.width * r), round(im.height * r)), Image.LANCZOS)
    l, t = (im.width - W) // 2, (im.height - H) // 2
    return im.crop((l, t, l + W, t + H))


def zoom(im, s, ax, ay):
    cw, ch = W / s, H / s
    l, t = ax * W - ax * cw, ay * H - ay * ch
    l, t = clamp(l, 0, W - cw), clamp(t, 0, H - ch)
    return im.resize((W, H), Image.BICUBIC, box=(l, t, l + cw, t + ch))


def hblur(im, amount):
    """motion blur horizontal (whip) somando cópias deslocadas."""
    if amount < 2:
        return im
    a = np.asarray(im).astype(np.float32)
    n = 9
    acc = np.zeros_like(a)
    for i in range(n):
        acc += np.roll(a, int((i - n // 2) * amount / n), axis=1)
    return Image.fromarray((acc / n).astype(np.uint8), im.mode)


# ---------------- recorte do produto (foto real, fundo branco) ----------------
def cutout(path, white=226, ramp_lo=185, glass=False):
    rgb = np.asarray(Image.open(path).convert("RGB")).astype(np.float32)
    h, w, _ = rgb.shape
    lum, mn, chroma = rgb.mean(2), rgb.min(2), rgb.max(2) - rgb.min(2)
    cand = (mn >= white) & (chroma <= 12)
    lab, n = ndi.label(cand, structure=np.ones((3, 3)))
    border = set(np.unique(np.concatenate([lab[0], lab[-1], lab[:, 0], lab[:, -1]]))) - {0}
    big = 0.02 * h * w
    sizes = ndi.sum_labels(np.ones_like(lab, np.float32), lab, index=np.arange(1, n + 1))
    bg = np.isin(lab, [i for i in range(1, n + 1) if i in border or sizes[i - 1] > big])
    bg = ndi.binary_opening(bg, np.ones((3, 3)))          # tira pontinhos soltos
    zone = ndi.binary_dilation(bg, np.ones((3, 3)), iterations=4)
    a = np.ones((h, w), np.float32)
    ramp = np.clip((255.0 - lum) / (255.0 - ramp_lo), 0, 1)
    a[zone] = ramp[zone]
    a = np.clip((ndi.gaussian_filter(a, 0.6) - 0.06) / 0.9, 0, 1)
    safe = np.maximum(a, 1e-3)[..., None]
    fg = np.where((a > 0.98)[..., None], rgb, np.clip((rgb - (1 - a)[..., None] * 255.0) / safe, 0, 255))
    if glass:
        # recipiente transparente abaixo da faixa escura mais baixa (tampa): alfa pelo brilho,
        # como vidro — paredes e graduação ficam semi-opacas, o branco do fundo some
        ys, xs = np.where(a > 0.02)
        bx0, bx1 = xs.min(), xs.max()
        darkfrac = (lum[:, bx0:bx1] < 70).mean(1)
        rows = np.where(darkfrac > 0.45)[0]
        if len(rows):
            lid = rows.max() + 2
            al = np.clip((248.0 - lum[lid:]) / 70.0, 0, 1) ** 0.85
            hull = ndi.binary_fill_holes(a[lid:] > 0.02) | ndi.binary_closing(a[lid:] > 0.02, np.ones((15, 15)))
            a[lid:] = np.where(hull, al, 0)
            fg[lid:] = rgb[lid:]
    ys, xs = np.where(a > 0.02)
    y0, y1, x0, x1 = ys.min(), ys.max() + 1, xs.min(), xs.max() + 1
    out = np.dstack([fg, a * 255]).astype(np.uint8)[y0:y1, x0:x1]
    return Image.fromarray(out, "RGBA")


def spin(prod, angle_deg, height):
    """giro em Y simulado: largura * |cos|, leve escurecimento de lado."""
    s = height / prod.height
    c = math.cos(math.radians(angle_deg))
    w = max(2, int(prod.width * s * max(abs(c), 0.04)))
    im = prod.resize((w, int(prod.height * s)), Image.BICUBIC)
    if abs(c) < 0.999:
        shade = Image.new("RGBA", im.size, (0, 0, 0, int(120 * (1 - abs(c)))))
        shade.putalpha(Image.fromarray((np.asarray(im.getchannel("A")) * (1 - abs(c)) * 0.5).astype(np.uint8)))
        im = Image.alpha_composite(im, shade)
    return im


def sweep_light(t, t0, t1):
    if not (t0 <= t <= t1):
        return None
    k = (t - t0) / (t1 - t0)
    cx = -300 + k * (W + 600)
    xs = np.arange(W)[None, :] + np.arange(H)[:, None] * 0.35
    a = np.exp(-((xs - cx - 300) ** 2) / (2 * 90 ** 2)) * 60
    lay = np.zeros((H, W, 4), np.uint8)
    lay[..., 0:3] = 255
    lay[..., 3] = a.astype(np.uint8)
    return Image.fromarray(lay, "RGBA")


def shadow(base, cx, cy, w, alpha=110):
    m = Image.new("L", (W, H), 0)
    ImageDraw.Draw(m).ellipse((cx - w / 2, cy - w * 0.07, cx + w / 2, cy + w * 0.07), fill=alpha)
    m = m.filter(ImageFilter.GaussianBlur(28))
    sh = Image.new("RGBA", (W, H), (0, 0, 0, 255))
    sh.putalpha(m)
    base.alpha_composite(sh)


def chip(txt, C, size=38):
    f = bold(size)
    tw = f.getlength(txt)
    hgt = int(size * 2.1)
    im = Image.new("RGBA", (int(tw + hgt * 1.4), hgt), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.rounded_rectangle((0, 0, im.width - 1, hgt - 1), hgt // 2, fill=(*C["ink"], 245))
    r = hgt * 0.22
    d.ellipse((hgt * 0.35 - r, hgt / 2 - r, hgt * 0.35 + r, hgt / 2 + r), fill=(*C["field"], 255))
    d.text((hgt * 0.75, hgt / 2), txt, font=f, fill=C["dark"], anchor="lm")
    return im


# ---------------- a peça ----------------
class Kinetic:
    def __init__(self, folder):
        self.dir = folder
        J = json.load(open(os.path.join(folder, "kinetic.json"), encoding="utf-8"))
        self.J = J
        self.C = {k: hexrgb(v) for k, v in J["palette"].items()}
        self.prod = cutout(os.path.join(folder, J["product_photo"]), glass=J.get("glass_container", False))
        kp = [os.path.join(folder, "keyframes", f"k{i}.png") for i in (1, 2, 3)]
        self.plates = [cover(Image.open(p).convert("RGB")).convert("RGBA") if os.path.exists(p) else None for p in kp]
        rnd = np.random.default_rng(3)
        self.grain = [Image.fromarray(rnd.normal(0, 7, (H // 2, W // 2)).clip(-30, 30).astype(np.int8).astype(np.uint8), "L")
                      for _ in range(6)]
        v = np.ones((H, W), np.float32)
        yy, xx = np.mgrid[0:H, 0:W]
        d = np.sqrt(((xx - W / 2) / (W * 0.75)) ** 2 + ((yy - H / 2) / (H * 0.75)) ** 2)
        self.vig = Image.fromarray((np.clip(d - 0.55, 0, 1) * 150).astype(np.uint8), "L")
        self.logo = self._load_logo(J.get("brand_logo", "mixconecta"))
        # cor fixa da marca no encerramento (igual em todos os vídeos, independe do tema)
        self.brand_color = hexrgb(J.get("brand_color", {"mixconecta": "#19C44B"}.get(J.get("brand_logo", "mixconecta"), "#FFFFFF")))
        self.hits_flash = [0.5, 3.5, 6.5, 8.0, 12.5, OUTRO]
        self.hits_shake = [0.5, 1.5, 3.5, 8.0, 8.5, 9.0, 9.5]

    def _load_logo(self, brand):
        """logo oficial em _engine/brand/<brand>.png (PNG com fundo transparente).
        Sem arquivo: logotipo provisório em texto (avisar o Guilherme)."""
        p = os.path.join(ENGINE, "brand", f"{brand}.png")
        if os.path.exists(p):
            lg = Image.open(p).convert("RGBA")
            a = np.asarray(lg)
            op = a[..., 3] > 128
            lum = a[..., :3][op].mean() if op.any() else 255
            self.logo_bg = (255, 255, 255) if lum < 110 else self.C["dark"]   # logo escura -> fundo claro
            self.logo_placeholder = False
            return lg
        self.logo_placeholder = True
        self.logo_bg = self.C["dark"]
        name = {"mixconecta": "MIX CONECTA"}.get(brand, brand.upper())
        return word(name, 150, (255, 255, 255))

    def s_outro(self, u):
        """encerramento padrão: logo entra com overshoot, varredura de luz, linha de destaque, fica parado."""
        C = self.C
        im = solid(self.logo_bg)
        k = out_back(u / 0.45, 1.6)
        lg = self.logo
        s = min(1.2, (W * 0.80) / lg.width, 560 / lg.height)
        paste(im, lg, W / 2, H / 2 - 30, s * (0.7 + 0.3 * k), clamp(u / 0.15))
        lw = W * 0.34 * out_expo((u - 0.3) / 0.4)
        if lw > 1:
            ImageDraw.Draw(im).rectangle((W / 2 - lw / 2, H / 2 + lg.height * s / 2 + 30,
                                          W / 2 + lw / 2, H / 2 + lg.height * s / 2 + 40), fill=self.brand_color)
        sw = sweep_light(u, 0.35, 0.95)
        if sw is not None:
            im.alpha_composite(sw)
        return im

    # ---- cenas (u = tempo local) ----
    def s_intro(self, u):  # 0-0.5 ponto pulsa e vira linha
        C = self.C
        im = solid(C["dark"])
        d = ImageDraw.Draw(im)
        if u < 0.25:
            r = 6 + 10 * math.sin(u / 0.25 * math.pi)
            d.ellipse((W / 2 - r, H / 2 - r, W / 2 + r, H / 2 + r), fill=C["field"])
        else:
            k = out_expo((u - 0.25) / 0.25)
            d.rectangle((W / 2 - W * 0.6 * k, H / 2 - 5, W / 2 + W * 0.6 * k, H / 2 + 5), fill=C["field"])
        return im

    def s_marquee(self, u, d):  # 2 linhas entram de lados opostos, travam legíveis e seguem derivando
        C, J = self.C, self.J
        im = solid(C["field"])
        words = J["hook"][0].split(" ", 1)
        if len(words) == 1:
            words = [words[0], ""]
        y0 = H / 2 - 170
        for j, txt in enumerate(words):
            if not txt:
                continue
            w = word(txt, 260, C["dark"] if j == 0 else (255, 255, 255))
            s = min(1.0, (W * 0.92) / w.width)
            k = out_expo(u / 0.32)
            side = -1 if j == 0 else 1
            x = W / 2 + side * (W * 1.2) * (1 - k) + side * -40 * (u / d)
            layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
            paste(layer, w, x, y0 + j * 300, s)
            im.alpha_composite(hblur(layer, 160 * (1 - k)) if k < 0.95 else layer)
        return im

    def s_slam(self, txt, u, bg, fg, size=250):
        im = solid(bg)
        k = out_back(u / 0.18, 1.4)
        sc = 1.6 - 0.6 * k
        w = word(txt, size, fg)
        if w.width > W * 0.9:
            w = w.resize((int(W * 0.9), int(w.height * W * 0.9 / w.width)), Image.BICUBIC)
        layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        paste(layer, w, W / 2, H / 2, sc, clamp(u / 0.08))
        if u < 0.12:
            layer = layer.filter(ImageFilter.GaussianBlur(6 * (1 - u / 0.12)))
        im.alpha_composite(layer)
        return im

    def s_plate(self, i, u, cuts):
        """plate com punch-in e jump cuts: cuts=[(t_local, scale_from, scale_to, ax, ay)]"""
        p = self.plates[i]
        if p is None:
            return solid(self.C["dark"])
        cur = cuts[0]
        for c in cuts:
            if u >= c[0]:
                cur = c
        lu = u - cur[0]
        sc = cur[1] + (cur[2] - cur[1]) * out_expo(lu / 0.35) + 0.03 * lu
        return zoom(p, sc, cur[3], cur[4])

    def tag(self, im, txt, x, y, u, t_in):
        if u < t_in:
            return
        k = out_expo((u - t_in) / 0.3)
        f = heavy(54)
        tw = f.getlength(txt)
        box = Image.new("RGBA", (int(tw + 60), 96), (*self.C["field"], 255))
        ImageDraw.Draw(box).text((30, 48), txt, font=f, fill=self.C["dark"], anchor="lm")
        box = box.crop((0, 0, max(1, int(box.width * k)), box.height))
        im.alpha_composite(box, (x, y))

    def s_product_spin(self, u, d):
        C, J = self.C, self.J
        im = solid(C["field"])
        bg = word(J["brand_word"], 420, C["field"], stroke=5, stroke_col=(*C["dark"], 255))
        paste(im, bg, W / 2 + 80 * (u / d), H / 2 - 120, 1.0, 0.9)
        k = out_back(u / 0.6, 1.2)
        ang = 90 * (1 - k)
        yb = math.sin(u * 3.2) * 10
        hgt = 1150
        shadow(im, W / 2, H / 2 + hgt / 2 + 25, 520 * max(0.3, abs(math.cos(math.radians(ang)))))
        paste(im, spin(self.prod, ang, hgt), W / 2, H / 2 + yb + 40 * (1 - k))
        return im

    def s_product_chips(self, u):
        C, J = self.C, self.J
        im = solid(C["dark"])
        g = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        ImageDraw.Draw(g).ellipse((W / 2 - 520, H / 2 - 520, W / 2 + 520, H / 2 + 520), fill=(*C["field"], 70))
        im.alpha_composite(g.filter(ImageFilter.GaussianBlur(120)))
        ang = 12 * math.sin(u * 2.4)
        hgt = 1050
        shadow(im, W / 2, H / 2 + hgt / 2 + 20, 460)
        paste(im, spin(self.prod, ang, hgt), W / 2, H / 2 + 6 * math.sin(u * 3))
        spots = [(250, 560), (830, 880), (250, 1200)]
        for j, txt in enumerate(J["chips"]):
            t0 = j * 0.4
            if u >= t0:
                k = out_back((u - t0) / 0.3, 2.2)
                c = chip(txt, C)
                x, y = spots[j]
                x = clamp(x, c.width / 2 + 30, W - c.width / 2 - 30)
                paste(im, c, x, y + 4 * math.sin(u * 4 + j), k)
        return im

    def s_behind(self, u, d):  # palavra gigante atrás, produto na frente
        C, J = self.C, self.J
        im = solid(C["dark"])
        w = word(J["behind_word"], 260, C["field"])
        sc = (W * 1.15) / w.width
        push = 1 + 0.08 * (u / d)
        paste(im, w, W / 2, H / 2 - 40, sc * push)
        hgt = 1000 * push
        shadow(im, W / 2, H / 2 + hgt / 2 + 10, 420)
        paste(im, spin(self.prod, -18 + 18 * out_cubic(u / 0.5), hgt), W / 2, H / 2 + 20)
        return im

    def s_end(self, u):
        C, J = self.C, self.J
        im = solid(C["field"])
        k = out_expo(u / 0.35)
        if k < 1:  # revelação circular sobre preto
            base = solid(C["dark"])
            m = Image.new("L", (W, H), 0)
            r = 1200 * k
            ImageDraw.Draw(m).ellipse((W * 0.72 - r, H * 0.5 - r, W * 0.72 + r, H * 0.5 + r), fill=255)
            base.paste(im, (0, 0), m)
            im = base
        hgt = 980
        settle = out_back(u / 0.5, 1.3)
        shadow(im, 760, 960 + hgt / 2 + 10, 380, 90)
        paste(im, spin(self.prod, 0, hgt), 760 + 300 * (1 - settle), 960)
        y = 330
        for j, ln in enumerate(J["end_lines"]):
            t0 = 0.15 + j * 0.12
            if u >= t0:
                kk = out_expo((u - t0) / 0.3)
                w = word(ln, 150, C["dark"] if j < len(J["end_lines"]) - 1 else C["ink"])
                s = min(1.0, 560 / w.width)
                paste(im, w, 60 + w.width * s / 2 - 60 * (1 - kk), y + w.height * s / 2, s, kk)
            y += 150 * 0.98
        if u >= 0.75:
            kk = out_back((u - 0.75) / 0.3, 2)
            f = bold(34)
            lines = J["cta"]
            tw = max(f.getlength(l) for l in lines)
            box = Image.new("RGBA", (int(tw + 70), 46 * len(lines) + 46), (0, 0, 0, 0))
            dd = ImageDraw.Draw(box)
            dd.rounded_rectangle((0, 0, box.width - 1, box.height - 1), 30, fill=(*C["dark"], 255))
            for j, l in enumerate(lines):
                dd.text((35, 23 + 46 * j + 23), l, font=f, fill=C["ink"] if j else (255, 255, 255), anchor="lm")
            paste(im, box, 60 + box.width / 2, y + 90, kk)
        return im

    # ---- timeline ----
    def frame(self, t):
        J, C = self.J, self.C
        whip = 0.0
        if t < 0.5:
            im = self.s_intro(t)
        elif t < 1.5:
            im = self.s_marquee(t - 0.5, 1.0)
        elif t < 2.0:
            im = self.s_slam(J["hook"][1], t - 1.5, C["dark"], C["field"])
        elif t < 3.5:
            u = t - 2.0
            im = self.s_plate(0, u, [(0, 1.35, 1.12, 0.5, 0.4), (0.75, 1.45, 1.38, 0.5, 0.3)])
            self.tag(im, J["plate_tags"][0], 60, 300, u, 0.2)
            if u > 1.3:
                whip = (u - 1.3) / 0.2
        elif t < 5.0:
            im = self.s_product_spin(t - 3.5, 1.5)
        elif t < 6.5:
            im = self.s_product_chips(t - 5.0)
            if t > 6.35:
                whip = (t - 6.35) / 0.15
        elif t < 8.0:
            u = t - 6.5
            im = self.s_plate(1, u, [(0, 1.45, 1.05, 0.55, 0.45), (0.75, 1.5, 1.42, 0.5, 0.62)])
            self.tag(im, J["plate_tags"][1], 60, 300, u, 0.25)
        elif t < 9.5:
            j = int((t - 8.0) / BEAT)
            bg, fg = (C["field"], C["dark"]) if j % 2 == 0 else (C["dark"], C["field"])
            im = self.s_slam(J["verbs"][j], (t - 8.0) - j * BEAT, bg, fg, 230)
        elif t < 11.0:
            im = self.s_behind(t - 9.5, 1.5)
            if t > 10.85:
                whip = (t - 10.85) / 0.15
        elif t < 12.5:
            u = t - 11.0
            im = self.s_plate(2, u, [(0, 1.5, 1.3, 0.25, 0.42), (0.5, 1.4, 1.18, 0.62, 0.45), (1.0, 1.15, 1.0, 0.5, 0.5)])
            self.tag(im, J["plate_tags"][2], 60, 300, u, 0.1)
        elif t < OUTRO:
            im = self.s_end(t - 12.5)
        else:
            im = self.s_outro(t - OUTRO)
        # whip: blur + deslocamento no fim do plano / início do próximo
        if t >= 2.0 and t < 2.12 or t >= 6.5 and t < 6.62 or t >= 11.0 and t < 11.12:
            whip = 1 - (t % 0.5) / 0.12 if t % 0.5 < 0.12 else 0
        if whip > 0:
            im = hblur(im, 140 * whip)
            im = im.transform(im.size, Image.AFFINE, (1, 0, -90 * whip, 0, 1, 0), Image.BILINEAR)
        # tremor de impacto
        sh = 0.0
        for h in self.hits_shake:
            if 0 <= t - h < 0.22:
                sh = max(sh, 16 * (1 - (t - h) / 0.22))
        if sh > 0 and t < 13.0:
            rnd = random.Random(int(t * 1000))
            im = im.transform(im.size, Image.AFFINE, (1, 0, rnd.uniform(-sh, sh), 0, 1, rnd.uniform(-sh, sh)), Image.BILINEAR)
        # flash
        for h in self.hits_flash:
            if 0 <= t - h < 0.1:
                fl = Image.new("RGBA", (W, H), (255, 255, 255, int(200 * (1 - (t - h) / 0.1))))
                im = Image.alpha_composite(im.convert("RGBA"), fl)
        im = im.convert("RGB")
        # vinheta + grão (textura de câmera)
        g = self.grain[int(t * FPS) % len(self.grain)].resize((W, H))
        gr = np.asarray(g).astype(np.int8).astype(np.int16)
        if t < OUTRO:                       # encerramento da marca fica limpo: sem vinheta, grão leve
            dark = Image.new("RGB", (W, H), (0, 0, 0))
            im = Image.composite(dark, im, self.vig)
        else:
            gr = gr // 3
        arr = np.asarray(im).astype(np.int16) + gr[..., None]
        return Image.fromarray(arr.clip(0, 255).astype(np.uint8))


def main():
    folder = os.path.abspath(sys.argv[1])
    mode = sys.argv[2] if len(sys.argv) > 2 else "render"
    K = Kinetic(folder)
    qa = os.path.join(folder, "qa")
    os.makedirs(qa, exist_ok=True)
    if mode == "preview":
        ts = sys.argv[3].split(",")
        ims = [K.frame(float(s)).resize((300, 533)) for s in ts]
        cols = min(5, len(ims))
        rows = (len(ims) + cols - 1) // cols
        sheet = Image.new("RGB", (308 * cols, 541 * rows), "white")
        for i, im in enumerate(ims):
            sheet.paste(im, ((i % cols) * 308, (i // cols) * 541))
        sheet.save(os.path.join(qa, "_kinetic.jpg"), quality=85)
        print("preview", os.path.join(qa, "_kinetic.jpg"))
        return
    out = os.path.join(folder, "kinetic.mp4")
    wr = imageio_ffmpeg.write_frames(out, (W, H), fps=FPS, codec="libx264", quality=None, macro_block_size=1,
                                     pix_fmt_out="yuv420p", output_params=["-crf", "18", "-preset", "medium", "-movflags", "+faststart"])
    wr.send(None)
    for i in range(int(DUR * FPS)):
        wr.send(np.asarray(K.frame(i / FPS)).tobytes())
    wr.close()
    K.frame(14.2).save(os.path.join(folder, "capa_kinetic.jpg"), quality=92)
    print("ok", out, "| logo PROVISÓRIA (falta _engine/brand/<marca>.png)" if K.logo_placeholder else "| logo oficial")


if __name__ == "__main__":
    main()
