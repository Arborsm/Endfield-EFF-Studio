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
