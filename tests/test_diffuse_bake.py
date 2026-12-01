from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import numpy as np
from PIL import Image

from studio.pipeline.blender.export.textures import bake_untinted_diffuse
from studio.pipeline.efmi.linear_dds import rgba8_unorm_dds


class DiffuseBakeTests(unittest.TestCase):
    def test_linear_midgray_keeps_its_value_and_reuses_output(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            source = root / 'source.dds'
            pixels = np.array([[[128, 64, 32, 255]]], dtype=np.uint8)
            source.write_bytes(rgba8_unorm_dds(pixels))
            cache = root / 'cache'
            result = bake_untinted_diffuse(source, [], cache)
            with Image.open(result) as image:
                np.testing.assert_array_equal(np.asarray(image.convert('RGBA')), pixels)
            self.assertEqual(bake_untinted_diffuse(source, [None], cache), result)
            self.assertEqual(list(cache.iterdir()), [result])
