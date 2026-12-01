"""Switch-related EFMI parsing: key names, colour variants, conditional pass-through.

Covers the JK mod regressions:
- ``VK_UP``/``VK_DOWN``/``VK_LEFT`` must reach EFF as ``UP``/``DOWN``/``LEFT``
  instead of falling back to arbitrary ``SHIFT+n`` keys;
- a colour variant selected by ``if $color == 0 ... else ...`` must record both
  the alternative and the default resource, otherwise the exporter drops the
  whole variant (it requires the default texture plus at least one alternative);
- a CPU-posed component whose only pass-through draw is inside ``if $mask == 1``
  with ``$mask`` defaulting to 0 is hidden by the source mod and must be hidden
  by EFF too, with the switch reported as unrepresentable.
"""
from __future__ import annotations

import unittest

import _bootstrap  # noqa: F401  (repo root on sys.path)

from studio.pipeline.efmi.command_parser import color_condition
from studio.pipeline.efmi.keymap import normalize_key_token, split_key_chord
from studio.pipeline.efmi.switch_state import (
    condition_variables,
    pass_through_visible,
    visible_at_defaults,
)


class KeyMapTests(unittest.TestCase):
    def test_virtual_key_names_map_to_eff_names(self) -> None:
        self.assertEqual(split_key_chord('VK_UP'), ([], 'UP'))
        self.assertEqual(split_key_chord('VK_DOWN'), ([], 'DOWN'))
        self.assertEqual(split_key_chord('VK_LEFT'), ([], 'LEFT'))
        self.assertEqual(split_key_chord('VK_PRIOR'), ([], 'PAGEUP'))
        self.assertEqual(split_key_chord('VK_NUMPAD4'), ([], 'NUMPAD4'))

    def test_modifiers_are_preserved(self) -> None:
        self.assertEqual(split_key_chord('CTRL + VK_LEFT'), (['CTRL'], 'LEFT'))
        self.assertEqual(split_key_chord('Shift+Alt+VK_UP'), (['SHIFT', 'ALT'], 'UP'))
        self.assertEqual(split_key_chord('CTRL+SHIFT+F1'), (['CTRL', 'SHIFT'], 'F1'))

    def test_punctuation_and_unknown_tokens(self) -> None:
        self.assertEqual(split_key_chord('/'), ([], '/'))
        # EFF has no ']' key name; keep it so validation rejects it and the
        # exporter picks a documented fallback key.
        self.assertEqual(split_key_chord('VK_OEM_6'), ([], 'OEM_6'))
        self.assertEqual(normalize_key_token('key_f9'), 'F9')

    def test_empty_input(self) -> None:
        self.assertEqual(split_key_chord(''), ([], ''))
        self.assertEqual(split_key_chord('   '), ([], ''))


class ColorConditionTests(unittest.TestCase):
    DEFAULTS = {'$color': 1, '$makeup': 2}

    def test_alternative_branch(self) -> None:
        self.assertEqual(color_condition('$color == 0', self.DEFAULTS), ('$color', 0))
        self.assertEqual(color_condition('($color == 0)', self.DEFAULTS), ('$color', 0))

    def test_else_branch_selects_the_default_value(self) -> None:
        self.assertEqual(color_condition('!($color == 0)', self.DEFAULTS), ('$color', 1))
        # default is 0, so the else branch of `$makeup == 2` selects 0
        self.assertEqual(color_condition('!( $makeup == 2 )', {'$makeup': 0}), ('$makeup', 0))

    def test_negated_branch_equal_to_excluded_value_is_skipped(self) -> None:
        self.assertIsNone(color_condition('!($color == 1)', self.DEFAULTS))

    def test_unrelated_conditions(self) -> None:
        self.assertIsNone(color_condition('$shoe == 1', self.DEFAULTS))
        self.assertIsNone(color_condition('ps == 1718.1', self.DEFAULTS))
        self.assertIsNone(color_condition('!($color == 0)', {}))


class SwitchStateTests(unittest.TestCase):
    def test_condition_variables(self) -> None:
        self.assertEqual(condition_variables(['$mask == 1', '($shoe == 1 && $hb == 0)']),
                         {'$mask', '$shoe', '$hb'})
        self.assertEqual(condition_variables([]), set())

    def test_conditional_pass_through_is_hidden_at_default(self) -> None:
        stacks = [['$mask == 1']]
        self.assertFalse(pass_through_visible(stacks, {'$mask': 0}, {'$mask'}))
        self.assertTrue(pass_through_visible(stacks, {'$mask': 1}, {'$mask'}))

    def test_unconditional_pass_through_stays_visible(self) -> None:
        self.assertTrue(pass_through_visible([[]], {'$mask': 0}, {'$mask'}))
        self.assertTrue(pass_through_visible([[], ['$mask == 1']], {'$mask': 0}, {'$mask'}))
        self.assertTrue(pass_through_visible([], {'$mask': 0}, {'$mask'}))

    def test_framework_variables_are_not_judged(self) -> None:
        # A pass-through conditioned only on a runtime variable must stay visible:
        # its INI default does not describe reachability at runtime.
        self.assertTrue(visible_at_defaults(['$mod_enabled'], {'$mod_enabled': 0}, {'$mask'}))
        self.assertTrue(visible_at_defaults(['$mask == 1 && $mod_enabled'], {'$mask': 0, '$mod_enabled': 0}, {'$mask'}))

    def test_without_switch_variables_everything_is_visible(self) -> None:
        self.assertTrue(visible_at_defaults(['$mask == 1'], {'$mask': 0}, set()))


if __name__ == '__main__':
    unittest.main()
