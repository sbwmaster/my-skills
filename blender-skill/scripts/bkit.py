"""bkit -- geometry toolkit: primitives, weathering, scene hygiene, seating.

Design rule: everything returns real objects placed in the scene, and every
helper takes an explicit `seed` where randomness is involved so the whole build
is reproducible from the script alone.

Coordinate convention: +Z is up, ground plane sits at z=0. Units are metres.

Owned by the `blender` skill; import it (do not copy it into a project). See
`bootstrap.py` next to this file for the two lines that make it importable
inside Blender.
"""
import math
import os
import random

import bpy
import bmesh
from mathutils import Vector, Euler, Matrix  # noqa: F401  (re-exported for callers)

TAU = math.pi * 2

# --------------------------------------------------------------------------- #
#  scene hygiene
# --------------------------------------------------------------------------- #


def wipe_scene():
    """Remove every object, stray collection and orphan datablock.

    Collections are removed too: they are not garbage collected with their
    objects, so a scratch collection from an earlier debugging run survives a
    "clean" wipe and shows up in the final file.
    """
    bpy.ops.object.select_all(action="SELECT")
    bpy.ops.object.delete(use_global=False)

    scene = bpy.context.scene
    for coll in list(bpy.data.collections):
        for c in list(coll.objects):
            coll.objects.unlink(c)
        bpy.data.collections.remove(coll)
    # rebuild the one collection the scene is expected to own
    root = bpy.data.collections.new("Collection")
    scene.collection.children.link(root)

    for datablocks in (bpy.data.meshes, bpy.data.materials, bpy.data.curves,
                       bpy.data.lights, bpy.data.cameras, bpy.data.images,
                       bpy.data.textures, bpy.data.worlds, bpy.data.node_groups):
        for block in list(datablocks):
            if block.users == 0:
                datablocks.remove(block)


def link(obj, collection=None):
    """Make sure `obj` lives in exactly one collection (the scene's by default)."""
    collection = collection or bpy.context.scene.collection
    for c in list(obj.users_collection):
        c.objects.unlink(obj)
    collection.objects.link(obj)
    return obj


def new_collection(name):
    c = bpy.data.collections.get(name)
    if c is None:
        c = bpy.data.collections.new(name)
        bpy.context.scene.collection.children.link(c)
    return c


# --------------------------------------------------------------------------- #
#  mesh construction
# --------------------------------------------------------------------------- #


def mesh_from(name, verts, faces, collection=None, fix_normals=True):
    """Build a mesh from raw verts/faces.

    fix_normals (default True): if the closed mesh's signed volume is negative the
    winding is inside-out, and we flip it.

    Why this exists — measured bug, not a theory: `make_box`'s original face list
    produced INWARD normals on all 6 faces (signed volume -1.0 for a unit cube).
    That silently breaks two things downstream:
      * inverted-hull outlines (the shader-side backface cull inverts -> no line),
      * cel shading (the tone ramp quantises dot(N, key_light), so an upward face
        reads as back-lit and is pinned to the darkest band forever).
    Non-closed meshes have ~0 volume and are left alone.
    """
    me = bpy.data.meshes.new(name)
    me.from_pydata([Vector(v) for v in verts], [], faces)
    me.validate(verbose=False)
    me.update()
    if fix_normals:
        try:
            import bmesh
            bm = bmesh.new()
            bm.from_mesh(me)
            if len(bm.faces) and bm.calc_volume(signed=True) < -1e-12:
                bmesh.ops.reverse_faces(bm, faces=bm.faces[:])
                bm.to_mesh(me)
                me.update()
            bm.free()
        except Exception:
            pass
    obj = bpy.data.objects.new(name, me)
    link(obj, collection)
    return obj


def make_box(name, size, loc=(0, 0, 0), rot=(0, 0, 0), collection=None):
    """Axis-aligned box of `size` (full extents) centred on `loc`.

    NOTE: the face winding below is OUTWARD (CCW seen from outside). An earlier
    version had it reversed, which produced inside-out normals and broke outlines
    and cel shading for every box in a scene — do not "simplify" this list.
    `mesh_from` also self-checks the signed volume as a second line of defence.
    """
    sx, sy, sz = (s * 0.5 for s in size)
    v = [(-sx, -sy, -sz), (sx, -sy, -sz), (sx, sy, -sz), (-sx, sy, -sz),
         (-sx, -sy, sz), (sx, -sy, sz), (sx, sy, sz), (-sx, sy, sz)]
    f = [(0, 3, 2, 1), (4, 5, 6, 7), (0, 1, 5, 4), (1, 2, 6, 5),
         (2, 3, 7, 6), (3, 0, 4, 7)]
    obj = mesh_from(name, v, f, collection)
    obj.location = loc
    obj.rotation_euler = rot
    return obj


def make_cyl(name, radius, depth, segments=24, loc=(0, 0, 0), rot=(0, 0, 0),
             collection=None, cap=True):
    """Cylinder along local Z, centred on `loc`."""
    verts, faces = [], []
    for i in range(segments):
        a = TAU * i / segments
        verts.append((radius * math.cos(a), radius * math.sin(a), -depth / 2))
    for i in range(segments):
        a = TAU * i / segments
        verts.append((radius * math.cos(a), radius * math.sin(a), depth / 2))
    for i in range(segments):
        j = (i + 1) % segments
        faces.append((i, j, j + segments, i + segments))
    if cap:
        faces.append(tuple(range(segments - 1, -1, -1)))
        faces.append(tuple(range(segments, segments * 2)))
    obj = mesh_from(name, verts, faces, collection)
    obj.location = loc
    obj.rotation_euler = rot
    return obj


def make_tube(name, radius, depth, segments=24, loc=(0, 0, 0), rot=(0, 0, 0),
              thickness=0.08, collection=None):
    """Open-ended tube with real wall thickness (good for fuselage sections)."""
    verts, faces = [], []
    ri = radius - thickness
    for z in (-depth / 2, depth / 2):
        for r in (radius, ri):
            for i in range(segments):
                a = TAU * i / segments
                verts.append((r * math.cos(a), r * math.sin(a), z))
    # ring index: (z_i * 2 + r_i)
    def ring(zi, ri_i):
        return (zi * 2 + ri_i) * segments

    for i in range(segments):
        j = (i + 1) % segments
        faces.append((ring(0, 0) + i, ring(0, 0) + j, ring(1, 0) + j, ring(1, 0) + i))  # outer
        faces.append((ring(0, 1) + j, ring(0, 1) + i, ring(1, 1) + i, ring(1, 1) + j))  # inner
        faces.append((ring(0, 1) + i, ring(0, 1) + j, ring(0, 0) + j, ring(0, 0) + i))  # cap A
        faces.append((ring(1, 0) + i, ring(1, 0) + j, ring(1, 1) + j, ring(1, 1) + i))  # cap B
    obj = mesh_from(name, verts, faces, collection)
    obj.location = loc
    obj.rotation_euler = rot
    return obj


def make_ico(name, radius, subdiv=2, loc=(0, 0, 0), collection=None):
    bpy.ops.mesh.primitive_ico_sphere_add(radius=radius, subdivisions=subdiv, location=loc)
    obj = bpy.context.active_object
    obj.name = name
    return link(obj, collection)


def make_rock(name, size, seed=0, loc=(0, 0, 0), collection=None):
    """Lumpy boulder: ico-sphere shoved around by value noise."""
    rnd = random.Random(seed)
    obj = make_ico(name, 1.0, 2, loc, collection)
    me = obj.data
    for v in me.vertices:
        d = 1.0 + 0.34 * rnd.random() - 0.14
        v.co *= d
        v.co.z *= 0.72                     # squash so it sits like a boulder
    obj.scale = (size, size * (0.8 + 0.4 * rnd.random()), size * (0.6 + 0.5 * rnd.random()))
    obj.rotation_euler = (0, 0, rnd.random() * TAU)
    bpy.ops.object.select_all(action="DESELECT")
    obj.select_set(True)
    bpy.context.view_layer.objects.active = obj
    bpy.ops.object.transform_apply(location=False, rotation=True, scale=True)
    return obj


def make_cone(name, r1, r2, depth, segments=16, loc=(0, 0, 0), rot=(0, 0, 0),
              collection=None):
    verts, faces = [], []
    for i in range(segments):
        a = TAU * i / segments
        verts.append((r1 * math.cos(a), r1 * math.sin(a), -depth / 2))
    for i in range(segments):
        a = TAU * i / segments
        verts.append((r2 * math.cos(a), r2 * math.sin(a), depth / 2))
    for i in range(segments):
        j = (i + 1) % segments
        faces.append((i, j, j + segments, i + segments))
    faces.append(tuple(range(segments - 1, -1, -1)))
    faces.append(tuple(range(segments, segments * 2)))
    obj = mesh_from(name, verts, faces, collection)
    obj.location = loc
    obj.rotation_euler = rot
    return obj


def make_sphere(name, radius, segments=20, rings=12, loc=(0, 0, 0), collection=None):
    verts, faces = [], []
    for r in range(rings + 1):
        phi = math.pi * r / rings
        for s in range(segments):
            th = TAU * s / segments
            verts.append((radius * math.sin(phi) * math.cos(th),
                          radius * math.sin(phi) * math.sin(th),
                          radius * math.cos(phi)))
    for r in range(rings):
        for s in range(segments):
            s2 = (s + 1) % segments
            a = r * segments + s
            b = r * segments + s2
            c = (r + 1) * segments + s2
            d = (r + 1) * segments + s
            if r == 0:
                faces.append((a, c, d))
            elif r == rings - 1:
                faces.append((a, b, c))
            else:
                faces.append((a, b, c, d))
    obj = mesh_from(name, verts, faces, collection)
    obj.location = loc
    return obj


# --------------------------------------------------------------------------- #
#  deformation
# --------------------------------------------------------------------------- #


def crinkle(obj, amount=0.02, freq=3.0, seed=0, axis=None):
    """Push vertices along their normal using cheap value noise.

    Gives panelled sheet metal the dents that make it read as salvaged rather
    than CAD-perfect.
    """
    rnd = random.Random(seed)
    me = obj.data
    if not me.vertices:
        return obj
    # build a small lattice of random values and trilinear-ish sample it
    grid = {(x, y, z): rnd.uniform(-1, 1)
            for x in range(6) for y in range(6) for z in range(6)}

    def noise(p):
        x, y, z = (p.x * freq, p.y * freq, p.z * freq)
        ix, iy, iz = int(math.floor(x)) % 5, int(math.floor(y)) % 5, int(math.floor(z)) % 5
        fx, fy, fz = x - math.floor(x), y - math.floor(y), z - math.floor(z)

        def lerp(a, b, t):
            return a + (b - a) * t

        def g(a, b, c):
            return grid[(a, b, c)]

        c00 = lerp(g(ix, iy, iz), g(ix + 1, iy, iz), fx)
        c10 = lerp(g(ix, iy + 1, iz), g(ix + 1, iy + 1, iz), fx)
        c01 = lerp(g(ix, iy, iz + 1), g(ix + 1, iy, iz + 1), fx)
        c11 = lerp(g(ix, iy + 1, iz + 1), g(ix + 1, iy + 1, iz + 1), fx)
        return lerp(lerp(c00, c10, fy), lerp(c01, c11, fy), fz)

    for v in me.vertices:
        n = v.normal.copy()
        if axis is not None:
            n = Vector(axis)
        v.co += n * (noise(v.co) * amount)
    me.update()
    return obj


def taper(obj, along="z", start=1.0, end=0.0, axis_min=None, axis_max=None):
    """Linearly scale cross-section along one axis (nose/tail of a fuselage)."""
    me = obj.data
    if not me.vertices:
        return obj
    idx = "xyz".index(along)
    vals = [v.co[idx] for v in me.vertices]
    lo = axis_min if axis_min is not None else min(vals)
    hi = axis_max if axis_max is not None else max(vals)
    span = (hi - lo) or 1.0
    others = [i for i in range(3) if i != idx]
    for v in me.vertices:
        t = (v.co[idx] - lo) / span
        s = start + (end - start) * t
        for o in others:
            v.co[o] *= s
    me.update()
    return obj


def apply_all(obj, location=False, rotation=True, scale=True):
    bpy.ops.object.select_all(action="DESELECT")
    obj.select_set(True)
    bpy.context.view_layer.objects.active = obj
    bpy.ops.object.transform_apply(location=location, rotation=rotation, scale=scale)
    return obj


def shade_smooth(obj, angle=math.radians(40)):
    me = obj.data
    for p in me.polygons:
        p.use_smooth = True
    mod = obj.modifiers.new("SmoothByAngle", "NODES")
    try:
        ng = bpy.data.node_groups.get("Smooth by Angle")
        if ng is None:
            bpy.ops.object.select_all(action="DESELECT")
            obj.select_set(True)
            bpy.context.view_layer.objects.active = obj
            bpy.ops.object.shade_auto_smooth(angle=angle)
            return obj
        mod.node_group = ng
    except Exception:
        pass
    return obj


def join(objs, name):
    """Join a list of mesh objects, return the survivor."""
    objs = [o for o in objs if o and o.name in bpy.data.objects]
    if not objs:
        return None
    bpy.ops.object.select_all(action="DESELECT")
    for o in objs:
        o.select_set(True)
    bpy.context.view_layer.objects.active = objs[0]
    bpy.ops.object.join()
    res = bpy.context.active_object
    res.name = name
    return res


# --------------------------------------------------------------------------- #
#  measurement, seating and self-check
# --------------------------------------------------------------------------- #


def bbox(objs):
    """World-space bounds of a list of objects -> (min Vector, max Vector).

    Walks the **real vertices**, not `obj.bound_box`. `bound_box` is cached and
    does not refresh after an in-place mesh edit (`bevel` / `subdivide` /
    `crinkle` / any primitive that rewrites vertices), so it can report bounds
    that are wildly stale -- measured once reporting 19x the true height, which
    silently mis-placed the whole object AND everything that centred on it.
    `min_vertex_z` below follows the same rule; if you write another
    bounds-based helper, follow it too.
    """
    bpy.context.view_layer.update()
    if not isinstance(objs, (list, tuple)):
        objs = [objs]
    mn = Vector((1e9, 1e9, 1e9))
    mx = Vector((-1e9, -1e9, -1e9))
    for o in objs:
        if o.type != "MESH" or not o.data.vertices:
            continue
        m = o.matrix_world
        for v in o.data.vertices:
            w = m @ v.co
            for i in range(3):
                mn[i] = min(mn[i], w[i])
                mx[i] = max(mx[i], w[i])
    return mn, mx


def drop_to_ground(obj, ground_z=0.0, offset=0.0):
    """Sit an object's lowest point on the ground plane."""
    mn, _ = bbox([obj])
    obj.location.z += (ground_z + offset) - mn.z
    return obj


def seat_on_terrain(obj, terrain_fn, offset=0.0, footprint=1.2):
    """Bed an object onto uneven ground using the terrain under its own footprint.

    Uses the *highest* sample so a prop straddling a slope rests on the crest
    instead of being swallowed by the dip. `footprint` is the half-extent in
    metres over which to probe.
    """
    mn, mx = bbox([obj])
    cx, cy = (mn.x + mx.x) * 0.5, (mn.y + mx.y) * 0.5
    return seat_at(obj, terrain_fn, cx, cy, offset=offset, footprint=footprint)


def min_vertex_z(obj):
    """True lowest world-space vertex of a mesh object.

    `bound_box` is an axis-aligned box in local space, so for a rotated object
    its lowest corner can sit several metres below any real geometry -- useless
    for deciding whether a prop is floating or buried.

    Freshly created objects have a stale `matrix_world` (still identity until
    the dependency graph runs), so the view layer is flushed first. Without this
    the measured height is silently wrong and everything lands in the wrong
    place.
    """
    bpy.context.view_layer.update()
    m = obj.matrix_world
    return min((m @ v.co).z for v in obj.data.vertices)


def seat_at(obj, terrain_fn, x, y, offset=0.0, footprint=0.0):
    """Drop an object onto the terrain at an explicit world (x, y) contact point.

    Uses the real lowest vertex, then moves the object along Z so that point
    lands on the terrain. `footprint` extends the probe outward when the contact
    patch is wider than a point.

    Seating sets an *absolute* Z, so anything you added to `location.z` before
    calling this is discarded. To lift an object above the ground, record the
    amount as the `lift` custom property instead -- it is added after seating:

        obj["lift"] = 0.4
        seat_on_terrain(obj, terrain_fn)     # ends up 0.4 m above the sand
    """
    lo = min_vertex_z(obj)
    samples = [terrain_fn(x, y)]
    if footprint > 0:
        for fx in (-1.0, 0.0, 1.0):
            for fy in (-1.0, 0.0, 1.0):
                samples.append(terrain_fn(x + fx * footprint, y + fy * footprint))
    ground = max(samples)
    delta = (ground + offset) - lo
    delta += obj.get("lift", 0.0)
    obj.location.z += delta
    return obj


def audit(objs, terrain_fn, label="objects", max_probe=600, verbose=True):
    """Measure how far every object in `objs` floats above / sinks into terrain.

    A bounds-based check is meaningless for anything wide: an object spanning
    290 m has bbox corners sitting on dunes metres away from where it actually
    touches. So sample *real vertices* and, for each one, compare its world Z
    with the terrain directly beneath **that same vertex**:

        contact = min over sampled vertices of (vertex_z - terrain_fn(v.x, v.y))

        contact > +0.30   hovering
        -0.20 .. -0.60    bedded in (intentional for props resting in sand)
        contact < -0.60   too deep -- reported as DEEP

    One caveat when reading the numbers: `seat_at` deliberately rests a prop on
    the *highest* terrain under its footprint, so a wide object straddling a
    slope always has its downhill-side vertices below the terrain. That is
    geometry, not a bug (a 22 m fuselage cannot touch ground everywhere at
    once) -- rigid groups are meant to be seated as a unit and read as embedded.

    Returns the raw rows as `(name, contact, location_z, vertex_count)` sorted
    deepest-first, so a caller can assert on them instead of reading the print.
    """
    rows = []
    for o in objs:
        if o.type != "MESH" or not o.data.vertices:
            continue
        if o.name.startswith(("TERRAIN", "ATMO")):
            continue
        verts = o.data.vertices
        step = max(1, len(verts) // max_probe)
        m = o.matrix_world
        worst = 1e9
        for i in range(0, len(verts), step):
            w = m @ verts[i].co
            worst = min(worst, w.z - terrain_fn(w.x, w.y))
        rows.append((o.name, worst, o.location.z, len(verts)))
    rows.sort(key=lambda r: r[1])
    if verbose:
        print("\n--- %s: deepest penetration first ---" % label)
        print("%-24s %10s %9s %8s" % ("object", "contact", "loc.z", "verts"))
        for n, c, lz, nv in rows[:10]:
            flag = "  <<< DEEP" if c < -0.60 else ("  < bedding-in" if c < -0.20 else "")
            print("%-24s %10.3f %9.2f %8d%s" % (n, c, lz, nv, flag))
        print("   ... %d objects, hover check (contact > +0.30):" % len(rows))
        for n, c, lz, nv in sorted(rows, key=lambda r: -r[1])[:8]:
            flag = "  <<< FLOATING" if c > 0.30 else ""
            print("%-24s %10.3f %9.2f %8d%s" % (n, c, lz, nv, flag))
    return rows


def frame_to_world(local_xy, origin, yaw):
    """Map a point built in a prop's local frame into world XY."""
    c, s = math.cos(yaw), math.sin(yaw)
    lx, ly = local_xy
    return (origin[0] + lx * c - ly * s, origin[1] + lx * s + ly * c)
