"""Match glyph2002 Type3 bitmaps against a font rendered in the same frame (92 px/em, baseline-aligned)."""
import sys, re, json, numpy as np, pymupdf, freetype, unicodedata
ROOT = "/Users/nathanhammond/repos/font-decomposition"
doc = pymupdf.open(f"{ROOT}/data/ccli/pdf/glyph.pdf")
W, H, OX, BY = 128, 128, 12, 100           # canvas, origin x, baseline y (y down)

def type3_bitmap(x):
    st = doc.xref_stream(x)
    wx, llx, lly, urx, ury = map(float, re.match(rb"\s*([-\d.]+)\s+[-\d.]+\s+([-\d.]+)\s+([-\d.]+)\s+([-\d.]+)\s+([-\d.]+)\s+d1", st).groups())
    a, b, c, d, e, f = map(float, re.search(rb"([-\d.]+)\s+([-\d.]+)\s+([-\d.]+)\s+([-\d.]+)\s+([-\d.]+)\s+([-\d.]+)\s+cm", st).groups())
    w, h = map(int, re.search(rb"/W (\d+)\s*/H (\d+)", st).groups())
    data = st[st.find(b"ID\n") + 3:]
    rowb = (w + 7) // 8
    bits = np.unpackbits(np.frombuffer(data[:rowb * h], np.uint8).reshape(h, rowb), axis=1)[:, :w]
    ink = (bits == 0)                          # image mask: 0 paints
    cv = np.zeros((H, W), bool)
    top, left = int(round(BY - (f + d))), int(round(OX + e))
    y0, x0 = max(top, 0), max(left, 0)
    cv[y0:top + h, x0:left + w] = ink[y0 - top:H - top, x0 - left:W - left][:min(h, H - top) - (y0 - top), :min(w, W - left) - (x0 - left)]
    return cv, (a, d)

def render(face, cp, em):
    face.set_pixel_sizes(0, em)
    face.load_char(chr(cp), freetype.FT_LOAD_RENDER)
    g = face.glyph; bm = g.bitmap
    if bm.rows == 0: return None
    a = np.array(bm.buffer, np.uint8).reshape(bm.rows, bm.pitch)[:, :bm.width] > 96
    cv = np.zeros((H, W), bool)
    top, left = BY - g.bitmap_top, OX + g.bitmap_left
    if top < 0 or left < 0 or top + bm.rows > H or left + bm.width > W: return None
    cv[top:top + bm.rows, left:left + bm.width] = a
    return cv

def feat(cv):
    """Shape: the ink cropped to its box, resized to 32×32, blurred, unit length. Geometry: the box in em units."""
    from PIL import Image, ImageFilter
    ys, xs = np.nonzero(cv)
    y0, y1, x0, x1 = ys.min(), ys.max() + 1, xs.min(), xs.max() + 1
    crop = Image.fromarray((cv[y0:y1, x0:x1] * 255).astype(np.uint8))
    side = max(y1 - y0, x1 - x0)                 # keep the aspect: pad to a square first
    sq = Image.new("L", (side, side)); sq.paste(crop, ((side - (x1 - x0)) // 2, (side - (y1 - y0)) // 2))
    v = np.asarray(sq.resize((48, 48), Image.BILINEAR).filter(ImageFilter.GaussianBlur(0.7)), np.float32).ravel()
    n = np.linalg.norm(v)
    return (v / n if n else v), np.array([x0 - OX, BY - y1, x1 - OX, BY - y0], np.float32)

RANGES = [(0x21, 0x7E), (0x2000, 0x206F), (0x2E80, 0x2FDF), (0x3000, 0x303F), (0x3400, 0x4DBF), (0x4E00, 0x9FFF),
          (0xF900, 0xFAFF), (0xFF01, 0xFF5E)]
def _big5():
    out = set()
    for hi in range(0xA1, 0xFA):
        for lo in list(range(0x40, 0x7F)) + list(range(0xA1, 0xFF)):
            try: out.add(ord(bytes([hi, lo]).decode("big5")))
            except UnicodeDecodeError: pass
    return out
BIG5 = _big5()
def candidates(face):
    """Big5 characters (a 2002 Big5-era document) plus ASCII; the font must have them."""
    have = {cp for cp, _ in face.get_chars()}
    return sorted(cp for cp in (BIG5 | set(range(0x21, 0x7F))) if cp in have)

if __name__ == "__main__":
    font_path, index = sys.argv[1], int(sys.argv[2]) if len(sys.argv) > 2 else 0
    xrefs = [int(x) for x in json.load(open(sys.argv[3]))] if len(sys.argv) > 3 else None
    face = freetype.Face(font_path, index)
    q = {x: type3_bitmap(x) for x in xrefs}
    em = int(sys.argv[5]) if len(sys.argv) > 5 else 92
    cps = candidates(face)
    C, G, keep = [], [], []
    for cp in cps:
        cv = render(face, cp, em)
        if cv is not None and cv.any():
            f_, g_ = feat(cv); C.append(f_); G.append(g_); keep.append(cp)
    C, G = np.stack(C), np.stack(G)
    out = {}
    for x, (cv, _) in q.items():
        f_, g_ = feat(cv)
        geo = np.abs(G - g_).sum(axis=1) / em          # box difference, in ems
        s = C @ f_ - 0.5 * geo
        top = np.argsort(-s)[:3]
        out[x] = [(chr(keep[i]), round(float(s[i]), 3)) for i in top]
    json.dump({str(k): v for k, v in out.items()}, open(sys.argv[4], "w"), ensure_ascii=False)
    sc = [v[0][1] for v in out.values()]
    print(font_path.split("/")[-1], index, "candidates", len(keep), "| best-score median", round(float(np.median(sc)), 3), "min", min(sc))
