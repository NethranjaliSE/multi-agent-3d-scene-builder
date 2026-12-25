"""Draw every library shape into gallery.png."""
import shapes as s
from checks import to_trimesh
from render import sheet
from tests.test_shapes import CASES

sheet({n: to_trimesh(s.LIBRARY[n](*CASES[n][0])) for n in CASES}, "gallery.png")
print("Saved gallery.png")
