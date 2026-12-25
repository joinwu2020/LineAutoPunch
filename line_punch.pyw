# -*- coding: utf-8 -*-
"""
LINE 自動打卡小幫手
- 在設定的區間內，手機插著就自動打卡；沒插就跳提醒
- 打卡步驟可以存多組，也可以錄製在 scrcpy 上的點擊
- 每次打卡都會記錄到 TYL_Auto.txt
- 手機接上時自動開 scrcpy，讓手機保持清醒、不上鎖
需要：Python 3.9+、scrcpy 資料夾裡的 adb.exe（不需另外安裝套件）
"""
import json
import math
import os
import random
import re
import subprocess
import sys
import threading
import time
import urllib.parse
import webbrowser
import http.server
import socketserver
import tkinter as tk
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta
from tkinter import filedialog, messagebox, simpledialog, ttk

APP_VERSION = "1.0.8"   # 改這裡就會發布新版本
APP_DIR = os.path.dirname(os.path.abspath(sys.argv[0]))
CFG_PATH = os.path.join(APP_DIR, "line_punch_config.json")


def resource(name):
    """圖示等內建資源：打包成 EXE 時在暫存資料夾，原始碼執行時在 assets 資料夾"""
    base = getattr(sys, "_MEIPASS", None)
    if base:
        return os.path.join(base, "assets", name)
    return os.path.join(APP_DIR, "assets", name)
LOG_PATH = os.path.join(APP_DIR, "TYL_Auto.txt")
TUTORIALS = [
    ("1. 開啟 USB 偵錯模式", "https://youtube.com/shorts/2BfAcYcaObI", (385, 838),
     "第一次使用前要做一次：讓電腦可以操作手機"),
    ("2. 連接手機、設定打卡時間", "https://youtu.be/JpLpDqaMv2c", (1027, 818),
     "插上手機、確認連線，設定上下班打卡時段"),
]
STEPS_HINT = "開啟 / 選單 1 1 / 按鈕文字 / 等待 2 / 等到 文字 / 確認 文字 / 座標 50 90 / 滑動 50 80 50 30"
NO_WIN = 0x08000000 if os.name == "nt" else 0
SCRCPY_TITLE = "LINE 投影 (scrcpy)"   # 跟 LINE 電腦版的視窗名稱區分開

DEFAULT_CFG = {
    "adb_path": "",
    "account_id": "@tylin-hrm",              # 公司 LINE 官方帳號 ID，例如 @abc1234（有填就會直接開啟該帳號）
    "in_from": "07:30",            # 上班自動打卡區間
    "in_to": "08:00",
    "out_from": "17:05",           # 下班自動打卡區間
    "out_to": "17:30",
    "auto_scrcpy": True,
    "scrcpy_height": "720",
    "hw_keyboard": True,           # scrcpy 模擬實體鍵盤：手機螢幕小鍵盤不會跳出來
    "days": [True, True, True, True, True, False, False],   # 週一～週日
    "steps": "開啟\n等待 2\n選單 1 1\n等待 5\n考勤打卡\n等待 15\n確定打卡\n等待 3\n確認 打卡成功",
    "wifi": False,                 # 插 USB 時自動開啟 WiFi 連線，之後可以改插充電器
    "wifi_ip": "",                 # 自訂手機 IP；空白 = 插 USB 時自動偵測
    "wifi_port": "5555",           # WiFi 偵錯的連接埠
    "wifi_addr": "",               # 上次成功的 WiFi 位址，例如 192.168.1.50:5555
    "phone_id": "",                # 這支手機的 USB 序號；同時插兩支時優先用它
    "office": "",                  # 公司位置「緯度,經度」，用來比對定位是否正常
    "chat_cmd": "/自動打卡",        # 在公司聊天室送出這串字就開始打卡；空白 = 關閉
    "step_sets": {},               # 多組打卡步驟 {名稱: 步驟}
    "step_current": "預設步驟",     # 目前使用的那一組
    "state": {"in": "", "out": "", "in_target": "", "out_target": ""},
}


# ---------------- 設定檔 ----------------
def load_cfg():
    cfg = json.loads(json.dumps(DEFAULT_CFG))
    if os.path.exists(CFG_PATH):
        try:
            with open(CFG_PATH, encoding="utf-8") as f:
                saved = json.load(f)
            cfg.update(saved)
            if "steps" not in saved and saved.get("steps_in"):
                cfg["steps"] = saved["steps_in"]       # 舊版設定：沿用上班步驟
            cfg["state"] = {**DEFAULT_CFG["state"], **saved.get("state", {})}
        except Exception:
            pass
    cfg.pop("steps_in", None)
    cfg.pop("steps_out", None)
    if not cfg["step_sets"]:                           # 舊版只有一組：變成第一組
        cfg["step_sets"] = {"預設步驟": cfg["steps"]}
    if cfg["step_current"] not in cfg["step_sets"]:
        cfg["step_current"] = next(iter(cfg["step_sets"]))
    cfg["steps"] = cfg["step_sets"][cfg["step_current"]]
    if not cfg.get("account_id"):
        cfg["account_id"] = DEFAULT_CFG["account_id"]
    if not cfg["adb_path"]:
        guess = os.path.join(APP_DIR, "adb.exe")
        if os.path.exists(guess):
            cfg["adb_path"] = guess
    return cfg


def save_cfg(cfg):
    with open(CFG_PATH, "w", encoding="utf-8") as f:
        json.dump(cfg, f, ensure_ascii=False, indent=2)


# ---------------- 教學影片播放（本機小網頁）----------------
PLAYER_HTML = """<!DOCTYPE html><html><head><meta charset="utf-8"><title>{title}</title>
<meta name="referrer" content="strict-origin-when-cross-origin">
<style>html,body{{margin:0;height:100%;background:#000;overflow:hidden}}
iframe{{border:0;width:100%;height:100%}}</style></head><body>
<iframe src="https://www.youtube.com/embed/{vid}?autoplay=1&rel=0&playsinline=1"
 allow="accelerometer; autoplay; clipboard-write; encrypted-media; gyroscope; picture-in-picture; web-share; fullscreen"
 referrerpolicy="strict-origin-when-cross-origin" allowfullscreen></iframe>
</body></html>"""

_player_port = None


def player_port():
    """啟動只聽 127.0.0.1 的小網頁伺服器，回傳埠號（只啟動一次）"""
    global _player_port
    if _player_port:
        return _player_port

    class H(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            q = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
            vid = re.sub(r"[^\w-]", "", q.get("v", [""])[0])[:11]
            title = q.get("t", ["教學影片"])[0].replace("<", "").replace(">", "")
            body = PLAYER_HTML.format(vid=vid, title=title).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *a):
            pass

    srv = socketserver.TCPServer(("127.0.0.1", 0), H)
    _player_port = srv.server_address[1]
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return _player_port


# ---------------- ADB 操作 ----------------
class Stopped(Exception):
    """使用者按了停止"""


class RetryNeeded(Exception):
    """還沒按「確定打卡」前出錯，可以從頭重跑"""


RETRY_WORDS = ("逾時", "請先確認是否可取用位置")


def bounds(n):
    m = re.findall(r"-?\d+", n.get("bounds", ""))
    return tuple(map(int, m)) if len(m) == 4 else None


def match_text(root, text):
    """找文字的位置；同樣的字有好幾個時，取畫面最下面（最新）的那一個"""
    exact, partial = None, None   # 取畫面最下面（最新）的那一個
    for n in root.iter("node"):
        label = (n.get("text") or "") + "|" + (n.get("content-desc") or "")
        if text not in label:
            continue
        m = re.findall(r"\d+", n.get("bounds", ""))
        if len(m) != 4:
            continue
        x1, y1, x2, y2 = map(int, m)
        pt = ((x1 + x2) // 2, (y1 + y2) // 2)
        if text in ((n.get("text") or ""), (n.get("content-desc") or "")):
            if not exact or pt[1] > exact[1]:
                exact = pt
        else:
            if not partial or pt[1] > partial[1]:
                partial = pt
    return exact or partial


def parse_location(dump, uptime):
    """從 dumpsys location 找出最新的一筆定位：{lat, lon, acc 公尺, age 秒, mock}"""
    best = None
    for line in dump.splitlines():
        if "coarse" in line.lower():
            continue                               # 故意模糊化的位置不用
        for m in re.finditer(r"Location\[(\w+) (-?\d+\.\d+),(-?\d+\.\d+)([^\]]*)", line):
            et = re.search(r"\bet=\+?((?:\d+(?:ms|[dhms]))+)", m.group(4))
            if not et:
                continue
            unit = {"d": 86400, "h": 3600, "m": 60, "s": 1, "ms": 0.001}
            at = sum(int(n) * unit[u] for n, u in re.findall(r"(\d+)(ms|[dhms])", et.group(1)))
            acc = re.search(r"\bhAcc=([\d.]+)", m.group(4))
            acc = float(acc.group(1)) if acc else 9999.0
            key = (round(at), -acc)
            if best is None or key > best[0]:
                best = (key, {"lat": float(m.group(2)), "lon": float(m.group(3)), "acc": acc,
                              "age": max(0, uptime - at), "mock": bool(re.search(r"\bmock\b", m.group(4)))})
    return best and best[1]


def distance_m(a, b, c, d):
    """兩個經緯度之間的距離（公尺）"""
    a, b, c, d = map(math.radians, (a, b, c, d))
    h = math.sin((c - a) / 2) ** 2 + math.cos(a) * math.cos(c) * math.sin((d - b) / 2) ** 2
    return 12742000 * math.asin(math.sqrt(h))


def judge_location(on, allowed, loc, office):
    """回傳 (是否正常, 說明)"""
    if not on:
        return False, "手機的定位沒有開啟"
    if allowed is False:
        return False, "LINE 沒有定位權限（手機設定 → 應用程式 → LINE → 權限 → 位置）"
    if not loc:
        return False, "讀不到手機的座標，請打開 Google 地圖定位一次再檢查"
    age = loc["age"]
    ago = "剛剛" if age < 60 else f"{age / 60:.0f} 分鐘前" if age < 3600 else f"{age / 3600:.0f} 小時前"
    text = f"{loc['lat']:.5f}, {loc['lon']:.5f}　誤差 {loc['acc']:.0f} 公尺　{ago}"
    bad = []
    if loc["mock"]:
        bad.append("這是模擬位置")
    if age > 1800:
        bad.append("座標太舊")
    if loc["acc"] > 200:
        bad.append("誤差太大")
    if office:
        d = distance_m(loc["lat"], loc["lon"], *office)
        text += f"　離公司 {d:.0f} 公尺" if d < 1000 else f"　離公司 {d / 1000:.1f} 公里"
        if d > 300 + loc["acc"]:
            bad.append("不在公司附近")
    return not bad, text + ("　→ " + "、".join(bad) if bad else "")


def find_command(root, cmd):
    def by_id(node, name):
        return [n for n in node.iter("node") if (n.get("resource-id") or "").endswith("/" + name)]

    if not by_id(root, "chat_ui_header_official_account_icon"):
        return None                                # 只認官方帳號，朋友聊天室不算
    found = None
    for row in by_id(root, "chat_ui_row_contentview_container"):
        texts = [(n.get("text") or "").strip() for n in by_id(row, "chat_ui_message_text")]
        if cmd in texts and by_id(row, "chat_ui_linear_layout_meta_data"):   # 這個只有自己送出的訊息才有
            times = by_id(row, "chat_ui_row_timestamp")
            found = (times[0].get("text") or "").strip() if times else ""
    return found


def just_now(label, now):
    """LINE 訊息時間（上午8:03、20:03、8:03 AM）是不是剛剛兩分鐘內"""
    m = re.search(r"(\d{1,2}):(\d{2})", label)
    if not m:
        return False
    h = int(m.group(1))
    if re.search(r"下午|PM", label, re.I):
        h = h % 12 + 12
    elif re.search(r"上午|AM", label, re.I):
        h %= 12
    diff = now.hour * 60 + now.minute - h * 60 - int(m.group(2))
    return -1 <= diff <= 2


def is_recent(label, since):
    """訊息裡的打卡時間是不是這次打的（避免把早上的「打卡成功」當成下班的）"""
    m = re.search(r"(\d{4}/\d{2}/\d{2})\s+(\d{1,2}:\d{2})", label)
    if not m:
        return True
    return datetime.strptime(" ".join(m.groups()), "%Y/%m/%d %H:%M") >= since - timedelta(minutes=2)


def is_tap(line):
    """這一行是不是會點手機畫面的步驟"""
    if not line or line in ("開啟", "主畫面"):
        return False
    return not line.startswith(("等待", "等到", "確認", "傳送", "滑動"))


class Phone:
    def __init__(self, adb_path, log, stop=None):
        self.adb = adb_path
        self.log = log
        self.stop = stop or threading.Event()

    def sleep(self, sec):
        if self.stop.wait(sec):
            raise Stopped("已手動停止")

    serial = ""                                    # 目前操作的裝置（USB 序號或 WiFi 位址），全程式共用
    SERVER_CMDS = ("devices", "connect", "disconnect", "kill-server", "start-server", "-s")

    prefer = ""                                    # 優先使用的 USB 序號
    version_warned = False

    def run(self, *args, binary=False, timeout=20):
        pick = []
        if args[0] not in self.SERVER_CMDS:
            if not Phone.serial:                   # 不指定裝置的話，adb 會自己挑一台，可能點到 WSA 或模擬器
                raise RuntimeError("手機沒有連接")
            pick = ["-s", Phone.serial]
        r = subprocess.run([self.adb, *pick, *args], capture_output=True,
                           timeout=timeout, creationflags=NO_WIN)
        if b"doesn't match this client" in r.stderr and not Phone.version_warned:
            Phone.version_warned = True
            self.log("⚠ 有其他程式用了不同版本的 adb，會互相斷線。請把它們的 adb 都指到同一個 adb.exe")
        return r.stdout if binary else r.stdout.decode("utf-8", "ignore")

    def devices(self):
        """adb 看得到的全部裝置 {名稱: 狀態}，包含 WSA、模擬器和其他程式連的"""
        out = self.run("devices", timeout=6)
        return dict(re.findall(r"^(\S+)\t(\S+)", out, re.M))

    @staticmethod
    def is_usb(name):
        """USB 手機的名稱沒有冒號；IP:埠號（WSA 也是）和 emulator-5554 都不是"""
        return ":" not in name and not name.startswith("emulator-")

    def others_online(self, wifi_addr=""):
        """有沒有別的程式正在用同一個 adb 連其他裝置（adb 沒回應時算沒有）"""
        try:
            on = [d for d, st in self.devices().items() if st == "device"]
        except Exception:
            return False
        usb = [d for d in on if self.is_usb(d)]
        return len(usb) > 1 or any(not self.is_usb(d) and d not in (wifi_addr, Phone.serial) for d in on)

    def connected(self, wifi_addr="", pick=True):
        """True=已連接 False=沒連接 None=adb 本身卡住/出錯。順便決定要操作哪一台：
        目前這台還在就不換；否則 WiFi 優先（拔 USB 換充電器時投影才不會斷），再來 USB。
        只認 USB 手機和自己設定的 WiFi 位址，其他裝置一律不碰。pick=False：只看目前這台，不換"""
        if not self.adb or not os.path.exists(self.adb):
            return False
        try:
            devs = self.devices()
            if not pick:
                return devs.get(Phone.serial) == "device"
            usb = [d for d, st in devs.items() if st == "device" and self.is_usb(d)]
            if wifi_addr and devs.get(wifi_addr) != "device" and Phone.serial not in usb:
                if wifi_addr in devs:                       # offline：先清掉再重連
                    self.run("disconnect", wifi_addr, timeout=6)
                try:
                    self.run("connect", wifi_addr, timeout=6)
                except subprocess.TimeoutExpired:
                    pass                                    # 手機不在這個網路
                devs = self.devices()
        except Exception:
            return None
        ready = [d for d, st in devs.items() if st == "device"
                 and (self.is_usb(d) or d in (wifi_addr, Phone.serial))]
        if Phone.serial not in ready:
            Phone.serial = next((d for d in (wifi_addr, Phone.prefer) if d in ready), next(iter(ready), ""))
        return bool(ready)

    def usb_serial(self):
        usb = [d for d, st in self.devices().items() if st == "device" and self.is_usb(d)]
        return Phone.prefer if Phone.prefer in usb else next(iter(usb), "")

    def try_connect(self, addr, times=1):
        """連到 WiFi 位址，成功就改用這台"""
        for i in range(times):
            if i:
                self.sleep(1.5)
            try:
                self.run("connect", addr, timeout=6)
            except subprocess.TimeoutExpired:
                pass
            if self.devices().get(addr) == "device":
                Phone.serial = addr
                return True
        return False

    def enable_wifi(self, usb, ip="", port="5555"):
        """手機插著 USB 時開啟 WiFi 偵錯並連上，回傳 WiFi 位址"""
        out = self.run("-s", usb, "shell", "ip -o -4 addr show wlan0")
        m = re.search(r"inet (\d+\.\d+\.\d+\.\d+)", out)
        if not m:
            raise RuntimeError("手機沒有連 WiFi")
        if ip and ip != m.group(1):
            raise RuntimeError(f"設定的 IP 是 {ip}，但手機現在是 {m.group(1)}，請修改或清空")
        addr = f"{m.group(1)}:{port}"
        if self.run("-s", usb, "shell", "getprop service.adb.tcp.port").strip() != port:
            self.run("-s", usb, "tcpip", port)              # 會讓 USB 連線短暫中斷
            self.sleep(2)
        if self.try_connect(addr, 4):
            return addr
        raise RuntimeError("電腦連不到手機，兩邊要在同一個網路，公司 WiFi 也可能擋裝置互連")

    def change_wifi(self, old, new):
        """換到新的 IP 或連接埠；只有連接埠不同時，透過舊連線叫手機換埠"""
        ok = self.try_connect(new)
        if not ok and old and old.split(":")[0] == new.split(":")[0] and self.devices().get(old) == "device":
            self.run("-s", old, "tcpip", new.split(":")[1])
            self.sleep(2)
            ok = self.try_connect(new, 4)
        if ok and old and old != new:
            self.run("disconnect", old, timeout=6)
        return ok

    def disable_wifi(self, addr):
        """切回只用 USB，關掉手機上的網路偵錯"""
        if self.devices().get(addr) == "device":
            self.run("-s", addr, "usb")
        self.run("disconnect", addr, timeout=6)
        if Phone.serial == addr:
            Phone.serial = ""

    def restart_server(self, wifi_addr=""):
        """重開 adb 會讓所有程式一起斷線；別的程式正在用就不重開。回傳有沒有重開"""
        if self.others_online(wifi_addr):
            return False
        for args in (("kill-server",), ("start-server",)):
            try:
                self.run(*args, timeout=15)
            except Exception:
                pass
        return True

    def screen_size(self):
        out = self.run("shell", "wm", "size")
        sizes = re.findall(r"(\d+)x(\d+)", out)
        w, h = sizes[-1] if sizes else (1080, 2400)
        return int(w), int(h)

    def wake(self):
        self.run("shell", "input", "keyevent", "KEYCODE_WAKEUP")
        self.sleep(0.8)
        w, h = self.screen_size()
        # 往上滑解除鎖定畫面（有設密碼的手機無法自動解鎖）
        self.run("shell", "input", "swipe", str(w // 2), str(int(h * 0.8)),
                 str(w // 2), str(int(h * 0.3)), "300")
        self.sleep(0.8)

    def locked(self):
        out = self.run("shell", "dumpsys", "window")
        return bool(re.search(r"(mDreamingLockscreen|isKeyguardShowing|mShowingLockscreen|KeyguardShowing)=true", out))

    def open_line(self, account_id):
        """用 LINE ID 直接打開官方帳號的聊天室（不管手機目前在哪個畫面）"""
        if not account_id:
            return
        acc = account_id.strip()
        acc = acc if acc.startswith("@") else "@" + acc
        # 先回主畫面，避免停在 LIFF 表單等頁面上
        self.run("shell", "input", "keyevent", "KEYCODE_HOME")
        self.sleep(1)
        self.log(f"  用 LINE ID {acc} 打開聊天室")
        self.run("shell", "am", "start", "-a", "android.intent.action.VIEW",
                 "-d", f"https://line.me/R/oaMessage/{acc}/")
        self.sleep(4)

    def dump(self):
        """讀取目前畫面的內容；先刪舊檔，讀取失敗時才不會拿到上一個畫面"""
        try:
            xml = self.run("exec-out", "rm -f /sdcard/line_punch_ui.xml; uiautomator dump /sdcard/line_punch_ui.xml "
                                       ">/dev/null 2>&1; cat /sdcard/line_punch_ui.xml 2>/dev/null")
            return ET.fromstring(xml[xml.find("<"):])
        except (ET.ParseError, subprocess.TimeoutExpired):
            return None

    def find_text(self, text):
        root = self.dump()
        if root is None:
            return None
        return match_text(root, text)

    def find_bounds(self, res_id):
        root = self.dump()
        if root is None:
            return None
        for n in root.iter("node"):
            if (n.get("resource-id") or "").endswith(res_id):
                m = re.findall(r"\d+", n.get("bounds", ""))
                if len(m) == 4:
                    return tuple(map(int, m))
        return None

    def location(self):
        """(定位有沒有開, LINE 有沒有權限, 最新座標)，只讀取不修改"""
        on = self.run("shell", "settings get secure location_mode").strip() != "0"
        perm = re.findall(r"ACCESS_(?:FINE|COARSE)_LOCATION: granted=(\w+)",
                          self.run("shell", "dumpsys", "package", "jp.naver.line.android"))
        up = re.match(r"[\d.]+", self.run("shell", "cat /proc/uptime"))
        loc = parse_location(self.run("shell", "dumpsys", "location"), float(up.group())) if up else None
        return on, ("true" in perm) if perm else None, loc

    def sent_command(self, cmd):
        """官方帳號聊天室裡，自己最後一次送出的指令：
        None = 沒有；"" = 還沒送達（沒有時間）；"上午8:03" = 已送出"""
        if "jp.naver.line.android" not in self.run("shell", "dumpsys window | grep mCurrentFocus"):
            return None
        root = self.dump()
        return None if root is None else find_command(root, cmd)

    def idle_ms(self):
        """手機多久沒有人操作（觸控、鍵盤、scrcpy 都算操作）；查不到回傳 None"""
        ages = re.findall(r"\bage=(\d+)ms", self.run("shell", "dumpsys", "input"))
        return min(map(int, ages)) if ages else None

    def keyboard_shown(self):
        out = self.run("shell", "dumpsys", "input_method")
        return "mInputShown=true" in out

    def bottom_left_button(self):
        """鍵盤模式時，左下角切換回功能選單的 ☰ 按鈕"""
        root = self.dump()
        if root is None:
            return None
        w, h = self.screen_size()
        best = None
        for n in root.iter("node"):
            if n.get("clickable") != "true":
                continue
            m = re.findall(r"\d+", n.get("bounds", ""))
            if len(m) != 4:
                continue
            x1, y1, x2, y2 = map(int, m)
            if y1 < h * 0.85 or x2 - x1 > w * 0.3:
                continue
            if not best or x1 < best[0]:
                best = (x1, y1, x2, y2)
        if best:
            return ((best[0] + best[2]) // 2, (best[1] + best[3]) // 2)
        return None

    def has_text(self, *words, since=None):
        """畫面上是否有某一則文字同時包含所有 words"""
        root = self.dump()
        if root is None:
            return False
        for n in root.iter("node"):
            label = (n.get("text") or "") + (n.get("content-desc") or "")
            if all(w in label for w in words) and (since is None or is_recent(label, since)):
                return True
        return False

    def tap(self, x, y):
        self.run("shell", "input", "tap", str(x), str(y))

    def screenshot(self, path):
        data = self.run("exec-out", "screencap", "-p", binary=True)
        with open(path, "wb") as f:
            f.write(data)

    def send_text(self, account_id, text):
        """用 LINE ID 打開聊天室，輸入框自動帶入文字，再按傳送"""
        acc = account_id.strip()
        if not acc:
            raise RuntimeError("要先在「打卡步驟」填公司 LINE ID")
        acc = acc if acc.startswith("@") else "@" + acc
        self.run("shell", "input", "keyevent", "KEYCODE_HOME")
        self.sleep(1)
        url = f"https://line.me/R/oaMessage/{acc}/?" + urllib.parse.quote(text)
        self.log(f"  用 {acc} 打開聊天室並輸入「{text}」")
        self.run("shell", "am", "start", "-a", "android.intent.action.VIEW", "-d", url)
        box = None
        for _ in range(10):
            self.sleep(1)
            box = self.find_bounds("chat_ui_send_button_image")
            if box:
                break
        if not box:
            raise RuntimeError("聊天室沒打開，或找不到傳送按鈕")
        self.sleep(1)
        box = self.find_bounds("chat_ui_send_button_image") or box
        self.log("  按傳送")
        self.tap((box[0] + box[2]) // 2, (box[1] + box[3]) // 2)
        self.sleep(1)
        self.run("shell", "input", "keyevent", "KEYCODE_BACK")   # 收起鍵盤

    def run_steps(self, steps_text, account_id=""):
        self.committed = False     # 按下「確定打卡」之後就不再重跑，避免重複打卡
        """步驟格式（一行一個）：
           按鈕上的文字      → 找到該文字就點
           等待 2            → 等 2 秒
           座標 50 90        → 點螢幕 寬50% 高90% 的位置（圖片按鈕用）
           滑動 50 80 50 30  → 從 (50%,80%) 滑到 (50%,30%)
        """
        w, h = self.screen_size()
        started = datetime.now()
        lines = [x.strip() for x in steps_text.splitlines() if x.strip()]
        last_tap = max((i for i, x in enumerate(lines) if is_tap(x)), default=-1)
        for i, line in enumerate(lines):
            if line == "開啟":
                acc = account_id.strip()
                if not acc:
                    raise RuntimeError("要先在「打卡步驟」填公司 LINE ID")
                acc = acc if acc.startswith("@") else "@" + acc
                self.log(f"  用 LINE ID {acc} 打開聊天室")
                self.run("shell", "am", "start", "-a", "android.intent.action.VIEW",
                         "-d", f"https://line.me/R/oaMessage/{acc}/")
                self.sleep(3)
            elif line.startswith("傳送"):
                self.send_text(account_id, line[2:].strip())
                self.sleep(1.5)
            elif line == "主畫面":
                self.log("  回主畫面")
                self.run("shell", "input", "keyevent", "KEYCODE_HOME")
                self.sleep(0.5)
                self.run("shell", "input", "keyevent", "KEYCODE_HOME")
                self.sleep(1)
            elif line.startswith("等到"):
                want = line[2:].strip()
                self.log(f"  等畫面出現「{want}」")
                for _ in range(15):
                    if self.has_text(want):
                        break
                    self.sleep(1)
                else:
                    raise RetryNeeded(f"等不到「{want}」，聊天室可能沒打開")
            elif line.startswith("等待"):
                sec = float(re.findall(r"[\d.]+", line)[0])
                self.log(f"  等待 {sec} 秒")
                self.sleep(sec)
            elif line.startswith("確認"):
                want = line[2:].strip()
                today = datetime.now().strftime("%Y/%m/%d")
                self.log(f"  確認畫面出現「{want}」（{today}）")
                ok = False
                for _ in range(20):
                    if self.has_text(want, today, since=started):
                        ok = True
                        break
                    self.sleep(1)
                if not ok:
                    raise RuntimeError(f"沒看到這次的「{want}」訊息，請在手機上確認")
            elif line.startswith("選單"):
                # 選單 列 欄：點官方帳號圖片選單（3 欄 x 2 列）的某一格
                r, c = map(int, re.findall(r"\d+", line)[:2])
                box = self.find_bounds("oa_richmenu_imageview")
                if not box:
                    self.log("  選單收起來了，先打開")
                    if self.keyboard_shown():
                        self.run("shell", "input", "keyevent", "KEYCODE_BACK")
                        self.sleep(1)
                    pt = self.find_text("功能選單")
                    if not pt:
                        pt = self.bottom_left_button()
                    if pt:
                        self.tap(*pt)
                        self.sleep(1.5)
                    box = self.find_bounds("oa_richmenu_imageview")
                if not box:
                    raise RetryNeeded("找不到下方的打卡選單")
                x1, y1, x2, y2 = box
                x = x1 + (x2 - x1) * (2 * c - 1) // 6
                y = y1 + (y2 - y1) * (2 * r - 1) // 4
                self.log(f"  點選單第 {r} 列第 {c} 格")
                self.tap(x, y)
                self.sleep(1.5)
            elif line.startswith("座標"):
                px, py = map(float, re.findall(r"[\d.]+", line)[:2])
                self.log(f"  點座標 {px}% {py}%")
                self.committed = self.committed or i == last_tap   # 最後一下可能就是「確定打卡」
                self.tap(int(w * px / 100), int(h * py / 100))
                self.sleep(1.5)
            elif line.startswith("滑動"):
                x1, y1, x2, y2 = map(float, re.findall(r"[\d.]+", line)[:4])
                self.log(f"  {line}")
                self.run("shell", "input", "swipe", str(int(w * x1 / 100)), str(int(h * y1 / 100)),
                         str(int(w * x2 / 100)), str(int(h * y2 / 100)), "400")
                self.sleep(1.5)
            else:
                pt = None
                for _ in range(15):
                    pt = self.find_text(line)
                    if pt:
                        break
                    if any(self.has_text(w) for w in RETRY_WORDS):
                        raise RetryNeeded("定位逾時")
                    self.sleep(1)
                if not pt:
                    raise RetryNeeded(f"畫面上找不到「{line}」")
                self.log(f"  點「{line}」")
                self.committed = self.committed or "確定" in line or i == last_tap
                self.tap(*pt)
                self.sleep(1.5)


# ---------------- 錄製 scrcpy 上的點擊 ----------------
def describe_tap(root, px, py, w, h):
    """把點擊位置換成步驟：優先用按鈕文字或選單格，認不出來才用座標"""
    x, y = w * px / 100, h * py / 100
    coord = f"座標 {px:.1f} {py:.1f}"
    if root is None:
        return coord

    def inside(b):
        return b and b[0] <= x <= b[2] and b[1] <= y <= b[3]

    def labels(n):
        return {t.strip() for t in (n.get("text") or "", n.get("content-desc") or "") if t.strip()}

    named, clickable = [], []
    for n in root.iter("node"):
        b = bounds(n)
        if not inside(b):
            continue
        area = (b[2] - b[0]) * (b[3] - b[1])
        if (n.get("resource-id") or "").endswith("oa_richmenu_imageview"):
            col = min(3, int((x - b[0]) * 3 / max(1, b[2] - b[0])) + 1)
            row = min(2, int((y - b[1]) * 2 / max(1, b[3] - b[1])) + 1)
            return f"選單 {row} {col}"
        if labels(n):
            named.append((area, n))
        if n.get("clickable") == "true":
            clickable.append((area, n))
    target, words = None, set()
    if clickable:                                  # 點在按鈕上、文字外面
        target = min(clickable, key=lambda t: t[0])[1]
        words = set().union(*(labels(c) for c in target.iter("node")))
    if len(words) != 1 and named:
        target = min(named, key=lambda t: t[0])[1]
        words = labels(target)
    if len(words) != 1:
        return coord
    word = words.pop()
    if len(word) > 20 or "\n" in word or not is_tap(word) or word.startswith(("選單", "座標")):
        return coord
    # 重播時會點到的位置必須就在這個按鈕上，否則改用座標
    pt, b = match_text(root, word), bounds(target)
    if not pt or not (b[0] <= pt[0] <= b[2] and b[1] <= pt[1] <= b[3]):
        return coord
    return word


class ScrcpyMouse:
    """讀取滑鼠左鍵，換算成手機畫面的百分比位置（只看 scrcpy 視窗裡的點擊）"""

    def __init__(self, phone_w, phone_h):
        import ctypes
        from ctypes import wintypes
        self.ct, self.wt = ctypes, wintypes
        self.u = u = ctypes.WinDLL("user32")
        u.FindWindowW.restype = u.WindowFromPoint.restype = u.GetAncestor.restype = wintypes.HWND
        u.FindWindowW.argtypes = [wintypes.LPCWSTR, wintypes.LPCWSTR]
        u.WindowFromPoint.argtypes = [wintypes.POINT]
        u.GetAncestor.argtypes = [wintypes.HWND, wintypes.UINT]
        u.GetCursorPos.argtypes = [ctypes.POINTER(wintypes.POINT)]
        u.ScreenToClient.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.POINT)]
        u.GetClientRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
        u.GetAsyncKeyState.restype = ctypes.c_short
        self.ratio = phone_w / phone_h
        u.GetAsyncKeyState(1)                      # 清掉之前的按鍵狀態

    def window(self):
        return self.u.FindWindowW(None, SCRCPY_TITLE)

    def pressed(self):
        return bool(self.u.GetAsyncKeyState(1) & 0x8000)

    def pos(self):
        """回傳 (寬%, 高%)；不在 scrcpy 的手機畫面上則回傳 None"""
        hwnd, pt = self.window(), self.wt.POINT()
        self.u.GetCursorPos(self.ct.byref(pt))
        if not hwnd or self.u.GetAncestor(self.u.WindowFromPoint(pt), 2) != hwnd:
            return None
        r = self.wt.RECT()
        self.u.ScreenToClient(hwnd, self.ct.byref(pt))
        self.u.GetClientRect(hwnd, self.ct.byref(r))
        return to_percent(pt.x, pt.y, r.right, r.bottom, self.ratio)


def to_percent(x, y, cw, ch, ratio):
    """視窗座標 → 手機畫面百分比（扣掉視窗比例不同時的黑邊）"""
    if cw <= 0 or ch <= 0:
        return None
    w, h = (cw, cw / ratio) if cw / ch < ratio else (ch * ratio, ch)
    px, py = (x - (cw - w) / 2) / w * 100, (y - (ch - h) / 2) / h * 100
    return (px, py) if 0 <= px <= 100 and 0 <= py <= 100 else None


class Recorder:
    """把點擊整理成步驟文字。畫面內容由背景持續讀取，點擊時拿點之前的畫面來認按鈕"""

    def __init__(self, phone, size, on_step):
        self.phone, self.size, self.on_step = phone, size, on_step
        self.lines = ["開啟"]
        self.snap = None                           # (開始讀取, 讀完, 畫面內容)
        self.last = self.last_activity = time.monotonic()
        self.down = None
        self.stop = threading.Event()

    def read_loop(self):
        while not self.stop.is_set():
            t0 = time.monotonic()
            try:
                root = self.phone.dump()
            except Exception:
                root = None
            if root is not None:
                self.snap = (t0, time.monotonic(), root)
            self.stop.wait(0.2)

    def ready(self):
        """上一次點擊之後的新畫面讀好了沒"""
        return bool(self.snap and self.snap[0] >= self.last + 0.3)

    def press(self, pos):
        root = self.snap[2] if self.ready() else None
        self.down = (pos, time.monotonic(), root)

    def release(self, pos):
        if not self.down:
            return
        (x, y), t, root = self.down
        self.down = None
        x2, y2 = pos or (x, y)
        w, h = self.size
        if abs(x2 - x) * w / 100 + abs(y2 - y) * h / 100 > 60:
            step = f"滑動 {x:.1f} {y:.1f} {x2:.1f} {y2:.1f}"
        else:
            step = describe_tap(root, x, y, w, h)
        self.lines += [f"等待 {min(30, max(1, round(t - self.last)))}", step]
        self.last = self.last_activity = time.monotonic()
        self.on_step(step)

    def text(self):
        lines = list(self.lines)
        taps = [x for x in lines if is_tap(x)]
        if taps and "確定打卡" in taps[-1]:
            lines += ["等待 3", "確認 打卡成功"]
        return "\n".join(lines)


# ---------------- 介面 ----------------
class App:
    def __init__(self, root):
        self.root = root
        self.cfg = load_cfg()
        self.busy = False
        self.was_connected = False
        self.scrcpy_proc = None
        self.scrcpy_serial = ""
        self.wifi_tried = False
        self.rec = None
        self.checking = False
        self.stop_evt = threading.Event()
        self.snooze = {}
        self.lock_warned = False
        self.lock_win = None
        self.offline_count = 0
        self.warn_win = None
        self.miss_count = 0
        self.adb_restarted = False
        root.title(f"LINE 自動打卡小幫手 v{APP_VERSION}")
        try:
            root.iconbitmap(resource("lineauto.ico"))
        except Exception:
            pass
        root.geometry("720x830")
        big = ("Microsoft JhengHei UI", 13)
        root.option_add("*Font", big)

        # 狀態列
        self.status = tk.Label(root, text="", font=("Microsoft JhengHei UI", 16, "bold"),
                               pady=8)
        self.status.pack(fill="x")
        self.today = tk.Label(root, text="", font=("Microsoft JhengHei UI", 14))
        self.today.pack(fill="x")

        # 按鈕
        bf = tk.Frame(root)
        bf.pack(pady=8)
        tk.Button(bf, text="▶ 現在打卡", width=12, bg="#d8f0d8",
                  command=self.punch_now).pack(side="left", padx=6)
        tk.Button(bf, text="■ 停止打卡", width=12, bg="#f8d0d0",
                  command=self.stop_punch).pack(side="left", padx=6)
        tk.Button(bf, text="📴 關手機螢幕", width=12, bg="#e0e4f0",
                  command=self.screen_off).pack(side="left", padx=6)
        tk.Button(bf, text="打開打卡紀錄", width=12,
                  command=self.open_records).pack(side="left", padx=6)

        # 設定
        nb = ttk.Notebook(root)
        nb.pack(fill="both", expand=True, padx=10, pady=6)
        t1 = tk.Frame(nb)
        nb.add(t1, text=" 時間設定 ")
        self.vars = {}
        self.plan_labels = {}
        rows = [("上班打卡提醒區間", "in_from", "in_to"),
                ("下班打卡提醒區間", "out_from", "out_to")]
        for r, (label, k1, k2) in enumerate(rows):
            tk.Label(t1, text=label).grid(row=r, column=0, sticky="w", padx=10, pady=10)
            for c, k in ((1, k1), (3, k2)):
                v = tk.StringVar(value=self.cfg[k])
                tk.Entry(t1, textvariable=v, width=7, justify="center").grid(row=r, column=c)
                self.vars[k] = v
            tk.Label(t1, text="～").grid(row=r, column=2)
            lab = tk.Label(t1, text="", fg="#1a5fb4", font=("Microsoft JhengHei UI", 13, "bold"))
            lab.grid(row=r, column=4, sticky="w", padx=(16, 0))
            self.plan_labels[k1[:-5] if k1.endswith("_from") else k1] = lab
        tk.Label(t1, text="　設定區間，提醒上下班連接手機打卡",
                 fg="gray", font=("Microsoft JhengHei UI", 11)).grid(
            row=2, column=0, columnspan=4, sticky="w", padx=10)

        tk.Label(t1, text="哪幾天要自動打卡").grid(row=3, column=0, sticky="w", padx=10, pady=(18, 4))
        df = tk.Frame(t1)
        df.grid(row=4, column=0, columnspan=4, sticky="w", padx=10)
        self.day_vars = []
        for d, name in enumerate("一二三四五六日"):
            v = tk.BooleanVar(value=self.cfg["days"][d])
            tk.Checkbutton(df, text=name, variable=v).pack(side="left", padx=4)
            self.day_vars.append(v)
        tk.Label(t1, text="　週末要加班時，把六、日勾起來再按「儲存設定」",
                 fg="gray", font=("Microsoft JhengHei UI", 11)).grid(
            row=5, column=0, columnspan=4, sticky="w", padx=10)

        t2 = tk.Frame(nb)
        nb.add(t2, text=" 打卡步驟 ")
        tk.Label(t2, text="公司 LINE 帳號 ID").pack(anchor="w", padx=8, pady=(8, 0))
        self.vars["account_id"] = tk.StringVar(value=self.cfg["account_id"])
        tk.Entry(t2, textvariable=self.vars["account_id"]).pack(fill="x", padx=8)
        sf = tk.Frame(t2)
        sf.pack(fill="x", padx=8, pady=(10, 0))
        tk.Label(sf, text="打卡步驟").pack(side="left")
        root.option_add("*TCombobox*Listbox.font", big)
        self.set_box = ttk.Combobox(sf, state="readonly", font=big, width=18)
        self.set_box.pack(side="left", padx=8)
        self.set_box.bind("<<ComboboxSelected>>", lambda e: self.switch_set(self.set_box.get()))
        tk.Button(sf, text="另存新組", command=self.add_set).pack(side="left", padx=2)
        tk.Button(sf, text="刪除", command=self.delete_set).pack(side="left", padx=2)
        self.rec_btn = tk.Button(sf, text="● 錄製點擊", bg="#f8d0d0", command=self.toggle_record)
        self.rec_btn.pack(side="right")
        self.steps_hint = tk.Label(t2, text=STEPS_HINT, fg="gray", font=("Microsoft JhengHei UI", 10))
        self.steps_hint.pack(anchor="w", padx=8, pady=(4, 0))
        self.steps = tk.Text(t2, height=10)
        self.steps.insert("1.0", self.cfg["steps"])
        self.steps.pack(fill="both", expand=True, padx=8, pady=(0, 8))
        self.refresh_sets()

        t4 = tk.Frame(nb)
        nb.add(t4, text=" 教學 ")
        tk.Label(t4, text="第一次使用請依序看這兩部影片", font=("Microsoft JhengHei UI", 14, "bold")).pack(
            anchor="w", padx=12, pady=(12, 4))
        for title, url, size, desc in TUTORIALS:
            box = tk.LabelFrame(t4, text=" " + title + " ", font=("Microsoft JhengHei UI", 13, "bold"),
                                padx=10, pady=8)
            box.pack(fill="x", padx=12, pady=8)
            tk.Label(box, text=desc, fg="gray").pack(anchor="w")
            bf2 = tk.Frame(box)
            bf2.pack(anchor="w", pady=(6, 0))
            tk.Button(bf2, text="▶ 播放影片（YouTube）", width=20, bg="#ffe0e0",
                      command=lambda u=url, z=size, t=title: self.play_yt(u, z, t)).pack(side="left")

        t3 = tk.Frame(nb)
        nb.add(t3, text=" 其他 ")
        tk.Label(t3, text="adb.exe 位置（在 scrcpy 資料夾裡）").pack(anchor="w", padx=8, pady=(8, 0))
        self.vars["adb_path"] = tk.StringVar(value=self.cfg["adb_path"])
        f = tk.Frame(t3)
        f.pack(fill="x", padx=8)
        tk.Entry(f, textvariable=self.vars["adb_path"]).pack(side="left", fill="x", expand=True)
        tk.Button(f, text="選擇", command=self.pick_adb).pack(side="left", padx=4)
        self.boot = tk.BooleanVar(value=self.boot_enabled())
        tk.Checkbutton(t3, text="開機登入後自動執行（勾選或取消馬上生效）",
                       variable=self.boot, command=self.set_boot).pack(anchor="w", padx=8, pady=(12, 0))
        self.auto_scrcpy = tk.BooleanVar(value=self.cfg.get("auto_scrcpy", True))
        tk.Checkbutton(t3, text="手機接上時自動開 scrcpy 投影（建議勾選，手機才不會鎖住）",
                       variable=self.auto_scrcpy).pack(anchor="w", padx=8, pady=(6, 0))
        self.wifi = tk.BooleanVar(value=self.cfg.get("wifi", False))
        tk.Checkbutton(t3, text="插 USB 時自動開啟 WiFi 連線（之後可拔掉，改插一般充電器）",
                       variable=self.wifi).pack(anchor="w", padx=8, pady=(6, 0))
        nf = tk.Frame(t3)
        nf.pack(anchor="w", padx=(36, 8), pady=(2, 0))
        for key, label, width in (("wifi_ip", "手機 IP", 15), ("wifi_port", "連接埠", 6)):
            tk.Label(nf, text=label).pack(side="left")
            self.vars[key] = tk.StringVar(value=self.cfg.get(key, ""))
            tk.Entry(nf, textvariable=self.vars[key], width=width, justify="center").pack(side="left", padx=(6, 12))
        tk.Label(nf, text="IP 空白＝自動偵測", fg="gray").pack(side="left")
        hf = tk.Frame(t3)
        hf.pack(anchor="w", padx=8, pady=(6, 0))
        tk.Label(hf, text="scrcpy 視窗高度").pack(side="left")
        self.vars["scrcpy_height"] = tk.StringVar(value=str(self.cfg.get("scrcpy_height", "720")))
        tk.Entry(hf, textvariable=self.vars["scrcpy_height"], width=6, justify="center").pack(side="left", padx=6)
        tk.Label(hf, text="像素（1080P 螢幕建議 720，重開 scrcpy 才生效）", fg="gray").pack(side="left")
        self.hw_keyboard = tk.BooleanVar(value=self.cfg.get("hw_keyboard", True))
        tk.Checkbutton(t3, text="用電腦鍵盤打字（手機螢幕小鍵盤不會跳出來，重開 scrcpy 才生效）",
                       variable=self.hw_keyboard).pack(anchor="w", padx=8, pady=(6, 0))
        cf = tk.Frame(t3)
        cf.pack(anchor="w", padx=8, pady=(6, 0))
        tk.Label(cf, text="打卡指令").pack(side="left")
        self.vars["chat_cmd"] = tk.StringVar(value=self.cfg.get("chat_cmd", ""))
        tk.Entry(cf, textvariable=self.vars["chat_cmd"], width=12).pack(side="left", padx=6)
        tk.Label(cf, text="在公司聊天室送出這串字就打卡（空白＝關閉）", fg="gray").pack(side="left")
        bf3 = tk.Frame(t3)
        bf3.pack(anchor="w", padx=8, pady=(8, 0))
        for text, cmd in (("手動開啟 scrcpy", lambda: self.start_scrcpy(manual=True)),
                          ("檢查定位", self.check_location),
                          ("設為公司位置", lambda: self.check_location(remember=True))):
            tk.Button(bf3, text=text, command=cmd).pack(side="left", padx=(0, 8))
        self.loc_label = tk.Label(t3, text="檢查定位：看手機座標正不正常；在公司時按「設為公司位置」可以比對距離",
                                  fg="gray", justify="left", wraplength=660, font=("Microsoft JhengHei UI", 11))
        self.loc_label.pack(anchor="w", padx=8, pady=(6, 0))

        tk.Button(root, text="儲存設定", bg="#cfe3ff", command=self.save).pack(pady=4)

        # 紀錄
        lf = tk.Frame(root)
        lf.pack(fill="x", padx=10)
        tk.Label(lf, text="執行紀錄", fg="gray").pack(side="left")
        tk.Button(lf, text="清除紀錄", command=self.clear_log).pack(side="right")
        self.logbox = tk.Text(root, height=8, state="disabled", bg="#f6f6f6",
                              font=("Microsoft JhengHei UI", 11))
        self.logbox.pack(fill="both", padx=10, pady=(2, 10))

        root.protocol("WM_DELETE_WINDOW", self.on_close)
        self.log("程式啟動")
        Phone.prefer = self.cfg.get("phone_id", "")
        old = self.boot_target()
        if old and not self.boot.get():
            self.log(f"⚠ 開機會執行的是另一個位置的小幫手：{old}。要改成這一個，請到「其他」重新勾選")
        def first():
            try:                                   # 只確認 adb 有開著，不重開，才不會讓其他程式斷線
                Phone(self.cfg["adb_path"], self.log).run("start-server", timeout=15)
            except Exception:
                pass
            self.root.after(0, self.tick)
        threading.Thread(target=first, daemon=True).start()
        threading.Thread(target=self.watch_command, daemon=True).start()

    # ----- 小工具 -----
    def log(self, msg):
        def _w():
            self.logbox.config(state="normal")
            self.logbox.insert("end", f"{datetime.now():%H:%M:%S} {msg}\n")
            self.logbox.see("end")
            self.logbox.config(state="disabled")
        self.root.after(0, _w)

    def play_yt(self, url, size=(960, 560), title="教學影片"):
        """用 Edge 的 App 模式開成無網址列的小視窗播放（不增加 EXE 大小）"""
        m = re.search(r"(?:shorts/|youtu\.be/|v=)([\w-]{11})", url)
        vid = m.group(1) if m else ""
        shorts = "shorts/" in url
        # 本機小網頁包住 YouTube 播放器：只有影片，沒有留言、推薦和其他按鈕
        page = f"http://localhost:{player_port()}/?v={vid}&t=" + urllib.parse.quote(title)
        # 影片大小照 YouTube 嵌入碼，再加上視窗標題列和邊框
        w, h = size[0] + 16, size[1] + 40
        sh = self.root.winfo_screenheight() - 80
        if h > sh:                                   # 螢幕比較矮時等比例縮小
            w, h = int(w * sh / h), sh
        x = self.root.winfo_rootx() + self.root.winfo_width() + 10
        y = max(0, self.root.winfo_rooty() - 30)
        edges = [os.path.expandvars(r"%ProgramFiles(x86)%\Microsoft\Edge\Application\msedge.exe"),
                 os.path.expandvars(r"%ProgramFiles%\Microsoft\Edge\Application\msedge.exe")]
        for e in edges:
            if os.path.exists(e):
                try:
                    subprocess.Popen([e, f"--app={page}", f"--window-size={w},{h}",
                                      f"--window-position={x},{y}"])
                    return
                except Exception:
                    break
        webbrowser.open(url)

    def pick_adb(self):
        p = filedialog.askopenfilename(filetypes=[("adb", "adb.exe")])
        if p:
            self.vars["adb_path"].set(p)

    def write_log(self, line):
        with open(LOG_PATH, "a", encoding="utf-8") as f:
            f.write(line + "\n")

    def open_records(self):
        if not os.path.exists(LOG_PATH):
            open(LOG_PATH, "a", encoding="utf-8").close()
        os.startfile(LOG_PATH)

    def save(self):
        for k in ("in_from", "in_to", "out_from", "out_to"):
            if not re.fullmatch(r"\d{2}:\d{2}", self.vars[k].get().strip()):
                messagebox.showerror("格式錯誤", f"時間要寫成 07:30 這種格式")
                return
        if not self.vars["scrcpy_height"].get().strip().isdigit():
            self.vars["scrcpy_height"].set("720")
        ip, port = self.vars["wifi_ip"].get().strip(), self.vars["wifi_port"].get().strip() or "5555"
        self.vars["wifi_port"].set(port)
        if ip and not (re.fullmatch(r"\d{1,3}(\.\d{1,3}){3}", ip) and all(int(x) <= 255 for x in ip.split("."))):
            messagebox.showerror("格式錯誤", "手機 IP 要寫成 192.168.1.50 這種格式，或留空自動偵測")
            return
        if not (re.fullmatch(r"\d{1,5}", port) and 1024 <= int(port) <= 65535):
            messagebox.showerror("格式錯誤", "連接埠要填 1024 到 65535 之間的數字，一般用 5555")
            return
        if (self.busy or self.rec) and (ip, port) != (self.cfg["wifi_ip"], self.cfg["wifi_port"]):
            messagebox.showinfo("稍後再改", "打卡或錄製進行中，請結束後再改 WiFi 的 IP 和連接埠")
            return
        for k, v in self.vars.items():
            self.cfg[k] = v.get().strip()
        self.cfg["days"] = [v.get() for v in self.day_vars]
        self.cfg["auto_scrcpy"] = self.auto_scrcpy.get()
        self.cfg["hw_keyboard"] = self.hw_keyboard.get()
        was, self.cfg["wifi"] = self.cfg.get("wifi"), self.wifi.get()
        if self.cfg["wifi"]:
            old = self.cfg["wifi_addr"]
            host = ip or old.split(":")[0]              # 都沒有就等插 USB 時自動偵測
            new = f"{host}:{port}" if host else ""
            if not was or new != old:
                self.wifi_tried = False
            if new and (not was or new != old):
                self.cfg["wifi_addr"] = new
                self.log(f"正在用 WiFi 連線 {new}…")

                def switch():
                    try:
                        ok = Phone(self.cfg["adb_path"], self.log).change_wifi(old, new)
                    except Exception:
                        ok = False
                    self.log(f"✔ WiFi 已連線（{new}）" if ok else
                             f"⚠ 連不到 {new}。手機重開機後或第一次使用，要插一次 USB")
                threading.Thread(target=switch, daemon=True).start()
        elif was and not self.cfg["wifi"] and self.cfg["wifi_addr"]:
            addr, self.cfg["wifi_addr"] = self.cfg["wifi_addr"], ""

            def off():
                try:
                    Phone(self.cfg["adb_path"], self.log).disable_wifi(addr)
                    self.log("已關閉 WiFi 連線，改用 USB")
                except Exception as e:
                    self.log(f"關閉 WiFi 連線失敗（手機重開機也會關閉）：{e}")
            threading.Thread(target=off, daemon=True).start()
        if not self.rec:                           # 錄製中編輯框是半成品，不存
            self.keep_steps()
        # 改了區間，已經挑好的預定時間不在新區間內就重挑
        today = datetime.now().strftime("%Y-%m-%d")
        for kind in ("in", "out"):
            a, b = self.cfg[kind + "_from"], self.cfg[kind + "_to"]
            t = self.cfg["state"].get(kind + "_target", "")
            if t[:10] == today and not a <= t[11:] < b:
                self.cfg["state"][kind + "_target"] = f"{today} {self.rand_time(a, b)}"
        save_cfg(self.cfg)
        self.log("設定已儲存")

    # ----- 多組步驟 -----
    def refresh_sets(self):
        self.set_box["values"] = list(self.cfg["step_sets"])
        self.set_box.set(self.cfg["step_current"])
        self.steps.delete("1.0", "end")
        self.steps.insert("1.0", self.cfg["steps"])

    def keep_steps(self):
        """把編輯框的內容存回目前這一組"""
        text = self.steps.get("1.0", "end").strip()
        self.cfg["steps"] = self.cfg["step_sets"][self.cfg["step_current"]] = text

    def switch_set(self, name):
        self.set_box.selection_clear()
        if self.busy or self.rec:
            self.set_box.set(self.cfg["step_current"])
            self.log("打卡或錄製進行中，不能切換步驟")
            return
        self.keep_steps()
        self.use_set(name, self.cfg["step_sets"][name])

    def use_set(self, name, text):
        self.cfg["step_sets"][name] = self.cfg["steps"] = text
        self.cfg["step_current"] = name
        save_cfg(self.cfg)
        self.refresh_sets()
        self.log(f"打卡步驟使用「{name}」")

    def add_set(self):
        if self.busy or self.rec:
            return
        name = (simpledialog.askstring("另存新組", "這組步驟的名稱：", parent=self.root) or "").strip()
        if not name:
            return
        if name in self.cfg["step_sets"]:
            messagebox.showerror("名稱重複", f"已經有「{name}」這一組了")
            return
        self.use_set(name, self.steps.get("1.0", "end").strip())

    def delete_set(self):
        if self.busy or self.rec:
            return
        name = self.cfg["step_current"]
        if len(self.cfg["step_sets"]) == 1:
            self.log("只剩一組步驟，不能刪除")
            return
        if messagebox.askyesno("刪除步驟", f"確定刪除「{name}」？"):
            del self.cfg["step_sets"][name]
            first = next(iter(self.cfg["step_sets"]))
            self.use_set(first, self.cfg["step_sets"][first])

    # ----- 錄製 -----
    def toggle_record(self):
        if self.rec:
            self.finish_record()
            return
        if os.name != "nt" or self.busy:
            self.log("打卡進行中，稍後再錄製")
            return
        self.keep_steps()
        self.cfg["account_id"] = self.vars["account_id"].get().strip()
        phone = Phone(self.cfg["adb_path"], self.log)
        try:
            if not phone.connected(self.cfg.get("wifi_addr", "") if self.cfg.get("wifi") else ""):
                self.log("手機沒有連接，不能錄製")
                return
            size = phone.screen_size()
            mouse = ScrcpyMouse(*size)
        except Exception as e:
            self.log(f"無法開始錄製：{e}")
            return
        if not mouse.window():
            self.log("找不到 scrcpy 視窗，請先開啟 scrcpy（其他 → 手動開啟 scrcpy）")
            return
        self.begin_record(phone, size, mouse)

    def begin_record(self, phone, size, mouse):
        def on_step(step):
            self.steps.insert("end", "\n" + "\n".join(self.rec.lines[-2:]))
            self.steps.see("end")
            self.log(f"  錄到：{step}")
        self.rec = rec = Recorder(phone, size, on_step)
        self.rec_btn.config(text="■ 停止錄製", bg="#ff9a9a")
        self.steps.delete("1.0", "end")
        self.steps.insert("1.0", "開啟")
        self.log("● 開始錄製。點擊會真的生效，點到「確定打卡」就是真的打卡")

        def start():
            try:
                phone.run_steps("開啟", self.cfg["account_id"])
            except Exception as e:
                self.log(f"打開聊天室失敗：{e}")
            rec.last = time.monotonic()
            rec.read_loop()
        threading.Thread(target=start, daemon=True).start()
        self.poll_record(rec, mouse, mouse.pressed())

    def poll_record(self, rec, mouse, was_down):
        if self.rec is not rec:
            return
        down = mouse.pressed()
        if down and not was_down:
            pos = mouse.pos()
            if pos:
                rec.press(pos)
        elif was_down and not down:
            rec.release(mouse.pos())
        self.steps_hint.config(
            text="● 錄製中：畫面讀好了，請點下一步" if rec.ready() else "● 錄製中：正在讀取畫面，請稍等…",
            fg="#1a7f1a" if rec.ready() else "#b00020")
        if time.monotonic() - rec.last_activity > 180:
            self.log("3 分鐘沒有點擊，自動停止錄製")
            self.finish_record()
            return
        self.root.after(15, lambda: self.poll_record(rec, mouse, down))

    def finish_record(self):
        rec, self.rec = self.rec, None
        rec.stop.set()
        self.rec_btn.config(text="● 錄製點擊", bg="#f8d0d0")
        self.steps_hint.config(text=STEPS_HINT, fg="gray")
        if len(rec.lines) == 1:
            self.refresh_sets()
            self.log("沒有錄到點擊，步驟維持原樣")
            return
        base = name = f"錄製 {datetime.now():%m-%d %H%M}"
        n = 2
        while name in self.cfg["step_sets"]:
            name, n = f"{base} ({n})", n + 1
        self.use_set(name, rec.text())
        if "確認" not in rec.text():
            self.log("⚠ 這組沒有「確認 打卡成功」，程式無法判斷有沒有打成功，請自己加在最後一行")

    # ----- 開機自動執行（啟動資料夾裡的 bat，有這個檔就會執行）-----
    @staticmethod
    def boot_file():
        """(bat 的位置, 內容)"""
        startup = os.path.join(os.environ["APPDATA"],
                               r"Microsoft\Windows\Start Menu\Programs\Startup")
        if getattr(sys, "frozen", False):      # 打包成 EXE
            cmd = f'start "" "{sys.executable}"'
        else:
            pyw = sys.executable.replace("python.exe", "pythonw.exe")
            cmd = f'start "" "{pyw}" "{os.path.abspath(sys.argv[0])}"'
        return os.path.join(startup, "LINE打卡小幫手.bat"), f'@echo off\ncd /d "{APP_DIR}"\n{cmd}\n'

    def boot_target(self):
        """現有的開機設定會執行哪個檔案；沒設定回傳空字串"""
        try:
            with open(self.boot_file()[0], encoding="mbcs") as f:
                return (re.findall(r'"([^"]*)"', f.read()) or [""])[-1]
        except Exception:
            return ""

    def boot_enabled(self):
        """已經設定，而且指向現在這支程式（搬過位置就算沒設定，重新勾一次即可）"""
        try:
            path, text = self.boot_file()
            with open(path, encoding="mbcs") as f:
                return f.read() == text
        except Exception:
            return False

    def set_boot(self):
        try:
            path, text = self.boot_file()
            if self.boot.get():
                with open(path, "w", encoding="mbcs") as f:
                    f.write(text)
            elif os.path.exists(path):
                os.remove(path)
            self.log("✔ 以後開機登入會自動執行" if self.boot.get() else "已取消開機自動執行")
        except Exception as e:
            self.log(f"⚠ 開機自動執行設定失敗：{e}")
        self.boot.set(self.boot_enabled())

    # ----- 主迴圈：每 10 秒檢查一次 -----
    def tick(self):
        if not self.checking:
            self.checking = True
            threading.Thread(target=self.check_bg, daemon=True).start()
        self.root.after(10000, self.tick)

    def check_bg(self):
        """在背景檢查手機，adb 卡住也不會讓視窗當掉"""
        phone = Phone(self.cfg["adb_path"], self.log)
        try:
            wifi = self.cfg.get("wifi_addr", "") if self.cfg.get("wifi") else ""
            working = self.busy or self.rec                # 打卡或錄製中不能換裝置，也不能重開 adb
            conn = phone.connected(wifi, pick=not working)
            if self.cfg.get("wifi") and conn and not working:
                self.setup_wifi(phone)
            if conn:
                self.miss_count, self.adb_restarted = 0, False
                if not self.cfg.get("phone_id") and phone.is_usb(Phone.serial):
                    self.cfg["phone_id"] = Phone.prefer = Phone.serial
                    save_cfg(self.cfg)
            else:
                self.miss_count += 1
            # adb 連續兩次沒反應，或 1 分鐘偵測不到手機 → 重開 adb 再試；手機沒接上時只試一次，不會一直重開
            stuck = conn is None and self.miss_count >= 2
            missing = conn is False and self.miss_count >= 6 and not self.adb_restarted
            if (stuck or missing) and not working and not self.scrcpy_alive():
                self.miss_count = 0
                if phone.restart_server(wifi):
                    self.adb_restarted = True
                    self.log("adb 沒反應，已重新啟動 adb" if stuck else "偵測不到手機，已重新啟動 adb 再找一次")
                    conn = phone.connected(wifi)
            # None = 不確定（沒接上或正在打卡），不拿來判斷
            locked = phone.locked() if (conn and not working) else None
        except Exception:
            conn = False
            locked = None
        def done():
            try:
                self.check(bool(conn))
                self.check_lock(bool(conn), locked)
            except Exception as e:
                self.log(f"錯誤：{e}")
            finally:
                self.checking = False
        self.root.after(0, done)

    def setup_wifi(self, phone):
        """插上 USB 時開好 WiFi 連線（每次插上只試一次）"""
        usb = phone.usb_serial()
        if not usb:
            self.wifi_tried = False
            return
        if self.wifi_tried or ":" in Phone.serial:
            return
        self.wifi_tried = True
        self.log("正在開啟 WiFi 連線…")
        try:
            addr = phone.enable_wifi(usb, self.cfg.get("wifi_ip", ""), self.cfg.get("wifi_port") or "5555")
        except Exception as e:
            self.log(f"⚠ WiFi 連線失敗，繼續用 USB：{e}")
            phone.connected()
            return
        self.cfg["wifi_addr"] = addr
        save_cfg(self.cfg)
        self.log(f"✔ WiFi 已連線（{addr}），可以拔掉 USB 改插充電器")

    def check_lock(self, conn, locked):
        """手機接上但停在鎖定畫面 → 提醒解鎖
        - 連續 30 秒偵測不到手機才算拔掉（adb 偶爾短暫斷線不算）
        - 提醒過一次後，要等手機解鎖過、又被鎖上，才會再提醒
        """
        self.offline_count = 0 if conn else self.offline_count + 1
        if self.offline_count >= 3:
            self.lock_warned = False
        if locked is None:
            return
        win_alive = False
        if self.lock_win is not None:
            try:
                win_alive = bool(self.lock_win.winfo_exists())
            except Exception:
                win_alive = False
        if locked:
            if not self.lock_warned and not win_alive:
                self.lock_warned = True
                self.log("⚠ 手機在鎖定畫面，請解鎖一次")
                self.lock_win = self.popup(
                    "🔒 請解鎖手機",
                    "手機已接上，但停在鎖定畫面\n請解鎖手機一次（scrcpy 會讓它保持不上鎖）\n解鎖後這個視窗會自動關閉")
        else:
            if self.lock_warned:
                self.log("✔ 手機已解鎖")
            self.lock_warned = False
            if win_alive:
                try:
                    self.lock_win.destroy()
                except Exception:
                    pass
            self.lock_win = None

    def popup(self, title, msg):
        """置頂提醒視窗＋提示音，回傳視窗"""
        win = tk.Toplevel(self.root)
        win.title(title)
        win.attributes("-topmost", True)
        win.geometry("520x240")
        win.configure(bg="#e8f0fe")
        tk.Label(win, text=title, bg="#e8f0fe", fg="#1a3e8c",
                 font=("Microsoft JhengHei UI", 22, "bold")).pack(pady=(22, 8))
        tk.Label(win, text=msg, bg="#e8f0fe", font=("Microsoft JhengHei UI", 14),
                 justify="center").pack()
        tk.Button(win, text="知道了", width=10, command=win.destroy).pack(pady=14)
        win.lift()
        win.focus_force()
        try:
            import winsound
            winsound.MessageBeep(winsound.MB_ICONEXCLAMATION)
        except Exception:
            self.root.bell()
        return win

    def screen_off(self):
        """在 scrcpy 視窗送出 Alt+O：關掉手機實體螢幕，scrcpy 照常運作、手機不會上鎖"""
        if os.name != "nt":
            return
        import ctypes
        from ctypes import wintypes
        u32 = ctypes.windll.user32
        hwnd = u32.FindWindowW(None, SCRCPY_TITLE)
        if not hwnd:
            self.log("找不到 scrcpy 視窗，請先開啟 scrcpy（其他 → 手動開啟 scrcpy）")
            return
        me = u32.GetForegroundWindow()
        u32.ShowWindow(hwnd, 9)                 # 縮小的話先還原
        u32.SetForegroundWindow(hwnd)
        time.sleep(0.3)
        VK_MENU, VK_O, KEYUP = 0x12, 0x4F, 0x0002
        u32.keybd_event(VK_MENU, 0, 0, 0)
        u32.keybd_event(VK_O, 0, 0, 0)
        u32.keybd_event(VK_O, 0, KEYUP, 0)
        u32.keybd_event(VK_MENU, 0, KEYUP, 0)
        time.sleep(0.2)
        if me:
            u32.SetForegroundWindow(me)         # 焦點還給打卡小幫手
        self.log("📴 已關閉手機螢幕（scrcpy 照常運作）")

    def office(self):
        m = re.fullmatch(r"(-?[\d.]+),(-?[\d.]+)", self.cfg.get("office", ""))
        return (float(m.group(1)), float(m.group(2))) if m else None

    def check_location(self, remember=False):
        """檢查手機定位；remember=True 時把目前座標記成公司位置"""
        def show(text, color):
            self.root.after(0, lambda: self.loc_label.config(text=text, fg=color))

        def work():
            try:
                phone = Phone(self.cfg["adb_path"], self.log)
                if not self.was_connected:
                    show("手機沒有連接", "#b00020")
                    return
                on, allowed, loc = phone.location()
                if remember:
                    good, text = judge_location(on, allowed, loc, None)
                    if not good:                       # 座標有問題時不能拿來當基準
                        show("沒有儲存：" + text, "#b00020")
                        return
                    self.cfg["office"] = f"{loc['lat']:.6f},{loc['lon']:.6f}"
                    save_cfg(self.cfg)
                    self.log("已記住公司位置")
                good, text = judge_location(on, allowed, loc, self.office())
                show(("✔ " if good else "⚠ ") + text, "#1a7f1a" if good else "#b00020")
                self.log(("✔ 定位正常：" if good else "⚠ 定位：") + text)
            except Exception as e:
                show(f"檢查失敗：{e}", "#b00020")
        self.loc_label.config(text="檢查中…", fg="gray")
        threading.Thread(target=work, daemon=True).start()

    def watch_command(self):
        """在公司聊天室送出指令就開始打卡。
        訊息要有送出時間（代表手機網路正常），而且剛剛真的有人在操作這支手機"""
        pending = None
        while True:
            time.sleep(1.5)
            cmd = self.cfg.get("chat_cmd", "").strip()
            if not cmd or not self.was_connected or self.busy or self.rec:
                continue
            try:
                phone = Phone(self.cfg["adb_path"], self.log)
                sent = phone.sent_command(cmd)
                now = datetime.now()
                if sent == "":
                    pending = pending or now
                    if pending != True and (now - pending).total_seconds() > 10:
                        self.log("⚠ 指令還沒送出去，請檢查手機的網路或 WiFi")
                        pending = True
                    continue
                pending = None
                key = f"{now:%Y-%m-%d} {sent}"
                if not sent or not just_now(sent, now) or self.cfg["state"].get("cmd_done") == key \
                        or self.busy or self.rec:
                    continue
                self.cfg["state"]["cmd_done"] = key       # 同一則訊息只執行一次，重開程式也一樣
                save_cfg(self.cfg)
                idle = phone.idle_ms()
                if idle is None or idle > 60000:
                    self.log(f"看到「{cmd}」，但這支手機剛才沒有人操作，不執行")
                    continue
                self.log(f"收到指令「{cmd}」（{sent} 已送出，網路正常）")
                self.root.after(0, self.punch_now)
                time.sleep(3)
            except Exception:
                pass                               # 手機剛好斷線，下一輪再看

    def scrcpy_alive(self):
        return bool(self.scrcpy_proc and self.scrcpy_proc.poll() is None)

    def check(self, conn):
        now = datetime.now()
        today = now.strftime("%Y-%m-%d")
        hm = now.strftime("%H:%M")
        st = self.cfg["state"]
        self.status.config(text=("📱 手機已連接（WiFi）" if ":" in Phone.serial else "📱 手機已連接") if conn else "手機未連接",
                           fg="#1a7f1a" if conn else "#999")
        self.today.config(text=f"今天　上班：{st['in'][11:] if st['in'][:10] == today else '—'}"
                               f"　　下班：{st['out'][11:] if st['out'][:10] == today else '—'}")

        workday = self.cfg["days"][now.weekday()]
        done_in = st["in"][:10] == today
        done_out = st["out"][:10] == today

        # 每天在區間內隨機挑時間
        for kind, k1, k2 in (("in", "in_from", "in_to"), ("out", "out_from", "out_to")):
            key = kind + "_target"
            if st.get(key, "")[:10] != today:
                st[key] = f"{today} {self.rand_time(self.cfg[k1], self.cfg[k2])}"
                save_cfg(self.cfg)
                if workday:
                    self.log(f"今天{'上' if kind == 'in' else '下'}班預計 {st[key][11:]} 自動打卡")

        # 下班時段內拔掉手機但沒打下班卡 → 警告
        if self.was_connected and not conn and workday and done_in and not done_out \
                and hm >= self.cfg["out_from"]:
            self.alert("⚠ 還沒打下班卡！", "手機已拔掉，請直接在手機上打下班卡")
        for kind in ("in", "out"):
            done = done_in if kind == "in" else done_out
            t = st.get(kind + "_target", "")[11:]
            if not workday:
                txt = "今天不打卡"
            elif done:
                txt = f"✔ 已打卡 {st[kind][11:]}"
            else:
                txt = f"今天預定 {t}"
            self.plan_labels[kind].config(text=txt)

        # 打卡時段內手機沒接上 → 每 5 分鐘跳一次置頂提醒＋提示音，直到接上或時段結束
        if workday and not conn:
            for kind, done, k_from, k_to in (("in", done_in, "in_from", "in_to"),
                                             ("out", done_out, "out_from", "out_to")):
                if done or not (self.cfg[k_from] <= hm < self.cfg[k_to]):
                    continue
                # 提醒視窗還開著 → 不再開新的
                if self.warn_win is not None and self.warn_alive():
                    continue
                # 每個時段一天只提醒一次；按了「稍後提醒」才會 5 分鐘後再提醒
                snooze = self.snooze.get(kind)
                if st.get("warn_" + kind, "") == today:
                    if not snooze or now < snooze:
                        continue
                self.snooze.pop(kind, None)
                st["warn_" + kind] = today
                save_cfg(self.cfg)
                name = "上班" if kind == "in" else "下班"
                self.log(f"⚠ {name}打卡時段，手機沒有連接")
                self.warn(kind, f"⚠ 該打{name}卡了！",
                          f"手機沒有接上電腦，沒辦法自動打卡\n"
                          f"請現在接上手機（{self.cfg[k_to]} 前）\n或直接用手機打{name}卡")
        if conn and self.warn_win is not None:
            self.close_warn(self.warn_win)

        dropped = self.scrcpy_proc is not None and self.scrcpy_proc.poll() == 2   # 2 = 連線中斷（自己關視窗是 0）
        moved = self.scrcpy_alive() and self.scrcpy_serial != Phone.serial         # USB ↔ WiFi 換了
        if conn and not self.busy and not self.rec and (not self.was_connected or dropped or moved):
            if moved:
                self.scrcpy_proc.terminate()
                self.scrcpy_proc.wait(timeout=5)
            self.start_scrcpy()
        self.was_connected = conn

        if not conn or not workday or self.busy or self.rec:
            return

        if not done_in:
            if st["in_target"][11:] <= hm < self.cfg["in_to"]:
                self.punch("in")
            elif self.cfg["in_to"] <= hm < self.cfg["out_from"] \
                    and st.get("late_ask", "") != today:
                st["late_ask"] = today
                save_cfg(self.cfg)
                self.log("已超過上班打卡時間，沒有自動打卡（需要的話按「現在打卡」）")
        elif not done_out and hm >= st["out_target"][11:]:
            self.punch("out")

    def start_scrcpy(self, manual=False):
        if not manual and not self.cfg.get("auto_scrcpy", True):
            return
        if self.scrcpy_proc and self.scrcpy_proc.poll() is None:
            return
        if self.scrcpy_running():
            self.log("scrcpy 已經在執行，不重複開啟")
            return
        exe = os.path.join(os.path.dirname(self.cfg["adb_path"] or APP_DIR + os.sep), "scrcpy.exe")
        if not os.path.exists(exe):
            self.log("找不到 scrcpy.exe（要放在 adb.exe 同一個資料夾）")
            return
        try:
            env = dict(os.environ)
            env["ADB"] = self.cfg["adb_path"]           # scrcpy 也用同一個 adb，避免版本不同互相斷線
            icon = resource("line.png")
            if os.path.exists(icon):
                env["SCRCPY_ICON_PATH"] = icon          # scrcpy 視窗改用 LINE 圖示
            self.scrcpy_proc = subprocess.Popen(
                [exe, "--turn-screen-off", "--stay-awake", "--window-title", SCRCPY_TITLE,
                 "--window-height", str(self.cfg.get("scrcpy_height") or 720)]
                + ([f"--serial={Phone.serial}"] if Phone.serial else [])
                # WiFi 偶爾斷線時不能順便關手機，否則會鎖住；畫質降一點比較順
                + (["--video-bit-rate=4M", "--max-fps=30"] if ":" in Phone.serial else ["--power-off-on-close"])
                + (["--keyboard=uhid"] if self.cfg.get("hw_keyboard", True) else []),
                cwd=os.path.dirname(exe), env=env, creationflags=NO_WIN)
            self.scrcpy_serial = Phone.serial
            self.log("已自動開啟 scrcpy（手機會保持清醒）")
        except Exception as e:
            self.log(f"開啟 scrcpy 失敗：{e}")

    @staticmethod
    def scrcpy_running():
        """小幫手的投影視窗是不是已經開著（其他程式開的 scrcpy 不算）"""
        if os.name != "nt":
            return False
        import ctypes
        return bool(ctypes.windll.user32.FindWindowW(None, SCRCPY_TITLE))

    def on_close(self):
        try:
            if self.scrcpy_alive():
                self.scrcpy_proc.terminate()
            else:                                  # 只關小幫手的投影視窗，不動其他程式開的 scrcpy
                subprocess.run(["taskkill", "/F", "/FI", "IMAGENAME eq scrcpy.exe",
                                "/FI", f"WINDOWTITLE eq {SCRCPY_TITLE}"],
                               capture_output=True, creationflags=NO_WIN)
        except Exception:
            pass
        try:
            phone = Phone(self.cfg["adb_path"], self.log)
            if not phone.others_online(self.cfg.get("wifi_addr", "")):
                phone.run("kill-server", timeout=10)
        except Exception:
            pass
        self.root.destroy()

    @staticmethod
    def rand_time(a, b):
        h1, m1 = map(int, a.split(":"))
        h2, m2 = map(int, b.split(":"))
        lo, hi = h1 * 60 + m1, h2 * 60 + m2
        t = random.randint(lo, max(lo, hi - 1))
        return f"{t // 60:02d}:{t % 60:02d}"

    # ----- 打卡 -----
    def clear_log(self):
        self.logbox.config(state="normal")
        self.logbox.delete("1.0", "end")
        self.logbox.config(state="disabled")

    def punch_now(self):
        """手動打卡：下班區間開始後算下班；之前沒打過上班卡算上班；
        其他（例如早上打過又再打）只打卡，不影響今天下班的自動打卡"""
        now = datetime.now()
        if now.strftime("%H:%M") >= self.cfg["out_from"]:
            kind = "out"
        elif self.cfg["state"]["in"][:10] != now.strftime("%Y-%m-%d"):
            kind = "in"
        else:
            kind = "extra"
        self.punch(kind, manual=True)

    def stop_punch(self):
        if self.busy:
            self.stop_evt.set()
            self.log("■ 停止中…")
        else:
            self.log("目前沒有在打卡")

    def punch(self, kind, manual=False):
        if self.busy:
            return
        if self.rec:
            self.log("錄製進行中，請先停止錄製再打卡")
            return
        self.busy = True
        self.stop_evt.clear()
        name = {"in": "上班", "out": "下班"}.get(kind, "臨時")

        def work():
            phone = Phone(self.cfg["adb_path"], self.log, self.stop_evt)
            try:
                if not phone.connected(self.cfg.get("wifi_addr", "") if self.cfg.get("wifi") else ""):
                    raise RuntimeError("手機沒有連接")
                self.log(f"開始{name}打卡…")
                phone.wake()
                if phone.locked():
                    time.sleep(1.5)
                    if phone.locked():
                        raise RuntimeError("手機在鎖定畫面，無法自動解鎖（請保持 scrcpy 開著，或先解鎖手機）")
                try:                                   # 先看定位狀況，只提示、不阻擋打卡
                    good, text = judge_location(*phone.location(), self.office())
                    self.log(("  定位正常：" if good else "  ⚠ 定位：") + text)
                except Stopped:
                    raise
                except Exception:
                    pass
                for attempt in range(1, 4):
                    try:
                        phone.run_steps(self.cfg["steps"], self.cfg["account_id"])
                        break
                    except RetryNeeded as e:
                        if getattr(phone, "committed", False) or attempt == 3:
                            raise RuntimeError(str(e))
                        if self.stop_evt.is_set():
                            raise Stopped()
                        self.log(f"  ⟳ {e}，關掉頁面從「開啟」重跑（第 {attempt + 1} 次）")
                        for _ in range(2):
                            phone.run("shell", "input", "keyevent", "KEYCODE_BACK")
                            time.sleep(1)
                        time.sleep(2)
                time.sleep(2)
                now = datetime.now()
                self.write_log(f"[系統狀態] ✅ 打卡完成！({now:%Y/%m/%d %H:%M})")
                if kind in ("in", "out"):
                    self.cfg["state"][kind] = now.strftime("%Y-%m-%d %H:%M")
                    save_cfg(self.cfg)
                self.log(f"✅ {name}打卡完成 {now:%H:%M}")
            except Stopped:
                self.log("■ 已停止打卡")
            except Exception as e:
                self.log(f"❌ {name}打卡失敗：{e}")
                try:
                    phone.screenshot(os.path.join(APP_DIR, "最後一次失敗畫面.png"))
                    self.log("  已存「最後一次失敗畫面.png」方便查原因")
                except Exception:
                    pass
                self.write_log(f"[系統狀態] ❌ {name}打卡失敗！({datetime.now():%Y/%m/%d %H:%M}) {e}")
                reason = f"{e}\n請直接在手機上打卡"
                self.root.after(0, lambda: self.alert(f"❌ {name}打卡失敗", reason))
            finally:
                self.busy = False

        threading.Thread(target=work, daemon=True).start()

    def ask_late(self):
        win = tk.Toplevel(self.root)
        win.title("還沒打上班卡")
        win.attributes("-topmost", True)
        win.geometry("440x260")
        tk.Label(win, text="今天還沒打上班卡", font=("Microsoft JhengHei UI", 20, "bold")).pack(pady=(24, 6))
        tk.Label(win, text="已超過自動打卡時間，要現在打嗎？").pack()
        tk.Button(win, text="現在打上班卡", font=("Microsoft JhengHei UI", 18, "bold"),
                  bg="#d8f0d8", width=12,
                  command=lambda: (win.destroy(), self.punch("in"))).pack(pady=12)
        tk.Button(win, text="不用（今天請假等）", command=win.destroy).pack()

    def warn(self, kind, title, msg):
        """重要提醒：置頂、搶焦點、發出提示音；同時只留一個視窗"""
        if self.warn_win is not None and self.warn_alive():
            self.warn_win.lift()
            return
        win = tk.Toplevel(self.root)
        self.warn_win = win
        win.title(title)
        win.attributes("-topmost", True)
        win.geometry("520x260")
        win.configure(bg="#fff3cd")
        tk.Label(win, text=title, bg="#fff3cd", fg="#b00020",
                 font=("Microsoft JhengHei UI", 22, "bold")).pack(pady=(24, 8))
        tk.Label(win, text=msg, bg="#fff3cd", font=("Microsoft JhengHei UI", 14),
                 justify="center").pack()
        bf = tk.Frame(win, bg="#fff3cd")
        bf.pack(pady=16)
        tk.Button(bf, text="✔ 我已打卡", width=12, bg="#d8f0d8",
                  font=("Microsoft JhengHei UI", 14, "bold"),
                  command=lambda: self.mark_done(kind, win)).pack(side="left", padx=8)
        tk.Button(bf, text="稍後提醒（5 分鐘）", width=16,
                  command=lambda: self.snooze_warn(kind, win)).pack(side="left", padx=8)
        win.protocol("WM_DELETE_WINDOW", lambda: self.close_warn(win))
        win.lift()
        win.focus_force()
        try:
            import winsound
            for _ in range(3):
                winsound.MessageBeep(winsound.MB_ICONEXCLAMATION)
                time.sleep(0.4)
        except Exception:
            self.root.bell()

    def warn_alive(self):
        try:
            return bool(self.warn_win.winfo_exists())
        except Exception:
            return False

    def close_warn(self, win):
        try:
            win.destroy()
        except Exception:
            pass
        self.warn_win = None

    def snooze_warn(self, kind, win):
        self.snooze[kind] = datetime.now() + timedelta(minutes=5)
        self.log("  5 分鐘後再提醒")
        self.close_warn(win)

    def mark_done(self, kind, win=None):
        """使用者已經自己用手機打卡：記下來，這個時段不再提醒"""
        now = datetime.now()
        self.cfg["state"][kind] = now.strftime("%Y-%m-%d %H:%M")
        save_cfg(self.cfg)
        name = "上班" if kind == "in" else "下班"
        self.write_log(f"[系統狀態] ✅ 打卡完成！({now:%Y/%m/%d %H:%M}) 手機手動")
        self.log(f"✔ 已標記{name}卡（手機手動打卡），不再提醒")
        if win:
            self.close_warn(win)

    def alert(self, title, msg):
        win = tk.Toplevel(self.root)
        win.title(title)
        win.attributes("-topmost", True)
        win.geometry("440x200")
        tk.Label(win, text=title, font=("Microsoft JhengHei UI", 18, "bold")).pack(pady=(24, 8))
        tk.Label(win, text=msg, font=("Microsoft JhengHei UI", 13)).pack()
        tk.Button(win, text="知道了", width=10, command=win.destroy).pack(pady=16)


def single_instance():
    """防止重複執行：已經有一個在跑，就把它叫到最前面，自己結束"""
    if os.name != "nt":
        return True
    import ctypes
    k32, u32 = ctypes.windll.kernel32, ctypes.windll.user32
    global _mutex
    _mutex = k32.CreateMutexW(None, False, "Global\\LineAutoPunch_SingleInstance")
    if k32.GetLastError() != 183:          # 183 = ERROR_ALREADY_EXISTS
        return True
    hwnd = u32.FindWindowW(None, f"LINE 自動打卡小幫手 v{APP_VERSION}")
    if hwnd:
        u32.ShowWindow(hwnd, 9)            # SW_RESTORE
        u32.SetForegroundWindow(hwnd)
    else:
        u32.MessageBoxW(None, "LINE 自動打卡小幫手已經在執行中。\n請看工作列或右下角。",
                        "已經在執行", 0x40 | 0x40000)
    return False


if __name__ == "__main__":
    if not single_instance():
        sys.exit(0)
    root = tk.Tk()
    App(root)
    root.mainloop()
