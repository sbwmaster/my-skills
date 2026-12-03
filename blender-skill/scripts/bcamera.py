"""bcamera -- framing aids: make "is this a good shot?" a number.

Choosing a camera by eye from a 640x360 test render is guesswork. These helpers
project world points through the camera so framing can be measured: is the
subject inside the frame, how much margin does it have, where does the horizon
land.
"""
import math

import bpy
from bpy_extras.object_utils import world_to_camera_view
from mathutils import Vector


def project(cam, point):
    """World point -> normalised camera coords (x right, y up, 0..1 in frame)."""
    return world_to_camera_view(bpy.context.scene, cam, Vector(point))


def frame_report(cam, points, label=""):
    """Report which points fall inside the frame and the bounding box of them."""
    us, vs, inside = [], [], []
    for name, p in points.items():
        c = project(cam, p)
        us.append(c.x)
        vs.append(c.y)
        ok = 0.0 <= c.x <= 1.0 and 0.0 <= c.y <= 1.0
        inside.append((name, c.x, c.y, ok))
    print("--- framing %s" % label)
    for name, x, y, ok in inside:
        print("    %-22s u=%6.3f v=%6.3f  %s" % (name, x, y, "IN" if ok else "OUT"))
    if us:
        print("    bbox u[%.3f, %.3f]  v[%.3f, %.3f]" % (min(us), max(us), min(vs), max(vs)))
    return inside


def horizon_v(cam):
    """Screen v (0..1) of the horizon, assuming a flat world at the camera's eye."""
    d = cam.matrix_world.to_quaternion() @ Vector((0, 0, -1))
    # v coordinate of a direction with no vertical component
    focal = cam.data.lens / cam.data.sensor_width      # in sensor-width units
    aspect = (bpy.context.scene.render.resolution_y
              / bpy.context.scene.render.resolution_x)
    if abs(d.z) < 1e-6:
        return 0.5
    # a point at infinity along the horizontal projection of the view direction
    flat = Vector((d.x, d.y, 0.0))
    if flat.length < 1e-6:
        return 0.5
    flat.normalize()
    c = world_to_camera_view(bpy.context.scene, cam, Vector(cam.location) + flat * 5000.0)
    return c.y


def score(cam, subjects, margins=(0.03, 0.97)):
    """Heuristic framing score: subjects inside frame, reasonably large, horizon placed.

    `subjects` maps a label to a list of world points that bound that subject.
    """
    lo, hi = margins
    total = 0.0
    detail = []
    all_u, all_v = [], []
    for label, pts in subjects.items():
        us, vs = [], []
        for p in pts:
            c = project(cam, p)
            us.append(c.x)
            vs.append(c.y)
            all_u.append(c.x)
            all_v.append(c.y)
        inside = sum(1 for u, v in zip(us, vs) if lo <= u <= hi and lo <= v <= hi)
        frac = inside / max(1, len(us))
        # reward being inside the frame, penalise hugging the very edge
        margin = min(min(us) - lo, hi - max(us), min(vs) - lo, hi - max(vs))
        s = frac * 2.0 + max(-1.0, min(1.0, margin * 6.0))
        total += s
        detail.append((label, frac, min(us), max(us), min(vs), max(vs), s))
    # prefer the subjects to span a decent part of the frame
    span_u = (max(all_u) - min(all_u)) if all_u else 0.0
    span_v = (max(all_v) - min(all_v)) if all_v else 0.0
    total += min(span_u, 0.95) * 1.5 + min(span_v, 0.85) * 1.0
    h = horizon_v(cam)
    # horizon in the middle third reads best for a landscape with objects on it
    total -= abs(h - 0.46) * 2.5
    return total, detail, span_u, span_v, h


def find_shot(cam, candidates, subjects, verbose=True):
    """Try camera placements and return the best-scoring one.

    `candidates` is a list of (name, location, target, lens) tuples.
    """
    best = None
    for name, loc, target, lens in candidates:
        cam.location = Vector(loc)
        aim = Vector(target) - Vector(loc)
        cam.rotation_euler = aim.to_track_quat("-Z", "Y").to_euler()
        cam.data.lens = lens
        bpy.context.view_layer.update()
        s, detail, su, sv, h = score(cam, subjects)
        if verbose:
            print("%-26s score=%6.2f  span_u=%.2f span_v=%.2f horizon_v=%.2f" %
                  (name, s, su, sv, h))
            for (label, frac, u0, u1, v0, v1, ss) in detail:
                print("      %-14s inside=%.2f u[%.2f,%.2f] v[%.2f,%.2f]" %
                      (label, frac, u0, u1, v0, v1))
        if best is None or s > best[0]:
            best = (s, name, tuple(loc), tuple(target), lens)
    return best
