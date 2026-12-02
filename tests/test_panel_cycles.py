"""Unit tests for interactive toggle-panel cycle extraction."""
import unittest

from studio.pipeline.efmi.model import IniSection
from studio.pipeline.efmi.panel_cycles import panel_cycle_domains


class PanelCycleTests(unittest.TestCase):
    def test_explicit_cycle_preserves_undrawn_zero_state(self):
        lines = ['if $part == 1', '$part = 2', 'elif $part == 2', '$part = 3',
                 'elif $part == 3', '$part = 0', 'else', '$part = 1', 'endif']
        self.assertEqual(panel_cycle_domains([IniSection('Present', lines=lines)]), {'$part': (0, 3)})
        lines[1] = '$part = 1'
        self.assertEqual(panel_cycle_domains([IniSection('Present', lines=lines)]), {})

    def test_wrap_domain_is_independent_of_command_order(self):
        def cycle(section, var, first, last):
            return IniSection(section, lines=[
                f'if {var} == {last}', f'{var} = {first}', 'else',
                f'{var} = {var} + 1', 'endif',
            ])

        sections = [
            cycle('CommandListSleeve', '$sleeve', -1, 1),
            cycle('Present', '$outfit', 0, 6),
            cycle('CommandListRepeat', '$sleeve', -1, 1),
            cycle('CommandListSmall', '$ambiguous', 0, 2),
            cycle('CommandListLarge', '$ambiguous', 0, 3),
            cycle('ResourcePanelImage', '$image', 0, 1),
        ]
        expected = {'$sleeve': (-1, 1), '$outfit': (0, 6)}
        self.assertEqual(panel_cycle_domains(sections), expected)
        self.assertEqual(panel_cycle_domains(reversed(sections)), expected)

    def test_grid_domain_requires_selection_writeback(self):
        def panel(name, variable, count, writeback=True):
            lines = ['run = CommandListReset', f'$choice = {variable}']
            for i in range(count):
                lines.extend([f'ps-t9 = ResourceIcon{i}', 'run = CommandListButton'])
            if writeback:
                lines.append(f'{variable} = $choice')
            return IniSection(name, lines=lines)

        sections = [
            IniSection('CommandListReset', lines=['$x = 0', '$y = 0']),
            IniSection('CommandListButton', lines=[
                'local $i = $y * $columns + $x', 'if $clicked == 1',
                '$choice = $i', 'endif', '$x = $x + 1', 'if $x == $columns',
                '$x = 0', '$y = $y + 1', 'endif',
            ]),
            panel('CommandListPalette', '$palette', 4),
            panel('CommandListOverlay', '$overlay', 6),
            panel('CommandListPreview', '$preview', 3, writeback=False),
        ]
        expected = {'$palette': (0, 3), '$overlay': (0, 5)}
        self.assertEqual(panel_cycle_domains(sections), expected)
        self.assertEqual(panel_cycle_domains(reversed(sections)), expected)
