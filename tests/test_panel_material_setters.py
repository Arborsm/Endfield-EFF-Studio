import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from studio.pipeline.efmi.parser import parse_mod


class PanelMaterialTests(unittest.TestCase):
    def test_direct_alias_sampler_preserves_two_color_axes(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / 'mod.ini').write_text("""
[Constants]
global persist $Hair = 0
global persist $Cloth = 0
[KeyHair]
type = cycle
key = H
$Hair = 0,1
[KeyCloth]
type = cycle
key = C
$Cloth = 0,1
[TextureOverride_Component0]
hash = abcdef12
match_index_count = 12
[CommandList_Draw_Component0]
ResourceLocalDiffuse = ref ResourceBase
if $hair == 1 && $cloth == 1
ResourceLocalDiffuse = ref ResourceTint
endif
run = CommandListBind
drawindexed = 12, 0, 0
[CommandListBind]
if ResourceLocalDiffuse !== null
ps-t17 = ResourceLocalDiffuse
endif
[ResourceBase]
filename = base.dds
[ResourceTint]
filename = tint.dds
""")
            draws = parse_mod(root).components[0].draws
        from studio.pipeline.efmi.visibility import default_condition_visible
        for hair in (0, 1):
            for cloth in (0, 1):
                state = {'$Hair': hair, '$Cloth': cloth, '$hair': hair, '$cloth': cloth}
                visible = [d.texture_refs.get('Diffuse') for d in draws
                           if default_condition_visible(d.conditions, state)]
                self.assertEqual(visible, ['ResourceTint' if hair and cloth else 'ResourceBase'])

    def test_static_instance_fold_respects_index_range_and_base_vertex(self):
        from studio.pipeline.efmi.raw_crossib import static_instance_lines

        lines = ['if $batch', 'drawindexedinstanced = 42, INSTANCE_COUNT, 6, 0, FIRST_INSTANCE',
                 'else', 'drawindexedinstanced = 42, 1, 6, 0, $first + $i', 'endif']
        self.assertEqual([s for s in static_instance_lines(lines) if s], [lines[1]])
        for different in ('48, 1, 6, 0', '42, 1, 9, 0', '42, 1, 6, 2'):
            changed = [*lines[:3], f'drawindexedinstanced = {different}, $first', lines[4]]
            self.assertEqual(static_instance_lines(changed), changed)

    def test_delegated_material_survives_draws_and_merges_conditional_replacement(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / 'mod.ini').write_text(r"""
[Constants]
global persist $style = 0
[TextureOverride_Component0]
hash = abcdef12
match_index_count = 24
[CommandList_Draw_Component0]
run = CommandListBase
if $style
run = CommandListAlt
drawindexed = 6,0,0
else
drawindexed = 6,6,0
endif
drawindexed = 6,12,0
drawindexed = 6,18,0
[CommandListBase]
run = CommandList\KatFXMatcap\Clear
ResourceD = ref ResourceBase
run = CommandListApply
[CommandListAlt]
run = CommandList\KatFXMatcap\Clear
ResourceD = ref ResourceAlt
run = CommandListApply
[CommandListApply]
ps-t0 = ResourceD
[ResourceBase]
filename = base.dds
[ResourceAlt]
filename = alt.dds
""")
            draws = parse_mod(root).components[0].draws
        by_offset = {}
        for draw in draws:
            by_offset.setdefault(draw.first, []).append((draw.conditions, draw.texture_refs['Diffuse']))
        self.assertEqual([r for _, r in by_offset[0]], ['ResourceAlt'])
        self.assertEqual([r for _, r in by_offset[6]], ['ResourceBase'])
        expected = [(['($style)'], 'ResourceAlt'), (['!($style)'], 'ResourceBase')]
        self.assertEqual(by_offset[12], expected)
        self.assertEqual(by_offset[18], expected)

    def test_menu_button_preserves_keyboard_cycle_and_both_vertex_buffers(self):
        from studio.pipeline.efmi.key_swaps import collect_key_swaps
        from studio.pipeline.efmi.model import IniSection, ResourceDef
        from studio.pipeline.efmi.raw_crossib import buffer_choice_blocks

        button = IniSection('KeyMenu', {'type': 'cycle', '$shoe': '3', 'key': 'VK_LBUTTON'})
        keyboard = IniSection('KeyShoes', {'type': 'cycle', '$shoe': '1,3', 'key': '8'})
        resources = {name: ResourceDef(name, name + '.buf') for name in ('ResourceA', 'ResourceB')}
        lines = ['if $shoe == 3', 'vb0 = ref ResourceB', 'else', 'vb0 = ref ResourceA', 'endif']
        for order in ([button, keyboard], [keyboard, button]):
            switches = collect_key_swaps(order)
            self.assertEqual(switches['$shoe']['key'], '8')
            self.assertEqual(buffer_choice_blocks(lines, resources, switches, {'$shoe': 1})[4],
                             ('$shoe', {1: {'vb0': 'ResourceA'}, 3: {'vb0': 'ResourceB'}}))

    def test_present_derives_default_from_flip_and_modulo_panel_states(self):
        from studio.pipeline.efmi.model import IniSection
        from studio.pipeline.efmi.toggles import collect_defaults_and_toggle_aliases

        sections = [
            IniSection('Constants', lines=['global persist $outfit = 1', 'global persist $style = 1',
                                           'global $body = 0']),
            IniSection('CommandListClick', lines=['$outfit = 1 - $outfit',
                                                  '$style = $style + 1', '$style = $style % 3']),
            IniSection('Present', lines=['if $outfit == 1 && $style == 1', '$body = 1',
                                         'else', '$body = 0', 'endif']),
        ]
        defaults, aliases = collect_defaults_and_toggle_aliases({}, sections)
        self.assertEqual(defaults['$body'], 1)
        self.assertEqual(aliases['$body'], ['joint', [['$outfit', [1], [0, 1]], ['$style', [1], [0, 1, 2]]]])

    def test_click_wrap_and_file_backed_material_replacement(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp)
            (path / 'mod.ini').write_text(r"""
namespace = Actor
[Constants]
global persist $style = 2
[TextureOverride_Component0]
hash = abcdef12
match_index_count = 24
[CommandList_Draw_Component0]
run = CommandListSetup
drawindexed = 12, 0, 0
run = CommandList\KatFXMatcap\Clear
drawindexed = 12, 12, 0
[CommandListSetup]
run = CommandList\KatFXMatcap\Clear
if $style
Resource\KatFXMatcap\Diffuse = ref ResourceSkin
run = CommandList\KatFXMatcap\Set
endif
[ResourceSkin]
filename = skin.dds
""")
            (path / 'button.ini').write_text(r"""
namespace = Panel
[CommandListClick]
$\Actor\style = $\Actor\style + 1
if $\Actor\style > 2
$\Actor\style = 0
endif
""")
            parsed = parse_mod(path)
        draws = parsed.components[0].draws
        self.assertEqual([(d.first, d.conditions, d.texture_refs) for d in draws], [
            (0, ['$style'], {'Diffuse': 'ResourceSkin'}),
            (0, ['!($style)'], {}),
            (12, [], {}),
        ])
        self.assertEqual(parsed.defaults['$style'], 2)
        self.assertEqual(parsed.key_swaps['$style']['values'], [0, 1, 2])

    def test_guarded_override_consumes_draw_local_alias(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp)
            (path / 'mod.ini').write_text(r"""
[TextureOverride_Component0]
hash = abcdef12
match_index_count = 24
[TextureOverrideSkin]
hash = 1234abcd
if $active
this = ref ResourceSelectedDiffuse
endif
[CommandList_Draw_Component0]
$active = 1
ResourceSelectedDiffuse = ref ResourceA
run = CommandList\EFMIv1\OverrideTextures
drawindexed = 12, 0, 0
run = CommandListRestore
drawindexed = 12, 12, 0
[ResourceA]
filename=a.dds
""")
            draws = parse_mod(path).components[0].draws
        self.assertEqual([d.texture_refs for d in draws], [{'Diffuse': 'ResourceA'}, {}])

    def test_committed_alias_keeps_diffuse_and_normal_in_same_state(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp)
            (path / 'mod.ini').write_text(r"""
[Constants]
global persist $Style = 0
[KeyStyle]
key=K
type=cycle
$Style=0,1
[TextureOverride_Component0]
hash=abcd1234
match_index_count=24
[CommandList_Draw_Component0]
if $style == 0
ResourcePendingDiffuse=ref ResourceA
ResourcePendingNormalMap=ref ResourceN
elif $style == 1
ResourcePendingDiffuse=ref ResourceB
ResourcePendingNormalMap=ref ResourceM
endif
run=CommandListCommit
drawindexed=12,0,0
[CommandListCommit]
ResourceActiveD=reference ResourcePendingDiffuse
ResourceActiveN=reference ResourcePendingNormalMap
ResourcePendingDiffuse=null
ResourcePendingNormalMap=null
run=CommandListApply
[CommandListApply]
ps-t17=ResourceActiveD
ps-t19=ResourceActiveN
[ResourceA]
filename=a.dds
[ResourceB]
filename=b.dds
[ResourceN]
filename=n.dds
[ResourceM]
filename=m.dds
""")
            draws = parse_mod(path).components[0].draws
        self.assertEqual([(d.conditions, d.texture_refs) for d in draws],
                         [(['$Style == 0'], {'Diffuse': 'ResourceA', 'NormalMap': 'ResourceN'}),
                          (['$Style == 1'], {'Diffuse': 'ResourceB', 'NormalMap': 'ResourceM'})])
