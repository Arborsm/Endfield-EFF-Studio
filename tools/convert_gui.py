"""Small Tkinter GUI for tools/convert_mod.py."""
from pathlib import Path
import subprocess, sys, threading, tkinter as tk
from tkinter import filedialog, messagebox

def app_root():
    if getattr(sys, 'frozen', False):
        exe_dir = Path(sys.executable).resolve().parent
        for candidate in (exe_dir, exe_dir / '_internal'):
            if (candidate / 'tools' / 'convert_mod.py').is_file():
                return candidate
        return exe_dir
    return Path(__file__).resolve().parents[1]


ROOT = app_root()


def browse_dir(var):
    value = filedialog.askdirectory()
    if value:
        var.set(value)


def main():
    root = tk.Tk()
    root.title('EFMI → EFF Converter')
    root.geometry('760x560')

    mod = tk.StringVar()
    eff = tk.StringVar()
    character = tk.StringVar(value='zhuangfangyi')
    out = tk.StringVar()
    install = tk.StringVar()
    lods = tk.StringVar(value='0,1,2,3')
    switches = tk.BooleanVar(value=True)
    colors = tk.BooleanVar(value=True)
    physics = tk.BooleanVar(value=False)

    def row(label, var, browse=False):
        frame = tk.Frame(root)
        frame.pack(fill='x', padx=10, pady=4)
        tk.Label(frame, text=label, width=18, anchor='w').pack(side='left')
        tk.Entry(frame, textvariable=var).pack(side='left', fill='x', expand=True)
        if browse:
            tk.Button(frame, text='浏览…', command=lambda: browse_dir(var)).pack(side='left', padx=4)

    row('EFMI/XXMI Mod', mod, True)
    row('官方 .eff 包', eff, True)
    row('角色配置', character)
    row('输出目录(可空)', out, True)
    row('安装到 mods(可空)', install, True)
    row('LOD', lods)

    opts = tk.Frame(root)
    opts.pack(fill='x', padx=10, pady=6)
    tk.Checkbutton(opts, text='部件切换', variable=switches).pack(side='left')
    tk.Checkbutton(opts, text='颜色切换', variable=colors).pack(side='left')
    tk.Checkbutton(opts, text='实验 physics', variable=physics).pack(side='left')

    log = tk.Text(root, height=20)
    log.pack(fill='both', expand=True, padx=10, pady=8)

    def append(text):
        log.insert('end', text)
        log.see('end')
        root.update_idletasks()

    def convert():
        if not mod.get().strip():
            messagebox.showerror('缺少输入', '请选择 EFMI/XXMI Mod 目录')
            return
        if getattr(sys, 'frozen', False):
            cli = Path(sys.executable).resolve().parent / 'efmi-converter-cli.exe'
            cmd = [str(cli)]
        else:
            cmd = [sys.executable, str(ROOT/'tools/convert_mod.py')]
        cmd += ['--mod', mod.get(), '--character', character.get(), '--lods', lods.get()]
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

    tk.Button(root, text='开始转换', command=convert, height=2).pack(fill='x', padx=10, pady=5)
    append('提示：角色配置默认读取 config/zhuangfangyi.json；输出默认可留空。\n')
    root.mainloop()


if __name__ == '__main__':
    main()
