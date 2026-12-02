"""Unit tests for the offline local Endfield animation & facial rig pipeline."""
from __future__ import annotations

import io
import json
import struct
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import numpy as np

from studio.core.local_anim_glb import _build_glb, clip_file_id
from studio.core.local_anim_index import _extract_preceding_name
from studio.core.local_face_rig import _lz4_decompress, _sample_hermite_curve
from studio.server.context import ServerContext
from studio.server.methods import viewer as viewer_mod


class TestLocalAnimIndexHelpers(unittest.TestCase):
    def test_extract_preceding_name_handles_printable_length_bytes(self):
        # Reproduce exact case where path_len == 99 ('c') and name_len == 35 ('#')
        name = b'A_actor_ardelia_ui_overview_loop_01'
        assert len(name) == 35  # 0x23 == '#'
        path = b'assets/' + b'a' * 92
        assert len(path) == 99  # 0x63 == 'c'
        blob = b'\x00\x00\x01' + bytes([len(name)]) + name + bytes([len(path)]) + path
        path_start = blob.index(b'assets/')
        self.assertEqual(_extract_preceding_name(blob, path_start, len(path)), name.decode('ascii'))

    def test_extract_preceding_name_handles_two_byte_varint_path_len(self):
        name = b'A_actor_test_clip'
        path = b'assets/' + b'b' * 140  # len = 147 >= 128
        plen = len(path)
        varint = bytes([(plen & 0x7F) | 0x80, plen >> 7])
        blob = b'\x00\x01' + bytes([len(name)]) + name + varint + path
        path_start = blob.index(b'assets/')
        self.assertEqual(_extract_preceding_name(blob, path_start, plen), name.decode('ascii'))


class TestLocalGlbBuilder(unittest.TestCase):
    def test_build_glb_writes_valid_gltf2_binary(self):
        nodes = [
            {'name': 'chr_root', 'translation': [0.0, 0.0, 0.0], 'rotation': [0.0, 0.0, 0.0, 1.0], 'scale': [1.0, 1.0, 1.0], 'children': [1]},
            {'name': 'Bip001', 'translation': [0.0, 1.0, 0.0], 'rotation': [0.0, 0.0, 0.0, 1.0], 'scale': [1.0, 1.0, 1.0]},
        ]
        times = np.array([0.0, 0.5, 1.0], dtype=np.float32)
        pos_dyn = np.array([[0.0, 1.0, 0.0], [0.1, 1.2, 0.0], [0.0, 1.0, 0.0]], dtype=np.float32)
        rot_static = np.array([[0.0, 0.0, 0.0, 1.0], [0.0, 0.0, 0.0, 1.0]], dtype=np.float32)
        glb = _build_glb(nodes, 'TestClip', times, [
            (1, 'translation', pos_dyn, False),
            (1, 'rotation', rot_static, True),
        ])
        magic, version, total_len = struct.unpack_from('<4sII', glb, 0)
        self.assertEqual(magic, b'glTF')
        self.assertEqual(version, 2)
        self.assertEqual(total_len, len(glb))

        jlen, jtype = struct.unpack_from('<I4s', glb, 12)
        self.assertEqual(jtype, b'JSON')
        self.assertEqual(jlen % 4, 0)
        doc = json.loads(glb[20:20 + jlen].decode('utf-8'))
        self.assertEqual(len(doc['nodes']), 2)
        self.assertEqual(doc['animations'][0]['name'], 'TestClip')
        self.assertEqual(len(doc['animations'][0]['channels']), 2)

        blen, btype = struct.unpack_from('<I4s', glb, 20 + jlen)
        self.assertEqual(btype, b'BIN\x00')
        self.assertEqual(blen, doc['buffers'][0]['byteLength'])

    def test_clip_file_id_is_deterministic_and_safe(self):
        f1 = clip_file_id('A_actor_ardelia_battle_skill_ult (1)', 123456)
        f2 = clip_file_id('A_actor_ardelia_battle_skill_ult (1)', 123456)
        self.assertEqual(f1, f2)
        self.assertTrue(f1.endswith('.glb'))
        self.assertNotIn(' ', f1)


class TestLocalFaceRigHelpers(unittest.TestCase):
    def test_lz4_block_decompress_literal_and_match(self):
        # Token 0x41: 4 literal bytes ('ABCD'), offset=2, matchlen=1+4=5 -> 'ABCDCDCDC'
        comp = bytes([0x41]) + b'ABCD' + struct.pack('<H', 2)
        self.assertEqual(_lz4_decompress(comp), b'ABCDCDCDC')

    def test_sample_hermite_curve_endpoints_and_midpoint(self):
        # Linear ramp from 0.0 at t=0 to 1.0 at t=0.5 (slope = 2.0)
        keys = [(0.0, 0.0, 2.0, 2.0), (0.5, 1.0, 2.0, 2.0)]
        samples = _sample_hermite_curve(keys, duration=0.5, rate=10)
        self.assertEqual(len(samples), 6)
        self.assertAlmostEqual(samples[0], 0.0, places=4)
        self.assertAlmostEqual(samples[3], 0.6, places=4)
        self.assertAlmostEqual(samples[-1], 1.0, places=4)


class TestViewerOfflineFirstRouting(unittest.TestCase):
    def test_viewer_clips_fetch_and_face_prefer_local_without_warfarin(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            clips_dir = root / 'work' / 'local-clips' / 'chr_0025_ardelia' / 'clips'
            clips_dir.mkdir(parents=True)
            glb_path = clips_dir / 'A_actor_ardelia_ui_overview_loop_01_abc.glb'
            glb_path.write_bytes(b'glTF' + b'\x00' * 80)

            ctx = ServerContext(stdout=io.BytesIO(), data_root=root, resource_root=root)
            reg = {}
            viewer_mod.register(reg)

            fake_clips = {
                'sounds': {}, 'tracks': {}, 'assets': {}, 'assetClips': {},
                'programs': {}, 'camera': {}, 'deco': {}, 'potential': False,
                'characters': ['chr_0025_ardelia'],
                'matched': 'chr_0025_ardelia',
                'clips': [{'file': glb_path.name, 'name': 'A_actor_ardelia_ui_overview_loop_01', 'source': 'ui', 'duration': 2.5, 'loop': True, 'bytes': 84, 'downloaded': True, 'local': True}],
                'defaultClip': glb_path.name,
                'featured': [],
                'clipsDir': clips_dir,
                'offline': True,
            }
            fake_face = {'matched': 'chr_0025_ardelia', 'face': {'bones': ['eyeRtJoint'], 'base': [[0]*9], 'ctrls': {}, 'emotions': {'normala': {'parts': {}}}}, 'offline': True}

            with (
                mock.patch('studio.core.local_animations.list_local_character_clips', return_value=fake_clips),
                mock.patch('studio.core.local_animations.ensure_local_character_clip', return_value=(glb_path, 'chr_0025_ardelia')),
                mock.patch('studio.core.local_animations.get_local_character_face_rig', return_value=fake_face),
                mock.patch('studio.server.methods.viewer.list_character_clips', side_effect=AssertionError('should not call Warfarin')),
                mock.patch('studio.server.methods.viewer.ensure_clip_downloaded', side_effect=AssertionError('should not call Warfarin')),
                mock.patch('studio.server.methods.viewer.get_character_face_rig', side_effect=AssertionError('should not call Warfarin')),
            ):
                res_clips = reg['viewer.clips'](ctx, {'character': 'ardelia'})
                self.assertTrue(res_clips['offline'])
                self.assertEqual(res_clips['matched'], 'chr_0025_ardelia')
                self.assertIsNotNone(res_clips['rootId'])

                res_fetch = reg['viewer.fetchClip'](ctx, {'character': 'ardelia', 'file': glb_path.name})
                self.assertTrue(res_fetch['offline'])
                self.assertEqual(res_fetch['relativePath'], glb_path.name)

                res_face = reg['viewer.faceRig'](ctx, {'character': 'ardelia'})
                self.assertTrue(res_face['offline'])
                self.assertEqual(res_face['matched'], 'chr_0025_ardelia')


if __name__ == '__main__':
    unittest.main()
