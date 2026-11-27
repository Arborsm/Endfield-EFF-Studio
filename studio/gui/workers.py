"""Background Qt workers used by the Studio window."""
from studio.gui.common import *  # noqa: F401,F403
from studio.gui.keymap import resolve_default_eff_keys
from studio.gui.progress import kill_process_tree, parse_progress_line
from studio.i18n import current_language, tr

class ModInspectWorker(QThread):
    finished_inspect = Signal(str, dict)

    def __init__(self, mod_dir: str, parent: QObject | None = None):
        super().__init__(parent)
        self.mod_dir = mod_dir

    @staticmethod
    def _clean_part_name(mesh_name: str, cid: int) -> str:
        name = re.sub(r'^Component\d+_', '', str(mesh_name or ''), flags=re.IGNORECASE)
        name = re.sub(r'^CommandList_Draw_', '', name, flags=re.IGNORECASE)
        # Strip raw XXMI hash prefixes like 0f9e1087-156318-0.001_copy
        name = re.sub(r'^[0-9a-f]{6,10}-\d+-[0-9._]*', '', name, flags=re.IGNORECASE)
        name = re.sub(r'^_+copy$|_copy$', '', name, flags=re.IGNORECASE)
        name = re.sub(r'\.\d+$', '', name).strip('_- ')
        if not name or name.lower() in ('copy', 'mesh', 'draw'):
            return tr('workers.inspect.component_fallback', cid=cid)
        return name[:22]

    def run(self) -> None:
        result: dict[str, Any] = {'ok': False, 'error': '', 'mod_dir': self.mod_dir}
        try:
            import studio.pipeline.efmi.parser as recon
            mod_path = Path(self.mod_dir)
            parsed = recon.parse_mod(mod_path)
            total_draws = sum(len(c.draws) for c in parsed.components.values())
            ttl_draws = sum(1 for c in parsed.components.values() for d in c.draws if d.ttl)

            color_vars: set[str] = set()
            var_parts: dict[str, list[str]] = {}
            var_has_ttl: dict[str, bool] = {}
            var_values_seen: dict[str, set[int]] = {}
            cond_var_re = re.compile(r'(\$\w+)\s*==\s*(-?\d+)')

            for cid, c in parsed.components.items():
                for d in c.draws:
                    part = self._clean_part_name(d.mesh_name, cid)
                    for cb in d.color_bindings:
                        var = str(cb.get('variable') or '')
                        if var:
                            color_vars.add(var)
                            lst = var_parts.setdefault(var, [])
                            if part not in lst:
                                lst.append(part)
                            try:
                                var_values_seen.setdefault(var, set()).add(int(cb.get('value', 0)))
                            except Exception:
                                pass
                    for cond in d.conditions:
                        if 'efmittl' in cond.lower() or '$ttl_' in cond.lower():
                            continue
                        for m in cond_var_re.finditer(cond):
                            var = m.group(1)
                            val = int(m.group(2))
                            lst = var_parts.setdefault(var, [])
                            if part not in lst:
                                lst.append(part)
                            if d.ttl:
                                var_has_ttl[var] = True
                            var_values_seen.setdefault(var, set()).add(val)

            switches: list[dict[str, Any]] = []
            seen_vars: set[str] = set()
            for var, meta in parsed.key_swaps.items():
                seen_vars.add(var)
                vals = [int(v) for v in (meta.get('values') or []) if isinstance(v, (int, float))]
                for v in sorted(var_values_seen.get(var, ())):
                    if v not in vals:
                        vals.append(v)
                if len(vals) < 2:
                    vals = [0, 1]
                is_color = var in color_vars or 'color' in var.lower()
                parts = var_parts.get(var, [])
                hint_bits = []
                if is_color:
                    hint_bits.append(tr('workers.inspect.color_levels', count=len(vals)))
                else:
                    hint_bits.append(tr('workers.inspect.switch_levels', count=len(vals)))
                if var_has_ttl.get(var):
                    hint_bits.append(tr('workers.inspect.ttl_transparent'))
                if parts:
                    shown = ' / '.join(parts[:2]) + (tr('workers.inspect.parts_more', count=len(parts)) if len(parts) > 2 else '')
                    hint_bits.append(shown)
                switches.append({
                    'variable': var,
                    'source_key': meta.get('key', ''),
                    'values': vals,
                    'default_val': int(parsed.defaults.get(var, vals[0] if vals else 0)),
                    'is_color': is_color,
                    'hint': ' · '.join(hint_bits),
                })

            for var in sorted(color_vars):
                if var not in seen_vars:
                    vals = sorted(var_values_seen.get(var, {0, 1}))
                    parts = var_parts.get(var, [])
                    shown = ' / '.join(parts[:2]) if parts else ''
                    switches.append({
                        'variable': var,
                        'source_key': '',
                        'values': vals,
                        'default_val': int(parsed.defaults.get(var, 0)),
                        'is_color': True,
                        'hint': tr('workers.inspect.color_levels', count=len(vals)) + (f' · {shown}' if shown else ''),
                    })

            resolve_default_eff_keys(switches)
            det_char, det_reason = auto_detect_character(ROOT, mod_path, parsed=parsed)
            profile, profile_path = load_mod_profile(ROOT, mod_path)
            result.update({
                'ok': True,
                'ini_name': parsed.ini_path.name,
                'format': 'raw XXMI' if getattr(parsed, 'raw_xxmi', False) else 'EFMI',
                'components': len(parsed.components),
                'draws': total_draws,
                'ttl_draws': ttl_draws,
                'switches': switches,
                'color_vars': sorted(color_vars),
                'detected_character': det_char,
                'detected_reason': det_reason,
                'profile': profile,
                'profile_path': str(profile_path) if profile_path else '',
            })
        except Exception as exc:
            result['error'] = str(exc)
        self.finished_inspect.emit(self.mod_dir, result)


class EnvProbeWorker(QThread):
    finished_probe = Signal(dict)

    def __init__(self, explicit_game: str = '', explicit_blender: str = '', parent: QObject | None = None):
        super().__init__(parent)
        self.explicit_game = explicit_game
        self.explicit_blender = explicit_blender

    def run(self) -> None:
        resolver = DependencyResolver(ROOT, interactive=False, assume_yes=False, allow_download=False)
        info = resolver.probe_all(
            explicit_game=self.explicit_game or None,
            explicit_blender=self.explicit_blender or None,
        )
        self.finished_probe.emit(info)


class UpdateCheckWorker(QThread):
    finished_check = Signal(dict, bool, bool)  # (report, is_manual, silent)

    def __init__(self, env_info: dict[str, dict[str, Any]], force: bool = False, silent: bool = False, parent: QObject | None = None):
        super().__init__(parent)
        self.env_info = dict(env_info or {})
        self.force = force
        self.silent = silent

    def run(self) -> None:
        report = update_checker.check_all_updates(ROOT, self.env_info, force=self.force)
        self.finished_check.emit(report, self.force, self.silent)


class ProcessStreamWorker(QThread):
    line_received = Signal(str)
    progress_received = Signal(dict)
    paths_detected = Signal(dict)
    finished_process = Signal(int, float)

    def __init__(self, cmd: list[str], cwd: Path, parent: QObject | None = None):
        super().__init__(parent)
        self.cmd = cmd
        self.cwd = cwd
        self._proc: subprocess.Popen | None = None
        self._cancelled = False

    def cancel(self) -> None:
        self._cancelled = True
        kill_process_tree(self._proc)

    def run(self) -> None:
        started = time.perf_counter()
        detected: dict[str, str] = {}
        flags = getattr(subprocess, 'CREATE_NO_WINDOW', 0) if os.name == 'nt' else 0
        env = dict(os.environ)
        env['PYTHONUTF8'] = '1'
        env['PYTHONIOENCODING'] = 'utf-8'
        env['EFMI2EFF_LANG'] = current_language()
        try:
            self._proc = subprocess.Popen(
                self.cmd,
                cwd=str(self.cwd),
                env=env,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                encoding='utf-8',
                errors='replace',
                bufsize=1,
                creationflags=flags,
            )
            assert self._proc.stdout is not None
            for raw in self._proc.stdout:
                prog = parse_progress_line(raw)
                if prog is not None:
                    self.progress_received.emit(prog)
                    continue
                self.line_received.emit(raw)
                stripped = raw.strip()
                for prefix, key in (
                    ('INSTALLED ', 'installed'),
                    ('DONE ', 'out'),
                    ('WORK ', 'work'),
                    ('LOGS ', 'logs'),
                    ('REPORTS ', 'reports'),
                ):
                    if stripped.startswith(prefix):
                        detected[key] = stripped[len(prefix):].strip()
                        self.paths_detected.emit(dict(detected))
            code = self._proc.wait()
            if self._cancelled:
                code = -1
        except Exception as exc:
            self.line_received.emit(f'ERROR {exc}\n')
            code = 1
        self.finished_process.emit(code, time.perf_counter() - started)
