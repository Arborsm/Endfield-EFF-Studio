"""Unit tests for texture-only pass-through EFMI component detection."""
import unittest

from studio.pipeline.efmi.component_scan import discover_component_entrypoints
from studio.pipeline.efmi.model import IniSection


class TexturePassthroughTests(unittest.TestCase):
    def test_texture_override_only_preserves_original_geometry(self):
        entry = IniSection('TextureOverride_EntryPoint_Component2', lines=[
            'if $mod_enabled && DRAW_TYPE == 4',
            r'    run = CommandList\EFMIv1\OverrideTextures',
            'endif',
        ])
        components, _ = discover_component_entrypoints([entry])
        self.assertTrue(components[2].texture_only_passthrough)

    def test_explicit_skip_still_intercepts_geometry(self):
        entry = IniSection('TextureOverride_EntryPoint_Component2', lines=[
            r'run = CommandList\EFMIv1\OverrideTextures',
            'handling = skip',
        ])
        components, _ = discover_component_entrypoints([entry])
        self.assertFalse(components[2].texture_only_passthrough)
