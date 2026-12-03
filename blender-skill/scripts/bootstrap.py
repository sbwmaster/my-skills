r"""bootstrap -- make this directory's Blender libraries importable, from inside Blender.

These scripts are never run by a shell `python3`: they run inside *Blender's own*
interpreter, driven over MCP. Blender has no idea this directory exists, so it
has to go on `sys.path` first. Once per Blender session -- substitute the real
path of this directory (the skill's `scripts/` folder):

    import sys
    sys.path.insert(0, r"<SKILL_DIR>\scripts")
    import bootstrap
    import bkit as K, bterrain as T, bmat as M, batmo as A, bcamera as C

(`sys.path.insert` by hand rather than exec'ing this file, so the line works no
matter what namespace `execute_blender_code` runs its code in. Importing this
module is what applies the two behaviours below.)

Two behaviours worth knowing about:

* **Bytecode writing is off.** Importing a library would otherwise drop a
  `__pycache__/` into the skill directory. (It is also a small correctness win:
  if a source file's mtime ever moves backwards -- restoring from a backup, say
  -- a stale `.pyc` gets used instead of the edit you are looking at.) Anything
  else that imports these libraries should set `sys.dont_write_bytecode = True`
  too, or the directory gets littered again.
* **`reload_all()` exists because `import` lies between exec() calls.** Modules
  already in `sys.modules` are *not* re-executed when you re-run your build
  script in the same Blender session: fix `bkit.py`, re-exec, and you keep
  running the old code while the file on disk looks correct. Call
  `bootstrap.reload_all()` after editing any of them.

Which library does what:

    bkit      geometry primitives, weathering, scene hygiene, terrain seating,
              the contact-depth audit
    bterrain  analytic dune terrain + `height(x, y)` + mesh/analytic assertion
    bmat      PBR material factory, procedural grime/rust, macro colour blotches
    batmo     sky, sun, volumetric dust, camera rig, render settings
    bcamera   projection-scored camera placement search
"""
import os
import sys

SCRIPTS = os.path.dirname(os.path.abspath(__file__))

sys.dont_write_bytecode = True
if SCRIPTS not in sys.path:
    sys.path.insert(0, SCRIPTS)

# dependency order: bkit first, the rest import from it
LIBS = ("bkit", "bterrain", "bmat", "batmo", "bcamera")


def reload_all():
    """Re-execute every skill library already imported in this session."""
    import importlib

    reloaded = {}
    for name in LIBS:
        mod = sys.modules.get(name)
        if mod is not None:
            reloaded[name] = importlib.reload(mod)
    return reloaded


print("bootstrap: sys.path += %s" % SCRIPTS)
print("bootstrap: importable -> %s ; call reload_all() after editing any of them"
      % ", ".join(LIBS))
