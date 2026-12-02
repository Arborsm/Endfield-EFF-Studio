import tempfile
from pathlib import Path
import unittest

from studio.pipeline.efmi.texture_variants import apply_texture_variants


class TextureVariantTests(unittest.TestCase):
    def test_materials_and_parts_are_cloned_per_value(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            mod_root = root / 'mod'
            (mod_root / 'Textures').mkdir(parents=True)
            (mod_root / 'Textures' / 'a.dds').write_bytes(b'A')
            (mod_root / 'Textures' / 'b.dds').write_bytes(b'B')
            official = root / 'official'
            (official / 'materials').mkdir(parents=True)
            (official / 'materials' / 'M_test.mat').write_text(
                'format=EFFMAT\nname=M_test\ntexture._BaseMap=TextureT_test_D_0\n', encoding='utf-8')
            (official / 'mod.ini').write_text(
                '[TextureT_test_D_0]\npath=textures/T_test_D.png\n'
                'source=assets/test/t_test_d.tga\nname=T_test_D\nlinear=false\n', encoding='utf-8')
            package = root / 'package'
            (package / 'textures').mkdir(parents=True)
            (package / 'mod.ini').write_text(
                '[Mod]\nformat=3\nid=Test\n\n[Constants]\npersist $switch=0\n\n'
                '[ReplaceT]target.asset=T\nparts=PartA\n\n'
                '[MaterialM_test]\npath=materials/M_test.effres\nsource.asset=M_test\n\n'
                '[PartPartA]\nmesh=MeshA\nvisible=1\nmaterial=MaterialM_test\nmaterial_slot=0\n\n'
                '[MeshA]\npath=meshes/A.effres\n', encoding='utf-8')
            variants = [{
                'section': 'TextureT_test_D_0', 'variable': '$tint', 'key': 'ctrl 1',
                'values': [0, 1], 'default': 0,
                'choices': {'0': 'Textures/a.dds', '1': 'Textures/b.dds'},
            }]
            reports = apply_texture_variants(package, variants, official, mod_root)
            self.assertEqual(len(reports), 1)
            text = (package / 'mod.ini').read_text(encoding='utf-8')
            self.assertIn('texture._BaseMap=Texturea', text)
            self.assertIn('source.path=assets/test/t_test_d.tga', text)
            self.assertIn('source.asset=T_test_D', text)
            self.assertIn('texture._BaseMap=Textureb', text)
            self.assertIn('$switch_2 == 1', text)
            self.assertIn('$switch_2 == 0', text)
            self.assertIn('label=tint', text)
            self.assertTrue((package / 'textures' / 'a.dds').is_file())
            self.assertTrue((package / 'textures' / 'b.dds').is_file())



    def test_clone_names_stay_unique_for_long_part_names(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            mod_root = root / 'mod'
            (mod_root / 'Textures').mkdir(parents=True)
            (mod_root / 'Textures' / 'a.dds').write_bytes(b'A')
            (mod_root / 'Textures' / 'b.dds').write_bytes(b'B')
            official = root / 'official'
            (official / 'materials').mkdir(parents=True)
            (official / 'materials' / 'M_test.mat').write_text(
                'format=EFFMAT\nname=M_test\ntexture._BaseMap=TextureT_test_D_0\n', encoding='utf-8')
            (official / 'mod.ini').write_text(
                '[TextureT_test_D_0]\npath=textures/T_test_D.png\n'
                'source=assets/test/t_test_d.tga\nname=T_test_D\nlinear=false\n', encoding='utf-8')
            package = root / 'package'
            (package / 'textures').mkdir(parents=True)
            prefix = 'Part' + 'A' * 58
            names = [prefix + 'x', prefix + 'y']
            sections = ['[Mod]\nformat=3\nid=Test\n', '[Constants]\npersist $switch=0\n',
                        f'[ReplaceT]\ntarget.asset=T\nparts={names[0]},{names[1]}\n',
                        '[MaterialM_test]\npath=materials/M_test.effres\nsource.asset=M_test\n']
            for name in names:
                sections.append(f'[{name}]\nmesh=MeshA\nvisible=1\n'
                                f'material=MaterialM_test\nmaterial_slot=0\n')
            sections.append('[MeshA]\npath=meshes/A.effres\n')
            (package / 'mod.ini').write_text('\n'.join(sections), encoding='utf-8')
            variants = [{
                'section': 'TextureT_test_D_0', 'variable': '$tint', 'key': 'ctrl 1',
                'values': [0, 1], 'default': 0,
                'choices': {'0': 'Textures/a.dds', '1': 'Textures/b.dds'},
            }]
            apply_texture_variants(package, variants, official, mod_root)
            text = (package / 'mod.ini').read_text(encoding='utf-8')
            section_names = __import__('re').findall(r'(?m)^\[([^\]]+)\]$', text)
            self.assertEqual(len(section_names), len(set(section_names)), 'duplicate section names')
            parts_line = next(line for line in text.splitlines()
                              if line.startswith('parts='))
            for part in parts_line.split('=', 1)[1].split(','):
                self.assertIn(f'[{part}]', text)

if __name__ == '__main__':
    unittest.main()
