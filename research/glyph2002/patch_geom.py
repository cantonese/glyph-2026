import sys
p = sys.argv[1]; s = open(p).read()
old_start = s.index("def bitmap(x, ppem):")
old_end = s.index("    for y, xx in zip(*np.nonzero(ink)):")
s = s[:old_start] + '''def geometry(x):
    """(cm a, d, e, f, bitmap W, H): the bitmap is W x H pixels placed over a x d glyph units at (e, f)."""
    st = doc.xref_stream(x)
    a, b, c, d, e, f = map(float, re.search(rb"([-\\d.]+)\\s+([-\\d.]+)\\s+([-\\d.]+)\\s+([-\\d.]+)\\s+([-\\d.]+)\\s+([-\\d.]+)\\s+cm", st).groups())
    w, h = map(int, re.search(rb"/W (\\d+)\\s*/H (\\d+)", st).groups())
    return a, d, e, f, w, h

def bitmap(x, ppem):
    st = doc.xref_stream(x)
    a, d, e, f, w, h = geometry(x)
    s_ = w / a if a else 1.0                         # pixels per glyph unit (1 for the notes, 1.5 for the 18 pt title)
    data = st[st.find(b"ID\\n") + 3:]; rowb = (w + 7) // 8
    ink = np.unpackbits(np.frombuffer(data[:rowb * h], np.uint8).reshape(h, rowb), axis=1)[:, :w] == 0
    N, BY, OX = frame(ppem)
    cv = np.zeros((N, N), bool); top, left = int(round(BY - (f + d) * s_)), int(round(OX + e * s_))
''' + s[old_end:]
a = '''        for x in {int(v) for v in re.findall(r"\\s(\\d+) 0 R", doc.xref_object(cp))}:
            k = bh(x)
            if k not in known: todo[ppem].setdefault(k, x)'''
assert s.count(a) == 1, "todo loop"
s = s.replace(a, '''        for x in {int(v) for v in re.findall(r"\\s(\\d+) 0 R", doc.xref_object(cp))}:
            k = bh(x)
            if k in known: continue
            a_, d_, e_, f_, w_, h_ = geometry(x)
            todo[round(ppem * (w_ / a_ if a_ else 1.0))].setdefault(k, x)   # the size it was rasterised at''')
open(p, "w").write(s)
print("patched")
