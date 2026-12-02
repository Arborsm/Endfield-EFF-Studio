"""Raw XXMI/CrossIB texture capture tests.

Newer EFMI/XXMI packages bind outfit textures through RabbitFX/EFMITTL named
slots instead of ``ps-t*``. Draw-scoped bindings populate ``draw.texture_refs``
without polluting component-wide ``component.texture_refs`` fallbacks.
"""
from __future__ import annotations

import unittest

import _bootstrap  # noqa: F401
from studio.pipeline.efmi.model import IniSection
from studio.pipeline.efmi.model import ResourceDef
from studio.pipeline.efmi.raw_crossib import parse_raw_crossib_components


def _section(name: str, lines: list[str], **kv: str) -> IniSection:
    return IniSection(name=name, kv=dict(kv), lines=list(lines))


def _resources(*names: str) -> dict[str, ResourceDef]:
    return {
        name: ResourceDef(name=name, filename=f'Textures/{name}.dds')
        for name in names
    }


def _parse(section: IniSection, resource_names: list[str]) -> dict:
    components: dict = {}
    parse_raw_crossib_components(
        [section],
        _resources(*resource_names),
        components,
        {section.name: section},
        {},
        {},
        None,
    )
    return components


class RawCrossibTextureCaptureTests(unittest.TestCase):
    def test_rabbitfx_named_bindings_are_captured(self) -> None:
        section = _section(
            'TextureOverride_40e4dccb_1234',
            [
                'ib = ref Resource_Component0_IB',
                'vb0 = ref Resource_Component0_VB0',
                r'Resource\RabbitFx\Diffuse = ref Resource-A1-0-DiffuseMap',
                r'Resource\RabbitFx\LightMap = ref Resource-AT4-0-LightMap',
                'ps-t0 = ref Resource-N1-0-NormalMap',
                '; [mesh:Ear] [vertex_count:120]',
                'drawindexed = 36, 0, 0',
            ],
        )
        components = _parse(
            section,
            [
                'Resource-A1-0-DiffuseMap',
                'Resource-AT4-0-LightMap',
                'Resource-N1-0-NormalMap',
            ],
        )
        self.assertEqual(len(components), 1)
        component = components[0]
        self.assertEqual(component.texture_refs, {})
        self.assertEqual(len(component.draws), 1)
        draw = component.draws[0]
        self.assertEqual(
            draw.texture_refs.get('Diffuse'), 'Resource-A1-0-DiffuseMap'
        )
        self.assertEqual(
            draw.texture_refs.get('LightMap'), 'Resource-AT4-0-LightMap'
        )
        self.assertEqual(
            draw.texture_refs.get('NormalMap'), 'Resource-N1-0-NormalMap'
        )

    def test_efmittl_namespace_is_equivalent(self) -> None:
        section = _section(
            'TextureOverride_4f006df1_200',
            [
                'ib = ref Resource_Component1_IB',
                'vb0 = ref Resource_Component1_VB0',
                r'Resource\EFMITTL\Diffuse = ref Resource-B2-0-DiffuseMap',
                'drawindexed = 18, 0, 0',
            ],
        )
        components = _parse(section, ['Resource-B2-0-DiffuseMap'])
        self.assertEqual(components[0].texture_refs, {})
        self.assertEqual(
            components[0].draws[0].texture_refs.get('Diffuse'),
            'Resource-B2-0-DiffuseMap',
        )

    def test_ps_t_bindings_still_work(self) -> None:
        section = _section(
            'TextureOverride_eddaabb8_300',
            [
                'ib = ref Resource_Component3_IB',
                'vb0 = ref Resource_Component3_VB0',
                'ps-t0 = ref Resource-C1-0-DiffuseMap',
                'ps-t1 = ref Resource-C1-1-LightMap',
                'drawindexed = 33, 0, 0',
            ],
        )
        components = _parse(
            section, ['Resource-C1-0-DiffuseMap', 'Resource-C1-1-LightMap']
        )
        component = components[0]
        self.assertEqual(component.texture_refs, {})
        draw = component.draws[0]
        self.assertEqual(
            draw.texture_refs.get('Diffuse'), 'Resource-C1-0-DiffuseMap'
        )
        self.assertEqual(
            draw.texture_refs.get('LightMap'), 'Resource-C1-1-LightMap'
        )

    def test_named_binding_without_resource_is_ignored(self) -> None:
        section = _section(
            'TextureOverride_eddaabb8_300',
            [
                'ib = ref Resource_Component3_IB',
                r'Resource\RabbitFx\Diffuse = ref Resource-Missing-0-DiffuseMap',
                'drawindexed = 33, 0, 0',
            ],
        )
        components = _parse(section, [])
        self.assertEqual(components[0].texture_refs, {})
        self.assertEqual(components[0].draws[0].texture_refs, {})


if __name__ == '__main__':
    unittest.main()
