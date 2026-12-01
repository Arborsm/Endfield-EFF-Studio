import unittest

import numpy as np

from studio.pipeline.efmi.buffers import decode_normals_10_10_10_2, decode_packed_tangents


class PackedTangentTests(unittest.TestCase):
    def test_axis_frame_preserves_source_sign_and_skips_unmarked_words(self):
        packed = 1 << 30
        words = np.array([packed, packed | (1 << 31), packed | (511 << 20), 0], dtype=np.uint32)
        normals = decode_normals_10_10_10_2(words)
        frames = decode_packed_tangents(words, normals)
        basis = np.array([-1., 1., 0.]) / np.sqrt(2.)
        np.testing.assert_allclose(frames[:3, :3], [basis, basis, -basis], atol=1e-6)
        np.testing.assert_array_equal(frames[:, 3], [-1, 1, -1, 0])
        np.testing.assert_array_equal(frames[3], np.zeros(4))
