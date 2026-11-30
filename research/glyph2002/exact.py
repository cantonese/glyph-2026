"""Decode Type3 glyph bitmaps by rendering a font at the glyph's own ppem (75 px/em for 9 pt at 600 dpi) and
taking the candidate with the highest pixel IoU over shifts (FFT). Prints top-2 with scores."""
import sys, json, numpy as np, freetype
here = sys.argv[0].rsplit("/", 1)[0]; args = sys.argv[1:]; sys.argv = ["x"]; sys.path.insert(0, here)
import match
font, idx, xref_file, out_file, em = args[0], int(args[1]), args[2], args[3], int(args[4])
face = freetype.Face(font, idx)
N, BY, OX = 160, 120, 20
def render(cp):
    face.set_pixel_sizes(0, em); face.load_char(chr(cp), freetype.FT_LOAD_RENDER); g = face.glyph; bm = g.bitmap
    if bm.rows == 0: return None
    a = np.array(bm.buffer, np.uint8).reshape(bm.rows, bm.pitch)[:, :bm.width] > 127
    cv = np.zeros((N, N), bool); t, l = BY - g.bitmap_top, OX + g.bitmap_left
    if t < 0 or l < 0 or t + bm.rows > N or l + bm.width > N: return None
    cv[t:t + bm.rows, l:l + bm.width] = a; return cv
def query(x):
    q, _ = match.type3_bitmap(x); c = np.zeros((N, N), bool); c[BY - 100:BY + 28, OX - 12:OX + 116] = q[:, :N - OX + 12]; return c
have = {cp for cp, _ in face.get_chars()}
pool = sorted(cp for cp in have if cp in match.BIG5 or 0x21 <= cp <= 0x7E or 0x3000 <= cp <= 0x303F or 0xFF01 <= cp <= 0xFF5E)
R, keep = [], []
for cp in pool:
    r = render(cp)
    if r is not None and r.any(): R.append(r.astype(np.float32)); keep.append(cp)
R = np.stack(R); FR = np.fft.rfft2(R); nR = R.sum((1, 2))
out = {}
for x in json.load(open(xref_file)):
    q = query(x).astype(np.float32); Fq = np.fft.rfft2(q); nq = q.sum(); s = np.zeros(len(keep), np.float32)
    for k in range(0, len(keep), 500):
        inter = np.fft.irfft2(Fq[None] * np.conj(FR[k:k + 500]), s=(N, N)).reshape(min(500, len(keep) - k), -1).max(1)
        s[k:k + 500] = inter / (nq + nR[k:k + 500] - inter)
    top = np.argsort(-s)[:2]
    out[x] = [(chr(keep[i]), round(float(s[i]), 3)) for i in top]
json.dump({str(k): v for k, v in out.items()}, open(out_file, "w"), ensure_ascii=False)
sc = sorted(v[0][1] for v in out.values())
print("pool", len(keep), "| best IoU: min", sc[0], "median", sc[len(sc) // 2], "| margin<0.05:", sum(1 for v in out.values() if v[0][1] - v[1][1] < 0.05))
