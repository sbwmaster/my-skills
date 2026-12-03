"""batmo -- sky, sun, dust-laden air and the camera rig.

The look being aimed at: late afternoon in a dust basin. A hard sun sitting low
enough to rake long shadows across the dunes, air thick enough that the horizon
washes out, and a haze layer that makes distance read as heat rather than fog.
"""
import math

import bpy
from mathutils import Vector

from bkit import mesh_from, new_collection

# --- sun ------------------------------------------------------------------ #
SUN_ELEV_DEG = 13.5          # low: long shadows, warm light
SUN_AZIM_DEG = 302.0         # meteorological convention: direction it comes FROM


def sun_direction():
    """Unit vector pointing from the scene toward the sun."""
    e = math.radians(SUN_ELEV_DEG)
    a = math.radians(SUN_AZIM_DEG)
    # azimuth measured clockwise from +Y (north); convert to XY
    x = math.sin(a) * math.cos(e)
    y = math.cos(a) * math.cos(e)
    return Vector((x, y, math.sin(e))).normalized()


# --------------------------------------------------------------------------- #
#  world: Nishita sky + dust
# --------------------------------------------------------------------------- #

def build_world(strength=1.0, dust=0.55, sun_intensity=1.0):
    world = bpy.data.worlds.get("WastelandWorld") or bpy.data.worlds.new("WastelandWorld")
    bpy.context.scene.world = world
    world.use_nodes = True
    nt = world.node_tree
    nt.nodes.clear()

    out = nt.nodes.new("ShaderNodeOutputWorld")
    out.location = (600, 0)

    bg = nt.nodes.new("ShaderNodeBackground")
    bg.location = (300, 0)
    bg.inputs["Strength"].default_value = strength

    sky = nt.nodes.new("ShaderNodeTexSky")
    sky.location = (0, 0)
    sky.sky_type = "NISHITA"
    sky.sun_elevation = math.radians(SUN_ELEV_DEG)
    sky.sun_rotation = math.radians(SUN_AZIM_DEG)
    sky.sun_intensity = sun_intensity
    sky.altitude = 900.0
    # Thick, dust-loaded air. This is what keeps the sky from reading as a flat
    # pale gradient: air_density darkens the zenith toward blue, dust_density
    # warms and washes the horizon.
    sky.air_density = 3.2
    sky.dust_density = 6.5
    sky.ozone_density = 0.9
    if hasattr(sky, "sun_disc"):
        sky.sun_disc = False       # the real sun is a lamp; avoids double shadow
    nt.links.new(sky.outputs["Color"], bg.inputs["Color"])

    # warm the sky very slightly and lift the shadows out of pure black
    nt.links.new(bg.outputs["Background"], out.inputs["Surface"])
    return world


# --------------------------------------------------------------------------- #
#  sun lamp + dust bounce fill
# --------------------------------------------------------------------------- #

def build_lights(coll):
    """Key sun, a weak warm bounce, and a cool sky fill.

    The sun is deliberately under-exposed relative to a naive setup so the sky
    stays bright and the ground stays harsh; the bounce is what sells sunlit
    sand as a light source.
    """
    d = sun_direction()

    sun_data = bpy.data.lights.new("SUN_Key", "SUN")
    sun_data.energy = 1.75
    sun_data.angle = math.radians(0.7)       # slightly soft-edged shadows
    sun_data.color = (1.0, 0.865, 0.685)     # low sun through dust
    sun = bpy.data.objects.new("SUN_Key", sun_data)
    coll.objects.link(sun)
    sun.location = d * 180.0
    sun.rotation_euler = (-d).to_track_quat("Z", "Y").to_euler()

    # --- bounce off the hot sand, from below/behind ----------------------
    fill_data = bpy.data.lights.new("SUN_Bounce", "AREA")
    fill_data.energy = 220.0
    fill_data.size = 70.0
    fill_data.color = (1.0, 0.80, 0.56)
    fill = bpy.data.objects.new("SUN_Bounce", fill_data)
    coll.objects.link(fill)
    fill.location = Vector((-40.0, 26.0, 16.0))
    aim = Vector((0.0, 0.0, 1.5)) - fill.location
    fill.rotation_euler = aim.to_track_quat("-Z", "Y").to_euler()

    # --- cool sky fill from the opposite side ----------------------------
    sky_fill_data = bpy.data.lights.new("SUN_SkyFill", "AREA")
    sky_fill_data.energy = 90.0
    sky_fill_data.size = 90.0
    sky_fill_data.color = (0.62, 0.76, 1.0)
    sky_fill = bpy.data.objects.new("SUN_SkyFill", sky_fill_data)
    coll.objects.link(sky_fill)
    sky_fill.location = Vector((55.0, -45.0, 34.0))
    aim2 = Vector((0.0, 0.0, 2.0)) - sky_fill.location
    sky_fill.rotation_euler = aim2.to_track_quat("-Z", "Y").to_euler()
    return sun, fill, sky_fill


# --------------------------------------------------------------------------- #
#  aerial perspective
# --------------------------------------------------------------------------- #

DUST_COLOR = (0.80, 0.70, 0.55)


def build_dust_slab(coll, z0=0.0, z1=13.0, size=600.0, density=0.0016,
                    color=DUST_COLOR):
    """A thin world-aligned slab of scattering medium sitting on the ground.

    Cheaper and far more controllable than a global volume: the camera can see
    through the top of it, so the sky stays clean while distance still hazes out.
    """
    sx = sy = size * 0.5
    verts = [(-sx, -sy, z0), (sx, -sy, z0), (sx, sy, z0), (-sx, sy, z0),
             (-sx, -sy, z1), (sx, -sy, z1), (sx, sy, z1), (-sx, sy, z1)]
    faces = [(0, 1, 2, 3), (4, 5, 6, 7), (0, 1, 5, 4),
             (1, 2, 6, 5), (2, 3, 7, 6), (3, 0, 4, 7)]
    obj = mesh_from("ATMO_DustSlab", verts, faces, coll)

    mat = bpy.data.materials.new("MAT_DustVolume")
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    out.location = (400, 0)
    vol = nt.nodes.new("ShaderNodeVolumePrincipled")
    vol.location = (100, 0)
    vol.inputs["Color"].default_value = (*color, 1)
    vol.inputs["Density"].default_value = density
    vol.inputs["Anisotropy"].default_value = 0.42
    if "Absorption Color" in vol.inputs:
        vol.inputs["Absorption Color"].default_value = (0.55, 0.42, 0.30, 1)
    nt.links.new(vol.outputs["Volume"], out.inputs["Volume"])
    obj.data.materials.append(mat)
    obj.visible_shadow = False
    return obj


def build_dust_motes(coll, count=2600, area=46.0, height=(0.05, 5.5), seed=101):
    """Airborne grit close to camera, for sun-lit sparkle in the beam."""
    import random
    rnd = random.Random(seed)
    verts = []
    for _ in range(count):
        # bias toward the camera's side of the scene and away from the horizon
        x = rnd.uniform(-area, area * 0.6)
        y = rnd.uniform(-area * 0.7, area * 0.5)
        z = rnd.uniform(*height)
        verts.append((x, y, z))
    obj = mesh_from("ATMO_DustMotes", verts, [], coll)
    # render each vertex as a tiny halo
    mat = bpy.data.materials.new("MAT_DustMote")
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    out.location = (400, 0)
    mix = nt.nodes.new("ShaderNodeMixShader")
    mix.location = (200, 0)
    trans = nt.nodes.new("ShaderNodeBsdfTransparent")
    trans.location = (0, -120)
    emit = nt.nodes.new("ShaderNodeEmission")
    emit.location = (0, 80)
    emit.inputs["Color"].default_value = (1.0, 0.90, 0.76, 1)
    emit.inputs["Strength"].default_value = 1.6
    lw = nt.nodes.new("ShaderNodeLayerWeight")
    lw.location = (-200, 0)
    lw.inputs["Blend"].default_value = 0.25
    nt.links.new(lw.outputs["Facing"], mix.inputs["Fac"])
    nt.links.new(trans.outputs["BSDF"], mix.inputs[1])
    nt.links.new(emit.outputs["Emission"], mix.inputs[2])
    nt.links.new(mix.outputs["Shader"], out.inputs["Surface"])
    obj.data.materials.append(mat)
    obj.visible_shadow = False
    return obj


# --------------------------------------------------------------------------- #
#  camera
# --------------------------------------------------------------------------- #

def make_camera(coll, name, loc, target, lens=35.0, fstop=5.6,
                focus_distance=None):
    cam_data = bpy.data.cameras.new(name)
    cam_data.lens = lens
    cam_data.sensor_width = 36.0
    cam_data.clip_start = 0.05
    cam_data.clip_end = 8000.0
    cam = bpy.data.objects.new(name, cam_data)
    coll.objects.link(cam)
    cam.location = Vector(loc)
    aim = Vector(target) - Vector(loc)
    cam.rotation_euler = aim.to_track_quat("-Z", "Y").to_euler()
    # gentle depth of field: keeps the foreground grit soft without mushing the
    # wreck, which is what a real lens at this distance would do
    if fstop:
        cam_data.dof.use_dof = True
        cam_data.dof.aperture_fstop = fstop
        cam_data.dof.focus_distance = (focus_distance if focus_distance
                                       else aim.length)
        cam_data.dof.aperture_blades = 9
    return cam


def frame_shot(cam, loc, target):
    cam.location = Vector(loc)
    aim = Vector(target) - Vector(loc)
    cam.rotation_euler = aim.to_track_quat("-Z", "Y").to_euler()
    cam.data.dof.focus_distance = aim.length
    return cam


# --------------------------------------------------------------------------- #
#  render settings
# --------------------------------------------------------------------------- #

def configure_render(samples=900, res=(1920, 1080), denoise=True,
                     transparent_glass=False):
    sc = bpy.context.scene
    sc.render.engine = "CYCLES"
    sc.cycles.device = "CPU"
    sc.cycles.samples = samples
    sc.cycles.use_adaptive_sampling = True
    sc.cycles.adaptive_threshold = 0.01
    sc.cycles.adaptive_min_samples = 64
    sc.cycles.max_bounces = 8
    sc.cycles.diffuse_bounces = 4
    sc.cycles.glossy_bounces = 4
    sc.cycles.transmission_bounces = 4
    sc.cycles.transparent_max_bounces = 8
    sc.cycles.volume_bounces = 2
    sc.cycles.use_denoising = denoise
    if denoise:
        sc.cycles.denoiser = "OPENIMAGEDENOISE"
        sc.cycles.denoising_input_passes = "RGB_ALBEDO_NORMAL"
    sc.cycles.use_fast_gi = False
    sc.cycles.blur_glossy = 1.0
    sc.cycles.sample_clamp_indirect = 6.0
    sc.render.resolution_x, sc.render.resolution_y = res
    sc.render.resolution_percentage = 100
    sc.render.film_transparent = False
    sc.render.image_settings.file_format = "PNG"
    sc.render.image_settings.color_mode = "RGB"
    sc.render.image_settings.compression = 20
    # filament look: AgX with a mild punch. Exposure stays at 0 -- the sun and
    # sky energies are set so a mid-grey sand surface lands around 0.45, which is
    # what keeps the aluminium from clipping to white.
    sc.view_settings.view_transform = "AgX"
    sc.view_settings.look = "AgX - Medium High Contrast"
    sc.view_settings.exposure = 0.0
    sc.view_settings.gamma = 1.0
    return sc
