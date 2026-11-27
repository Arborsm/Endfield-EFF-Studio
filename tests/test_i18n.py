import os
import unittest
from unittest.mock import patch

import _bootstrap  # noqa: F401
from studio.i18n.manager import normalize_language, resolve_language, tr


class I18nTests(unittest.TestCase):
    def test_normalize_language(self):
        self.assertEqual(normalize_language('zh_CN'), 'zh-CN')
        self.assertEqual(normalize_language('en-US'), 'en-US')
        self.assertEqual(normalize_language('auto'), 'system')

    def test_translate_and_fallback(self):
        self.assertEqual(tr('common.cancel', language='en-US'), 'Cancel')
        self.assertEqual(tr('common.cancel', language='zh-CN'), '取消')
        self.assertEqual(tr('missing.test.key', language='en-US'), 'missing.test.key')

    def test_plural_selection(self):
        self.assertEqual(tr('workspace.convert.finished', language='en-US', count=1), 'Conversion finished (1 mod)')
        self.assertEqual(tr('workspace.convert.finished', language='en-US', count=3), 'Conversion finished (3 mods)')

    def test_explicit_environment_overrides_configured_language(self):
        with patch.dict(os.environ, {'EFMI2EFF_LANG': 'en-US'}):
            self.assertEqual(resolve_language('zh-CN'), 'en-US')

    def test_structured_index_progress_uses_name_key(self):
        from studio.gui.progress import format_index_progress_text
        from studio.i18n import set_language

        payload = {
            'name_key': 'deps.index.update', 'params': {}, 'name': '本地增量更新索引',
            'done': 12, 'total': 20, 'percent': 60, 'parsed': 3, 'reused': 9,
            'rate': 4.0, 'eta_sec': 8,
        }
        old = set_language('en-US')
        try:
            text = format_index_progress_text(payload)
            self.assertIn('Updating local incremental index', text)
            self.assertIn('New 3', text)
            self.assertIn('About 8s left', text)
        finally:
            set_language(old)


if __name__ == '__main__':
    unittest.main()
