"""Unit tests for stride-24 and custom vertex buffer layout decoding."""
import struct
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

import numpy as np

from studio.pipeline.efmi.buffers import load_mesh_buffers
from studio.pipeline.efmi.model import ResourceDef


class VertexLayoutTests(unittest.TestCase):
    def test_float_position_normal_and_float_weights_with_wide_indices(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            resources = {}
            for name, stride, fmt, data in [
                ('ib', 2, 'R16_UINT', struct.pack('<3H', 0, 1, 0)),
                ('vb0', 24, 'R32G32B32_FLOAT', struct.pack(
                    '<12f', 2, 3, -5, 0, 1, 0, -7, 11, 13, -1, 0, 0)),
                ('vb1', 8, None, struct.pack('<4f', 0, 0, 1, 1)),
                ('vb2', 24, None, struct.pack('<4f4H', .75, .25, 0, 0, 257, 3, 0, 0)
                 + struct.pack('<4f4H', 1, 0, 0, 0, 1025, 0, 0, 0)),
            ]:
                filename = name + '.buf'
                (root / filename).write_bytes(data)
                resources[name] = ResourceDef(name, filename, stride, fmt)
            result = load_mesh_buffers(root, SimpleNamespace(resources=resources),
                                       {name: name for name in resources})
            self.assertEqual(Path(result['position_path']), (root / 'vb0.buf').resolve())
            np.testing.assert_array_equal(result['positions'], [[2, 3, -5], [-7, 11, 13]])
            np.testing.assert_array_equal(result['normals'], [[0, 1, 0], [-1, 0, 0]])
            np.testing.assert_array_equal(result['weights'], [[.75, .25, 0, 0], [1, 0, 0, 0]])
            np.testing.assert_array_equal(result['blend_indices'], [[257, 3, 0, 0], [1025, 0, 0, 0]])
            self.assertNotIn('tangents', result)
