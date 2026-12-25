import numpy as np
import trimesh
from manifold3d import Manifold

SINK = 0.1  # push objects 0.1 mm into the base so they fuse (limit is 0.3)

def to_trimesh(solid):
    m = solid.to_mesh()
    return trimesh.Trimesh(m.vert_properties[:, :3], m.tri_verts)

base = Manifold.cube([40, 40, 3], True).translate([0, 0, 1.5])
cube = Manifold.cube([20, 20, 20], True)
hole = Manifold.cylinder(30, 5, 5, 64, True)
part = (cube - hole).translate([0, 0, 3 + 10 - SINK])

to_trimesh(part).export("cube.stl")
to_trimesh(base + part).export("scene.stl")

for name in ["cube.stl", "scene.stl"]:
    m = trimesh.load(name)  # round trip: check the saved file
    print(name)
    print("  closed:", m.is_watertight and m.is_winding_consistent and m.volume > 0)
    print("  bodies:", m.body_count)
    print("  size  :", np.round(m.extents, 2))
    print("  holes :", 1 - m.euler_number // 2)