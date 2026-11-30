"""2002 glyph bitmaps vs candidate fonts, for the characters p. 98's embedded subsets contain."""
import sys, json, re, glob, collections
here = sys.argv[0].rsplit("/", 1)[0]
src = open(here + "/decode_all.py").read().split("# glyphs to decode")[0]
sys.argv = ["x", "data/ccli/pdf/glyph.pdf", "data/ccli/glyph2002_glyphs.json", "/dev/null"]
exec(src)
from fontTools.ttLib import TTFont
gm = json.load(open("data/ccli/glyph2002_glyphs.json", encoding="utf-8"))
F = "data/ccli/typst2002/fonts/"
def corr(q, c, rr):
    x = np.fft.irfft2(np.fft.rfft2(q) * np.conj(np.fft.rfft2(c)), s=q.shape)
    w = np.concatenate([x[:, :rr + 1], x[:, -rr:]], 1); w = np.concatenate([w[:rr + 1], w[-rr:]], 0)
    i = w.max(); return i / (q.sum() + c.sum() - i)
tests = [("kai", F + "kai05.ttf", ["data/external/winxp-sp3-tw/I386/kaiu.ttf", "/Library/Fonts/DFFN_K5.ttc"]),
         ("ming", F + "pming05.ttf", ["data/external/winxp-sp3-tw/I386/mingliu.ttc"]),
         ("ming", F + "ming05.ttf", ["data/external/winxp-sp3-tw/I386/mingliu.ttc"])]
for kind, emb, others in tests:
    cov = set(map(chr, TTFont(emb).getBestCmap()))
    res = collections.defaultdict(list)
    for k, v in gm.items():
        if v["char"] not in cov or "px/em" not in v["source"] or "bold" in v["source"]: continue
        if kind == "kai" and not v["source"].startswith("DFKai"): continue
        if kind == "ming" and not v["source"].startswith("MingLiU"): continue
        ppem = int(re.search(r"at (\d+) px", v["source"]).group(1)); frame(ppem)
        x = v.get("xref") or v.get("kai_xref"); q = bitmap(x, ppem).astype(np.float32)
        for path in [emb] + others:
            c = render(freetype.Face(path, 0), ord(v["char"]), ppem)
            if c is not None: res[path.split("/")[-1]].append(corr(q, c.astype(np.float32), max(3, ppem // 12)))
    print(emb.split("/")[-1], {p: (len(s), round(float(np.median(s)), 3), round(float(min(s)), 3)) for p, s in res.items()})
# coverage of the document's CJK text by the p. 98 subsets
chars = collections.defaultdict(set)
for f in glob.glob("data/ccli/typst2002/pages/p*.typ"):
    if f.endswith("p098.typ"): continue
    for l in open(f):
        m = re.match(r'#t\("(\w+)", [^,]+, [^,]+, [^,]+, (.*)', l)
        if m:
            for s_ in re.findall(r'"((?:[^"\\]|\\.)*)"', m.group(2)): chars[m.group(1).rstrip("b")] |= set(s_.replace("\\u{2060}", ""))
emb_all = {n: set(map(chr, TTFont(F + n + ".ttf").getBestCmap())) for n in ("pming05", "ming05", "song05", "kai05")}
for fam, embs in (("ming", ("pming05", "ming05")), ("kai", ("kai05",))):
    have = set().union(*(emb_all[e] for e in embs))
    print(fam, "document characters", len(chars[fam]), "in p.98 subsets", len(chars[fam] & have))
