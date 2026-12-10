import sys, os, json; sys.path.insert(0, "/tmp/spp-neu")
from spp_zu_tcraft import spp
from spp_zu_tcraft.texturecraft import TextureCraft, finden
d = spp.SppDatei(sys.argv[1])
def painter(items, e=0, out=None):
    for it in reversed(items):  # oben zuerst
        out.append("  " * e + str(it.get("label")))
        sub = (it.get("subStack") or {}).get("items")
        if sub: painter(sub, e + 1, out)
    return out
os.chdir(os.path.dirname(sys.argv[2]))
t = TextureCraft(finden(), os.path.dirname(sys.argv[2]))
t.raw("project.open", path=os.path.basename(sys.argv[2]))
sets = t("textureSet.list")
for m in d.materialien:
    ts = next(s["index"] for s in sets if s["name"] == m.name)
    t("textureSet.select", ts=ts)
    tcl = []
    def w(ls, e=0):
        for l in ls:
            tcl.append("  " * e + l["name"]); w(l.get("children", []), e + 1)
    w(t.raw("session.inspect")["layers"])
    p = painter(m.stapel, 0, [])
    print("==", m.name)
    import itertools
    for a, b in itertools.zip_longest(p, tcl, fillvalue=""):
        print(("   " if a.strip() == b.strip() and a == b else "!! ") + a.ljust(40) + " | " + b)
t.beenden()
