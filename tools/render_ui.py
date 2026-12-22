import os, sys, shutil, subprocess, tempfile, runpy
src, out = sys.argv[1], sys.argv[2]
TAB = int(sys.argv[3]) if len(sys.argv) > 3 else 0
d = tempfile.mkdtemp()
shutil.copy(src, os.path.join(d, "line_punch.pyw"))
shutil.copytree(os.path.join(os.path.dirname(os.path.abspath(src)), "assets"), os.path.join(d, "assets"))
os.startfile = lambda *a: None
import tkinter as tk
_orig = tk.Tk.__init__
def init(self, *a, **k):
    _orig(self, *a, **k)
    def snap():
        # 收起提醒視窗、執行紀錄只留啟動那一行，畫面才乾淨
        def walk(w):
            for c in w.winfo_children():
                yield c
                yield from walk(c)
        for c in list(walk(self)):
            if isinstance(c, tk.Toplevel):
                c.withdraw()
            elif isinstance(c, tk.Text) and str(c.cget("state")) == "disabled":
                c.config(state="normal"); c.delete("1.0", "end")
                c.insert("end", "08:00:00 程式啟動，重新啟動 adb…\n"); c.config(state="disabled")
        for c in walk(self):                       # 第 3 個參數：要截第幾個分頁
            if c.winfo_class() == "TNotebook":
                c.select(TAB)
        self.update()
        x, y, w, h = self.winfo_rootx(), self.winfo_rooty(), self.winfo_width(), self.winfo_height()
        subprocess.run(["import", "-window", "root", "-crop", f"{w}x{h}+{x}+{y}", out])
        os._exit(0)
    self.after(4000, snap)
tk.Tk.__init__ = init
sys.argv = [os.path.join(d, "line_punch.pyw")]
runpy.run_path(sys.argv[0], run_name="__main__")
