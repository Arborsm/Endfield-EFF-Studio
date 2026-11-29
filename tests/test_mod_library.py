import tempfile
import unittest
import zipfile
from pathlib import Path

import _bootstrap  # noqa: F401
import studio.core.mod_library.manager as mlm


class ModLibraryManagerTests(unittest.TestCase):
    def test_import_archive_switch_edit_and_activation_cycle(self):
        root = Path(__file__).resolve().parents[1]
        with tempfile.TemporaryDirectory() as td:
            pdir = Path(td) / 'plugin'
            m1 = pdir / 'mods' / 'old_mod'
            m1.mkdir(parents=True)
            (m1 / 'mod.ini').write_text(
                '[Mod]\nid=m1\n[TextureOverride_0]\ntarget.path=assets/actor_zhuangfy_body\n',
                encoding='utf-8',
            )
            zpath = Path(td) / 'sample.zip'
            with zipfile.ZipFile(zpath, 'w') as zf:
                zf.writestr(
                    'demo_mod/mod.ini',
                    '[Mod]\n'
                    'id=m2\n'
                    'key_switch_enabled=1\n'
                    '[KeySwitch1]\n'
                    'key=CTRL+SHIFT+1\n'
                    'type=cycle\n'
                    'label=ears\n'
                    '$switch=0,1\n'
                    '[TextureOverride_0]\n'
                    'target.path=assets/actor_zhuangfy_body\n',
                )
                zf.writestr('demo_mod/preview.jpg', b'jpg')

            imported = mlm.import_eff_source(zpath, pdir)
            self.assertEqual(len(imported), 1)
            self.assertTrue((imported[0] / 'mod.ini.off').is_file())

            archived = mlm.archive_mods_to_library(root, pdir)
            self.assertEqual(len(archived['moved']), 1)

            switches = mlm.load_eff_mod_switches(imported[0])
            self.assertEqual(len(switches['switches']), 1)
            mlm.save_eff_mod_switches(
                Path(switches['ini_path']),
                {'KeySwitch1': {'label': '兔耳', 'key': 'CTRL+SHIFT+A'}},
                key_switch_enabled=True,
            )
            switches2 = mlm.load_eff_mod_switches(imported[0])
            self.assertEqual(switches2['switches'][0]['label'], '兔耳')
            self.assertEqual(switches2['switches'][0]['key'], 'CTRL+SHIFT+A')

            activated = mlm.activate_mod_in_library(root, pdir, 'demo_mod')
            self.assertEqual(activated['activated'], 'demo_mod')
            scan_active = mlm.scan_eff_library(root, pdir)
            demo_active = next(e for e in scan_active['entries'] if e['folder_name'] == 'demo_mod')
            self.assertTrue(demo_active['active'])
            self.assertEqual(scan_active['active_count'], 1)

            mlm.deactivate_mod_to_library(pdir, 'demo_mod')
            scan_off = mlm.scan_eff_library(root, pdir)
            demo_off = next(e for e in scan_off['entries'] if e['folder_name'] == 'demo_mod')
            self.assertFalse(demo_off['active'])
            self.assertEqual(scan_off['active_count'], 0)


if __name__ == '__main__':
    unittest.main()
