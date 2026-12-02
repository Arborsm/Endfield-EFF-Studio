"""Unit tests for unmodified target filtering and hairt pass restoration."""
import unittest
from types import SimpleNamespace

from studio.pipeline.blender.export.transfer import (
    filter_unmodified_targets,
    restore_vanilla_hairt_passes,
)


class MeshObject(dict):
    name = 'mesh'
    hide_render = False
    data = SimpleNamespace(polygons=[1])


class MaterialVariantTransferTests(unittest.TestCase):
    def setUp(self):
        self.mesh = MeshObject(efmi_colour_conditions_json='{"$a":[0],"$b":[1]}')

    def test_full_coverage_mesh_with_joint_material_is_exported(self):
        official = SimpleNamespace(name='original', data=self.mesh.data)
        kept, skipped = filter_unmodified_targets(
            [self.mesh], lambda obj: obj.name, lambda token: official,
            {}, {'mesh': 1.0}, {},
        )
        self.assertEqual(kept, [self.mesh])
        self.assertEqual(skipped, [])
        self.mesh.clear()
        kept, skipped = filter_unmodified_targets(
            [self.mesh], lambda obj: obj.name, lambda token: official,
            {}, {'mesh': 1.0}, {},
        )
        self.assertEqual(kept, [])
        self.assertEqual(skipped[0]['object'], 'mesh')

    def test_joint_material_skips_vanilla_hairt_restoration(self):
        added = restore_vanilla_hairt_passes(
            [self.mesh], lambda obj: obj.name, self.fail, {}, {'mesh': 1.0}, {},
        )
        self.assertEqual(added, [])
