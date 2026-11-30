"""Decode every Type3 glyph of glyph.pdf not yet decoded: render candidates at the glyph's own ppem (1/FontMatrix),
score pixel IoU over a limited shift window (FFT), stage 1 at half resolution over the whole pool, stage 2 at full
resolution over the top 8. Fonts: DFKaiShu-W5 (CJK + punctuation) and Times New Roman (Latin)."""
import sys, re, json, hashlib, collections, numpy as np, pymupdf, freetype
PDF, GLYPHS, OUT = sys.argv[1], sys.argv[2], sys.argv[3]
doc = pymupdf.open(PDF)
known = json.load(open(GLYPHS, encoding="utf-8"))

def bh(x):
    st = doc.xref_stream(x); return hashlib.sha1(st[st.find(b"ID\n"):]).hexdigest()

def geometry(x):
    """(cm a, d, e, f, bitmap W, H): the bitmap is W x H pixels placed over a x d glyph units at (e, f)."""
    st = doc.xref_stream(x)
    a, b, c, d, e, f = map(float, re.search(rb"([-\d.]+)\s+([-\d.]+)\s+([-\d.]+)\s+([-\d.]+)\s+([-\d.]+)\s+([-\d.]+)\s+cm", st).groups())
    w, h = map(int, re.search(rb"/W (\d+)\s*/H (\d+)", st).groups())
    return a, d, e, f, w, h

def bitmap(x, ppem):
    st = doc.xref_stream(x)
    a, d, e, f, w, h = geometry(x)
    s_ = w / a if a else 1.0                         # pixels per glyph unit (1 for the notes, 1.5 for the 18 pt title)
    data = st[st.find(b"ID\n") + 3:]; rowb = (w + 7) // 8
    ink = np.unpackbits(np.frombuffer(data[:rowb * h], np.uint8).reshape(h, rowb), axis=1)[:, :w] == 0
    N, BY, OX = frame(ppem)
    cv = np.zeros((N, N), bool); top, left = int(round(BY - (f + d) * s_)), int(round(OX + e * s_))
    for y, xx in zip(*np.nonzero(ink)):
        Y, X = y + top, xx + left
        if 0 <= Y < N and 0 <= X < N: cv[Y, X] = True
    return cv

def frame(ppem):
    N = int(2 * ppem) // 4 * 4; return N, int(1.4 * ppem), int(0.25 * ppem)

def render(face, cp, ppem):
    N, BY, OX = frame(ppem)
    face.set_pixel_sizes(0, ppem)
    try: face.load_char(chr(cp), freetype.FT_LOAD_RENDER)
    except Exception: return None
    g = face.glyph; bm = g.bitmap
    if bm.rows == 0: return None
    a = np.array(bm.buffer, np.uint8).reshape(bm.rows, bm.pitch)[:, :bm.width] > 127
    cv = np.zeros((N, N), bool); t, l = BY - g.bitmap_top, OX + g.bitmap_left
    ys, xs = np.nonzero(a); ys, xs = ys + t, xs + l; ok = (ys >= 0) & (ys < N) & (xs >= 0) & (xs < N)
    cv[ys[ok], xs[ok]] = True
    return cv

def big5():
    out = set()
    for hi in range(0xA1, 0xFA):
        for lo in list(range(0x40, 0x7F)) + list(range(0xA1, 0xFF)):
            try: out.add(ord(bytes([hi, lo]).decode("big5")))
            except UnicodeDecodeError: pass
    return out
B5 = big5()
dup = lambda cp: 0x2E80 <= cp <= 0x2FDF or 0xF900 <= cp <= 0xFAFF or 0xE000 <= cp <= 0xF8FF or 0xFE30 <= cp <= 0xFE4F or 0xFF61 <= cp <= 0xFF9F
FONTS = {"MingLiU 3.21": ("data/external/winxp-sp3-tw/I386/mingliu.ttc", lambda cp: cp in B5 or 0x21 <= cp <= 0x7E or 0x3000 <= cp <= 0x303F or 0xFF01 <= cp <= 0xFF5E or 0x2000 <= cp <= 0x206F), "DFKaiShu-W5": ("/Library/Fonts/DFFN_K5.ttc", lambda cp: cp in B5 or 0x21 <= cp <= 0x7E or 0x3000 <= cp <= 0x303F or 0xFF01 <= cp <= 0xFF5E or 0x2000 <= cp <= 0x206F),
         "Times New Roman": ("/System/Library/Fonts/Supplemental/Times New Roman.ttf", lambda cp: 0x21 <= cp <= 0x7E or 0x2000 <= cp <= 0x206F or 0xA1 <= cp <= 0xFF)}

# glyphs to decode: every Type3 CharProc whose bitmap is not decoded yet, grouped by ppem
todo = collections.defaultdict(dict)                 # ppem -> {bitmap hash: CharProc xref}
for p in doc:
    for fnt in p.get_fonts(full=True):
        if fnt[2] != "Type3": continue
        obj = doc.xref_object(fnt[0]); ppem = round(1 / float(re.search(r"/FontMatrix\s*\[\s*([\d.]+)", obj).group(1)))
        cp = int(re.search(r"/CharProcs\s+(\d+) 0 R", obj).group(1))
        for x in {int(v) for v in re.findall(r"\s(\d+) 0 R", doc.xref_object(cp))}:
            k = bh(x)
            if k in known: continue
            a_, d_, e_, f_, w_, h_ = geometry(x)
            todo[round(ppem * (w_ / a_ if a_ else 1.0))].setdefault(k, x)   # the size it was rasterised at
print({p: len(v) for p, v in todo.items()}, flush=True)

def corr_best(Fq, nq, FR, nR, shape, r):
    corr = np.fft.irfft2(Fq[None] * np.conj(FR), s=shape)
    win = np.concatenate([corr[:, :, :r + 1], corr[:, :, -r:]], 2); win = np.concatenate([win[:, :r + 1], win[:, -r:]], 1)
    inter = win.reshape(win.shape[0], -1).max(1)
    return inter / (nq + nR - inter)

out = {}
for ppem, glyphs in sorted(todo.items()):
    N, BY, OX = frame(ppem); r = max(4, ppem // 12)
    Q = {k: bitmap(x, ppem) for k, x in glyphs.items()}
    half = lambda a: a.reshape(N // 2, 2, N // 2, 2).any(axis=(1, 3)).astype(np.float32)
    results = {k: [] for k in Q}
    for fname, (path, allow) in FONTS.items():
        face = freetype.Face(path, 0)
        pool = sorted(cp for cp, _ in face.get_chars() if allow(cp))
        cps, R = [], []
        for cp in pool:
            c = render(face, cp, ppem)
            if c is not None and c.any(): cps.append(cp); R.append(c)
        Rh = np.stack([half(c) for c in R]); FRh = np.fft.rfft2(Rh); nRh = Rh.sum((1, 2))
        for k, q in Q.items():
            qh = half(q); Fq = np.fft.rfft2(qh); s = np.zeros(len(cps), np.float32)
            for i in range(0, len(cps), 1500):
                s[i:i + 1500] = corr_best(Fq, qh.sum(), FRh[i:i + 1500], nRh[i:i + 1500], qh.shape, max(2, r // 2))
            top = np.argsort(-(s - np.array([0.01 if dup(c) else 0 for c in cps], np.float32)))[:8]
            qf = q.astype(np.float32); Fqf = np.fft.rfft2(qf)
            Rt = np.stack([R[i].astype(np.float32) for i in top])
            sf = corr_best(Fqf, qf.sum(), np.fft.rfft2(Rt), Rt.sum((1, 2)), q.shape, r)
            for i, v in zip(top, sf): results[k].append((float(v), chr(cps[i]), fname))
        print(ppem, fname, "done", flush=True)
    for k, v in results.items():
        v.sort(reverse=True)
        out[k] = {"char": v[0][1], "font": v[0][2], "iou": round(v[0][0], 3), "next": [v[1][1], round(v[1][0], 3)], "ppem": ppem, "xref": glyphs[k]}
json.dump(out, open(OUT, "w", encoding="utf-8"), ensure_ascii=False, indent=0)
sc = sorted(v["iou"] for v in out.values())
print(len(out), "decoded; IoU min", sc[0], "median", sc[len(sc) // 2], "| below 0.8:", sum(s < 0.8 for s in sc))
