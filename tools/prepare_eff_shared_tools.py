"""Prepare EFF shared native tools through the addon's own updater."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
from eff_addon_runtime import ensure_eff_addon

ensure_eff_addon()
import EFF_Blender.eiem_shared_resources as shared

path = shared.ensure_native_tools()
print('EFF_SHARED_TOOLS', path)
