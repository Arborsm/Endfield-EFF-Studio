"""The official body renderer is restored as a base Part for body targets."""
import tempfile
from pathlib import Path
import unittest

from studio.pipeline.efmi.vanilla_base import add_vanilla_base


class VanillaBaseTests(unittest.TestCase):
    def _packages(self, root: Path) -> tuple[Path, Path]:
        official = root / 'official'
        (official / 'meshes').mkdir(parents=True)
        (official / 'meshes' / 'S_actor_test_body_01_lod0.mesh').write_bytes(b'MESH')
        (official / 'mod.ini').write_text(
            '[MeshS_actor_test_body_01_lod0_0]\n'
            'path=meshes/S_actor_test_body_01_lod0.mesh\n'
            'source=assets/test/s_actor_test_body_01_lod0.asset\n'
            'asset=S_actor_test_body_01_lod0\n', encoding='utf-8')
        package = root / 'package'
        (package / 'meshes').mkdir(parents=True)
        (package / 'mod.ini').write_text(
            '[Mod]\nformat=3\nid=Test\n\n'
            '[ReplaceS_actor_test_body_01_lod0]\n'
            'target.asset=S_actor_test_body_01_lod0\n'
            'parts=PartTorso,PartArm\n\n'
            '[MaterialM_actor_test_body_01_0]\npath=materials/M.effres\n'
            'source.asset=M_actor_test_body_01\n\n'
            '[PartTorso]\nmesh=MeshTorso\nvisible=1\nmaterial_slot=0\n'
            'material=MaterialM_actor_test_body_01_0\n\n'
            '[MeshTorso]\npath=meshes/Torso.effres\n\n'
            '[PartArm]\nmesh=MeshArm\nvisible=($switch == 1)\nmaterial_slot=0\n'
            'material=MaterialM_actor_test_body_01_0\n\n'
            '[MeshArm]\npath=meshes/Arm.effres\n', encoding='utf-8')
        (package / 'mod.ini.off').write_text('', encoding='utf-8')
        return package, official

    def test_body_base_part_is_prepended(self):
        with tempfile.TemporaryDirectory() as td:
            package, official = self._packages(Path(td))
            reports = add_vanilla_base(package, official)
            self.assertEqual(len(reports), 1)
            self.assertEqual(reports[0]['target'], 'S_actor_test_body_01_lod0')
            self.assertEqual(reports[0]['material'], 'MaterialM_actor_test_body_01_0')
            self.assertTrue((package / 'meshes' / 'S_actor_test_body_01_lod0.mesh').is_file())
            text = (package / 'mod.ini').read_text(encoding='utf-8')
            self.assertIn('parts=PartVanillaBase_0,PartTorso,PartArm', text)
            self.assertIn('[MeshVanillaBase_0]', text)
            self.assertIn('source=assets/test/s_actor_test_body_01_lod0.asset', text)
            self.assertIn('[PartVanillaBase_0]\nmesh=MeshVanillaBase_0\nvisible=1', text)

    def test_non_body_targets_are_untouched(self):
        with tempfile.TemporaryDirectory() as td:
            package, official = self._packages(Path(td))
            (package / 'mod.ini').write_text(
                '[Mod]\nformat=3\nid=Test\n\n'
                '[ReplaceS_actor_test_face_01_lod0]\n'
                'target.asset=S_actor_test_face_01_lod0\nparts=PartFace\n\n'
                '[PartFace]\nmesh=MeshFace\nvisible=1\nmaterial_slot=0\n',
                encoding='utf-8')
            self.assertEqual(add_vanilla_base(package, official), [])

    def test_missing_official_mesh_is_skipped(self):
        with tempfile.TemporaryDirectory() as td:
            package, official = self._packages(Path(td))
            (official / 'meshes' / 'S_actor_test_body_01_lod0.mesh').unlink()
            self.assertEqual(add_vanilla_base(package, official), [])


if __name__ == '__main__':
    unittest.main()


class GapFillTests(unittest.TestCase):
    def test_body_gap_is_filled_with_the_largest_skin_variant(self):
        from studio.pipeline.efmi.vanilla_base import fill_body_gap_with_variant

        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            package = root / 'package'
            (package / 'meshes').mkdir(parents=True)
            # Official body base: only covers the upper half of the body.
            _write_effmesh(package / 'meshes' / 'body.mesh', z_low=0.73, z_high=1.49)
            # Author variants: a small mask spanning the edge and the real thigh.
            for name in ('mask', 'thigh'):
                (package / 'meshes' / f'{name}.effres').write_bytes(b'x')
            shapes = {
                'body.mesh': (0.73, 1.49, 300),
                'mask.effres': (0.62, 1.25, 100),
                'thigh.effres': (0.68, 1.14, 1000),
            }

            def bounds(path):
                low, high, triangles = shapes[path.name]
                return {
                    'vertices': [0.0, 0.0, low, 0.0, 0.0, high],
                    'indices': [0] * (triangles * 3),
                }

            (package / 'mod.ini').write_text(
                '[Mod]\nformat=3\nid=Test\n\n'
                '[ReplaceS_actor_test_body_01_lod0]\n'
                'target.asset=S_actor_test_body_01_lod0\n'
                'parts=PartVanillaBase_0,PartMask,PartThigh\n\n'
                '[MaterialM_body]\npath=materials/M.effres\nsource.asset=M_body\n\n'
                '[PartVanillaBase_0]\nmesh=MeshBase\nvisible=1\nmaterial_slot=0\n'
                'material=MaterialM_body\n\n'
                '[PartMask]\nmesh=MeshMask\nvisible=($switch_1 == 1)\nmaterial_slot=0\n'
                'material=MaterialM_body\n\n'
                '[PartThigh]\nmesh=MeshThigh\nvisible=($switch_1 == 0)\nmaterial_slot=0\n'
                'material=MaterialM_body\n\n'
                '[MeshBase]\npath=meshes/body.mesh\n\n'
                '[MeshMask]\npath=meshes/mask.effres\n\n'
                '[MeshThigh]\npath=meshes/thigh.effres\n', encoding='utf-8')

            reports = fill_body_gap_with_variant(package, mesh_reader=bounds)
            self.assertEqual(len(reports), 1)
            self.assertEqual(reports[0]['source_part'], 'PartThigh')
            text = (package / 'mod.ini').read_text(encoding='utf-8')
            self.assertIn('visible=!(($switch_1 == 0))', text)
            self.assertIn('mesh=MeshThigh', text)


def _write_effmesh(path: Path, *, z_low: float, z_high: float) -> None:
    import struct
    body = bytearray()
    body.extend(b'EFFMESH\x00')
    body.extend(struct.pack('<i', 1))
    for text in ('unity', 'test', 'mesh'):
        raw = text.encode()
        body.extend(struct.pack('<B', len(raw)))
        body.extend(raw)
    body.extend(struct.pack('<i', 2))  # vertex count
    positions = (0.0, 0.0, z_low, 0.0, 0.0, z_high)
    body.extend(struct.pack('<i', len(positions)))
    body.extend(struct.pack(f'<{len(positions)}f', *positions))
    for _ in range(11):
        body.extend(struct.pack('<i', 0))
    body.extend(struct.pack('<i', 0))  # index count
    path.write_bytes(bytes(body))


def _mesh_vertices(path: Path) -> list[float]:
    import struct
    raw = path.read_bytes()
    position = len(b'EFFMESH\x00') + 4
    for _ in range(3):
        size = raw[position]
        position += 1 + size
    position += 4
    count = struct.unpack_from('<i', raw, position)[0]
    position += 4
    return list(struct.unpack_from(f'<{count}f', raw, position))
