import unittest

from studio.pipeline.efmi.derived_vars import (
    collect_derived_aliases,
    expand_derived_conditions,
)
from studio.pipeline.efmi.model import IniSection


class DerivedVariableTests(unittest.TestCase):
    def _aliases(self):
        present = IniSection('Present', lines=[
            'if $arm_style == 0 || $arm_style == 4',
            '  $swapvar_shoubi = 3',
            'elif $arm_style == 1',
            '  $swapvar_shoubi = -1',
            'elif $arm_style == 2',
            '  $swapvar_shoubi = 1',
            'else',
            '  $swapvar_shoubi = 2',
            'endif',
            '$gilberta_gloves = ($arm_style == 4)',
            'if $gb_cuff_style_v1 == 0',
            '  $swapvar_shouwan = -1',
            'else',
            '  $swapvar_shouwan = 0',
            'endif',
        ])
        key_swaps = {
            '$arm_style': {'values': [0, 1, 2, 3, 4]},
            '$gb_cuff_style_v1': {'values': [0, 1, 2]},
        }
        return collect_derived_aliases([present], {}, key_swaps)

    def test_collect_piecewise_and_boolean_maps(self):
        aliases = self._aliases()
        self.assertEqual(aliases['$swapvar_shoubi']['values'], {
            3: [0, 4], -1: [1], 1: [2], 2: [3],
        })
        self.assertEqual(aliases['$gilberta_gloves']['values'], {
            1: [4], 0: [0, 1, 2, 3],
        })
        self.assertEqual(aliases['$swapvar_shouwan']['values'], {
            -1: [0], 0: [1, 2],
        })

    def test_expand_conditions_to_controller_values(self):
        aliases = self._aliases()
        text = '(($swapvar_shoubi == 3) && ($gilberta_gloves == 0))'
        expanded = expand_derived_conditions(text, aliases)
        self.assertNotIn('$swapvar_shoubi', expanded)
        self.assertNotIn('$gilberta_gloves', expanded)
        self.assertIn('$arm_style == 0', expanded)
        self.assertIn('$arm_style == 4', expanded)
        self.assertIn('$arm_style == 2', expanded)

        cuff = expand_derived_conditions('$swapvar_shouwan == -1', aliases)
        self.assertEqual(cuff, '($gb_cuff_style_v1 == 0)')

        gloves = expand_derived_conditions('$gilberta_gloves == 1', aliases)
        self.assertEqual(gloves, '($arm_style == 4)')

    def test_unreachable_default_derived_value_stays_as_base(self):
        aliases = self._aliases()
        expanded = expand_derived_conditions('$swapvar_shoubi == 0', aliases)
        self.assertNotIn('-2147483648', expanded)
        self.assertIn('$arm_style == 0', expanded)
        self.assertIn('$arm_style == 4', expanded)

    def test_other_unreachable_derived_value_becomes_false(self):
        aliases = self._aliases()
        expanded = expand_derived_conditions('$swapvar_shoubi == 99', aliases)
        self.assertIn('-2147483648', expanded)


if __name__ == '__main__':
    unittest.main()
