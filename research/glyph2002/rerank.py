"""Shortlist by shape+geometry, then rerank by best normalised cross-correlation over sizes and shifts."""
import sys, json, numpy as np, freetype
sys.path.insert(0, sys.argv[0].rsplit("/", 1)[0]); sys_argv = sys.argv; sys.argv = ["x"]
import match
from scipy.ndimage import binary_dilation
sys.argv = sys_argv
font_path, index, xref_file, out_file = sys.argv[1], int(sys.argv[2]), sys.argv[3], sys.argv[4]
face = freetype.Face(font_path, index)
PUNCT = "：。，、；？！（）｛｝「」『』〔〕【】《》〈〉…—－‧·．,.:;()[]{}<>!?-~/\\'\"*+=_|"
def is_hanzi(cp): return 0x4E00 <= cp <= 0x9FFF or 0x3400 <= cp <= 0x4DBF or 0xF900 <= cp <= 0xFAFF
have = {cp for cp, _ in face.get_chars()}
pool = sorted(cp for cp in have if (cp in match.BIG5 and is_hanzi(cp)) or chr(cp) in PUNCT)
C, G, keep = [], [], []
for cp in pool:
    cv = match.render(face, cp, 75)
    if cv is not None and cv.any():
        f_, g_ = match.feat(cv); C.append(f_); G.append(g_); keep.append(cp)
C, G = np.stack(C), np.stack(G)
D = lambda a: binary_dilation(a, iterations=1).astype(np.float32)
def ncc_best(q, c):
    """max over shifts of IoU(q, shift(c)) for binary images: |q∩c| by FFT correlation, |q∪c| = |q| + |c| − |q∩c|.
    The candidate is tried as rendered and thickened by one pixel (the 2002 bitmaps are heavier)."""
    q = q.astype(np.float32); best = 0.0
    Fq = np.fft.rfft2(q)
    for cc in (c.astype(np.float32), binary_dilation(c > 0, iterations=1).astype(np.float32)):
        inter = np.fft.irfft2(Fq * np.conj(np.fft.rfft2(cc)), s=q.shape)
        k = int(np.argmax(inter)); i = inter.flat[k]
        best = max(best, float(i / (q.sum() + cc.sum() - i + 1e-9)))
    return best
out = {}
for x in json.load(open(xref_file)):
    q, _ = match.type3_bitmap(x)
    f_, g_ = match.feat(q)
    s = C @ f_ - 0.5 * np.abs(G - g_).sum(axis=1) / 75
    short = np.argsort(-s)[:300]
    qd = q
    quick = []                                   # one size first (the typical best, 64 px/em)
    for i in short:
        cv = match.render(face, keep[i], 64)
        quick.append((ncc_best(qd, cv) if cv is not None and cv.any() else 0.0, i))
    quick.sort(reverse=True)
    scored = []
    for _, i in quick[:10]:
        cp = keep[i]; best = 0.0
        for em in range(58, 76, 2):
            cv = match.render(face, cp, em)
            if cv is None or not cv.any(): continue
            best = max(best, ncc_best(qd, cv))
        scored.append((best, chr(cp)))
    scored.sort(reverse=True)
    out[x] = [(c, round(v, 3)) for v, c in scored[:3]]
json.dump({str(k): v for k, v in out.items()}, open(out_file, "w"), ensure_ascii=False)
print(font_path.split("/")[-1], index, "pool", len(keep), "median best", round(float(np.median([v[0][1] for v in out.values()])), 3))
