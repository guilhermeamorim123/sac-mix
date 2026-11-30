"""Motor de montagem do Reels (motion-sazonal).

Pasta da peça (job):
  keyframes/k1.png k2.png k3.png   imagens-base 9:16 (obrigatório)
  clips/a.mp4                      clipe IA da cena 1 (opcional; sem ele a cena 1 é animada localmente)
  job.json                         textos, tema e layout (ver job.example.json)

uso:
  python render.py <pasta> preview 1.5,4.4,7,9.5,14.5   -> qa/t*.jpg + qa/_sheet.jpg
  python render.py <pasta>                              -> reels.mp4 (1080x1920, 30fps, 15s) + capa.jpg
  python render.py <pasta> verify                       -> confere o MP4 gerado
"""
import json, math, os, random, sys
import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont
import imageio_ffmpeg

W, H, FPS, DUR, XF = 1080, 1920, 30, 15.0, 0.4
ENGINE = os.path.dirname(os.path.abspath(__file__))


def hexrgb(h):
    h = h.lstrip("#")
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))


def ease(x):
    x = min(max(x, 0.0), 1.0)
    return 1 - (1 - x) ** 3


def cover(im):
    r = max(W / im.width, H / im.height)
    im = im.resize((round(im.width * r), round(im.height * r)), Image.LANCZOS)
    l, t = (im.width - W) // 2, (im.height - H) // 2
    return im.crop((l, t, l + W, t + H))


def zoom(im, s, ax, ay):
    if abs(s - 1.0) < 1e-4:
        return im
    cw, ch = W / s, H / s
    l, t = ax * W - ax * cw, ay * H - ay * ch
    return im.resize((W, H), Image.BICUBIC, box=(l, t, l + cw, t + ch))


def font(name, size, var=None):
    f = ImageFont.truetype(os.path.join(ENGINE, "fonts", name), size)
    if var:
        f.set_variation_by_name(var)
    return f


FONTS = {
    "display": lambda s: font("Anton-Regular.ttf", s),
    "serif": lambda s: font("PlayfairDisplay.ttf", s, "Black"),
    "sans": lambda s: font("Montserrat.ttf", s, "Bold"),
}


def fit(kind, txt, maxw, start):
    s = start
    while FONTS[kind](s).getlength(txt) > maxw and s > 18:
        s -= 2
    return FONTS[kind](s)


def scrim(box, alpha, rgb):
    m = Image.new("L", (W, H), 0)
    ImageDraw.Draw(m).rounded_rectangle(box, 40, fill=alpha)
    m = m.filter(ImageFilter.GaussianBlur(55))
    lay = Image.new("RGBA", (W, H), (*rgb, 255))
    lay.putalpha(m)
    return lay


def draw_text(lay, txt, f, col, x, y, anchor):
    sh = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    ImageDraw.Draw(sh).text((x + 3, y + 4), txt, font=f, fill=(0, 0, 0, 160), anchor=anchor)
    lay = Image.alpha_composite(lay, sh.filter(ImageFilter.GaussianBlur(4)))
    ImageDraw.Draw(lay).text((x, y), txt, font=f, fill=col, anchor=anchor)
    return lay


# ---------------- blocos de texto ----------------
def block_title(spec, C):
    """título empilhado: lines (display) + sub (serif) numa coluna/caixa."""
    x0, x1 = spec["box"][0], spec["box"][2]
    y = spec["box"][1]
    align = spec.get("align", "left")
    ax = {"left": x0, "right": x1, "center": (x0 + x1) // 2}[align]
    anc = {"left": "ls", "right": "rs", "center": "ms"}[align]
    lay = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    items = []
    lines = spec.get("lines", [])
    big = fit("display", max(lines, key=len), x1 - x0, spec.get("size", 110)) if lines else None
    for ln in lines:
        y += big.size
        items.append((ln, big, C["text"], ax, y, anc))
        y += int(big.size * 0.04)
    if spec.get("sub"):
        sub = fit("serif", max(spec["sub"], key=len), x1 - x0, spec.get("sub_size", 64))
        for ln in spec["sub"]:
            y += int(sub.size * 1.12)
            items.append((ln, sub, C["accent"], ax, y, anc))
    if spec.get("scrim", True):
        lay = Image.alpha_composite(lay, scrim((x0 - 50, spec["box"][1] - 30, x1 + 50, y + 40), 195, C["scrim"]))
    for it in items:
        lay = draw_text(lay, *it)
    return lay


def block_pills(spec, C):
    f = FONTS["sans"](spec.get("size", 30))
    lay = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(lay)
    x, y = spec["x"], spec["y"]
    for txt in spec["items"]:
        tw = f.getlength(txt)
        d.rounded_rectangle((x - 26, y - 40, int(x + 40 + tw + 30), y + 40), 40, fill=(*C["pill"], 235))
        d.ellipse((x + 2, y - 9, x + 20, y + 9), fill=(*C["accent"], 255))
        d.text((x + 40, y), txt, font=f, fill=C["text"], anchor="lm")
        y += spec.get("step", 104)
    return lay


def block_cta(spec, C):
    f = FONTS["sans"](spec.get("size", 36))
    lines = spec["lines"]
    tw = max(f.getlength(l) for l in lines)
    lh = int(f.size * 1.25)
    cx, cy = spec["x"], spec["y"]
    hh = lh * len(lines) / 2
    box = (int(cx - tw / 2 - 36), int(cy - hh - 26), int(cx + tw / 2 + 36), int(cy + hh + 26))
    lay = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    ImageDraw.Draw(lay).rounded_rectangle(box, 34, fill=(*C["cta"], 245), outline=(*C["accent"], 255), width=3)
    for i, l in enumerate(lines):
        y = cy - hh + lh * (i + 0.5)
        lay = draw_text(lay, l, f, C["text"] if i == 0 else C["accent"], cx, int(y), "mm")
    return lay


BLOCKS = {"title": block_title, "pills": block_pills, "cta": block_cta}


# ---------------- partículas e luz ----------------
class Particles:
    def __init__(self, kind, n, seed, avoid, C):
        rnd = random.Random(seed)
        self.kind, self.avoid = kind, avoid
        conf = [C["accent"], C["cta"], C["text"], C.get("extra", C["accent"])]
        self.p = []
        for _ in range(n):
            self.p.append(dict(x=rnd.random() * W, y=rnd.random() * H, r=rnd.uniform(1.6, 4.2) * (2.2 if kind == "confetti" else 1),
                               a=rnd.uniform(0.3, 0.8), v=rnd.uniform(25, 70) * (2.5 if kind == "confetti" else 1),
                               ph=rnd.random() * 6.28, sw=rnd.uniform(8, 26), col=rnd.choice(conf)))

    def layer(self, t):
        lay = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        d = ImageDraw.Draw(lay)
        for q in self.p:
            up = self.kind in ("gold", "sparks")
            y = (q["y"] + q["v"] * t * (-1 if up else 1)) % H
            x = q["x"] + math.sin(t * 1.3 + q["ph"]) * q["sw"]
            if self.avoid and self.avoid[0] < x < self.avoid[2] and self.avoid[1] < y < self.avoid[3]:
                continue
            tw = 0.6 + 0.4 * math.sin(t * 3 + q["ph"])
            col = {"snow": (255, 255, 255), "gold": q["col"], "sparks": (255, 214, 140)}.get(self.kind, q["col"])
            a, r = int(255 * q["a"] * (tw if self.kind != "snow" else 1)), q["r"]
            if self.kind == "confetti":
                ang = t * 4 + q["ph"]
                dx, dy = r * 1.6 * math.cos(ang), r * 0.7
                d.polygon([(x - dx, y - dy), (x + dx, y - dy), (x + dx, y + dy), (x - dx, y + dy)], fill=(*col, a))
            else:
                d.ellipse((x - r, y - r, x + r, y + r), fill=(*col, a))
        return lay.filter(ImageFilter.GaussianBlur(1.2 if self.kind != "confetti" else 0.6))


def sweep(t, t0, t1):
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


# ---------------- cenas ----------------
class Job:
    def __init__(self, folder):
        self.dir = folder
        J = json.load(open(os.path.join(folder, "job.json"), encoding="utf-8"))
        self.J = J
        pal = J["palette"]
        self.C = {k: hexrgb(v) for k, v in pal.items()}
        self.k = [cover(Image.open(os.path.join(folder, "keyframes", f"k{i}.png")).convert("RGB")) for i in (1, 2, 3)]
        clip = os.path.join(folder, "clips", "a.mp4")
        self.a = None
        if os.path.exists(clip):
            rd = imageio_ffmpeg.read_frames(clip)
            meta = next(rd)
            self.a = [cover(Image.frombytes("RGB", meta["size"], fr)) for fr in rd]
            self.a_fps = meta["fps"]
        S = J["scenes"]
        self.S = S
        self.parts = [Particles(s.get("particles", "none"), s.get("n", 70), 7 + i * 4, s.get("avoid"), self.C)
                      if s.get("particles", "none") != "none" else None for i, s in enumerate(S)]
        self.txt = []
        for i, s in enumerate(S):
            lays = [(BLOCKS[b["type"]](b, self.C), b.get("t_in", 0.9), b.get("t_out")) for b in s.get("text", [])]
            self.txt.append(lays)

    def scene(self, i, t):
        s = self.S[i]
        if i == 0 and self.a is not None:
            im = self.a[min(int(t * self.a_fps), len(self.a) - 1)]
        else:
            mv = s.get("move", {"from": 1.0, "to": 1.07, "ax": 0.5, "ay": 0.4, "dur": 5.4})
            sc = mv["from"] + (mv["to"] - mv["from"]) * ease(t / mv["dur"])
            im = zoom(self.k[i], sc, mv["ax"], mv["ay"])
        im = im.convert("RGBA")
        if self.parts[i]:
            im = Image.alpha_composite(im, self.parts[i].layer(t))
        if s.get("sweep"):
            sw = sweep(t, *s["sweep"])
            if sw:
                im = Image.alpha_composite(im, sw)
        return im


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


def frame(job, t):
    b1, b2 = 5.0, 10.0
    loc = [t, t - b1 + XF / 2, t - b2 + XF / 2]
    if t < b1 - XF / 2:
        im = job.scene(0, loc[0])
    elif t < b1 + XF / 2:
        im = Image.blend(job.scene(0, loc[0]), job.scene(1, loc[1]), (t - (b1 - XF / 2)) / XF)
    elif t < b2 - XF / 2:
        im = job.scene(1, loc[1])
    elif t < b2 + XF / 2:
        im = Image.blend(job.scene(1, loc[1]), job.scene(2, loc[2]), (t - (b2 - XF / 2)) / XF)
    else:
        im = job.scene(2, loc[2])
    starts = [0, b1, b2]
    for i, lays in enumerate(job.txt):
        for lay, t_in, t_out in lays:
            im = with_text(im, lay, t, starts[i] + t_in, starts[i] + t_out if t_out else None)
    return im.convert("RGB")


def ffmpeg():
    return imageio_ffmpeg.get_ffmpeg_exe()


def main():
    folder = os.path.abspath(sys.argv[1])
    mode = sys.argv[2] if len(sys.argv) > 2 else "render"
    qa = os.path.join(folder, "qa")
    os.makedirs(qa, exist_ok=True)
    if mode == "verify":
        import subprocess
        out = os.path.join(folder, "reels.mp4")
        info = subprocess.run([ffmpeg(), "-hide_banner", "-i", out], capture_output=True, text=True).stderr
        print([l.strip() for l in info.splitlines() if "Duration" in l or "Video:" in l])
        fr = [np.asarray(Image.open(p), float) for p in _grab(out, [13.0, 14.9], qa)]
        print("encerramento estável (dif média):", round(abs(fr[0] - fr[1]).mean() / 255, 4))
        return
    job = Job(folder)
    if mode == "preview":
        ts = sys.argv[3].split(",")
        ims = []
        for s in ts:
            im = frame(job, float(s))
            im.save(os.path.join(qa, f"t{s}.jpg"), quality=85)
            ims.append(im.resize((360, 640)))
        sheet = Image.new("RGB", (370 * len(ims), 640), "white")
        for i, im in enumerate(ims):
            sheet.paste(im, (i * 370, 0))
        sheet.save(os.path.join(qa, "_sheet.jpg"), quality=85)
        print("preview:", os.path.join(qa, "_sheet.jpg"))
        return
    out = os.path.join(folder, "reels.mp4")
    wr = imageio_ffmpeg.write_frames(out, (W, H), fps=FPS, codec="libx264", quality=None, macro_block_size=1,
                                     pix_fmt_out="yuv420p", output_params=["-crf", "18", "-preset", "medium", "-movflags", "+faststart"])
    wr.send(None)
    for i in range(int(DUR * FPS)):
        wr.send(np.asarray(frame(job, i / FPS)).tobytes())
    wr.close()
    frame(job, 14.5).save(os.path.join(folder, "capa.jpg"), quality=92)
    print("ok", out)


def _grab(video, ts, qa):
    import subprocess
    paths = []
    for t in ts:
        p = os.path.join(qa, f"v_{t}.jpg")
        subprocess.run([ffmpeg(), "-loglevel", "error", "-y", "-ss", str(t), "-i", video, "-frames:v", "1", p])
        paths.append(p)
    return paths


if __name__ == "__main__":
    main()
