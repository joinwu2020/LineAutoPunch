"""產生 docs/reminder.png：上班、下班打卡提醒＋手機解鎖提醒的模擬截圖（上下排列）
用法：xvfb-run -s "-screen 0 1280x900x24" python3 tools/render_reminder.py line_punch.pyw docs/reminder.png
"""
import os, sys, shutil, subprocess, tempfile, runpy
src, out = sys.argv[1], sys.argv[2]
d = tempfile.mkdtemp()
shutil.copy(src, os.path.join(d, "line_punch.pyw"))
shutil.copytree(os.path.join(os.path.dirname(os.path.abspath(src)), "assets"), os.path.join(d, "assets"))
os.startfile = lambda *a: None
sys.argv = [os.path.join(d, "line_punch.pyw")]
ns = runpy.run_path(sys.argv[0], run_name="lp")
import tkinter as tk
root = tk.Tk()
app = ns["App"](root)
root.withdraw()
shots = []
for kind, name, to in (("in", "上班", app.cfg["in_to"]), ("out", "下班", app.cfg["out_to"])):
    app.warn_win = None
    app.warn(kind, f"⚠ 該打{name}卡了！",
             f"手機沒有接上電腦，沒辦法自動打卡\n請現在接上手機（{to} 前）\n或直接用手機打{name}卡")
    w = app.warn_win
    w.geometry("+40+40")
    for _ in range(20):
        root.update()
    x, y, ww, hh = w.winfo_rootx(), w.winfo_rooty(), w.winfo_width(), w.winfo_height()
    f = os.path.join(d, f"{kind}.png")
    subprocess.run(["import", "-window", "root", "-crop", f"{ww}x{hh}+{x}+{y}", f])
    shots.append(f)
    w.destroy()
# 解鎖提醒
app.lock_win = None
app.lock_warned = False
app.check_lock(True, True)
w = app.lock_win
w.geometry("+40+40")
for _ in range(20):
    root.update()
x, y, ww, hh = w.winfo_rootx(), w.winfo_rooty(), w.winfo_width(), w.winfo_height()
f = os.path.join(d, "lock.png")
subprocess.run(["import", "-window", "root", "-crop", f"{ww}x{hh}+{x}+{y}", f])
shots.append(f)
# 上下排列，中間留白
args = ["convert"]
for i, f in enumerate(shots):
    if i:
        args += ["-size", "1x16", "xc:white"]
    args.append(f)
subprocess.run(args + ["-background", "white", "-append", out])
os._exit(0)
