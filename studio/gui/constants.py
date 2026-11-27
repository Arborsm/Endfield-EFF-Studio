"""Visual constants and pipeline stage metadata."""
from studio.gui.common import *  # noqa: F401,F403

ACCENT_COLOR = '#2563EB'


LIGHT_BG = QColor('#F3F5F9')


DARK_BG = QColor('#13161C')


AVATAR_PALETTES = [
    ('#F59E0B', '#B45309'),
    ('#06B6D4', '#0E7490'),
    ('#8B5CF6', '#5B21B6'),
    ('#EC4899', '#9D174D'),
    ('#10B981', '#047857'),
    ('#3B82F6', '#1D4ED8'),
    ('#EF4444', '#991B1B'),
    ('#14B8A6', '#0F766E'),
]


PIPELINE_STAGES = [
    ('source', 'pipeline.stage.source'),
    ('slotmap', 'pipeline.stage.slotmap'),
    ('reconstruct', 'pipeline.stage.reconstruct'),
    ('bones', 'pipeline.stage.bones'),
    ('attach', 'pipeline.stage.attach'),
    ('physics', 'pipeline.stage.physics'),
    ('export', 'pipeline.stage.export'),
    ('install', 'pipeline.stage.install'),
]
