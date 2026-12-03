"""bmat -- material factory: PBR wiring plus procedural weathering.

Texture sets come from Poly Haven (download them with the recipe in the skill's
SKILL.md). Each set is wired as:
    Diffuse -> Base Color (through an AO multiply)
    nor_gl  -> Normal Map
    Rough   -> Roughness
    Displacement -> Bump
    arm     -> [A]O / [R]ough / [M]etal, split with a Separate Color node

Textures use box projection with a world-space (Object) coordinate source, so
objects get correctly-scaled detail with no manual UV unwrapping. That matters
here because most props are procedurally generated and have no useful UVs.

Albedo of a textured slot is fixed by the image, so the only brightness knob is
a multiplier: `tex_gain` on `pbr()` / `grime()`. `gain_for()` derives that
multiplier, plus a hue-only `tint` to go with it, from a target albedo and the
texture's measured mean. There is no hidden clamp -- if a slot still looks flat,
the texture's own contrast is the limit, not this module.

Both builders cache by material name: calling `pbr("Sand", ...)` twice with
different parameters returns the *first* material unchanged, so a re-tuned
parameter silently does nothing (the classic no-op). Use a fresh name per
tuning pass, or `bpy.data.materials.remove(bpy.data.materials["Sand"])` first.

Where the textures live: `manifest.json` (written by the downloader) maps an
asset name to the *absolute* paths of its maps. Point this module at that file's
directory either with the `BLENDER_SKILL_TEX_DIR` environment variable or by
calling `set_tex_dir(path)` before building materials. The default is a
`textures/` folder sitting next to this file, which is usually empty.
"""
import json
import math
import os

import bpy
from mathutils import Vector

TEX_DIR = os.environ.get("BLENDER_SKILL_TEX_DIR") or os.path.join(
    os.path.dirname(os.path.abspath(__file__)), "textures")
_MANIFEST = None


def set_tex_dir(path):
    """Point the material factory at a directory holding `manifest.json`."""
    global TEX_DIR, _MANIFEST
    TEX_DIR = path
    _MANIFEST = None          # force a re-read on next manifest()
    return TEX_DIR


# --------------------------------------------------------------------------- #
#  texture lookup
# --------------------------------------------------------------------------- #


def manifest():
    global _MANIFEST
    if _MANIFEST is None:
        p = os.path.join(TEX_DIR, "manifest.json")
        with open(p) as f:
            _MANIFEST = json.load(f)
    return _MANIFEST


def tex_path(asset, map_name):
    """Absolute path of one map from a downloaded set, or None if absent."""
    entry = manifest().get(asset, {})
    for key, path in entry.items():
        if key.lower() == map_name.lower():
            if os.path.exists(path):
                return path
    return None


def _img(asset, map_name, colorspace="sRGB"):
    path = tex_path(asset, map_name)
    if not path:
        return None
    img = bpy.data.images.load(path, check_existing=True)
    img.colorspace_settings.name = colorspace
    return img


# --------------------------------------------------------------------------- #
#  node helpers
# --------------------------------------------------------------------------- #


def _tex_node(nt, img, loc, scale=1.0, coord="Object", non_color=False):
    """One image texture with box projection driven by world/object coords."""
    n = nt.nodes.new("ShaderNodeTexImage")
    n.image = img
    n.location = loc
    if non_color:
        n.image.colorspace_settings.name = "Non-Color"
    n.projection = "BOX"
    n.projection_blend = 0.35
    n.extension = "REPEAT"
    n.interpolation = "Smart"
    # coordinate chain
    tc = nt.nodes.new("ShaderNodeTexCoord")
    tc.location = (loc[0] - 620, loc[1])
    mp = nt.nodes.new("ShaderNodeMapping")
    mp.location = (loc[0] - 430, loc[1])
    mp.inputs["Scale"].default_value = (scale, scale, scale)
    nt.links.new(tc.outputs[coord], mp.inputs["Vector"])
    nt.links.new(mp.outputs["Vector"], n.inputs["Vector"])
    return n


def _mix(nt, blend, loc, fac=0.5):
    n = nt.nodes.new("ShaderNodeMix")
    n.data_type = "RGBA"
    n.blend_type = blend
    n.location = loc
    n.inputs["Factor"].default_value = fac
    return n


def _gain_value(tex_gain):
    """Coerce `tex_gain` to a usable scalar; 1.0 means "leave the colour alone"."""
    return max(0.0, float(tex_gain))


def _apply_gain(nt, color_out, tex_gain, loc):
    """Multiply a texture colour by `tex_gain`, or pass it straight through.

    The strength goes into the B socket with Factor pinned to 1.0. A
    `Mix(MULTIPLY)` node computes `lerp(A, A*B, Fac)`, so a Factor-driven
    strength collapses to `A` whenever B is left at its default white -- the
    parameter then exists, raises nothing, and does absolutely nothing. This is
    the same trap the skill's cel-shading notes describe for every other
    strength knob; do not rewrite this to use Factor.
    """
    gain = _gain_value(tex_gain)
    if gain == 1.0:
        return color_out                      # no extra node for the default
    g = _mix(nt, "MULTIPLY", loc, fac=1.0)
    g.inputs[7].default_value = (gain, gain, gain, 1.0)
    nt.links.new(color_out, g.inputs[6])
    return g.outputs[2]


# --------------------------------------------------------------------------- #
#  albedo tuning
# --------------------------------------------------------------------------- #


def gain_for(target_rgb, slot_mean, lo=0.30, hi=3.40):
    """Split a target albedo into `(tint, tex_gain)` for a textured slot.

    Two different sand/concrete/rust textures can differ by 3x in mean linear
    value, so one gain that flatters a pale plaster blows out dark painted
    metal, and re-tuning with `tint_fac` alone just brightens the *colour* it is
    mixed toward instead of the result. Measure the slot's mean and let this
    compute the multiplier:

        tint, tex_gain = M.gain_for((0.62, 0.60, 0.56), slot_mean=0.235)
        M.pbr("Roof", "roof_tile", tint=tint, tint_fac=1.0, tex_gain=tex_gain)

    The per-channel gain is clamped to `lo`/`hi` so a nearly-black map is not
    multiplied into noise, then normalised by its own mean: the returned `tint`
    carries only *hue* (mean 1.0) and `tex_gain` carries the brightness, which
    keeps the two from double-counting. Pass the tint with `tint_fac=1.0` so it
    is applied in full.

    `slot_mean` must be the mean *linear* value of the diffuse map, not sRGB --
    reading the image into `bpy.data.images[...].pixels` already gives linear
    values, so average those directly.
    """
    if slot_mean <= 0:
        raise ValueError("slot_mean must be > 0 (mean linear value of the map)")
    g = tuple(max(lo, min(hi, t / slot_mean)) for t in target_rgb)
    m = sum(g) / 3.0
    return tuple(x / m for x in g), m


# --------------------------------------------------------------------------- #
#  main PBR builder
# --------------------------------------------------------------------------- #


def pbr(name, asset, scale=1.0, bump=0.3, ao_strength=1.0, rough_mul=1.0,
        rough_add=0.0, tint=(1, 1, 1), tint_fac=0.0, coord="Object",
        tex_gain=1.0):
    """Build (or fetch) a material from a downloaded Poly Haven set.

    `tex_gain` multiplies the diffuse map before the AO multiply and the tint
    mix, so it moves brightness while `tint` keeps carrying hue -- see
    `gain_for()` for deriving the pair. When the set has no diffuse map the
    gain scales the flat `tint` fallback instead.

    Cached by `name`: calling this twice with the same name and *different*
    parameters returns the first material unchanged, so re-tuning a value
    against an existing name silently does nothing. Use a fresh name per tuning
    pass, or remove the material before rebuilding.
    """
    if name in bpy.data.materials:
        return bpy.data.materials[name]
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()

    out = nt.nodes.new("ShaderNodeOutputMaterial")
    out.location = (900, 0)
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.location = (560, 0)
    nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])

    x = -1400
    diff = _img(asset, "Diffuse", "sRGB")
    nrm = _img(asset, "nor_gl", "Non-Color")
    rgh = _img(asset, "Rough", "Non-Color")
    dsp = _img(asset, "Displacement", "Non-Color")
    arm = _img(asset, "arm", "Non-Color")
    met = _img(asset, "Metal", "Non-Color")

    base_out = None
    if diff:
        n = _tex_node(nt, diff, (x, 400), scale, coord)
        base_out = _apply_gain(nt, n.outputs["Color"], tex_gain, (x + 240, 400))
    if arm and ao_strength > 0:
        # AO lives in the red channel of the packed arm map
        a = _tex_node(nt, arm, (x, 120), scale, coord, non_color=True)
        sep = nt.nodes.new("ShaderNodeSeparateColor")
        sep.location = (x + 240, 120)
        nt.links.new(a.outputs["Color"], sep.inputs["Color"])
        dark = _mix(nt, "MULTIPLY", (x + 420, 260), fac=ao_strength)
        dark.inputs[7].default_value = (1, 1, 1, 1)
        if base_out:
            nt.links.new(base_out, dark.inputs[6])
            nt.links.new(sep.outputs["Red"], dark.inputs["Factor"])
            # factor drives AO amount; keep base visible
            rgb = nt.nodes.new("ShaderNodeMix")
            rgb.data_type = "RGBA"
            rgb.blend_type = "MIX"
            rgb.location = (x + 620, 300)
            rgb.inputs["Factor"].default_value = ao_strength
            nt.links.new(base_out, rgb.inputs[6])
            nt.links.new(dark.outputs[2], rgb.inputs[7])
            base_out = rgb.outputs[2]
    if tint_fac > 0:
        t = _mix(nt, "MIX", (x + 820, 380))
        t.inputs["Factor"].default_value = tint_fac
        t.inputs[7].default_value = (tint[0], tint[1], tint[2], 1)
        nt.links.new(base_out or nt.nodes.new("ShaderNodeRGB").outputs[0], t.inputs[6])
        base_out = t.outputs[2]
    if base_out:
        nt.links.new(base_out, bsdf.inputs["Base Color"])
    else:
        g = _gain_value(tex_gain)             # no diffuse map: scale the fallback
        bsdf.inputs["Base Color"].default_value = (tint[0] * g, tint[1] * g,
                                                   tint[2] * g, 1)

    if rgh:
        r = _tex_node(nt, rgh, (x, -160), scale, coord, non_color=True)
        if rough_mul != 1.0 or rough_add != 0.0:
            mr = nt.nodes.new("ShaderNodeMapRange")
            mr.location = (x + 260, -160)
            mr.inputs["From Min"].default_value = 0.0
            mr.inputs["From Max"].default_value = 1.0
            mr.inputs["To Min"].default_value = max(0.0, rough_add)
            mr.inputs["To Max"].default_value = min(1.0, rough_mul + rough_add)
            nt.links.new(r.outputs["Color"], mr.inputs["Value"])
            nt.links.new(mr.outputs["Result"], bsdf.inputs["Roughness"])
        else:
            nt.links.new(r.outputs["Color"], bsdf.inputs["Roughness"])
    else:
        bsdf.inputs["Roughness"].default_value = 0.75

    if arm:
        a = _tex_node(nt, arm, (x, -560), scale, coord, non_color=True)
        sep = nt.nodes.new("ShaderNodeSeparateColor")
        sep.location = (x + 240, -560)
        nt.links.new(a.outputs["Color"], sep.inputs["Color"])
        nt.links.new(sep.outputs["Blue"], bsdf.inputs["Metallic"])
    elif met:
        m = _tex_node(nt, met, (x, -560), scale, coord, non_color=True)
        nt.links.new(m.outputs["Color"], bsdf.inputs["Metallic"])

    if nrm:
        nm = nt.nodes.new("ShaderNodeNormalMap")
        nm.location = (x + 460, -300)
        nm.inputs["Strength"].default_value = 1.0
        n = _tex_node(nt, nrm, (x, -300), scale, coord, non_color=True)
        nt.links.new(n.outputs["Color"], nm.inputs["Color"])
        src = nm.outputs["Normal"]
        if dsp and bump > 0:
            b = nt.nodes.new("ShaderNodeBump")
            b.location = (x + 700, -520)
            b.inputs["Strength"].default_value = bump
            b.inputs["Distance"].default_value = 0.02
            d = _tex_node(nt, dsp, (x, -820), scale, coord, non_color=True)
            nt.links.new(d.outputs["Color"], b.inputs["Height"])
            nt.links.new(src, b.inputs["Normal"])
            src = b.outputs["Normal"]
        nt.links.new(src, bsdf.inputs["Normal"])
    elif dsp and bump > 0:
        b = nt.nodes.new("ShaderNodeBump")
        b.location = (x + 700, -520)
        b.inputs["Strength"].default_value = bump
        d = _tex_node(nt, dsp, (x, -820), scale, coord, non_color=True)
        nt.links.new(d.outputs["Color"], b.inputs["Height"])
        nt.links.new(b.outputs["Normal"], bsdf.inputs["Normal"])

    # dust films over everything outdoors
    if bump > 0:
        bsdf.inputs["Specular IOR Level"].default_value = 0.4
    return mat


# --------------------------------------------------------------------------- #
#  procedural materials (no textures, still look right)
# --------------------------------------------------------------------------- #


def _noise(nt, loc, scale=8.0, detail=6.0, rough=0.55, distortion=0.0):
    n = nt.nodes.new("ShaderNodeTexNoise")
    n.location = loc
    n.inputs["Scale"].default_value = scale
    n.inputs["Detail"].default_value = detail
    n.inputs["Roughness"].default_value = rough
    if "Distortion" in n.inputs:
        n.inputs["Distortion"].default_value = distortion
    return n


def _ramp(nt, loc, stops):
    n = nt.nodes.new("ShaderNodeValToRGB")
    n.location = loc
    el = n.color_ramp.elements
    while len(el) > 1:
        el.remove(el[-1])
    el[0].position, el[0].color = stops[0]
    for pos, col in stops[1:]:
        e = el.new(pos)
        e.color = col
    return n


def _hue_mix(nt, base, mask, loc, stops):
    """Tint `base` toward a ramp of colours driven by `mask`.

    A desert floor is not one colour: it runs from pale rippled crest to dark
    damp hollow over tens of metres. A single tiled sand texture cannot express
    that, so the variation is added procedurally at a much larger scale.
    """
    ramp = _ramp(nt, loc, stops)
    nt.links.new(mask, ramp.inputs["Fac"])
    mix = nt.nodes.new("ShaderNodeMix")
    mix.data_type = "RGBA"
    mix.blend_type = "MULTIPLY"
    mix.location = (loc[0] + 260, loc[1] + 100)
    mix.inputs["Factor"].default_value = 1.0
    nt.links.new(base, mix.inputs["A"])
    nt.links.new(ramp.outputs["Color"], mix.inputs["B"])
    return mix.outputs["Result"]


def grime(name, asset, scale=1.0, bump=0.4, rough_mul=1.0, tint=(1, 1, 1),
          tint_fac=0.0, grime_color=(0.16, 0.11, 0.075), grime_amount=0.55,
          grime_scale=6.0, streak=0.7, streak_fac=0.45,
          patch_scale=0.0, patch_stops=None, tex_gain=1.0):
    """A textured PBR surface with procedural dirt worked into it.

    The texture set alone reads as clean sheet metal, which is exactly wrong for
    salvage. This layers on:

      * a large-scale blotch mask (mud, oxidation, soot)
      * fine speckle (grit, pitting)
      * vertical streaking, stretched along the surface normal's dominant axis,
        which is what rain and dust actually leave on a panel
      * optional very-large-scale colour patching (`patch_scale`), for ground
        surfaces where the tiled texture has no macro variation of its own

    The dirt darkens base colour and *raises* roughness, because clean metal is
    shiny and filthy metal is not.

    `tex_gain` works as in `pbr()` (multiplies the diffuse map, or the flat
    `tint` when the set has no diffuse map). Also cached by `name`, with the
    same re-tuning caveat.
    """
    if name in bpy.data.materials:
        return bpy.data.materials[name]
    mat = pbr("__tmp_" + name, asset, scale=scale, bump=bump,
              rough_mul=rough_mul, tint=tint, tint_fac=tint_fac)
    bpy.data.materials.remove(mat)
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()

    out = nt.nodes.new("ShaderNodeOutputMaterial")
    out.location = (1600, 0)
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.location = (1300, 0)
    nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])

    tc = nt.nodes.new("ShaderNodeTexCoord")
    tc.location = (-1700, 0)

    diff = _img(asset, "Diffuse", "sRGB")
    nrm = _img(asset, "nor_gl", "Non-Color")
    rgh = _img(asset, "Rough", "Non-Color")
    dsp = _img(asset, "Displacement", "Non-Color")
    arm = _img(asset, "arm", "Non-Color")

    base = None
    if diff:
        n = _tex_node(nt, diff, (-1400, 500), scale)
        base = _apply_gain(nt, n.outputs["Color"], tex_gain, (-1250, 620))
    else:
        g = _gain_value(tex_gain)
        rgb = nt.nodes.new("ShaderNodeRGB")
        rgb.location = (-1400, 500)
        rgb.outputs[0].default_value = (tint[0] * g, tint[1] * g, tint[2] * g, 1)
        base = rgb.outputs[0]

    if tint_fac > 0:
        t = nt.nodes.new("ShaderNodeMix")
        t.data_type = "RGBA"
        t.blend_type = "MIX"
        t.location = (-1150, 500)
        t.inputs["Factor"].default_value = tint_fac
        t.inputs["B"].default_value = (*tint, 1)
        nt.links.new(base, t.inputs["A"])
        base = t.outputs["Result"]

    # ---- dirt masks ------------------------------------------------------
    blotch = _noise(nt, (-1700, 100), scale=grime_scale * 0.35, detail=6,
                    rough=0.62, distortion=1.1)
    nt.links.new(tc.outputs["Object"], blotch.inputs["Vector"])
    speck = _noise(nt, (-1700, -200), scale=grime_scale * 4.0, detail=7, rough=0.55)
    nt.links.new(tc.outputs["Object"], speck.inputs["Vector"])
    # streaks: squash the coordinate along Z so features stretch vertically
    map_s = nt.nodes.new("ShaderNodeMapping")
    map_s.location = (-1700, -560)
    map_s.inputs["Scale"].default_value = (1.0, 1.0, 0.11)
    nt.links.new(tc.outputs["Object"], map_s.inputs["Vector"])
    streak_n = _noise(nt, (-1450, -560), scale=grime_scale * 0.9, detail=6, rough=0.5)
    nt.links.new(map_s.outputs["Vector"], streak_n.inputs["Vector"])

    m1 = nt.nodes.new("ShaderNodeMix")
    m1.data_type = "FLOAT"
    m1.blend_type = "MIX"
    m1.location = (-1150, -60)
    m1.inputs["Factor"].default_value = 0.5
    nt.links.new(blotch.outputs["Fac"], m1.inputs[2])
    nt.links.new(speck.outputs["Fac"], m1.inputs[3])

    dirt_mask = _ramp(nt, (-950, -60), [
        (0.28, (0, 0, 0, 1)),
        (0.72, (1, 1, 1, 1)),
    ])
    nt.links.new(m1.outputs[0], dirt_mask.inputs["Fac"])

    # combine blotch/speck with streaks
    dmix = nt.nodes.new("ShaderNodeMix")
    dmix.data_type = "FLOAT"
    dmix.blend_type = "SCREEN"
    dmix.location = (-750, -180)
    dmix.inputs["Factor"].default_value = streak_fac
    nt.links.new(dirt_mask.outputs["Color"], dmix.inputs[2])
    nt.links.new(streak_n.outputs["Fac"], dmix.inputs[3])

    amt = nt.nodes.new("ShaderNodeMix")
    amt.data_type = "FLOAT"
    amt.blend_type = "MULTIPLY"
    amt.location = (-550, -180)
    amt.inputs["B"].default_value = grime_amount
    nt.links.new(dmix.outputs[0], amt.inputs["A"])

    # ---- grime into base colour -----------------------------------------
    grime_rgb = nt.nodes.new("ShaderNodeRGB")
    grime_rgb.location = (-550, 380)
    grime_rgb.outputs[0].default_value = (*grime_color, 1)
    over = nt.nodes.new("ShaderNodeMix")
    over.data_type = "RGBA"
    over.blend_type = "MIX"
    over.location = (-200, 480)
    nt.links.new(base, over.inputs["A"])
    nt.links.new(grime_rgb.outputs[0], over.inputs["B"])
    nt.links.new(amt.outputs[0], over.inputs["Factor"])
    clean_base = over.outputs["Result"]

    if arm:
        a = _tex_node(nt, arm, (-1400, 100), scale, non_color=True)
        sep = nt.nodes.new("ShaderNodeSeparateColor")
        sep.location = (-1150, 100)
        nt.links.new(a.outputs["Color"], sep.inputs["Color"])
        ao = nt.nodes.new("ShaderNodeMix")
        ao.data_type = "RGBA"
        ao.blend_type = "MULTIPLY"
        ao.location = (100, 480)
        ao.inputs["Factor"].default_value = 0.75
        nt.links.new(clean_base, ao.inputs["A"])
        nt.links.new(sep.outputs["Red"], ao.inputs["B"])
        clean_base = ao.outputs["Result"]
        nt.links.new(sep.outputs["Blue"], bsdf.inputs["Metallic"])

    # ---- macro colour patching (ground surfaces) -------------------------
    if patch_scale > 0 and patch_stops:
        pmap = nt.nodes.new("ShaderNodeMapping")
        pmap.location = (-1700, 900)
        pmap.inputs["Scale"].default_value = (1.0, 1.0, 0.25)
        nt.links.new(tc.outputs["Object"], pmap.inputs["Vector"])
        pnoise = _noise(nt, (-1450, 900), scale=patch_scale, detail=4,
                        rough=0.55, distortion=0.35)
        nt.links.new(pmap.outputs["Vector"], pnoise.inputs["Vector"])
        clean_base = _hue_mix(nt, clean_base, pnoise.outputs["Fac"],
                              (-900, 900), patch_stops)

    nt.links.new(clean_base, bsdf.inputs["Base Color"])

    # ---- roughness: dirt is rough ---------------------------------------
    if rgh:
        r = _tex_node(nt, rgh, (-1400, -800), scale, non_color=True)
    else:
        r = nt.nodes.new("ShaderNodeValue")
        r.location = (-1400, -800)
        r.outputs[0].default_value = 0.6
    rscale = nt.nodes.new("ShaderNodeMapRange")
    rscale.location = (-1150, -800)
    rscale.inputs["To Min"].default_value = 0.0
    rscale.inputs["To Max"].default_value = rough_mul
    nt.links.new(r.outputs[0], rscale.inputs["Value"])
    rup = nt.nodes.new("ShaderNodeMix")
    rup.data_type = "FLOAT"
    rup.blend_type = "ADD"
    rup.location = (100, -800)
    rup.inputs["B"].default_value = 0.0
    nt.links.new(rscale.outputs["Result"], rup.inputs["A"])
    gr = nt.nodes.new("ShaderNodeMix")
    gr.data_type = "FLOAT"
    gr.blend_type = "MULTIPLY"
    gr.location = (-200, -800)
    gr.inputs["B"].default_value = 0.45
    nt.links.new(dmix.outputs[0], gr.inputs["A"])
    nt.links.new(gr.outputs[0], rup.inputs["B"])
    clamp = nt.nodes.new("ShaderNodeClamp")
    clamp.location = (350, -800)
    clamp.inputs["Min"].default_value = 0.05
    clamp.inputs["Max"].default_value = 1.0
    nt.links.new(rup.outputs[0], clamp.inputs["Value"])
    nt.links.new(clamp.outputs["Result"], bsdf.inputs["Roughness"])

    # ---- normal: texture detail + dirt relief ---------------------------
    if nrm:
        nm = nt.nodes.new("ShaderNodeNormalMap")
        nm.location = (350, -400)
        n = _tex_node(nt, nrm, (-1400, -400), scale, non_color=True)
        nt.links.new(n.outputs["Color"], nm.inputs["Color"])
        src = nm.outputs["Normal"]
    else:
        src = None
    if dsp:
        b = nt.nodes.new("ShaderNodeBump")
        b.location = (650, -650)
        b.inputs["Strength"].default_value = bump
        b.inputs["Distance"].default_value = 0.015
        d = _tex_node(nt, dsp, (-1400, -1150), scale, non_color=True)
        nt.links.new(d.outputs["Color"], b.inputs["Height"])
        if src:
            nt.links.new(src, b.inputs["Normal"])
        src = b.outputs["Normal"]
    # fine grit bump from the speckle noise
    grit = nt.nodes.new("ShaderNodeBump")
    grit.location = (950, -300)
    grit.inputs["Strength"].default_value = 0.16
    grit.inputs["Distance"].default_value = 0.01
    nt.links.new(speck.outputs["Fac"], grit.inputs["Height"])
    if src:
        nt.links.new(src, grit.inputs["Normal"])
    nt.links.new(grit.outputs["Normal"], bsdf.inputs["Normal"])

    bsdf.inputs["Specular IOR Level"].default_value = 0.42
    mat["grime_amount"] = grime_amount
    return mat


def _base_mat(name):
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    out.location = (700, 0)
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.location = (380, 0)
    nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
    return mat, nt, bsdf


def mat_rubber(name="MAT_Rubber", color=(0.02, 0.02, 0.022)):
    """Tyre rubber: near-black, rough, with faint tread-like noise."""
    if name in bpy.data.materials:
        return bpy.data.materials[name]
    mat, nt, bsdf = _base_mat(name)
    n = _noise(nt, (-200, 0), scale=22, detail=4)
    r = _ramp(nt, (0, 0), [(0.35, (0.55, 0.55, 0.55, 1)), (0.75, (0.92, 0.92, 0.92, 1))])
    nt.links.new(n.outputs["Fac"], r.inputs["Fac"])
    nt.links.new(r.outputs["Color"], bsdf.inputs["Roughness"])
    b = nt.nodes.new("ShaderNodeBump")
    b.location = (150, -240)
    b.inputs["Strength"].default_value = 0.12
    nt.links.new(n.outputs["Fac"], b.inputs["Height"])
    nt.links.new(b.outputs["Normal"], bsdf.inputs["Normal"])
    bsdf.inputs["Base Color"].default_value = (*color, 1)
    bsdf.inputs["Metallic"].default_value = 0.0
    return mat


def mat_glass(name="MAT_Glass", color=(0.35, 0.42, 0.38), rough=0.35):
    if name in bpy.data.materials:
        return bpy.data.materials[name]
    mat, nt, bsdf = _base_mat(name)
    bsdf.inputs["Base Color"].default_value = (*color, 1)
    bsdf.inputs["Roughness"].default_value = rough
    bsdf.inputs["Metallic"].default_value = 0.0
    # grimy glass: opaque-ish, keeps the render cheap and reads as filthy
    bsdf.inputs["IOR"].default_value = 1.45
    bsdf.inputs["Alpha"].default_value = 1.0
    n = _noise(nt, (-200, -200), scale=60, detail=5)
    b = nt.nodes.new("ShaderNodeBump")
    b.location = (150, -260)
    b.inputs["Strength"].default_value = 0.25
    nt.links.new(n.outputs["Fac"], b.inputs["Height"])
    nt.links.new(b.outputs["Normal"], bsdf.inputs["Normal"])
    return mat


def mat_paint(name, color, roughness=0.55, metallic=0.0, wear_scale=9.0,
              wear_amount=0.4, seed=0.0):
    """Weathered paint: noise-driven colour + roughness breakup over a base tint."""
    if name in bpy.data.materials:
        return bpy.data.materials[name]
    mat, nt, bsdf = _base_mat(name)
    tc = nt.nodes.new("ShaderNodeTexCoord")
    tc.location = (-900, 0)
    # large blotches + fine grime
    big = _noise(nt, (-680, 220), scale=wear_scale * 0.25, detail=5, rough=0.6)
    fine = _noise(nt, (-680, -120), scale=wear_scale * 3.0, detail=6, rough=0.5)
    mixn = nt.nodes.new("ShaderNodeMix")
    mixn.data_type = "FLOAT"
    mixn.blend_type = "MIX"
    mixn.location = (-460, 60)
    mixn.inputs["Factor"].default_value = 0.45
    nt.links.new(tc.outputs["Object"], big.inputs["Vector"])
    nt.links.new(tc.outputs["Object"], fine.inputs["Vector"])
    nt.links.new(big.outputs["Fac"], mixn.inputs[2])
    nt.links.new(fine.outputs["Fac"], mixn.inputs[3])

    ramp = _ramp(nt, (-240, 60), [
        (0.30, (color[0] * 0.45, color[1] * 0.42, color[2] * 0.40, 1)),
        (0.55, (color[0], color[1], color[2], 1)),
        (0.80, (min(1, color[0] * 1.25), min(1, color[1] * 1.22), min(1, color[2] * 1.2), 1)),
    ])
    nt.links.new(mixn.outputs[0], ramp.inputs["Fac"])
    nt.links.new(ramp.outputs["Color"], bsdf.inputs["Base Color"])

    rramp = _ramp(nt, (-240, -240), [
        (0.25, (max(0.0, roughness - 0.2),) * 3 + (1,)),
        (0.70, (min(1.0, roughness + 0.3),) * 3 + (1,)),
    ])
    nt.links.new(mixn.outputs[0], rramp.inputs["Fac"])
    nt.links.new(rramp.outputs["Color"], bsdf.inputs["Roughness"])

    # rust bleeding through the paint
    rust = _noise(nt, (-680, -420), scale=wear_scale * 1.4, detail=7, rough=0.65,
                  distortion=0.9)
    nt.links.new(tc.outputs["Object"], rust.inputs["Vector"])
    rmask = _ramp(nt, (-460, -420), [(0.52, (0, 0, 0, 1)), (0.70, (1, 1, 1, 1))])
    nt.links.new(rust.outputs["Fac"], rmask.inputs["Fac"])
    rust_col = nt.nodes.new("ShaderNodeRGB")
    rust_col.location = (-460, -620)
    rust_col.outputs[0].default_value = (0.13, 0.045, 0.014, 1)
    over = nt.nodes.new("ShaderNodeMix")
    over.data_type = "RGBA"
    over.blend_type = "MIX"
    over.location = (60, 60)
    over.inputs["Factor"].default_value = wear_amount
    nt.links.new(ramp.outputs["Color"], over.inputs[6])
    nt.links.new(rust_col.outputs[0], over.inputs[7])
    fmix = nt.nodes.new("ShaderNodeMix")
    fmix.data_type = "FLOAT"
    fmix.blend_type = "MULTIPLY"
    fmix.location = (60, -160)
    fmix.inputs[2].default_value = wear_amount
    nt.links.new(rmask.outputs["Color"], fmix.inputs[3])
    nt.links.new(fmix.outputs[0], over.inputs["Factor"])
    nt.links.new(over.outputs[2], bsdf.inputs["Base Color"])

    bump = nt.nodes.new("ShaderNodeBump")
    bump.location = (150, -420)
    bump.inputs["Strength"].default_value = 0.28
    nt.links.new(fine.outputs["Fac"], bump.inputs["Height"])
    nt.links.new(bump.outputs["Normal"], bsdf.inputs["Normal"])

    bsdf.inputs["Metallic"].default_value = metallic
    return mat


def mat_emissive(name, color, strength):
    if name in bpy.data.materials:
        return bpy.data.materials[name]
    mat, nt, bsdf = _base_mat(name)
    bsdf.inputs["Base Color"].default_value = (*color, 1)
    bsdf.inputs["Emission Color"].default_value = (*color, 1)
    bsdf.inputs["Emission Strength"].default_value = strength
    bsdf.inputs["Roughness"].default_value = 0.4
    return mat


def mat_dust(name="MAT_Dust", color=(0.62, 0.50, 0.34), rough=0.9):
    """Loose blown sand used for drifts piled against props."""
    if name in bpy.data.materials:
        return bpy.data.materials[name]
    mat, nt, bsdf = _base_mat(name)
    tc = nt.nodes.new("ShaderNodeTexCoord")
    tc.location = (-700, 0)
    n = _noise(nt, (-480, 0), scale=14, detail=7, rough=0.6)
    nt.links.new(tc.outputs["Object"], n.inputs["Vector"])
    r = _ramp(nt, (-240, 0), [
        (0.30, (color[0] * 0.7, color[1] * 0.7, color[2] * 0.7, 1)),
        (0.75, (*color, 1)),
    ])
    nt.links.new(n.outputs["Fac"], r.inputs["Fac"])
    nt.links.new(r.outputs["Color"], bsdf.inputs["Base Color"])
    bsdf.inputs["Roughness"].default_value = rough
    bsdf.inputs["Metallic"].default_value = 0.0
    b = nt.nodes.new("ShaderNodeBump")
    b.location = (0, -240)
    b.inputs["Strength"].default_value = 0.45
    nt.links.new(n.outputs["Fac"], b.inputs["Height"])
    nt.links.new(b.outputs["Normal"], bsdf.inputs["Normal"])
    return mat


def assign(obj, mat):
    if obj is None or mat is None:
        return obj
    obj.data.materials.clear()
    obj.data.materials.append(mat)
    return obj
