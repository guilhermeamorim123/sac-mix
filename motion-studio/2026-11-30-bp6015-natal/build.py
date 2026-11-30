"""Monta o Reels de Natal do Mixer BTOP BP-6015 (modo econômico).

Cena A (0-5 s)  : clipe de IA (Seedance) a partir do keyframe 1
Cena B (5-10 s) : keyframe 2 animado localmente (zoom lento, pó dourado, varredura de luz)
Cena C (10-15 s): keyframe 3 animado localmente (dolly-out, neve leve, 2 s finais estáveis)
Texto e CTA entram na pós, fora das áreas de UI do Reels (topo 250 px, base 420 px).

uso: python build.py [preview t1,t2,...]   -> salva frames de conferência em qa/
     python build.py                       -> renderiza reels.mp4
"""
import math, random, sys, os
import numpy as np
from PIL import Image, ImageDraw, ImageFont, ImageFilter
import imageio_ffmpeg

W, H, FPS, DUR = 1080, 1920, 30, 15.0
XF = 0.4  # duração das dissoluções
HERE = os.path.dirname(os.path.abspath(__file__))
P = lambda *a: os.path.join(HERE, *a)

EVERGREEN = (15, 61, 46)
GOLD = (222, 186, 102)
CREAM = (246, 238, 222)
CRANBERRY = (142, 27, 44)


def ease(x):  # cubic-bezier(0.22,1,0.36,1) aproximado por ease-out cúbico
    x = min(max(x, 0.0), 1.0)
    return 1 - (1 - x) ** 3


def cover(im, w=W, h=H):
    r = max(w / im.width, h / im.height)
    im = im.resize((round(im.width * r), round(im.height * r)), Image.LANCZOS)
    l, t = (im.width - w) // 2, (im.height - h) // 2
    return im.crop((l, t, l + w, t + h))


def zoom(im, s, ax, ay):
    """escala s (>=1) ancorada no ponto normalizado (ax, ay)."""
    if s == 1.0:
        return im
    cw, ch = W / s, H / s
    l = ax * W - ax * cw
    t = ay * H - ay * ch
    return im.resize((W, H), Image.BICUBIC, box=(l, t, l + cw, t + ch))


def font(path, size, var=None):
    f = ImageFont.truetype(P("fonts", path), size)
    if var:
        f.set_variation_by_name(var)
    return f


# ---------- textos ----------
def text_layer(lines, scrim_box=None):
    """lines: [(texto, fonte, cor, x, y, anchor)] -> RGBA"""
    lay = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    if scrim_box:
        sc = Image.new("L", (W, H), 0)
        ImageDraw.Draw(sc).rounded_rectangle(scrim_box, 40, fill=195)
        sc = sc.filter(ImageFilter.GaussianBlur(55))
        dark = Image.new("RGBA", (W, H), (6, 18, 14, 255))
        dark.putalpha(sc)
        lay = Image.alpha_composite(lay, dark)
    d = ImageDraw.Draw(lay)
    for item in lines:
        if item[0] == "PILL":
            _, box, fill = item
            d.rounded_rectangle(box, radius=(box[3] - box[1]) // 2, fill=fill)
            continue
        txt, f, col, x, y, anchor = item
        # sombra suave
        sh = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        ImageDraw.Draw(sh).text((x + 3, y + 4), txt, font=f, fill=(0, 0, 0, 160), anchor=anchor)
        lay = Image.alpha_composite(lay, sh.filter(ImageFilter.GaussianBlur(4)))
        d = ImageDraw.Draw(lay)
        d.text((x, y), txt, font=f, fill=col, anchor=anchor)
    return lay


def build_texts(L):
    anton = lambda s: font("Anton-Regular.ttf", s)
    play = lambda s: font("PlayfairDisplay.ttf", s, "Black")
    mont = lambda s: font("Montserrat.ttf", s, "Bold")
    def fit(fn, txt, maxw, start):
        s = start
        while fn(s).getlength(txt) > maxw and s > 20:
            s -= 2
        return fn(s)

    # cena A: coluna estreita à direita do cabo, alinhada à direita
    colw = L["A_x"] - L["A_left"]
    a1, a2 = fit(anton, "CHOCOLATE", colw, 110), None
    items, y = [], L["A_y"]
    for w_ in ("CHOCOLATE", "QUENTE"):
        items.append((w_, a1, CREAM, L["A_x"], y, "rs"))
        y += int(a1.size * 1.02)
    a2 = fit(play, "cremoso em", colw, 64)
    for w_ in ("cremoso em", "segundos"):
        y += int(a2.size * 0.15)
        items.append((w_, a2, GOLD, L["A_x"], y, "rs"))
        y += int(a2.size * 1.0)
    A = text_layer(items, (L["A_left"] - 50, L["A_y"] - a1.size - 40, W, y + 30))
    feats = ["3 VELOCIDADES", "RECARREGÁVEL USB-C", "COPO DE 300 ML"]
    fb = mont(L["B_size"])
    items = []
    for i, ftxt in enumerate(feats):
        y = L["B_y"] + i * L["B_step"]
        tw = fb.getlength(ftxt)
        items.append(("PILL", (L["B_x"] - 26, y - 40, int(L["B_x"] + 40 + tw + 30), y + 40), (*EVERGREEN, 235)))
        items.append(("PILL", (L["B_x"] + 2, y - 9, L["B_x"] + 20, y + 9), (*GOLD, 255)))
        items.append((ftxt, fb, CREAM, L["B_x"] + 40, y, "lm"))
    B = text_layer(items)
    C1 = text_layer([
        ("O PRESENTE CERTO", anton(L["C_size"]), CREAM, L["C_x"], L["C_y"], "ms"),
        ("neste Natal", play(L["C_size2"]), GOLD, L["C_x2"], L["C_y2"], L["C_anchor2"]),
    ], L.get("C_scrim"))
    # CTA em 2 linhas sobre a caixa de presente (cenário, não produto)
    cf = mont(L["CTA_size"])
    l1, l2 = "GARANTA O SEU", "ANTES DO NATAL"
    tw = max(cf.getlength(l1), cf.getlength(l2))
    cx, cy = L["CTA_x"], L["CTA_y"]
    lh = int(cf.size * 1.25)
    box = (int(cx - tw / 2 - 36), cy - lh - 26, int(cx + tw / 2 + 36), cy + lh + 26)
    lay = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    ImageDraw.Draw(lay).rounded_rectangle(box, 34, fill=(*CRANBERRY, 245), outline=(*GOLD, 255), width=3)
    C2 = Image.alpha_composite(lay, text_layer([
        (l1, cf, CREAM, cx, cy - lh // 2, "mm"),
        (l2, cf, GOLD, cx, cy + lh // 2, "mm"),
    ]))
    return {"A": A, "B": B, "C1": C1, "C2": C2}


# ---------- partículas ----------
class Particles:
    def __init__(self, n, seed, kind, avoid=None):
        rnd = random.Random(seed)
        self.kind, self.avoid = kind, avoid
        self.p = [dict(x=rnd.random() * W, y=rnd.random() * H, r=rnd.uniform(1.6, 4.2),
                       a=rnd.uniform(0.25, 0.75), v=rnd.uniform(25, 70),
                       ph=rnd.random() * 6.28, sw=rnd.uniform(8, 26)) for _ in range(n)]

    def layer(self, t):
        lay = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        d = ImageDraw.Draw(lay)
        col = GOLD if self.kind == "gold" else (255, 255, 255)
        for q in self.p:
            dy = q["v"] * t * (-1 if self.kind == "gold" else 1)
            y = (q["y"] + dy) % H
            x = q["x"] + math.sin(t * 1.3 + q["ph"]) * q["sw"]
            if self.avoid:
                ax0, ay0, ax1, ay1 = self.avoid
                if ax0 < x < ax1 and ay0 < y < ay1:
                    continue
            tw = 0.6 + 0.4 * math.sin(t * 3 + q["ph"]) if self.kind == "gold" else 1
            a = int(255 * q["a"] * tw)
            r = q["r"]
            d.ellipse((x - r, y - r, x + r, y + r), fill=(*col, a))
        return lay.filter(ImageFilter.GaussianBlur(1.2))


def sweep(t, t0, t1):
    """faixa de luz diagonal passando da esquerda para a direita."""
    if not (t0 <= t <= t1):
        return None
    k = (t - t0) / (t1 - t0)
    cx = -300 + k * (W + 600)
    xs = np.arange(W)[None, :] + np.arange(H)[:, None] * 0.35
    a = np.exp(-((xs - cx - 300) ** 2) / (2 * 110 ** 2)) * 38
    lay = np.zeros((H, W, 4), np.uint8)
    lay[..., 0:3] = (255, 236, 200)
    lay[..., 3] = a.astype(np.uint8)
    return Image.fromarray(lay, "RGBA")


# ---------- cenas ----------
class Scenes:
    def __init__(self, L):
        self.L = L
        self.k2 = cover(Image.open(P("keyframes", "k2.png")).convert("RGB"))
        self.k3 = cover(Image.open(P("keyframes", "k3.png")).convert("RGB"))
        if os.path.exists(P("clips", "a.mp4")):
            rd = imageio_ffmpeg.read_frames(P("clips", "a.mp4"))
            meta = next(rd)
            sw, sh = meta["size"]
            self.a = [cover(Image.frombytes("RGB", (sw, sh), fr)) for fr in rd]
            self.a_fps = meta["fps"]
        else:  # só para pré-visualizar layout antes do clipe chegar
            self.a, self.a_fps = [cover(Image.open(P("keyframes", "k1.png")).convert("RGB"))], 30
        self.gold = Particles(70, 7, "gold", avoid=L["B_avoid"])
        self.snow = Particles(90, 11, "snow", avoid=L["C_avoid"])
        self.T = build_texts(L)

    def A(self, t):
        i = min(int(t * self.a_fps), len(self.a) - 1)
        return self.a[i].convert("RGBA")

    def B(self, t):  # t local 0..5(+XF)
        s = 1.0 + 0.07 * ease(t / 5.4)
        im = zoom(self.k2, s, 0.62, 0.30).convert("RGBA")
        im = Image.alpha_composite(im, self.gold.layer(t))
        sw = sweep(t, 0.8, 3.0)
        return Image.alpha_composite(im, sw) if sw else im

    def C(self, t):  # t local 0..5 ; dolly-out 0..3, estável 3..5
        s = 1.06 - 0.06 * ease(t / 3.0)
        im = zoom(self.k3, s, 0.60, 0.19).convert("RGBA")
        return Image.alpha_composite(im, self.snow.layer(t))


def with_text(im, lay, t, t_in, t_out=None, rise=28):
    if t < t_in or (t_out and t > t_out):
        return im
    k = ease((t - t_in) / 0.45)
    if t_out:
        k = min(k, ease((t_out - t) / 0.35))
    l = lay.copy()
    l.putalpha(l.getchannel("A").point(lambda v: int(v * k)))
    off = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    off.paste(l, (0, int(rise * (1 - k))), l)
    return Image.alpha_composite(im, off)


def frame(S, t):
    if t < 5 - XF / 2:
        im = S.A(t)
    elif t < 5 + XF / 2:
        k = (t - (5 - XF / 2)) / XF
        im = Image.blend(S.A(t), S.B(t - 5 + XF / 2), k)
    elif t < 10 - XF / 2:
        im = S.B(t - 5 + XF / 2)
    elif t < 10 + XF / 2:
        k = (t - (10 - XF / 2)) / XF
        im = Image.blend(S.B(t - 5 + XF / 2), S.C(t - 10 + XF / 2), k)
    else:
        im = S.C(t - 10 + XF / 2)
    im = with_text(im, S.T["A"], t, 0.9, 4.6)
    im = with_text(im, S.T["B"], t, 5.6, 9.6)
    im = with_text(im, S.T["C1"], t, 10.7)
    im = with_text(im, S.T["C2"], t, 11.6)
    return im.convert("RGB")


LAYOUT = dict(
    # cena A: coluna direita, sobre a árvore
    A_x=1040, A_left=700, A_y=470,
    # cena B: lista à esquerda, sobre o bokeh
    B_x=66, B_y=360, B_step=104, B_size=29,
    B_avoid=(470, 0, 1080, 1920),
    # cena C: título no topo, acima do cabo; "neste Natal" à esquerda; CTA na faixa de baixo
    C_x=540, C_y=355, C_size=92, C_x2=60, C_y2=470, C_anchor2="ls", C_size2=66,
    C_scrim=(40, 240, 1040, 500),
    CTA_x=245, CTA_y=1130, CTA_size=36,
    C_avoid=(420, 330, 860, 1560),
)

if __name__ == "__main__":
    S = Scenes(LAYOUT)
    os.makedirs(P("qa"), exist_ok=True)
    if len(sys.argv) > 2 and sys.argv[1] == "preview":
        for ts in sys.argv[2].split(","):
            frame(S, float(ts)).save(P("qa", f"t{ts}.jpg"), quality=85)
        sys.exit()
    out = P("reels.mp4")
    wr = imageio_ffmpeg.write_frames(out, (W, H), fps=FPS, codec="libx264", quality=None,
                                     macro_block_size=1, pix_fmt_out="yuv420p",
                                     output_params=["-crf", "18", "-preset", "slow", "-movflags", "+faststart"])
    wr.send(None)
    n = int(DUR * FPS)
    for i in range(n):
        wr.send(np.asarray(frame(S, i / FPS)).tobytes())
    wr.close()
    frame(S, 14.5).save(P("capa.jpg"), quality=92)
    print("ok", out)
