"""Heading bitmaps vs a regular Ming emboldened by an outline stroke of s % of the em (≈ Typst text stroke)."""
import sys, json
here = sys.argv[0].rsplit("/", 1)[0]
src = open(here + "/decode_all.py").read().split("# glyphs to decode")[0]
sys.argv = ["x", "data/ccli/pdf/glyph.pdf", "data/ccli/glyph2002_glyphs.json", "/dev/null"]
exec(src)
gm = json.load(open("data/ccli/glyph2002_glyphs.json", encoding="utf-8"))
bold = {k: dict(v, xref=v["xref"], ppem=int(re.search(r"at (\d+) px", v["source"]).group(1))) for k, v in gm.items() if "bold heading" in v["source"] and v["source"].startswith("DFKai")}
def render_b(face, cp, ppem, s):
    N, BY, OX = frame(ppem); face.set_pixel_sizes(0, ppem)
    face.load_char(chr(cp), freetype.FT_LOAD_NO_BITMAP | freetype.FT_LOAD_NO_HINTING)
    g = face.glyph
    if s: freetype.raw.FT_Outline_Embolden(freetype.ctypes.byref(g._FT_GlyphSlot.contents.outline), int(s / 100 * ppem * 64))      # total stroke growth s % em (both axes)
    g.render(freetype.FT_RENDER_MODE_NORMAL); bm = g.bitmap
    a = np.array(bm.buffer, np.uint8).reshape(bm.rows, bm.pitch)[:, :bm.width] > 127
    cv = np.zeros((N, N), bool); t, l = BY - g.bitmap_top, OX + g.bitmap_left
    ys, xs = np.nonzero(a); ys, xs = ys + t, xs + l; ok = (ys >= 0) & (ys < N) & (xs >= 0) & (xs < N)
    cv[ys[ok], xs[ok]] = True; return cv
def corr(q, c, rr):
    x = np.fft.irfft2(np.fft.rfft2(q) * np.conj(np.fft.rfft2(c)), s=q.shape)
    w = np.concatenate([x[:, :rr + 1], x[:, -rr:]], 1); w = np.concatenate([w[:rr + 1], w[-rr:]], 0)
    i = w.max(); return i / (q.sum() + c.sum() - i)
items = [(k, v) for k, v in bold.items() if ord(gm[k]["char"][0]) > 0x2E80]
for path in ["data/external/winxp-sp3-tw/I386/kaiu.ttf"]:
    face = freetype.Face(path, 0)
    for s in [0, 1.5, 2, 2.5, 3]:
        sc = []
        for k, v in items:
            ppem = v["ppem"]; frame(ppem); q = bitmap(v["xref"], ppem).astype(np.float32)
            sc.append(corr(q, render_b(face, ord(gm[k]["char"]), ppem, s).astype(np.float32), max(4, ppem // 12)))
        print(path.split("/")[-1], s, round(float(np.median(sc)), 3), round(float(np.mean(sc)), 3), flush=True)
