"""Runtime helper for enabling/importing the EFF_Blender addon in headless runs."""

def ensure_eff_addon():
    import bpy
    try:
        import addon_utils

        addon_utils.enable('EFF_Blender')
    except (ImportError, RuntimeError, ValueError):
        pass

    try:
        import EFF_Blender
    except ImportError as exc:
        raise RuntimeError(
            'EFF_Blender addon is not importable; install it for Blender 5.2 '
            'or provide a bundled addon-scripts/addons/EFF_Blender directory'
        ) from exc

    def ops_ready() -> bool:
        try:
            return (
                hasattr(bpy.ops, 'eiem')
                and hasattr(bpy.ops.eiem, 'import_package')
                and hasattr(bpy.ops.eiem, 'export_package')
            )
        except (AttributeError, RuntimeError):
            return False

    if not ops_ready():
        try:
            EFF_Blender.register()
        except ValueError:
            # Classes can remain registered while operator visibility is stale.
            # In that case addon_utils.enable() above is the recovery path.
            if not ops_ready():
                raise
    return EFF_Blender
