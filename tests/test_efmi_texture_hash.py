"""Unit tests for CRC32C texture hashing and official Texture2D matching."""
import json
from pathlib import Path
import struct
import tempfile
from types import SimpleNamespace
import unittest

from studio.pipeline.efmi.texture_hash import crc32c_append, resolve_texture_sections, texture2d_hash


class TextureHashTests(unittest.TestCase):
    def test_static_and_conflicting_replacements(self):
        mip = bytes(range(16))
        digest = texture2d_hash(mip, 4, 4, 1, 99)
        resource = lambda name: SimpleNamespace(normalized_filename=name)
        resources = {'ResourceA': resource('a.dds'), 'ResourceB': resource('b.dds')}

        def section(*commands):
            return SimpleNamespace(name='TextureOverrideFace', kv={'hash': digest},
                                   lines=[f'hash = {digest}', *commands])

        direct = section('this = ResourceA')
        guarded = section('if $object_detected', 'this = ref ResourceA', 'endif')
        conditional = section('if $outfit', 'this = ResourceA', 'endif')
        conflict = section('this = ResourceB')
        with tempfile.TemporaryDirectory() as tmp:
            package = Path(tmp)
            source = package / 'source'
            (source / 'streams').mkdir(parents=True)
            (source / 'streams' / 'bundle.bytes').write_bytes(b'prefix' + mip)
            details = dict(format='BC7', colorSpace=1, width=4, height=4, mipCount=1,
                           stream=dict(path='bundle', offset=6, size=16))
            item = dict(type='Texture2D', authorSection='TextureFace', details=details)
            (source / 'manifest.json').write_text(json.dumps({'resources': [item]}), encoding='utf-8')
            for sections, accepted in [([direct, guarded], True), ([direct, conflict], False),
                                       ([conflict, direct], False), ([direct, conditional], False)]:
                with self.subTest(sections=sections):
                    parsed = SimpleNamespace(sections=sections, resources=resources)
                    result, warnings = resolve_texture_sections(parsed, package)
                    self.assertEqual(result, {'TextureFace': 'a.dds'} if accepted else {})
                    self.assertEqual(warnings, [] if accepted else [
                        f'TextureOverride {digest}: conditional or conflicting replacements'])

    def test_crc32c_can_resume_after_first_mip(self):
        self.assertEqual(crc32c_append(crc32c_append(0, b'1234'), b'56789'),
                         0xE3069283)

    def test_hash_includes_shader_resource_descriptor(self):
        mip = bytes(range(16))
        descriptor = struct.pack('<11I', 4, 4, 1, 1, 99, 1, 0, 0, 8, 0, 0)
        expected = crc32c_append(0, mip + descriptor)
        self.assertEqual(texture2d_hash(mip, 4, 4, 1, 99), f'{expected:08x}')
        self.assertNotEqual(texture2d_hash(mip, 4, 4, 1, 98), f'{expected:08x}')
