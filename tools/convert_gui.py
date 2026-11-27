"""Tkinter GUI for tools/convert_mod.py."""
from pathlib import Path
import json, subprocess, sys, threading, tkinter as tk
from tkinter import filedialog, messagebox, ttk


def app_root():
    if getattr(sys, 'frozen', False):
        exe_dir = Path(sys.executable).resolve().parent
        for candidate in (exe_dir, exe_dir / '_internal'):
            if (candidate / 'tools' / 'convert_mod.py').is_file():
                return candidate
        return exe_dir
    return Path(__file__).resolve().parents[1]


ROOT = app_root()


def load_characters():
    result = []
    for path in sorted((ROOT / 'config').glob('*.json')):
        try:
            data = json.loads(path.read_text(encoding='utf-8-sig'))
        except Exception:
            continue
        prefab = data.get('prefab', '')
        internal = Path(prefab).stem.replace('_postmodel', '') if prefab else data.get('character', path.stem)
        result.append({
            'id': data.get('character', path.stem),
            'name': data.get('display_name') or data.get('character', path.stem),
            'internal': internal,
            'config': data,
        })
    return result


def browse_dir(var):
    value = filedialog.askdirectory()
    if value:
        var.set(value)


def main():
    root = tk.Tk()
    root.title('EFMI → EFF Converter')
    root.geometry('900x720')

    characters = load_characters()
    mod = tk.StringVar()
    eff = tk.StringVar()
    out = tk.StringVar()
    install = tk.StringVar()
    lods = tk.StringVar(value='0,1,2,3')
    switches = tk.BooleanVar(value=True)
    colors = tk.BooleanVar(value=True)
    physics = tk.BooleanVar(value=False)
    selected = tk.StringVar(value=characters[0]['id'] if characters else '')

    def row(label, var, browse=False):
        frame = ttk.Frame(root)
        frame.pack(fill='x', padx=10, pady=3)
        ttk.Label(frame, text=label, width=18).pack(side='left')
        ttk.Entry(frame, textvariable=var).pack(side='left', fill='x', expand=True)
        if browse:
            ttk.Button(frame, text='浏览…', command=lambda: browse_dir(var)).pack(side='left', padx=4)

    row('EFMI/XXMI Mod', mod, True)
    row('官方 .eff 包(可空)', eff, True)
    row('输出目录(可空)', out, True)
    row('安装到 mods(可空)', install, True)
    row('LOD', lods)

    char_frame = ttk.LabelFrame(root, text='转换对象（角色内部编号）')
    char_frame.pack(fill='x', padx=10, pady=6)
    avatar_label = ttk.Label(char_frame, text='无头像', width=12, anchor='center')
    avatar_label.pack(side='left', padx=8, pady=8)
    avatar_image = {'image': None}

    def character_info():
        return next((x for x in characters if x['id'] == selected.get()), None)

    def update_avatar(*_):
        info = character_info() or {}
        avatar_path = ROOT / 'config' / 'avatars' / (info.get('id', '') + '.png')
        if avatar_path.is_file():
            try:
                img = tk.PhotoImage(file=str(avatar_path))
                if img.width() > 96:
                    img = img.subsample(max(1, img.width() // 96))
                avatar_image['image'] = img
                avatar_label.configure(image=img, text='')
            except Exception:
                avatar_label.configure(image='', text='头像\n加载失败')
        else:
            initial = (info.get('name') or '?')[:1]
            avatar_label.configure(image='', text=initial + '\n' + info.get('internal', ''))
        details.set(f"{info.get('name','')}  |  {info.get('internal','')}  |  config/{info.get('id','')}.json")

    details = tk.StringVar()
    ids = [x['id'] for x in characters]
    combo = ttk.Combobox(char_frame, values=ids, textvariable=selected, state='readonly', width=24)
    combo.pack(side='left', padx=6)
    combo.bind('<<ComboboxSelected>>', update_avatar)
    ttk.Label(char_frame, textvariable=details).pack(side='left', padx=8)
    update_avatar()

    opts = ttk.Frame(root)
    opts.pack(fill='x', padx=10, pady=4)
    ttk.Checkbutton(opts, text='部件切换', variable=switches).pack(side='left')
    ttk.Checkbutton(opts, text='颜色变体(自动检测)', variable=colors).pack(side='left')
    ttk.Checkbutton(opts, text='实验 physics', variable=physics).pack(side='left')

    switch_frame = ttk.LabelFrame(root, text='Switch 自定义（每行：$变量 | 按键 | 动作名称；留空则用 EFMI 默认）')
    switch_frame.pack(fill='x', padx=10, pady=5)
    switch_text = tk.Text(switch_frame, height=5)
    switch_text.pack(fill='x', padx=6, pady=4)
    switch_text.insert('1.0', '# 示例：$swapkey0 | Ctrl 5 | 外套\n')

    log = tk.Text(root, height=18)
    log.pack(fill='both', expand=True, padx=10, pady=8)

    def append(text):
        log.insert('end', text)
        log.see('end')
        root.update_idletasks()

    def write_overrides():
        overrides = {}
        for raw in switch_text.get('1.0', 'end').splitlines():
            raw = raw.strip()
            if not raw or raw.startswith('#'):
                continue
            parts = [x.strip() for x in raw.split('|')]
            if not parts[0]:
                continue
            variable = parts[0] if parts[0].startswith('$') else '$' + parts[0]
            entry = {}
            if len(parts) > 1 and parts[1]:
                entry['key'] = parts[1]
            if len(parts) > 2 and parts[2]:
                entry['label'] = parts[2]
            if entry:
                overrides[variable] = entry
        if not overrides:
            return None
        path = ROOT / 'work' / 'gui-switch-overrides.json'
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(overrides, ensure_ascii=False, indent=2), encoding='utf-8')
        return path

    def convert():
        if not mod.get().strip():
            messagebox.showerror('缺少输入', '请选择 EFMI/XXMI Mod 目录')
            return
        if getattr(sys, 'frozen', False):
            cli = Path(sys.executable).resolve().parent / 'efmi-converter-cli.exe'
            cmd = [str(cli)]
        else:
            cmd = [sys.executable, str(ROOT / 'tools/convert_mod.py')]
        cmd += ['--mod', mod.get(), '--character', selected.get(), '--lods', lods.get(), '--yes']
        if eff.get().strip():
            cmd += ['--eff', eff.get()]
        if out.get().strip():
            cmd += ['--out', out.get()]
        if install.get().strip():
            cmd += ['--install', install.get()]
        if not switches.get():
            cmd.append('--no-switches')
        if not colors.get():
            cmd.append('--no-colors')
        override_path = write_overrides()
        if override_path:
            cmd += ['--switch-overrides', str(override_path)]
        if physics.get():
            cmd += ['--physics', 'inherit']
        append('$ ' + ' '.join(cmd) + '\n')

        def worker():
            try:
                proc = subprocess.Popen(cmd, cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding='utf-8', errors='replace')
                for line in proc.stdout:
                    root.after(0, append, line)
                code = proc.wait()
                root.after(0, append, f'\n退出码: {code}\n')
            except Exception as exc:
                root.after(0, append, f'ERROR {exc}\n')
        threading.Thread(target=worker, daemon=True).start()

    ttk.Button(root, text='开始转换', command=convert).pack(fill='x', padx=10, pady=5)
    append('角色头像可放在 config/avatars/<角色id>.png；没有头像时显示首字和内部编号。\n')
    root.mainloop()


if __name__ == '__main__':
    main()
