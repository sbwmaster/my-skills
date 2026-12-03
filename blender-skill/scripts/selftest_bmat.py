"""Regression test for bmat's tex_gain / gain_for contract (no GUI session needed).

Run:  & "<BLENDER>" -b --factory-startup --python "<SKILL_DIR>\\scripts\\selftest_bmat.py"

It writes a throwaway 4x4 texture plus a `manifest.json` into
`scripts/_smoketex/`, builds materials through `pbr()` / `grime()`, asserts the
gain node lands in the B socket with Factor pinned to 1.0 (the no-op trap),
then deletes the directory again. Prints one line per check and exits non-zero
on any failure, so a regression is a red run rather than a silent one.

Why bother: a `Mix(MULTIPLY)` strength moved into Factor -- or a gain applied
before the texture -- looks fine in the node editor and renders fine, and only
shows up later as "that parameter does nothing". Cheap to re-run after touching
bmat.
"""
import json
import os
import shutil
import sys

import bpy

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import bootstrap                                                    # noqa: F401
import bmat as M

TEXDIR = os.path.join(HERE, "_smoketex")
fails = []


def check(label, cond, detail=""):
    print("%-4s %s %s" % ("OK" if cond else "FAIL", label, detail))
    if not cond:
        fails.append(label)


def build_textures():
    if os.path.isdir(TEXDIR):
        shutil.rmtree(TEXDIR)
    os.makedirs(TEXDIR)
    img = bpy.data.images.new("smoke_src", 4, 4, alpha=False)
    img.pixels = [0.5, 0.5, 0.5, 1.0] * 16
    path = os.path.join(TEXDIR, "fake_diffuse.png")
    img.filepath_raw = path
    img.file_format = "PNG"
    img.save()
    with open(os.path.join(TEXDIR, "manifest.json"), "w") as f:
        json.dump({"fake": {"Diffuse": path}, "bare": {}}, f)
    return path


def gain_nodes(mat):
    """RGBA MULTIPLY nodes whose B socket is not plain white == gain nodes."""
    out = []
    for n in mat.node_tree.nodes:
        if n.type == "MIX" and n.data_type == "RGBA" and n.blend_type == "MULTIPLY":
            b = n.inputs[7].default_value
            if abs(b[0] - 1.0) > 1e-6 or abs(b[2] - 1.0) > 1e-6:
                out.append(n)
    return out


def base_color_source(mat):
    bsdf = next(n for n in mat.node_tree.nodes if n.type == "BSDF_PRINCIPLED")
    for link in mat.node_tree.links:
        if link.to_socket == bsdf.inputs["Base Color"]:
            return link.from_node
    return None


def same_node(a, b):
    """bpy wrappers are not guaranteed to be identical objects; compare pointers."""
    return a is not None and b is not None and a.as_pointer() == b.as_pointer()


def main():
    build_textures()
    M.set_tex_dir(TEXDIR)
    print("texdir", M.TEX_DIR, "manifest keys", sorted(M.manifest()))

    # 1. default: no extra node at all
    m1 = M.pbr("T1", "fake")
    check("default adds no gain node", gain_nodes(m1) == [])
    src = base_color_source(m1)
    check("default base colour comes straight from the image",
          src is not None and src.type == "TEX_IMAGE", src.type if src else None)

    # 2. explicit gain lands in the B socket with Factor pinned to 1.0
    m2 = M.pbr("T2", "fake", tex_gain=2.5)
    gn = gain_nodes(m2)
    check("tex_gain=2.5 creates exactly one gain node", len(gn) == 1, len(gn))
    if gn:
        b = gn[0].inputs[7].default_value
        f = gn[0].inputs["Factor"].default_value
        check("gain value in B socket", abs(b[0] - 2.5) < 1e-6, tuple(b))
        check("Factor pinned to 1.0", abs(f - 1.0) < 1e-6, f)
        upstream = gn[0].inputs[6].links
        check("gain consumes the image colour",
              len(upstream) == 1 and upstream[0].from_node.type == "TEX_IMAGE")
        check("gain feeds Base Color", same_node(base_color_source(m2), gn[0]),
              base_color_source(m2).type if base_color_source(m2) else None)

    # 3. grime accepts it too
    m3 = M.grime("G1", "fake", tex_gain=1.8)
    g3 = gain_nodes(m3)
    check("grime tex_gain=1.8 creates one gain node", len(g3) == 1, len(g3))
    if g3:
        check("grime gain value", abs(g3[0].inputs[7].default_value[0] - 1.8) < 1e-6)
        # the grime overlay sits between the gain node and the BSDF, and the
        # gain node must actually be consumed by something
        src3 = base_color_source(m3)
        gi = next(i for i, s in enumerate(g3[0].outputs) if s.is_linked)
        check("grime gain is consumed and sits upstream of Base Color",
              not same_node(src3, g3[0]) and src3 is not None and gi >= 0,
              "base<-%s, gain out[%d] linked" % (src3.type if src3 else None, gi))

    # 4. no diffuse map -> gain scales the flat tint fallback
    m4 = M.pbr("T4", "bare", tint=(0.5, 0.5, 0.5), tex_gain=2.0)
    bsdf4 = next(n for n in m4.node_tree.nodes if n.type == "BSDF_PRINCIPLED")
    v = bsdf4.inputs["Base Color"].default_value
    check("flat fallback scaled by gain",
          all(abs(v[i] - 1.0) < 1e-6 for i in range(3)), tuple(v))
    m4b = M.pbr("T4b", "bare", tint=(0.5, 0.5, 0.5))
    bsdf4b = next(n for n in m4b.node_tree.nodes if n.type == "BSDF_PRINCIPLED")
    check("flat fallback untouched at gain 1.0",
          all(abs(bsdf4b.inputs["Base Color"].default_value[i] - 0.5) < 1e-6
              for i in range(3)))

    # 5. name cache really does freeze the first build (documented caveat)
    again = M.pbr("T2", "fake", tex_gain=1.0)
    check("same name returns the cached material with its old gain",
          again is m2 and abs(gain_nodes(again)[0].inputs[7].default_value[0] - 2.5) < 1e-6)

    # 6. gain_for: normalisation, clamping, validation
    tint, gain = M.gain_for((0.62, 0.60, 0.56), 0.235)
    mean = sum(tint) / 3.0
    check("gain_for normalises tint to mean 1", abs(mean - 1.0) < 1e-9, tint)
    check("gain_for returns the mean gain", abs(gain - 2.525) < 0.01, gain)
    check("gain_for keeps hue order (r>g>b)",
          tint[0] > tint[1] > tint[2], tint)
    t_hi, g_hi = M.gain_for((1.0, 1.0, 1.0), 0.1)
    check("gain_for clamps at hi=3.4", abs(g_hi - 3.4) < 1e-9, g_hi)
    check("clamped tint stays neutral", all(abs(x - 1.0) < 1e-9 for x in t_hi), t_hi)
    t_lo, g_lo = M.gain_for((0.01, 0.01, 0.01), 0.5)
    check("gain_for clamps at lo=0.30", abs(g_lo - 0.30) < 1e-9, g_lo)
    try:
        M.gain_for((0.5, 0.5, 0.5), 0.0)
        check("gain_for rejects slot_mean=0", False, "no exception")
    except ValueError:
        check("gain_for rejects slot_mean=0", True)

    # 7. the documented pair round-trips to the target albedo
    tgt = (0.62, 0.60, 0.56)
    tint, gain = M.gain_for(tgt, 0.235)
    got = tuple(tint[i] * gain * 0.235 for i in range(3))
    check("tint*gain*slot_mean == target", all(abs(got[i] - tgt[i]) < 1e-9 for i in range(3)),
          got)


try:
    main()
finally:
    if os.path.isdir(TEXDIR):
        shutil.rmtree(TEXDIR)
    print("cleanup:", not os.path.isdir(TEXDIR))

print("SMOKE_RESULT %s (%d failures)" % ("PASS" if not fails else "FAIL", len(fails)))
for f in fails:
    print("  failed:", f)
if fails:
    raise SystemExit(1)
