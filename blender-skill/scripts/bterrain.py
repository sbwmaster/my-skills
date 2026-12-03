"""bterrain -- analytic dune terrain.

Dunes are generated analytically rather than with a Displace modifier: it is
deterministic, needs no texture datablocks, and lets you flatten a deliberate
"pad" so props do not float or sink.

Wind direction is +X. Dune crests therefore run along Y, ripples are stretched
along X, and every wind-blown prop in the scene should be oriented to match.

**The constants below are a scene, not a default.** `PADS`, `TRAIL`,
`GROUND_SIZE`, `GROUND_RES` and the dune amplitude are tuned for one particular
crashed-vehicle scene. For a new scene, copy this file's *structure*, keep
`height(x, y)` as the single source of truth, and re-derive the constants -- do
not quietly reuse `PADS`, or your new terrain grows two flat pads belonging to
a crash site that is not there. Keep the mesh-vs-analytic assertion (see
SKILL.md §J): if the terrain mesh and `height()` disagree, every seated prop is
wrong.
"""
import math

import bpy
from mathutils import Vector

from bkit import mesh_from, new_collection, TAU

# world extent of the sand sheet
GROUND_SIZE = 700.0
GROUND_RES = 600          # vertices per side -> ~1.17 m spacing

# Sampling limit. The mesh is a 1.17 m grid, so any terrain feature with a
# wavelength near or below 2.3 m aliases into noise that will NOT match the
# analytic height() used to seat props and the track. Every fine feature below
# is therefore kept well above that limit, and anything smaller is carried by
# the sand texture's normal map instead of by geometry.
WIND_DIR = Vector((1.0, 0.18, 0.0)).normalized()

# ripple train: wavelength ~7.5 m along the wind, ~1.2 m across it
RIPPLE_ACROSS_FREQ = 0.83
RIPPLE_ALONG_FREQ = 0.20
RIPPLE_AMP = 0.075


# --------------------------------------------------------------------------- #
#  cheap deterministic value noise
# --------------------------------------------------------------------------- #

def _hash2(x, y, seed):
    n = math.sin(x * 127.1 + y * 311.7 + seed * 74.7) * 43758.5453123
    return n - math.floor(n)


def _vnoise(x, y, seed=0.0):
    """Smooth value noise in [0,1]."""
    xi, yi = math.floor(x), math.floor(y)
    xf, yf = x - xi, y - yi
    u = xf * xf * (3.0 - 2.0 * xf)
    v = yf * yf * (3.0 - 2.0 * yf)
    a = _hash2(xi, yi, seed)
    b = _hash2(xi + 1, yi, seed)
    c = _hash2(xi, yi + 1, seed)
    d = _hash2(xi + 1, yi + 1, seed)
    return (a * (1 - u) + b * u) * (1 - v) + (c * (1 - u) + d * u) * v


def fbm(x, y, octaves=5, seed=0.0):
    total, amp, freq, norm = 0.0, 1.0, 1.0, 0.0
    for o in range(octaves):
        total += _vnoise(x * freq, y * freq, seed + o * 13.0) * amp
        norm += amp
        amp *= 0.5
        freq *= 2.03
    return total / norm


# --------------------------------------------------------------------------- #
#  dune field
# --------------------------------------------------------------------------- #

def _raw_dune_height(x, y):
    """The dune field with no pads or corridors carved into it.

    Kept separate from height() so a pad's floor can be set to the *natural*
    ground level at its centre. Forcing pads to an arbitrary elevation (0, or a
    nominal -0.25) carves a visible quarry with a hard rim all the way round,
    which reads as a bug the moment the camera gets high enough to see it.
    """
    # --- large dune ridges: crests run along Y, ~110 m wavelength -----------
    ridge_phase = (x * 0.055 + fbm(x * 0.012, y * 0.012, 3, 7.0) * 1.5)
    ridge = (math.sin(ridge_phase) * 0.5 + 0.5) ** 1.7
    wander = fbm(x * 0.03, y * 0.05, 3, 21.0) - 0.5
    h = ridge * (5.0 + wander * 3.6)

    # --- stacked second dune train, offset and taller ----------------------
    ridge2 = (math.sin(x * 0.031 - 1.1 + fbm(x * 0.008, y * 0.02, 3, 33.0) * 2.2) * 0.5 + 0.5) ** 2.2
    h += ridge2 * (6.8 + (fbm(x * 0.02, y * 0.02, 2, 41.0) - 0.5) * 5.0)

    # --- broad undulation + mid detail -------------------------------------
    # kept above the 2.3 m sampling limit so the mesh reproduces height()
    h += (fbm(x * 0.02, y * 0.02, 4, 3.0) - 0.5) * 4.2
    h += (fbm(x * 0.055, y * 0.055, 3, 55.0) - 0.5) * 1.6
    return h


def _ring_mean_height(cx, cy, radius, samples=24, factor=1.5):
    """Mean natural dune height on a ring around (cx, cy).

    A pad's floating floor is taken from here rather than from the single centre
    point: the centre of a dune field can sit 4 m above the ground immediately
    around it, and flattening to that value builds a mesa with the settlement on
    top. The ring average is what the pad has to blend into at its rim.
    """
    r = radius * factor
    total = 0.0
    for i in range(samples):
        a = TAU * i / samples
        total += _raw_dune_height(cx + math.cos(a) * r, cy + math.sin(a) * r)
    return total / samples


# Flat-ish working areas so structures sit properly. `floor` is None meaning
# "derive it from the surrounding terrain"; a number overrides it.
PADS = [
    (Vector((0.0, 0.0)), 26.0, None),        # outpost pad
    # The crash pad is deliberately oversized: the fuselage is 22 m long and the
    # debris trail is raked 40 m, so the whole wreck footprint has to sit inside
    # the flat zone. If any of it laps onto the pad rim, the wreck ends up
    # straddling a slope and one end either buries or hovers.
    (Vector((19.0, -15.0)), 36.0, None),     # crash site
]

# The debris trail runs southwest out of the crash pad, along the impact
# direction. Without this corridor the panels and the impact crater land on a
# dune face that climbs 5 m over 30 m, which no amount of seating can fix.
#
# It is a *rotated* rectangle: a world-axis box wide enough to reach the trail
# also swallows the outpost pad 15 m to the north and drags the whole settlement
# onto the trail floor. Aligning the corridor with the trail lets it stay narrow.
TRAIL = {
    "cx": 6.0, "cy": -12.0,       # centre of the raked-out debris field
    "hl": 34.0,                   # half length, along the impact direction
    "hw": 8.5,                    # half width, across it
    "angle": math.radians(156.0),  # impact direction in world XY
    "feather": 9.0,               # metres of soft edge
    "floor": None,                # derived below, like the pads
}

# Resolved once at import, from the terrain that surrounds each flat area.
PAD_FLOORS = [_ring_mean_height(p[0].x, p[0].y, p[1]) for p in PADS]
TRAIL["floor"] = _ring_mean_height(TRAIL["cx"], TRAIL["cy"], TRAIL["hw"])


def _trail_mask(x, y):
    """1.0 inside the debris corridor, falling off smoothly over `feather` m.

    Each axis is feathered independently and the two are multiplied, so a point
    diagonally outside the rectangle is attenuated by both -- a single Euclidean
    distance would leave a triangular plateau at the corners.
    """
    dx, dy = x - TRAIL["cx"], y - TRAIL["cy"]
    c, s = math.cos(-TRAIL["angle"]), math.sin(-TRAIL["angle"])
    lx = dx * c - dy * s           # along the trail
    ly = dx * s + dy * c           # across it

    def axis_fall(v, half):
        over = abs(v) - half
        if over <= 0.0:
            return 1.0
        t = min(1.0, over / TRAIL["feather"])
        return 1.0 - (t * t * (3.0 - 2.0 * t))

    return axis_fall(lx, TRAIL["hl"]) * axis_fall(ly, TRAIL["hw"])


def _pad_weight_floor(x, y):
    """Strongest flattening weight at (x, y), and the floor that goes with it.

    Smoothstep rather than a quadratic falloff: a quadratic leaves a crease at
    the pad rim, which shows up as a hard ridge right where the wreckage sits.
    """
    best_w, best_floor = 0.0, 0.0
    for i, (centre, radius, override) in enumerate(PADS):
        d = math.hypot(x - centre.x, y - centre.y)
        t = min(1.0, d / radius)
        s = t * t * (3.0 - 2.0 * t)          # smoothstep
        w = 1.0 - s
        if w > best_w:
            best_w = w
            best_floor = PAD_FLOORS[i] if override is None else override
    wt = _trail_mask(x, y)
    if wt > best_w:
        best_w, best_floor = wt, TRAIL["floor"]
    return best_w, best_floor


def height(x, y):
    """Terrain height in metres at world (x, y).

    Amplitudes are tuned so the dunes read at 20-60 m from the camera: a 3-6 m
    ridge field over a ~110 m wavelength, with a second taller train crossing it
    so the horizon is broken rather than a single repeating wave.
    """
    pad, floor = _pad_weight_floor(x, y)
    h = _raw_dune_height(x, y)

    # --- aeolian ripples, stretched along the wind --------------------------
    # rotate into a frame where `across` runs perpendicular to the wind, then
    # modulate slowly along the wind so the crests are not perfectly parallel
    across = x * WIND_DIR.y - y * WIND_DIR.x
    along = x * WIND_DIR.x + y * WIND_DIR.y
    ripple_phase = (across * RIPPLE_ACROSS_FREQ
                    + math.sin(along * RIPPLE_ALONG_FREQ) * 1.9
                    + (fbm(x * 0.03, y * 0.03, 2, 61.0) - 0.5) * 2.0)
    h += math.sin(ripple_phase) * RIPPLE_AMP * (0.55 + pad * 0.45)

    # --- flatten under the structures --------------------------------------
    h *= (1.0 - pad)
    h += floor * pad
    return h


def build_ground(collection, material):
    n = GROUND_RES
    half = GROUND_SIZE * 0.5
    step = GROUND_SIZE / (n - 1)
    verts = []
    for j in range(n):
        y = -half + j * step
        for i in range(n):
            x = -half + i * step
            verts.append((x, y, height(x, y)))
    faces = []
    for j in range(n - 1):
        for i in range(n - 1):
            a = j * n + i
            faces.append((a, a + 1, a + 1 + n, a + n))
    obj = mesh_from("TERRAIN_Sand", verts, faces, collection)
    obj.data.materials.append(material)
    return obj


# --------------------------------------------------------------------------- #
#  dirt track worn into the sand
# --------------------------------------------------------------------------- #

def track_path(t_start=-150.0, t_end=140.0, samples=90):
    """Polyline of the access road, gently curving, passing the outpost."""
    pts = []
    for i in range(samples):
        t = t_start + (t_end - t_start) * i / (samples - 1)
        x = t
        y = -6.0 + math.sin(t * 0.012) * 9.0 + math.sin(t * 0.031 + 1.3) * 3.4
        pts.append(Vector((x, y, 0.0)))
    return pts


def build_track(collection, material_a, material_b):
    """Two tyre ruts sunken into the sand, plus the scuffed centre strip."""
    objs = []
    pts = track_path()
    for offset, mat, width, depth in ((-1.55, material_a, 0.62, 0.10),
                                      (1.55, material_a, 0.62, 0.10),
                                      (0.0, material_b, 2.4, 0.045)):
        verts, faces = [], []
        for k, p in enumerate(pts):
            if k == 0:
                tangent = (pts[1] - pts[0])
            elif k == len(pts) - 1:
                tangent = (pts[-1] - pts[-2])
            else:
                tangent = (pts[k + 1] - pts[k - 1])
            tangent.normalize()
            normal = Vector((-tangent.y, tangent.x, 0.0))
            centre = p + normal * offset
            for side in (-1, 1):
                q = centre + normal * (width * 0.5 * side)
                z = height(q.x, q.y) - depth
                verts.append((q.x, q.y, z))
        for k in range(len(pts) - 1):
            a = k * 2
            faces.append((a, a + 1, a + 3, a + 2))
        o = mesh_from("TRACK_%d" % offset, verts, faces, collection)
        o.data.materials.append(mat)
        objs.append(o)
    return objs
