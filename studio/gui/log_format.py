"""Log line classification and mini-log syntax highlighting."""
from studio.gui.common import *  # noqa: F401,F403

_LOG_LEVEL_RE = re.compile(
    r'^\s*(?:\[(?!warn(?:ing)?\]|error\]|fail(?:ed)?\]|traceback\]|exception\]|audit_fail\])[^\]]+\]\s*)*'
    r'\[?(warning|warn|error|fail|failed|traceback|exception|audit_fail)\]?(?=\s*(?::|$)|\s+(?!=))',
    re.IGNORECASE,
)


_PY_WARNING_RE = re.compile(r'\b\w*Warning:')


_PY_ERROR_RE = re.compile(r'\b\w*Error:')


def _log_line_level(line: str) -> str:
    m = _LOG_LEVEL_RE.match(line)
    if m:
        return 'warning' if m.group(1).lower() in ('warn', 'warning') else 'error'
    if _PY_WARNING_RE.search(line):
        return 'warning'
    if _PY_ERROR_RE.search(line):
        return 'error'
    return ''


class _MiniLogHighlighter(QSyntaxHighlighter):
    """Highlight WARNING / ERROR / DONE lines directly inside WorkspacePage.mini_log."""

    def highlightBlock(self, text: str) -> None:
        if not text:
            return
        dark = isDarkTheme()
        up = text.upper()
        level = _log_line_level(text)
        fmt = QTextCharFormat()
        if level == 'error' or 'EXIT CODE' in up:
            fmt.setForeground(QColor('#F87171' if dark else '#DC2626'))
            fmt.setFontWeight(QFont.Weight.Bold)
            self.setFormat(0, len(text), fmt)
        elif level == 'warning':
            fmt.setForeground(QColor('#FBBF24' if dark else '#B45309'))
            fmt.setBackground(QColor('#3A2B11' if dark else '#FEF3C7'))
            fmt.setFontWeight(QFont.Weight.Bold)
            self.setFormat(0, len(text), fmt)
        elif text.startswith(('DONE ', 'INSTALLED ')):
            fmt.setForeground(QColor('#4ADE80' if dark else '#15803D'))
            fmt.setFontWeight(QFont.Weight.DemiBold)
            self.setFormat(0, len(text), fmt)
