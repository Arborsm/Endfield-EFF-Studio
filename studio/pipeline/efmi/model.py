"""Data model for parsed EFMI/XXMI mod packages."""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path


@dataclass
class IniSection:
    name: str
    kv: dict[str, str] = field(default_factory=dict)
    lines: list[str] = field(default_factory=list)
    namespace: str = ''
    source_ini: Path | None = None


@dataclass
class ResourceDef:
    name: str
    filename: str | None = None
    stride: int | None = None
    format: str | None = None
    type: str | None = None

    @property
    def normalized_filename(self) -> str | None:
        return self.filename.replace('\\', '/') if self.filename else None


@dataclass
class DrawRange:
    component_id: int
    count: int
    first: int
    conditions: list[str]
    mesh_name: str
    commented_vertex_count: int | None
    ttl: bool = False
    ttl_alpha: float | None = None
    ttl_mask_channel: int | None = None
    color_bindings: list[dict] = field(default_factory=list)
    resources: dict[str, str] = field(default_factory=dict)
    texture_refs: dict[str, str] = field(default_factory=dict)
    runtime_texture_slots: dict[str, str] = field(default_factory=dict)
    material_variant: bool = False
    geometry_conditions: list[str] | None = None

    @property
    def triangle_count(self) -> int:
        return self.count // 3


@dataclass
class ComponentDef:
    component_id: int
    hash: str | None = None
    match_index_count: int | None = None
    match_first_index: int | None = None
    match_first_vertex: int | None = None
    bone_index_offset: int = 0
    resources: dict[str, str] = field(default_factory=dict)
    texture_refs: dict[str, str] = field(default_factory=dict)
    draws: list[DrawRange] = field(default_factory=list)
    # CPU-posed components cannot have their vertex buffers modded (EFMIv1
    # framework limitation); their draw command list uses `draw = from_caller`
    # so the vanilla mesh is redrawn as-is with only texture overrides. Such
    # components must NOT be treated as hidden replacements.
    cpu_posed: bool = False
    # Active condition stack of every pass-through (placeholder) draw, e.g.
    # ``[('$mask == 1',)]``. An empty tuple means unconditional redraw.
    pass_through_conditions: list[tuple[str, ...]] = field(default_factory=list)
    texture_only_passthrough: bool = False
    vanilla_fallback_conditions: list[str] = field(default_factory=list)
    degenerate_draw_count: int = 0


@dataclass
class ParsedMod:
    root: Path
    ini_path: Path
    pre_kv: dict[str, str]
    sections: list[IniSection]
    resources: dict[str, ResourceDef]
    components: dict[int, ComponentDef]
    defaults: dict[str, int]
    key_swaps: dict[str, dict]
    has_merged_skeleton: bool = False
    toggle_aliases: dict[str, list] = field(default_factory=dict)
    # Primary + secondary INI sections (shape key shaders/pools live in sibling
    # files like KatModular/ShapekeyCtrl.ini); `sections` keeps primary-only.
    all_sections: list[IniSection] = field(default_factory=list)
    # Variables written by command lists at runtime (mod_enabled, lod_level,
    # per-draw dispatch flags...). Their declared default is not a constant, so
    # visibility translation must not fold them.
    dynamic_variables: set[str] = field(default_factory=set)

    def section(self, name: str) -> IniSection | None:
        for section in self.sections:
            if section.name == name:
                return section
        return None
