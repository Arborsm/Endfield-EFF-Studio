"""Compatibility facade for the EFF mod library core.

The implementation is split into focused scanner/importer/activation/switches/
efmi_scan/drop modules. Existing callers continue importing this module as
``studio.core.mod_library.manager``.
"""
from studio.core.mod_library.scanner import (  # noqa: F401
    MANAGED_MARKER,
    SKIP_EFMI_DIR_TOKENS,
    SKIP_INI_TOKENS,
    _build_char_token_map,
    _dir_size_mb,
    _find_mod_inis,
    _find_preview_in_dir,
    _load_switcher_selected_folders,
    _match_char_from_ini,
    scan_eff_library,
    set_folder_inis_live,
)
from studio.core.mod_library.importer import (  # noqa: F401
    _discover_eff_packages_in_tree,
    _find_7z,
    _safe_extract_archive,
    _unique_dest,
    import_eff_source,
)
from studio.core.mod_library.activation import (  # noqa: F401
    activate_mod_in_library,
    archive_mods_to_library,
    deactivate_mod_to_library,
    delete_eff_mod,
)
from studio.core.mod_library.switches import (  # noqa: F401
    EFF_RESERVED_KEYS,
    EFF_SPECIAL_KEYS,
    load_eff_mod_switches,
    save_eff_mod_switches,
    validate_eff_key_expr,
)
from studio.core.mod_library.efmi_scan import (  # noqa: F401
    _looks_like_efmi_character_mod,
    detect_efmi_mods_dirs,
    scan_efmi_mods_dir,
)
from studio.core.mod_library.drop import classify_and_prepare_drop  # noqa: F401
