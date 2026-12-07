"""
Hanu's Sols Radar — Sol's RNG 상인·날씨 디스코드 알리미 (화면 없이 백그라운드 동작)

상인: %LOCALAPPDATA%\\Roblox\\rbx-storage.db (로블록스 캐시, 읽기 전용)
  상인이 나타나면 로블록스가 그 상인 애니메이션 파일을 읽고, 캐시의 atime(마지막 사용 시각)이 바뀐다.
  식별값은 오픈소스 MMacro(GPL-3.0) merchant_cache.py 참고.
날씨: 로그 파일의 [BloxstrapRPC] 줄 largeImage.hoverText
서버: 내 브섭 = 내 링크로 알림 / 공섭 = [공섭] + 그 서버 링크 / 남의 브섭·따라 들어간 서버 = 알림 안 함
  들어왔을 때 이미 있던 상인·날씨 = 알림 안 함
  브섭 알림은 '내 서버로 접속' 버튼이나 내 링크로 들어간 서버에서만 (따라 들어간 남의 서버 X)
판매 목록 (상인별 선택, 기본 꺼짐)
  Merchant Teleporter -> E -> Open Shop -> 캡처 -> 상점 닫기 -> OCR 로 아이템 이름 정리 -> 웹훅
  버튼 위치는 MMacro gui_points.json(GPL-3.0)의 화면 크기별 좌표로 자동 계산, 필요하면 직접 기록.

License: GPL-3.0
"""
import ctypes
import glob
import json
import os
import re
import sqlite3
import sys
import threading
import time
from datetime import datetime, timezone
from urllib.request import pathname2url

try:
    import requests
except ImportError:          # pyw 를 부품이 안 깔린 파이썬으로 열었을 때 -> 시작할 때 자동 설치 (ensure_packages)
    requests = None

APP_NAME = "Hanu's Sols Radar"
APP_VERSION = "1.0.1"
IS_WIN = sys.platform == "win32"
LOCAL = os.environ.get("LOCALAPPDATA") or os.path.expanduser(r"~\AppData\Local")

if IS_WIN:
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
    except Exception:
        try:
            ctypes.windll.user32.SetProcessDPIAware()
        except Exception:
            pass

if getattr(sys, "frozen", False):
    BASE_DIR = os.path.dirname(sys.executable)
else:
    BASE_DIR = os.path.dirname(os.path.abspath(__file__))


def _writable(d):
    try:
        test = os.path.join(d, ".hanus_write_test")
        with open(test, "w") as f:
            f.write("ok")
        os.remove(test)
        return True
    except OSError:
        return False


# 설정·기록 파일 위치: 프로그램 옆 (쓸 수 없는 폴더면 %APPDATA%\HanusSolsRadar)
DATA_DIR = BASE_DIR
if not _writable(BASE_DIR):
    DATA_DIR = os.path.join(os.environ.get("APPDATA") or os.path.expanduser("~"), "HanusSolsRadar")
    os.makedirs(DATA_DIR, exist_ok=True)
CONFIG_PATH = os.path.join(DATA_DIR, "merchant_alert_config.json")
_config_lock = threading.Lock()

# ---------------- 머천트 정의 ----------------
MERCHANTS = {
    "Jester": {"emoji": "🃏", "color": 0x9B59FF},
    "Rin": {"emoji": "🌸", "color": 0xFF8C00},
    "Mari": {"emoji": "🧺", "color": 0xFFD700},
}
ADDRESSES = {"Mari": {"e19e08c3454fe2d8fac8d447434a7c16"},
             "Jester": {"7a41a0002e8294562cd0ac3048386152"},
             "Rin": {"6a3e15a8e4d909486bc445bdb8fe4996"}}
FILE_KEYS = {"Mari": {"3322c570efc137a477a1e2f04bb39fe7"},
             "Jester": {"1fc3405b9963491cf03fd7b5f89b801b"},
             "Rin": {"25f70ebc3654f26af69047a7d941c859"}}
ALL_KEYS = {k for ks in FILE_KEYS.values() for k in ks}
ADDRESS_RE = re.compile(rb"/(?:v\d+/)?sc\d+/([0-9a-f]{32})")

TAG_RE = re.compile(r"<[^>]+>")
# 시스템 메시지는 "Text:" 바로 뒤에 [Merchant] 가 온다 (플레이어 채팅은 "Text: 닉네임: ..." 이라 걸러짐)
CHAT_MERCHANT_RE = re.compile(r"Text:\s*\[Merchant\]:\s*(Mari|Jester|Rin)\s+has arrived", re.I)
LOOSE_MERCHANT_RE = re.compile(r"^[^:]*\[Merchant\]:\s*(Mari|Jester|Rin)\s+has arrived", re.I)


# ---------------- 날씨 정의 (이름: 색, 기본 알림, 기본 @everyone) ----------------
BIOMES = {
    "NORMAL": (0xB5BAC1, False, False),
    "WINDY": (0x9ED9FF, False, False),
    "RAINY": (0x4A7BD0, False, False),
    "SNOWY": (0xDCEBFF, False, False),
    "SAND STORM": (0xE0A85A, False, False),
    "HELL": (0xC0392B, True, False),
    "STARFALL": (0x6C7BFF, True, False),
    "CORRUPTION": (0x8E44AD, True, False),
    "NULL": (0x6B6B6B, True, False),
    "HEAVEN": (0xFFE89A, True, False),
    "LOST FOREST": (0x2E8B57, True, False),
    "GLITCHED": (0x3BE37A, True, True),
    "DREAMSPACE": (0xE86AF0, True, True),
    "CYBERSPACE": (0x2FD3FF, True, True),
    "SINGULARITY": (0x4B1E8C, True, True),
    "THE RADIANT FOREST": (0xFFF1A8, True, True),
    "GRAVEYARD": (0x5E6B5A, True, False),
    "PUMPKIN MOON": (0xFF7A1A, True, False),
    "BLOOD RAIN": (0x8B0A1A, True, False),
    "うっせぇわ": (0xFF2336, True, False),
    "唱": (0xFFB226, True, False),
    "踊": (0x2DD5FF, True, False),
    "ビバリウム": (0x99D2EB, True, False),
    "モンストロ": (0xD742FF, True, False),
}

# ---------------- 상점 캡처: 기록할 위치 ----------------
SHOP_STEPS = [
    ("inventory", "인벤토리 열기 버튼", True),
    ("items_tab", "인벤토리의 Items(아이템) 탭  (없으면 건너뛰기)", False),
    ("search", "아이템 검색창", True),
    ("result", "검색 결과 첫 번째 칸 (Merchant Teleporter)", True),
    ("use", "Use(사용) 버튼", True),
    ("inv_close", "인벤토리 닫기(X) 버튼", True),
    ("dialog_skip", "상인 대화 글자 위 (대화 넘기기 클릭 위치)", False),
    ("open_shop", "대화 선택지의 'Open Shop' 버튼", True),
    ("shop_close", "상점 닫기 버튼", True),
]

DEFAULT_CONFIG = {
    "webhook_url": "",
    "weather_webhook_url": "",
    "roblox_name": "",
    "server_link": "",
    "merchants": {"Jester": {"alert": True, "ping": True},
                  "Rin": {"alert": True, "ping": True},
                  "Mari": {"alert": True, "ping": False}},
    "biomes": {b: {"alert": a, "ping": p} for b, (_, a, p) in BIOMES.items()},
    "ping_count": 3,
    "ping_delay_sec": 1.5,
    "repeat_sec": 240,
    "poll_sec": 1.0,
    "fancy": True,              # 미소녀 모드 (배경 그림 · 핑크 테마)
    "shop": {
        "merchants": {"Jester": False, "Rin": False, "Mari": False},   # 판매 목록 전송 (머천트별)
        "points": {},
        "speed": 1.0,
        "search_text": "merchant teleporter",
        "pause_key": "",
        "resume_key": "",
    },
}


def load_config():
    cfg = json.loads(json.dumps(DEFAULT_CONFIG))
    try:
        with open(CONFIG_PATH, encoding="utf-8") as f:
            saved = json.load(f)
        for k, v in saved.items():
            if k in ("merchants", "biomes") and isinstance(v, dict):
                for name, opt in v.items():
                    if isinstance(opt, dict):
                        cfg[k].setdefault(name, {}).update(opt)
            elif k == "shop" and isinstance(v, dict):
                for sk, sv in v.items():
                    if sk == "merchants" and isinstance(sv, dict):
                        cfg["shop"]["merchants"].update(sv)
                    else:
                        cfg["shop"][sk] = sv
            elif k in cfg:
                cfg[k] = v
    except Exception:
        pass
    cfg["biomes"].pop("기타 (새 날씨)", None)
    for old in ("public_alerts", "own_codes", "own_jobs", "server_mode"):     # 예전 버전 설정
        cfg.pop(old, None)
    if cfg["shop"].pop("enabled", True) is False:      # 예전 설정: 전체 꺼짐이었으면 머천트별도 끔
        cfg["shop"]["merchants"] = {m: False for m in MERCHANTS}
    return cfg


def _write_config(text):
    tmp = CONFIG_PATH + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(text)
    os.replace(tmp, CONFIG_PATH)


def save_config(cfg):
    """임시 파일에 쓴 뒤 바꿔치기 (저장 도중 꺼져도 설정이 깨지지 않게).
    켜져 있는 동안 프로그램 폴더가 지워지거나 옮겨졌으면 폴더를 다시 만들고,
    그래도 안 되면 %APPDATA%\\HanusSolsRadar 에 저장."""
    global DATA_DIR, CONFIG_PATH
    with _config_lock:
        text = json.dumps(cfg, ensure_ascii=False, indent=2)
        try:
            _write_config(text)
            return
        except OSError:
            pass
        try:
            os.makedirs(DATA_DIR, exist_ok=True)
            _write_config(text)
            return
        except OSError:
            pass
        DATA_DIR = os.path.join(os.environ.get("APPDATA") or os.path.expanduser("~"), "HanusSolsRadar")
        os.makedirs(DATA_DIR, exist_ok=True)
        CONFIG_PATH = os.path.join(DATA_DIR, "merchant_alert_config.json")
        _write_config(text)


# ================= 예전 버전이 넣은 채팅 로그 설정 지우기 =================
# v1.0~v1.2 는 채팅을 로그에 남기려고 FFlag 두 개를 넣었지만, 로블록스가 허용 목록에 없는 FFlag 라서
# "Denied local configuration" 으로 거부한다 (채팅 감지는 어느 PC 에서도 안 됨). 그래서 지운다.
OLD_FLAGS = {"FStringDebugLuaLogLevel": "trace", "FStringDebugLuaLogPattern": "ExpChat/mountClientApp"}


def roblox_version_dirs():
    roots = [os.path.join(LOCAL, "Roblox", "Versions"),
             os.path.join(os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)"), "Roblox", "Versions"),
             os.path.join(LOCAL, "Bloxstrap", "Versions"),
             os.path.join(LOCAL, "Fishstrap", "Versions")]
    out = []
    for r in roots:
        for exe in glob.glob(os.path.join(glob.escape(r), "*", "RobloxPlayerBeta.exe")):
            out.append(os.path.dirname(exe))
    return out


def remove_old_flags():
    """우리가 넣었던 두 값만 지움 (다른 설정은 그대로). 지운 파일 수 반환"""
    paths = [os.path.join(d, "ClientSettings", "ClientAppSettings.json") for d in roblox_version_dirs()]
    for name in ("Bloxstrap", "Fishstrap"):
        paths.append(os.path.join(LOCAL, name, "Modifications", "ClientSettings", "ClientAppSettings.json"))
    n = 0
    for p in paths:
        try:
            with open(p, encoding="utf-8-sig") as f:
                data = json.load(f)
            if not isinstance(data, dict) or not any(data.get(k) == v for k, v in OLD_FLAGS.items()):
                continue
            for k, v in OLD_FLAGS.items():
                if data.get(k) == v:
                    del data[k]
            with open(p, "w", encoding="utf-8") as f:
                json.dump(data, f, indent=2)
            n += 1
        except Exception:
            pass
    return n


# ================= 내 비공개 서버 확인 (로블록스 실행 정보) =================
# 비공개 서버 링크로 로블록스가 켜지면 실행 정보(명령줄)에 서버 코드가 들어 있다.
#   웹 링크: ...PlaceLauncher.ashx?request=RequestPrivateGame&placeId=..&linkCode=<코드>
#   앱 링크: roblox://navigation/share_links?code=<공유코드>&type=Server
# 코드 값만 꺼내서 해시로 비교한다 (명령줄 전체나 로그인 정보는 저장·기록하지 않음).
CODE_RES = [("L", re.compile(r"(?i)(?:privateServerLinkCode|linkCode)=([A-Za-z0-9_-]{6,})")),
            ("A", re.compile(r"(?i)(?:accessCode|reservedServerAccessCode)=([0-9a-f]{8}-[0-9a-f-]{27})")),
            ("S", re.compile(r"(?i)share_links\?code=([A-Za-z0-9_-]{6,})")),
            ("S", re.compile(r"(?i)/share\?code=([A-Za-z0-9_-]{6,})"))]


def _code_hash(kind, code):
    import hashlib
    return hashlib.sha256(f"{kind}:{code.lower() if kind == 'A' else code}".encode()).hexdigest()[:24]


def _unquote(text):
    from urllib.parse import unquote
    for _ in range(3):
        text = unquote(text)
    return text


def _roblox_cmdlines():
    """[(create_time, cmdline)] — psutil, 없으면 윈도우 기본 기능(PowerShell)으로"""
    out = []
    try:
        import psutil
        for p in psutil.process_iter(["name", "create_time"]):
            try:
                if (p.info["name"] or "").lower() == "robloxplayerbeta.exe":
                    out.append((p.info["create_time"], " ".join(p.cmdline())))
            except Exception:
                continue
        return out, "psutil"
    except ImportError:
        pass
    if not IS_WIN:
        return [], "없음"
    import subprocess
    ps = ("Get-CimInstance Win32_Process -Filter \"Name='RobloxPlayerBeta.exe'\" | "
          "ForEach-Object { ([DateTimeOffset]$_.CreationDate).ToUnixTimeSeconds().ToString() + \"`t\" + $_.CommandLine }")
    try:
        r = subprocess.run(["powershell", "-NoProfile", "-Command", ps], capture_output=True, text=True,
                           timeout=15, creationflags=0x08000000)       # CREATE_NO_WINDOW
        for line in r.stdout.splitlines():
            t, _, cmd = line.partition("\t")
            if cmd:
                out.append((float(t), cmd))
    except Exception:
        pass
    return out, "powershell"


def link_codes(text):
    """링크/실행 정보 속 비공개 서버 코드 (공유 코드·링크 코드·접속 코드) -> 해시 집합"""
    text = _unquote(text or "")
    return {_code_hash(kind, c) for kind, rx in CODE_RES for c in rx.findall(text)}


SPECIFIC_REF_RE = re.compile(r"(?i)server|job|follow|friend|profile|user")
FOLLOW_RE = re.compile(r"(?i)RequestGameJob|RequestFollowUser|gameInstanceId=|[?&]gameId=")


def roblox_launch(near_ts=None):
    """로그 파일이 시작된 시각에 가장 가까운 로블록스의 실행 정보 -> (명령줄 문자열 또는 None, 설명)"""
    procs, how = _roblox_cmdlines()
    if not procs:
        return None, "로블록스 실행 정보를 못 읽음" + (" (psutil 없음)" if how != "psutil" else "")
    return _unquote(min(procs, key=lambda p: abs(p[0] - near_ts) if near_ts else 0)[1]), ""


def deep_link(link):
    """공유 링크 -> 로블록스를 바로 여는 주소 (브라우저를 거치지 않음)"""
    m = re.search(r"(?i)/share\?code=([A-Za-z0-9_-]{6,})", link or "")
    if m and "type=server" in link.lower():
        return f"roblox://navigation/share_links?code={m.group(1)}&type=Server"
    return None


def log_start_ts(path):
    """로그 파일 이름의 시작 시각 (…_20261206T132456Z_Player_…)"""
    m = re.search(r"_(\d{8}T\d{6})Z_", os.path.basename(path))
    if not m:
        return None
    return datetime.strptime(m.group(1), "%Y%m%dT%H%M%S").replace(tzinfo=timezone.utc).timestamp()


# ================= 캐시 DB (머천트, 읽기 전용) =================
def _changed(path):
    try:
        return max(os.path.getmtime(p) for p in (path, path + "-wal") if os.path.exists(p))
    except (OSError, ValueError):
        return 0


def find_db():
    found = [os.path.join(LOCAL, "Roblox", "rbx-storage.db")]
    store = os.path.join(glob.escape(os.path.join(LOCAL, "Packages")), "ROBLOXCORPORATION.ROBLOX*")
    for sub in (("LocalCache", "Local", "Roblox"), ("LocalState",)):
        found += glob.glob(os.path.join(store, *sub, "rbx-storage.db"))
    found = [p for p in found if os.path.isfile(p)]
    return max(found, key=_changed) if found else None


def _connect(path):
    return sqlite3.connect("file:%s?mode=ro" % pathname2url(path), uri=True, timeout=5)


def read_keys(path):
    con = _connect(path)
    try:
        ids = [bytes.fromhex(k) for k in sorted(ALL_KEYS)]
        rows = con.execute("SELECT id, atime FROM files WHERE id IN (%s)" % ",".join("?" * len(ids)), ids)
        return {k.hex(): atime for k, atime in rows}
    finally:
        con.close()


def touched_addresses(path, since_ms):
    con = _connect(path)
    try:
        out = []
        for content, atime in con.execute(
                "SELECT content, atime FROM files WHERE +category = 11 AND atime > ?", (int(since_ms),)):
            if content:
                m = ADDRESS_RE.search(content)
                if m:
                    out.append((m.group(1).decode(), atime))
        return out
    finally:
        con.close()


class MerchantCacheTracker:
    def __init__(self, path):
        self.path = path
        self.since = int(time.time() * 1000)
        self.last_read = {}

    def poll(self):
        came = set()
        for address, atime in touched_addresses(self.path, self.since):
            self.since = max(self.since, atime)
            came.update(n for n, a in ADDRESSES.items() if address in a)
        for key, atime in read_keys(self.path).items():
            if key in self.last_read and atime > self.last_read[key]:
                came.update(n for n, ks in FILE_KEYS.items() if key in ks)
            self.last_read[key] = atime
        return came


# ================= 로그 (날씨 + 채팅 머천트) =================
LOG_DIRS = [os.path.join(LOCAL, "Roblox", "logs")]
RPC_MARK = "[BloxstrapRPC]"


def _mtime(p):
    try:
        return os.path.getmtime(p)
    except OSError:          # 로블록스가 오래된 로그를 지우는 중
        return -1


def newest_player_log():
    files = []
    for d in LOG_DIRS:
        files += [p for p in glob.glob(os.path.join(glob.escape(d), "*.log"))
                  if "CrashHandler" not in os.path.basename(p)]
    best = max(files, key=_mtime) if files else None
    return best if best and _mtime(best) >= 0 else None


def biome_from_line(line):
    i = line.find(RPC_MARK)
    if i < 0:
        return None
    try:
        data = json.loads(line[i + len(RPC_MARK):].strip()).get("data") or {}
        name = (data.get("largeImage") or {}).get("hoverText")
        return name.strip() if isinstance(name, str) and name.strip() else None
    except (ValueError, AttributeError):
        return None


def merchant_from_line(line):
    if "[Merchant]" not in line and "[merchant]" not in line.lower():
        return None
    clean = TAG_RE.sub("", line)
    if "Text:" in clean:
        m = CHAT_MERCHANT_RE.search(clean)
    else:  # 혹시 형식이 다르면: 줄 앞부분에 다른 이름 없이 바로 [Merchant] 인 경우만
        m = LOOSE_MERCHANT_RE.search(clean.split("]", 1)[-1] if clean.startswith("20") else clean)
    return m.group(1).capitalize() if m else None


JOIN_RE = re.compile(r"! Joining game '([0-9a-f-]{36})' place (\d+)")
REFERRAL_RE = re.compile(r"game_join_loadtime:.*referral_page:([A-Za-z]*)")
# 들어왔을 때 이미 와 있던 상인 판단: 게임 로딩이 끝난 뒤(첫 [BloxstrapRPC] 줄, 실제 로그 기준 입장 후 7~26초)
# 이 시간(초) 안에 캐시로 잡히면 '이미 있던 상인'. 로딩 신호가 없으면 입장 후 PRESENT_NO_RPC 초까지.
PRESENT_AFTER_LOAD = 20
PRESENT_NO_RPC = 60


class LogTracker:
    """가장 최근 Player 로그를 따라 읽음.
    poll() -> (날씨 이벤트, 상인 이벤트, 새로 연 파일)
    이벤트 = dict(name, kind, job, place, mine, followed, in_private)

    kind:         "start" = 지금 막 시작/도착, "present" = 들어왔을 때 이미 와 있음 (알림 안 함)
    mine:         내 서버로 확인된 접속 -- '내 서버로 접속' 버튼으로 들어갔거나, 로블록스가 내 링크로 켜짐.
                  게임 안 서버 이동(텔레포트)은 이어받고, 다른 길로 새 서버에 들어가면 풀림.
    followed:     특정 서버를 골라서 들어감 (서버 링크·서버 목록·친구 따라가기) = 남의 서버일 수 있음
    in_private:   비공개 서버로 들어옴 (referral_page 로 확실히 알 수 있음). 게임 안 서버 이동은 이어받음
                  -- 게임이 브섭에서 공섭으로 옮기는 일은 없음
    """

    BUTTON_SEC = 120                    # '내 서버로 접속'을 누른 뒤 이 시간 안의 첫 입장 = 내 서버

    def __init__(self, get_link=lambda: ""):
        self.get_link = get_link        # -> 입력한 내 브섭 링크
        self.path, self.pos, self.buf, self.current = None, 0, "", None
        self.job = self.place = None
        self.pending = (None, None)
        self.mine = self.followed = self.private_join = False
        self.in_private = False         # 비공개 서버에 있음 (게임 안 이동은 이어받음)
        self.left = False               # 마지막 입장 뒤 게임에서 나감 (다음 입장이 텔레포트가 아님)
        self.how = ""                   # 이번 접속을 어떻게 판단했는지 (상태 확인용)
        self.joins_in_file = 0
        self.join_ts = 0.0
        self.loaded_ts = 0.0            # 입장 뒤 게임 로딩이 끝난 시각 (첫 RPC 줄)
        self.fresh_biome = False
        self.button_ts = 0.0

    @property
    def in_game(self):
        return self.job is not None

    def state(self):
        return (self.in_game, self.mine, self.followed, self.private_join, self.in_private)

    def expect_mine(self):
        """'내 서버로 접속' 버튼을 누름"""
        self.button_ts = time.time()

    def _by_button(self, live):
        if not self.button_ts:
            return False
        fresh = live or (log_start_ts(self.path) or 0) >= self.button_ts - 5
        if not fresh:
            return False
        hit = time.time() - self.button_ts < self.BUTTON_SEC
        self.button_ts = 0.0            # 버튼 뒤 첫 입장 한 번에만 적용
        return hit

    def snapshot(self, kind):
        return {"kind": kind, "job": self.job, "place": self.place, "mine": self.mine,
                "followed": self.followed, "in_private": self.in_private}

    def _join(self, ref, live):
        job, place = self.pending
        ref = ref or ""
        button = self._by_button(live)
        # 게임 안 서버 이동(텔레포트) = referral 이 비어 있고, 그 전에 게임에서 나간 기록(returnToLuaApp)이 없음.
        # 게임에서 나간 뒤 referral 없이 들어간 건 앱에서 친구 따라가기 등으로 들어간 것 (실제 로그로 확인)
        teleport = not ref and self.joins_in_file > 0 and not self.left
        self.left = False
        private = "private" in ref.lower()
        # 특정 서버를 골라 들어감 (서버 목록·서버 링크·친구 따라가기) = 누구 서버인지 모름
        specific = (not private and bool(SPECIFIC_REF_RE.search(ref))) or (not ref and not teleport)
        if teleport:
            pass                             # 이전 판단(내 브섭 / 공섭 / 남의 서버)을 그대로 이어받음
        elif self.joins_in_file == 0:        # 로블록스를 켜면서 들어온 서버 -> 실행 정보로 어떻게 켰는지 확인
            self.private_join = self.in_private = private
            cmd, note = roblox_launch(log_start_ts(self.path))
            if button:
                self.mine, self.followed, self.how = True, False, "‘내 서버로 접속’으로 들어옴"
            elif cmd is None:
                self.mine, self.followed, self.how = False, specific, note
            else:
                mine_codes = link_codes(self.get_link())
                self.mine = bool(mine_codes & link_codes(cmd))
                self.followed = not self.mine and bool(specific or FOLLOW_RE.search(cmd) or link_codes(cmd))
                self.how = ("내 링크로 켜짐" if self.mine else
                            "다른 서버 링크로 켜짐" if self.followed else "링크 없이 켜짐")
        elif button:                         # 로블록스가 켜진 채로 버튼으로 내 서버에 감
            self.private_join = self.in_private = private
            self.mine, self.followed, self.how = True, False, "‘내 서버로 접속’으로 들어옴"
        else:                                # 앱에서 다른 서버로 들어감 (홈 플레이·친구 따라가기·서버 목록 등)
            self.private_join = self.in_private = private
            self.mine, self.followed = False, private or specific
            self.how = "앱에서 " + ("다른 서버를 골라" if self.followed else "플레이로") + " 들어감"
        self.joins_in_file += 1
        self.job, self.place = job, place
        self.join_ts = time.time() if live else 0.0
        self.loaded_ts = 0.0
        self.fresh_biome = True

    def poll(self):
        latest = newest_player_log()
        if not latest:
            return [], [], None
        new_file = latest != self.path
        if new_file:  # 새 로그: 처음부터 읽어서 지금 상태만 파악 (알림 X)
            self.path, self.buf, self.pos = latest, "", 0
            self.current, self.job, self.place = None, None, None
            self.mine = self.followed = self.private_join = self.in_private = self.left = False
            self.joins_in_file, self.how = 0, ""
        size = os.path.getsize(self.path)
        if size < self.pos:
            self.pos = 0
        if size == self.pos:
            return [], [], (latest if new_file else None)
        with open(self.path, "rb") as f:
            f.seek(self.pos)
            data = f.read()
        self.pos += len(data)
        lines = (self.buf + data.decode("utf-8", errors="ignore")).split("\n")
        self.buf = lines.pop()
        live = not new_file
        biomes, merchants = [], []
        for line in lines:
            m = JOIN_RE.search(line)
            if m:
                self.pending = (m.group(1), m.group(2))
            m = REFERRAL_RE.search(line)
            if m:
                self._join(m.group(1), live)
            if "returnToLuaApp:" in line:      # 게임에서 나감
                self.job = None
                self.left = True
            if "[BloxstrapRPC]" in line and self.join_ts and not self.loaded_ts:
                self.loaded_ts = time.time()
            b = biome_from_line(line)
            if b:
                if self.current is not None and live and (b != self.current or self.fresh_biome):
                    # 들어온 직후 첫 날씨 = 이미 진행 중이던 날씨
                    biomes.append(dict(self.snapshot("present" if self.fresh_biome else "start"), name=b))
                self.current = b
                self.fresh_biome = False
            mer = merchant_from_line(line)
            if mer and live:
                merchants.append(dict(self.snapshot("start"), name=mer))
        return biomes, merchants, (latest if new_file else None)

    def cache_event(self, name):
        """캐시로 잡힌 상인: 들어온 직후면 '이미 와 있던 상인'"""
        now = time.time()
        if not self.join_ts:
            kind = "start"
        elif self.loaded_ts:
            kind = "present" if now - self.loaded_ts < PRESENT_AFTER_LOAD else "start"
        else:
            kind = "present" if now - self.join_ts < PRESENT_NO_RPC else "start"
        return dict(self.snapshot(kind), name=name)


# ================= 디스코드 =================
def post_webhook(url, payload, file_png=None):
    for _ in range(3):
        if file_png:
            r = requests.post(url, data={"payload_json": json.dumps(payload)},
                              files={"files[0]": ("shop.png", file_png, "image/png")}, timeout=20)
        else:
            r = requests.post(url, json=payload, timeout=10)
        if r.status_code == 429:
            time.sleep(float(r.json().get("retry_after", 1)))
            continue
        r.raise_for_status()
        return
    raise RuntimeError("Discord rate limit")


def public_link(ev):
    """공개 서버에 바로 들어가는 링크"""
    if ev and ev.get("job") and ev.get("place"):
        return f"https://www.roblox.com/games/start?placeId={ev['place']}&gameInstanceId={ev['job']}"
    return ""


def _fields(cfg, ev=None):
    fields = []
    if cfg["roblox_name"]:
        fields.append({"name": "계정", "value": cfg["roblox_name"], "inline": True})
    if ev and ev.get("server") == "public":
        link = public_link(ev)
        if link:
            fields.append({"name": "서버", "value": f"공개 서버 · [이 서버로 입장]({link})", "inline": True})
    elif cfg["server_link"]:
        fields.append({"name": "서버", "value": f"비공개 서버 · [바로 입장]({cfg['server_link']})", "inline": True})
    return fields


def send(cfg, url, title, desc, color, ping, log, ev=None):
    embed = {"title": title, "description": desc, "color": color, "fields": _fields(cfg, ev),
             "timestamp": datetime.now(timezone.utc).isoformat(), "footer": {"text": f"{APP_NAME} v{APP_VERSION}"}}
    n = max(1, int(cfg["ping_count"])) if ping else 1
    for i in range(n):
        payload = {"allowed_mentions": {"parse": ["everyone"] if ping else []}}
        if ping:
            payload["content"] = f"@everyone {title} ({i + 1}/{n})"
        if i == 0:
            payload["embeds"] = [embed]
        try:
            post_webhook(url, payload)
        except Exception as e:
            log(f"[웹훅 오류] {e}")
        if i < n - 1:
            time.sleep(cfg["ping_delay_sec"])


def _tag(ev):
    return "[공섭] " if ev and ev.get("server") == "public" else ""


def send_merchant(cfg, m, log, ev=None):
    info = MERCHANTS[m]
    if ev and ev.get("kind") == "present":
        desc = f"**{m}**가 이미 섬에 와 있어요. (들어왔을 때 와 있었음 · 곧 떠날 수 있어요)"
        title = f"{_tag(ev)}{info['emoji']} {m} 있음!"
    else:
        desc = f"**{m}**가 섬에 도착했어요. (약 3분간 머물러요)"
        title = f"{_tag(ev)}{info['emoji']} {m} 도착!"
    send(cfg, cfg["webhook_url"], title, desc, info["color"], cfg["merchants"][m]["ping"], log, ev)


def format_items(items):
    if items is None:
        return "목록 읽기 실패 — 사진을 확인하세요."
    if not items:
        return "아이템을 읽지 못했어요 — 사진을 확인하세요."
    lines = []
    for n, (name, sure) in enumerate(items, start=1):
        lines.append(f"`{n}.` **{name}**" if sure else f"`{n}.` {name} *(읽은 그대로)*")
    return "\n".join(lines)


def send_shop_image(cfg, m, png, log, items=None, ev=None):
    info = MERCHANTS[m]
    embed = {"title": f"{_tag(ev)}🛒 {m} 판매 목록", "color": info["color"],
             "description": format_items(items),
             "image": {"url": "attachment://shop.png"},
             "fields": _fields(cfg, ev),
             "timestamp": datetime.now(timezone.utc).isoformat(),
             "footer": {"text": f"{APP_NAME} v{APP_VERSION}"}}
    payload = {"allowed_mentions": {"parse": []}, "embeds": [embed]}
    try:
        post_webhook(cfg["webhook_url"], payload, file_png=png)
        log(f"{m} 판매 목록 전송 완료")
    except Exception as e:
        log(f"[웹훅 오류] {e}")


def send_test(cfg, url, what, log):
    """연결 확인용 테스트 메시지 (실제 알림처럼 보이지 않게, @everyone 없음)"""
    embed = {"title": "🧪 테스트 메시지",
             "description": f"**{what} 알림** 웹훅이 잘 연결됐어요!\n이건 테스트예요. 실제 {what} 알림이 아니에요.",
             "color": 0xB5BAC1, "fields": _fields(cfg),
             "timestamp": datetime.now(timezone.utc).isoformat(), "footer": {"text": f"{APP_NAME} v{APP_VERSION}"}}
    try:
        post_webhook(url, {"allowed_mentions": {"parse": []}, "embeds": [embed]})
        log(f"{what} 웹훅 테스트 메시지 보냄")
    except Exception as e:
        log(f"[웹훅 오류] {e}")


def send_biome(cfg, name, log, ev=None):
    if ev and ev.get("kind") == "present":
        title, desc = f"{_tag(ev)}🌦 {name} 진행 중!", f"들어간 서버의 날씨가 **{name}**이에요."
    else:
        title, desc = f"{_tag(ev)}🌦 {name} 시작!", f"날씨가 **{name}**(으)로 바뀌었어요."
    send(cfg, cfg["weather_webhook_url"], title, desc, BIOMES.get(name, (0x58B9FF,))[0],
         cfg["biomes"].get(name, {}).get("ping", False), log, ev)


# ================= 로블록스 창 / 입력 (윈도우 전용) =================
_U32 = None


def user32():
    """창 핸들(HWND)을 64비트로 제대로 주고받도록 타입을 지정한 user32"""
    global _U32
    if _U32 is None:
        from ctypes import wintypes
        u = ctypes.WinDLL("user32", use_last_error=True)
        H = wintypes.HWND
        u.GetForegroundWindow.restype = H
        u.GetForegroundWindow.argtypes = []
        for name in ("SetForegroundWindow", "IsIconic", "IsWindowVisible"):
            getattr(u, name).argtypes = [H]
            getattr(u, name).restype = wintypes.BOOL
        u.ShowWindow.argtypes, u.ShowWindow.restype = [H, ctypes.c_int], wintypes.BOOL
        u.GetWindowTextW.argtypes = [H, wintypes.LPWSTR, ctypes.c_int]
        u.GetClassNameW.argtypes = [H, wintypes.LPWSTR, ctypes.c_int]
        u.GetClientRect.argtypes = [H, ctypes.POINTER(wintypes.RECT)]
        u.ClientToScreen.argtypes = [H, ctypes.POINTER(wintypes.POINT)]
        u.GetCursorPos.argtypes = [ctypes.POINTER(wintypes.POINT)]
        u.VkKeyScanW.argtypes, u.VkKeyScanW.restype = [wintypes.WCHAR], ctypes.c_short
        u.MapVirtualKeyW.argtypes, u.MapVirtualKeyW.restype = [wintypes.UINT, wintypes.UINT], wintypes.UINT
        u.keybd_event.argtypes = [wintypes.BYTE, wintypes.BYTE, wintypes.DWORD, ctypes.c_size_t]
        u.EnumWindows.argtypes = [ctypes.c_void_p, wintypes.LPARAM]
        _U32 = u
    return _U32


class RobloxWindow:
    @staticmethod
    def find():
        if not IS_WIN:
            return None
        from ctypes import wintypes
        u = user32()
        found = []
        proto = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

        def cb(h, _):
            if u.IsWindowVisible(h):
                t = ctypes.create_unicode_buffer(256)
                u.GetWindowTextW(h, t, 256)
                c = ctypes.create_unicode_buffer(256)
                u.GetClassNameW(h, c, 256)
                if t.value == "Roblox" and c.value == "WINDOWSCLIENT":
                    found.append(h)
            return True

        callback = proto(cb)
        u.EnumWindows(ctypes.cast(callback, ctypes.c_void_p), 0)
        return found[0] if found else None

    @staticmethod
    def client_rect(h):
        from ctypes import wintypes
        r = wintypes.RECT()
        user32().GetClientRect(h, ctypes.byref(r))
        pt = wintypes.POINT(0, 0)
        user32().ClientToScreen(h, ctypes.byref(pt))
        return pt.x, pt.y, r.right - r.left, r.bottom - r.top

    @staticmethod
    def foreground():
        return user32().GetForegroundWindow() if IS_WIN else None

    @staticmethod
    def is_minimized(h):
        return bool(user32().IsIconic(h))

    @staticmethod
    def activate(h):
        u = user32()
        if u.IsIconic(h):
            u.ShowWindow(h, 9)  # SW_RESTORE
        u.keybd_event(0x12, 0, 0, 0)       # ALT 눌렀다 떼기: 포커스 뺏기 제한 우회
        u.SetForegroundWindow(h)
        u.keybd_event(0x12, 0, 2, 0)
        time.sleep(0.4)
        return u.GetForegroundWindow() == h

    @staticmethod
    def minimize(h):
        user32().ShowWindow(h, 6)  # SW_MINIMIZE

    @staticmethod
    def cursor():
        from ctypes import wintypes
        pt = wintypes.POINT()
        user32().GetCursorPos(ctypes.byref(pt))
        return pt.x, pt.y


# ================= 자동 위치 (MMacro gui_points.json 의 화면 크기별 버튼 좌표, GPL-3.0) =================
GUI_BOXES = json.loads(r'''{"2560x1440":{"mainInterfaceInventory":[10,653,64,64],"inventoryItemsTab":[1476,433,438,32],"inventorySearchContent":[1075,478,840,26],"inventoryInvItem[1,1]":[1063,570,137,137],"inventoryUseButton":[838,753,144,41],"inventoryInvClose":[1863,369,57,57],"dialogueSkipDialogue":[986,997,826,152],"dialogueChoicesFrame":[691,1223,1179,67],"dialogueChoice[1 of 2]":[691,1223,531,67],"merchantShopCloseButton":[2393,442,39,39],"merchantShopItem[1]":[1158,924,254,70],"merchantShopItem[2]":[1412,924,254,70],"merchantShopItem[3]":[1666,924,254,70],"merchantShopItem[4]":[1920,924,254,70],"merchantShopItem[5]":[2174,924,254,70]},"1920x1080":{"mainInterfaceInventory":[10,489,48,48],"inventoryItemsTab":[1107,325,329,24],"inventorySearchContent":[807,358,630,20],"inventoryInvItem[1,1]":[798,427,103,103],"inventoryUseButton":[629,565,108,31],"inventoryInvClose":[1397,277,43,43],"dialogueSkipDialogue":[739,748,619,114],"dialogueChoicesFrame":[518,918,884,50],"dialogueChoice[1 of 2]":[518,918,398,50],"merchantShopCloseButton":[1794,331,30,30],"merchantShopItem[1]":[869,692,191,53],"merchantShopItem[2]":[1060,692,191,53],"merchantShopItem[3]":[1251,692,191,53],"merchantShopItem[4]":[1442,692,191,53],"merchantShopItem[5]":[1633,692,191,53]},"1366x768":{"mainInterfaceInventory":[10,347,35,35],"inventoryItemsTab":[788,231,234,17],"inventorySearchContent":[574,255,449,14],"inventoryInvItem[1,1]":[568,304,73,73],"inventoryUseButton":[449,402,77,22],"inventoryInvClose":[995,197,30,30],"dialogueSkipDialogue":[527,532,441,82],"dialogueChoicesFrame":[369,653,629,36],"dialogueChoice[1 of 2]":[369,653,284,36],"merchantShopCloseButton":[1277,236,21,21],"merchantShopItem[1]":[618,493,136,38],"merchantShopItem[2]":[754,493,136,38],"merchantShopItem[3]":[890,493,136,38],"merchantShopItem[4]":[1026,493,136,38],"merchantShopItem[5]":[1162,493,136,38]},"2560x1369":{"mainInterfaceInventory":[10,617,64,64],"inventoryItemsTab":[1476,397,438,32],"inventorySearchContent":[1075,442,840,26],"inventoryInvItem[1,1]":[1063,534,137,137],"inventoryUseButton":[838,717,144,41],"inventoryInvClose":[1863,333,57,57],"dialogueSkipDialogue":[1001,948,785,145],"dialogueChoicesFrame":[720,1164,1121,63],"dialogueChoice[1 of 2]":[720,1164,505,63],"merchantShopCloseButton":[2393,406,39,39],"merchantShopItem[1]":[1158,888,254,70],"merchantShopItem[2]":[1412,888,254,70],"merchantShopItem[3]":[1666,888,254,70],"merchantShopItem[4]":[1920,888,254,70],"merchantShopItem[5]":[2174,888,254,70]},"1920x1009":{"mainInterfaceInventory":[10,454,48,48],"inventoryItemsTab":[1107,289,329,24],"inventorySearchContent":[807,322,630,20],"inventoryInvItem[1,1]":[798,391,103,103],"inventoryUseButton":[629,529,108,31],"inventoryInvClose":[1397,241,43,43],"dialogueSkipDialogue":[754,699,579,107],"dialogueChoicesFrame":[547,858,826,47],"dialogueChoice[1 of 2]":[547,858,372,47],"merchantShopCloseButton":[1794,296,30,30],"merchantShopItem[1]":[869,657,191,53],"merchantShopItem[2]":[1060,657,191,53],"merchantShopItem[3]":[1251,657,191,53],"merchantShopItem[4]":[1442,657,191,53],"merchantShopItem[5]":[1633,657,191,53]},"1366x697":{"mainInterfaceInventory":[10,312,35,35],"inventoryItemsTab":[788,195,234,17],"inventorySearchContent":[574,219,449,14],"inventoryInvItem[1,1]":[568,268,73,73],"inventoryUseButton":[449,366,77,22],"inventoryInvClose":[995,161,30,30],"dialogueSkipDialogue":[541,483,400,74],"dialogueChoicesFrame":[398,593,571,33],"dialogueChoice[1 of 2]":[398,593,257,33],"merchantShopCloseButton":[1277,200,21,21],"merchantShopItem[1]":[618,457,136,38],"merchantShopItem[2]":[754,457,136,38],"merchantShopItem[3]":[890,457,136,38],"merchantShopItem[4]":[1026,457,136,38],"merchantShopItem[5]":[1162,457,136,38]},"1536x864":{"mainInterfaceInventory":[10,391,39,39],"inventoryItemsTab":[886,259,263,19],"inventorySearchContent":[646,286,504,16],"inventoryInvItem[1,1]":[639,341,82,82],"inventoryUseButton":[503,451,86,25],"inventoryInvClose":[1118,221,34,34],"dialogueSkipDialogue":[591,599,496,92],"dialogueChoicesFrame":[414,735,708,40],"dialogueChoice[1 of 2]":[414,735,319,40],"merchantShopCloseButton":[1436,265,24,24],"merchantShopItem[1]":[696,554,153,42],"merchantShopItem[2]":[849,554,153,42],"merchantShopItem[3]":[1002,554,153,42],"merchantShopItem[4]":[1155,554,153,42],"merchantShopItem[5]":[1308,554,153,42]},"1280x720":{"mainInterfaceInventory":[9,323,35,35],"inventoryItemsTab":[738,216,219,16],"inventorySearchContent":[538,239,420,13],"inventoryInvItem[1,1]":[532,285,69,69],"inventoryUseButton":[420,376,72,21],"inventoryInvClose":[931,184,29,29],"dialogueSkipDialogue":[493,499,413,77],"dialogueChoicesFrame":[345,612,590,34],"dialogueChoice[1 of 2]":[345,612,266,34],"merchantShopCloseButton":[1196,221,20,20],"merchantShopItem[1]":[579,463,127,35],"merchantShopItem[2]":[706,463,127,35],"merchantShopItem[3]":[833,463,127,35],"merchantShopItem[4]":[960,463,127,35],"merchantShopItem[5]":[1087,463,127,35]},"2048x1152":{"mainInterfaceInventory":[10,521,52,52],"inventoryItemsTab":[1181,346,350,26],"inventorySearchContent":[860,382,672,21],"inventoryInvItem[1,1]":[851,455,109,109],"inventoryUseButton":[671,602,115,33],"inventoryInvClose":[1491,295,45,45],"dialogueSkipDialogue":[789,798,661,122],"dialogueChoicesFrame":[553,979,943,54],"dialogueChoice[1 of 2]":[553,979,425,54],"merchantShopCloseButton":[1914,353,32,32],"merchantShopItem[1]":[927,739,203,56],"merchantShopItem[2]":[1130,739,203,56],"merchantShopItem[3]":[1333,739,203,56],"merchantShopItem[4]":[1536,739,203,56],"merchantShopItem[5]":[1739,739,203,56]},"1707x960":{"mainInterfaceInventory":[10,434,43,43],"inventoryItemsTab":[984,289,293,22],"inventorySearchContent":[717,319,561,18],"inventoryInvItem[1,1]":[709,380,91,91],"inventoryUseButton":[560,503,96,28],"inventoryInvClose":[1243,246,38,38],"dialogueSkipDialogue":[658,665,551,102],"dialogueChoicesFrame":[461,816,786,45],"dialogueChoice[1 of 2]":[461,816,354,45],"merchantShopCloseButton":[1595,294,27,27],"merchantShopItem[1]":[772,616,170,47],"merchantShopItem[2]":[942,616,170,47],"merchantShopItem[3]":[1112,616,170,47],"merchantShopItem[4]":[1282,616,170,47],"merchantShopItem[5]":[1452,616,170,47]},"3840x2160":{"mainInterfaceInventory":[10,979,96,96],"inventoryItemsTab":[2215,648,656,48],"inventorySearchContent":[1613,715,1259,39],"inventoryInvItem[1,1]":[1596,852,205,205],"inventoryUseButton":[1257,1127,215,62],"inventoryInvClose":[2795,553,85,85],"dialogueSkipDialogue":[1478,1495,1238,228],"dialogueChoicesFrame":[1036,1835,1768,100],"dialogueChoice[1 of 2]":[1036,1835,796,100],"merchantShopCloseButton":[3589,663,59,59],"merchantShopItem[1]":[1738,1385,381,105],"merchantShopItem[2]":[2119,1385,381,105],"merchantShopItem[3]":[2500,1385,381,105],"merchantShopItem[4]":[2881,1385,381,105],"merchantShopItem[5]":[3262,1385,381,105]},"1920x1200":{"mainInterfaceInventory":[10,549,48,48],"inventoryItemsTab":[1107,385,329,24],"inventorySearchContent":[807,418,630,20],"inventoryInvItem[1,1]":[798,487,103,103],"inventoryUseButton":[629,625,108,31],"inventoryInvClose":[1397,337,43,43],"dialogueSkipDialogue":[720,829,672,124],"dialogueChoicesFrame":[480,1014,960,54],"dialogueChoice[1 of 2]":[480,1014,432,54],"merchantShopCloseButton":[1794,391,30,30],"merchantShopItem[1]":[869,752,191,53],"merchantShopItem[2]":[1060,752,191,53],"merchantShopItem[3]":[1251,752,191,53],"merchantShopItem[4]":[1442,752,191,53],"merchantShopItem[5]":[1633,752,191,53]},"1707x1067":{"mainInterfaceInventory":[10,488,43,43],"inventoryItemsTab":[984,342,293,22],"inventorySearchContent":[717,372,561,18],"inventoryInvItem[1,1]":[709,433,91,91],"inventoryUseButton":[560,556,96,28],"inventoryInvClose":[1243,299,38,38],"dialogueSkipDialogue":[641,737,598,111],"dialogueChoicesFrame":[427,902,854,48],"dialogueChoice[1 of 2]":[427,902,385,48],"merchantShopCloseButton":[1595,348,27,27],"merchantShopItem[1]":[772,670,170,47],"merchantShopItem[2]":[942,670,170,47],"merchantShopItem[3]":[1112,670,170,47],"merchantShopItem[4]":[1282,670,170,47],"merchantShopItem[5]":[1452,670,170,47]},"1440x900":{"mainInterfaceInventory":[10,412,36,36],"inventoryItemsTab":[830,289,247,18],"inventorySearchContent":[605,315,473,15],"inventoryInvItem[1,1]":[599,367,77,77],"inventoryUseButton":[472,469,81,23],"inventoryInvClose":[1048,253,32,32],"dialogueSkipDialogue":[540,623,504,94],"dialogueChoicesFrame":[360,761,720,41],"dialogueChoice[1 of 2]":[360,761,324,41],"merchantShopCloseButton":[1346,293,22,22],"merchantShopItem[1]":[652,564,143,40],"merchantShopItem[2]":[795,564,143,40],"merchantShopItem[3]":[938,564,143,40],"merchantShopItem[4]":[1081,564,143,40],"merchantShopItem[5]":[1224,564,143,40]},"1600x900":{"mainInterfaceInventory":[10,408,40,40],"inventoryItemsTab":[922,271,274,20],"inventorySearchContent":[672,299,525,16],"inventoryInvItem[1,1]":[665,357,86,86],"inventoryUseButton":[523,471,90,26],"inventoryInvClose":[1164,231,36,36],"dialogueSkipDialogue":[617,624,516,96],"dialogueChoicesFrame":[432,765,737,42],"dialogueChoice[1 of 2]":[432,765,332,42],"merchantShopCloseButton":[1495,276,25,25],"merchantShopItem[1]":[724,577,159,44],"merchantShopItem[2]":[883,577,159,44],"merchantShopItem[3]":[1042,577,159,44],"merchantShopItem[4]":[1201,577,159,44],"merchantShopItem[5]":[1360,577,159,44]},"3440x1440":{"mainInterfaceInventory":[10,631,86,86],"inventoryItemsTab":[1941,396,494,36],"inventorySearchContent":[1488,447,948,29],"inventoryInvItem[1,1]":[1475,550,154,154],"inventoryUseButton":[1222,756,162,46],"inventoryInvClose":[2378,324,64,64],"dialogueSkipDialogue":[1426,997,826,152],"dialogueChoicesFrame":[1131,1223,1179,67],"dialogueChoice[1 of 2]":[1131,1223,531,67],"merchantShopCloseButton":[3217,360,51,51],"merchantShopItem[1]":[1620,983,328,90],"merchantShopItem[2]":[1948,983,328,90],"merchantShopItem[3]":[2276,983,328,90],"merchantShopItem[4]":[2604,983,328,90],"merchantShopItem[5]":[2932,983,328,90]},"2560x1080":{"mainInterfaceInventory":[10,473,64,64],"inventoryItemsTab":[1446,297,371,27],"inventorySearchContent":[1107,335,711,22],"inventoryInvItem[1,1]":[1097,413,116,116],"inventoryUseButton":[908,567,121,35],"inventoryInvClose":[1774,243,48,48],"dialogueSkipDialogue":[1059,748,619,114],"dialogueChoicesFrame":[838,918,884,50],"dialogueChoice[1 of 2]":[838,918,398,50],"merchantShopCloseButton":[2394,270,38,38],"merchantShopItem[1]":[1196,737,246,68],"merchantShopItem[2]":[1442,737,246,68],"merchantShopItem[3]":[1688,737,246,68],"merchantShopItem[4]":[1934,737,246,68],"merchantShopItem[5]":[2180,737,246,68]},"1680x1050":{"mainInterfaceInventory":[10,480,42,42],"inventoryItemsTab":[968,337,288,21],"inventorySearchContent":[705,366,551,17],"inventoryInvItem[1,1]":[698,426,90,90],"inventoryUseButton":[550,546,95,27],"inventoryInvClose":[1223,295,37,37],"dialogueSkipDialogue":[630,726,588,109],"dialogueChoicesFrame":[420,888,840,48],"dialogueChoice[1 of 2]":[420,888,378,48],"merchantShopCloseButton":[1570,342,26,26],"merchantShopItem[1]":[760,659,167,46],"merchantShopItem[2]":[927,659,167,46],"merchantShopItem[3]":[1094,659,167,46],"merchantShopItem[4]":[1261,659,167,46],"merchantShopItem[5]":[1428,659,167,46]},"1536x960":{"mainInterfaceInventory":[10,438,39,39],"inventoryItemsTab":[886,307,263,19],"inventorySearchContent":[646,334,504,16],"inventoryInvItem[1,1]":[639,389,82,82],"inventoryUseButton":[503,499,86,25],"inventoryInvClose":[1118,269,34,34],"dialogueSkipDialogue":[576,664,538,100],"dialogueChoicesFrame":[384,811,768,44],"dialogueChoice[1 of 2]":[384,811,346,44],"merchantShopCloseButton":[1436,313,24,24],"merchantShopItem[1]":[696,602,153,42],"merchantShopItem[2]":[849,602,153,42],"merchantShopItem[3]":[1002,602,153,42],"merchantShopItem[4]":[1155,602,153,42],"merchantShopItem[5]":[1308,602,153,42]},"1280x1024":{"mainInterfaceInventory":[9,474,35,35],"inventoryItemsTab":[738,368,219,16],"inventorySearchContent":[538,391,420,13],"inventoryInvItem[1,1]":[532,437,69,69],"inventoryUseButton":[420,528,72,21],"inventoryInvClose":[931,336,29,29],"dialogueSkipDialogue":[480,693,448,83],"dialogueChoicesFrame":[320,816,640,37],"dialogueChoice[1 of 2]":[320,816,288,37],"merchantShopCloseButton":[1196,373,20,20],"merchantShopItem[1]":[579,615,127,35],"merchantShopItem[2]":[706,615,127,35],"merchantShopItem[3]":[833,615,127,35],"merchantShopItem[4]":[960,615,127,35],"merchantShopItem[5]":[1087,615,127,35]},"1280x800":{"mainInterfaceInventory":[9,363,35,35],"inventoryItemsTab":[738,256,219,16],"inventorySearchContent":[538,279,420,13],"inventoryInvItem[1,1]":[532,325,69,69],"inventoryUseButton":[420,416,72,21],"inventoryInvClose":[931,224,29,29],"dialogueSkipDialogue":[480,553,448,83],"dialogueChoicesFrame":[320,676,640,37],"dialogueChoice[1 of 2]":[320,676,288,37],"merchantShopCloseButton":[1196,261,20,20],"merchantShopItem[1]":[579,503,127,35],"merchantShopItem[2]":[706,503,127,35],"merchantShopItem[3]":[833,503,127,35],"merchantShopItem[4]":[960,503,127,35],"merchantShopItem[5]":[1087,503,127,35]},"3072x1728":{"mainInterfaceInventory":[10,783,77,77],"inventoryItemsTab":[1772,519,525,38],"inventorySearchContent":[1290,573,1007,31],"inventoryInvItem[1,1]":[1277,683,164,164],"inventoryUseButton":[1006,902,172,49],"inventoryInvClose":[2236,443,68,68],"dialogueSkipDialogue":[1183,1196,991,183],"dialogueChoicesFrame":[829,1468,1415,80],"dialogueChoice[1 of 2]":[829,1468,637,80],"merchantShopCloseButton":[2872,530,47,47],"merchantShopItem[1]":[1391,1108,305,84],"merchantShopItem[2]":[1696,1108,305,84],"merchantShopItem[3]":[2001,1108,305,84],"merchantShopItem[4]":[2306,1108,305,84],"merchantShopItem[5]":[2611,1108,305,84]},"2194x1234":{"mainInterfaceInventory":[10,559,55,55],"inventoryItemsTab":[1266,371,375,28],"inventorySearchContent":[922,410,720,23],"inventoryInvItem[1,1]":[912,488,117,117],"inventoryUseButton":[720,645,123,35],"inventoryInvClose":[1597,316,49,49],"dialogueSkipDialogue":[845,855,707,131],"dialogueChoicesFrame":[592,1050,1010,57],"dialogueChoice[1 of 2]":[592,1050,455,57],"merchantShopCloseButton":[2051,379,34,34],"merchantShopItem[1]":[993,792,218,60],"merchantShopItem[2]":[1211,792,218,60],"merchantShopItem[3]":[1429,792,218,60],"merchantShopItem[4]":[1647,792,218,60],"merchantShopItem[5]":[1865,792,218,60]},"2560x1600":{"mainInterfaceInventory":[10,732,64,64],"inventoryItemsTab":[1476,513,438,32],"inventorySearchContent":[1075,558,840,26],"inventoryInvItem[1,1]":[1063,650,137,137],"inventoryUseButton":[838,833,144,41],"inventoryInvClose":[1863,449,57,57],"dialogueSkipDialogue":[960,1105,896,166],"dialogueChoicesFrame":[640,1352,1280,72],"dialogueChoice[1 of 2]":[640,1352,576,72],"merchantShopCloseButton":[2393,522,39,39],"merchantShopItem[1]":[1158,1004,254,70],"merchantShopItem[2]":[1412,1004,254,70],"merchantShopItem[3]":[1666,1004,254,70],"merchantShopItem[4]":[1920,1004,254,70],"merchantShopItem[5]":[2174,1004,254,70]},"2048x1280":{"mainInterfaceInventory":[10,585,52,52],"inventoryItemsTab":[1181,410,350,26],"inventorySearchContent":[860,446,672,21],"inventoryInvItem[1,1]":[851,519,109,109],"inventoryUseButton":[671,666,115,33],"inventoryInvClose":[1491,359,45,45],"dialogueSkipDialogue":[768,884,717,133],"dialogueChoicesFrame":[512,1081,1024,58],"dialogueChoice[1 of 2]":[512,1081,461,58],"merchantShopCloseButton":[1914,417,32,32],"merchantShopItem[1]":[927,803,203,56],"merchantShopItem[2]":[1130,803,203,56],"merchantShopItem[3]":[1333,803,203,56],"merchantShopItem[4]":[1536,803,203,56],"merchantShopItem[5]":[1739,803,203,56]},"1360x768":{"mainInterfaceInventory":[10,347,35,35],"inventoryItemsTab":[784,231,233,17],"inventorySearchContent":[571,255,447,14],"inventoryInvItem[1,1]":[565,303,73,73],"inventoryUseButton":[446,402,77,22],"inventoryInvClose":[990,197,30,30],"dialogueSkipDialogue":[524,532,441,82],"dialogueChoicesFrame":[366,653,629,36],"dialogueChoice[1 of 2]":[366,653,284,36],"merchantShopCloseButton":[1271,236,21,21],"merchantShopItem[1]":[615,493,135,37],"merchantShopItem[2]":[750,493,135,37],"merchantShopItem[3]":[885,493,135,37],"merchantShopItem[4]":[1020,493,135,37],"merchantShopItem[5]":[1155,493,135,37]},"1646x1029":{"mainInterfaceInventory":[10,470,42,42],"inventoryItemsTab":[949,330,282,21],"inventorySearchContent":[692,359,540,17],"inventoryInvItem[1,1]":[684,418,88,88],"inventoryUseButton":[540,536,93,27],"inventoryInvClose":[1198,289,37,37],"dialogueSkipDialogue":[618,712,577,107],"dialogueChoicesFrame":[412,870,823,47],"dialogueChoice[1 of 2]":[412,870,371,47],"merchantShopCloseButton":[1538,336,26,26],"merchantShopItem[1]":[745,646,163,45],"merchantShopItem[2]":[908,646,163,45],"merchantShopItem[3]":[1071,646,163,45],"merchantShopItem[4]":[1234,646,163,45],"merchantShopItem[5]":[1397,646,163,45]},"1504x1003":{"mainInterfaceInventory":[10,461,38,38],"inventoryItemsTab":[868,333,257,19],"inventorySearchContent":[632,360,494,16],"inventoryInvItem[1,1]":[625,414,81,81],"inventoryUseButton":[493,521,85,24],"inventoryInvClose":[1094,295,34,34],"dialogueSkipDialogue":[564,689,527,98],"dialogueChoicesFrame":[376,834,752,43],"dialogueChoice[1 of 2]":[376,834,339,43],"merchantShopCloseButton":[1406,338,23,23],"merchantShopItem[1]":[681,621,149,41],"merchantShopItem[2]":[830,621,149,41],"merchantShopItem[3]":[979,621,149,41],"merchantShopItem[4]":[1128,621,149,41],"merchantShopItem[5]":[1277,621,149,41]},"1368x912":{"mainInterfaceInventory":[10,419,35,35],"inventoryItemsTab":[789,302,234,17],"inventorySearchContent":[575,327,449,14],"inventoryInvItem[1,1]":[569,376,73,73],"inventoryUseButton":[449,474,77,22],"inventoryInvClose":[995,268,31,31],"dialogueSkipDialogue":[513,627,479,89],"dialogueChoicesFrame":[342,758,684,39],"dialogueChoice[1 of 2]":[342,758,308,39],"merchantShopCloseButton":[1279,307,21,21],"merchantShopItem[1]":[619,565,136,38],"merchantShopItem[2]":[755,565,136,38],"merchantShopItem[3]":[891,565,136,38],"merchantShopItem[4]":[1027,565,136,38],"merchantShopItem[5]":[1163,565,136,38]},"1920x1280":{"mainInterfaceInventory":[10,589,48,48],"inventoryItemsTab":[1107,425,329,24],"inventorySearchContent":[807,458,630,20],"inventoryInvItem[1,1]":[798,527,103,103],"inventoryUseButton":[629,665,108,31],"inventoryInvClose":[1397,377,43,43],"dialogueSkipDialogue":[720,879,672,124],"dialogueChoicesFrame":[480,1064,960,54],"dialogueChoice[1 of 2]":[480,1064,432,54],"merchantShopCloseButton":[1794,431,30,30],"merchantShopItem[1]":[869,792,191,53],"merchantShopItem[2]":[1060,792,191,53],"merchantShopItem[3]":[1251,792,191,53],"merchantShopItem[4]":[1442,792,191,53],"merchantShopItem[5]":[1633,792,191,53]},"1440x960":{"mainInterfaceInventory":[10,441,36,36],"inventoryItemsTab":[830,319,247,18],"inventorySearchContent":[605,345,473,15],"inventoryInvItem[1,1]":[599,397,77,77],"inventoryUseButton":[472,499,81,23],"inventoryInvClose":[1048,283,32,32],"dialogueSkipDialogue":[540,660,504,94],"dialogueChoicesFrame":[360,798,720,41],"dialogueChoice[1 of 2]":[360,798,324,41],"merchantShopCloseButton":[1346,323,22,22],"merchantShopItem[1]":[652,594,143,40],"merchantShopItem[2]":[795,594,143,40],"merchantShopItem[3]":[938,594,143,40],"merchantShopItem[4]":[1081,594,143,40],"merchantShopItem[5]":[1224,594,143,40]},"1829x1029":{"mainInterfaceInventory":[10,466,46,46],"inventoryItemsTab":[1055,310,313,23],"inventorySearchContent":[768,342,601,19],"inventoryInvItem[1,1]":[760,408,98,98],"inventoryUseButton":[599,538,103,30],"inventoryInvClose":[1331,264,41,41],"dialogueSkipDialogue":[704,713,591,109],"dialogueChoicesFrame":[493,875,843,48],"dialogueChoice[1 of 2]":[493,875,380,48],"merchantShopCloseButton":[1710,316,28,28],"merchantShopItem[1]":[828,661,182,50],"merchantShopItem[2]":[1010,661,182,50],"merchantShopItem[3]":[1192,661,182,50],"merchantShopItem[4]":[1374,661,182,50],"merchantShopItem[5]":[1556,661,182,50]},"1728x1080":{"mainInterfaceInventory":[10,493,44,44],"inventoryItemsTab":[996,346,296,22],"inventorySearchContent":[725,376,568,18],"inventoryInvItem[1,1]":[717,438,93,93],"inventoryUseButton":[566,561,97,28],"inventoryInvClose":[1258,303,38,38],"dialogueSkipDialogue":[648,746,605,112],"dialogueChoicesFrame":[432,913,864,49],"dialogueChoice[1 of 2]":[432,913,389,49],"merchantShopCloseButton":[1615,352,27,27],"merchantShopItem[1]":[782,678,172,47],"merchantShopItem[2]":[954,678,172,47],"merchantShopItem[3]":[1126,678,172,47],"merchantShopItem[4]":[1298,678,172,47],"merchantShopItem[5]":[1470,678,172,47]},"1024x768":{"mainInterfaceInventory":[6,347,35,35],"inventoryItemsTab":[590,270,176,13],"inventorySearchContent":[430,288,337,11],"inventoryInvItem[1,1]":[425,325,55,55],"inventoryUseButton":[336,399,58,17],"inventoryInvClose":[745,244,23,23],"dialogueSkipDialogue":[384,522,359,67],"dialogueChoicesFrame":[256,621,512,29],"dialogueChoice[1 of 2]":[256,621,231,29],"merchantShopCloseButton":[957,273,16,16],"merchantShopItem[1]":[464,466,102,28],"merchantShopItem[2]":[566,466,102,28],"merchantShopItem[3]":[668,466,102,28],"merchantShopItem[4]":[770,466,102,28],"merchantShopItem[5]":[872,466,102,28]},"2752x1152":{"mainInterfaceInventory":[10,504,69,69],"inventoryItemsTab":[1553,317,396,29],"inventorySearchContent":[1191,358,759,24],"inventoryInvItem[1,1]":[1181,440,124,124],"inventoryUseButton":[977,606,130,37],"inventoryInvClose":[1903,259,51,51],"dialogueSkipDialogue":[1141,798,661,122],"dialogueChoicesFrame":[905,979,943,54],"dialogueChoice[1 of 2]":[905,979,425,54],"merchantShopCloseButton":[2574,288,41,41],"merchantShopItem[1]":[1297,787,263,72],"merchantShopItem[2]":[1560,787,263,72],"merchantShopItem[3]":[1823,787,263,72],"merchantShopItem[4]":[2086,787,263,72],"merchantShopItem[5]":[2349,787,263,72]},"2048x864":{"mainInterfaceInventory":[10,378,52,52],"inventoryItemsTab":[1157,237,297,22],"inventorySearchContent":[885,267,570,18],"inventoryInvItem[1,1]":[877,329,93,93],"inventoryUseButton":[726,453,97,28],"inventoryInvClose":[1419,194,39,39],"dialogueSkipDialogue":[847,599,496,92],"dialogueChoicesFrame":[670,735,708,40],"dialogueChoice[1 of 2]":[670,735,319,40],"merchantShopCloseButton":[1915,216,31,31],"merchantShopItem[1]":[957,590,197,54],"merchantShopItem[2]":[1154,590,197,54],"merchantShopItem[3]":[1351,590,197,54],"merchantShopItem[4]":[1548,590,197,54],"merchantShopItem[5]":[1745,590,197,54]},"1344x840":{"mainInterfaceInventory":[10,383,35,35],"inventoryItemsTab":[775,270,230,17],"inventorySearchContent":[565,294,441,14],"inventoryInvItem[1,1]":[558,342,72,72],"inventoryUseButton":[441,438,75,22],"inventoryInvClose":[978,236,30,30],"dialogueSkipDialogue":[504,581,471,87],"dialogueChoicesFrame":[336,710,672,38],"dialogueChoice[1 of 2]":[336,710,303,38],"merchantShopCloseButton":[1256,274,21,21],"merchantShopItem[1]":[608,528,134,37],"merchantShopItem[2]":[742,528,134,37],"merchantShopItem[3]":[876,528,134,37],"merchantShopItem[4]":[1010,528,134,37],"merchantShopItem[5]":[1144,528,134,37]},"1824x1216":{"mainInterfaceInventory":[10,559,46,46],"inventoryItemsTab":[1052,404,312,23],"inventorySearchContent":[766,436,599,19],"inventoryInvItem[1,1]":[758,502,98,98],"inventoryUseButton":[598,632,102,30],"inventoryInvClose":[1327,358,41,41],"dialogueSkipDialogue":[684,835,639,118],"dialogueChoicesFrame":[456,1010,912,52],"dialogueChoice[1 of 2]":[456,1010,411,52],"merchantShopCloseButton":[1705,410,28,28],"merchantShopItem[1]":[826,754,181,50],"merchantShopItem[2]":[1007,754,181,50],"merchantShopItem[3]":[1188,754,181,50],"merchantShopItem[4]":[1369,754,181,50],"merchantShopItem[5]":[1550,754,181,50]},"1600x1200":{"mainInterfaceInventory":[10,557,40,40],"inventoryItemsTab":[922,421,274,20],"inventorySearchContent":[672,449,525,16],"inventoryInvItem[1,1]":[665,507,86,86],"inventoryUseButton":[523,621,90,26],"inventoryInvClose":[1164,381,36,36],"dialogueSkipDialogue":[600,816,560,103],"dialogueChoicesFrame":[400,970,800,45],"dialogueChoice[1 of 2]":[400,970,360,45],"merchantShopCloseButton":[1495,426,25,25],"merchantShopItem[1]":[724,727,159,44],"merchantShopItem[2]":[883,727,159,44],"merchantShopItem[3]":[1042,727,159,44],"merchantShopItem[4]":[1201,727,159,44],"merchantShopItem[5]":[1360,727,159,44]},"5120x1440":{"mainInterfaceInventory":[10,589,128,128],"inventoryItemsTab":[2781,396,494,36],"inventorySearchContent":[2328,447,948,29],"inventoryInvItem[1,1]":[2315,550,154,154],"inventoryUseButton":[2062,756,162,46],"inventoryInvClose":[3218,324,64,64],"dialogueSkipDialogue":[2266,997,826,152],"dialogueChoicesFrame":[1971,1223,1179,67],"dialogueChoice[1 of 2]":[1971,1223,531,67],"merchantShopCloseButton":[4813,360,51,51],"merchantShopItem[1]":[3216,983,328,90],"merchantShopItem[2]":[3544,983,328,90],"merchantShopItem[3]":[3872,983,328,90],"merchantShopItem[4]":[4200,983,328,90],"merchantShopItem[5]":[4528,983,328,90]},"3840x1600":{"mainInterfaceInventory":[10,700,96,96],"inventoryItemsTab":[2166,440,549,40],"inventorySearchContent":[1663,496,1053,32],"inventoryInvItem[1,1]":[1649,610,171,171],"inventoryUseButton":[1367,840,180,52],"inventoryInvClose":[2652,360,71,71],"dialogueSkipDialogue":[1593,1107,917,169],"dialogueChoicesFrame":[1265,1359,1310,74],"dialogueChoice[1 of 2]":[1265,1359,590,74],"merchantShopCloseButton":[3592,400,56,56],"merchantShopItem[1]":[1817,1092,365,100],"merchantShopItem[2]":[2182,1092,365,100],"merchantShopItem[3]":[2547,1092,365,100],"merchantShopItem[4]":[2912,1092,365,100],"merchantShopItem[5]":[3277,1092,365,100]},"1093x614":{"mainInterfaceInventory":[7,270,35,35],"inventoryItemsTab":[630,184,188,14],"inventorySearchContent":[459,203,360,12],"inventoryInvItem[1,1]":[454,243,59,59],"inventoryUseButton":[358,320,62,18],"inventoryInvClose":[796,157,24,24],"dialogueSkipDialogue":[421,426,353,65],"dialogueChoicesFrame":[295,522,503,29],"dialogueChoice[1 of 2]":[295,522,227,29],"merchantShopCloseButton":[1022,188,17,17],"merchantShopItem[1]":[495,394,109,30],"merchantShopItem[2]":[604,394,109,30],"merchantShopItem[3]":[713,394,109,30],"merchantShopItem[4]":[822,394,109,30],"merchantShopItem[5]":[931,394,109,30]},"1463x914":{"mainInterfaceInventory":[10,418,37,37],"inventoryItemsTab":[844,293,251,19],"inventorySearchContent":[615,319,481,16],"inventoryInvItem[1,1]":[608,372,79,79],"inventoryUseButton":[479,476,83,24],"inventoryInvClose":[1065,256,33,33],"dialogueSkipDialogue":[549,633,513,95],"dialogueChoicesFrame":[366,773,732,42],"dialogueChoice[1 of 2]":[366,773,330,42],"merchantShopCloseButton":[1367,298,23,23],"merchantShopItem[1]":[662,574,145,40],"merchantShopItem[2]":[807,574,145,40],"merchantShopItem[3]":[952,574,145,40],"merchantShopItem[4]":[1097,574,145,40],"merchantShopItem[5]":[1242,574,145,40]},"1463x823":{"mainInterfaceInventory":[10,373,37,37],"inventoryItemsTab":[844,248,251,19],"inventorySearchContent":[615,274,481,16],"inventoryInvItem[1,1]":[608,327,79,79],"inventoryUseButton":[479,431,83,24],"inventoryInvClose":[1065,211,33,33],"dialogueSkipDialogue":[564,571,472,88],"dialogueChoicesFrame":[395,701,674,38],"dialogueChoice[1 of 2]":[395,701,304,38],"merchantShopCloseButton":[1367,252,23,23],"merchantShopItem[1]":[662,528,145,40],"merchantShopItem[2]":[807,528,145,40],"merchantShopItem[3]":[952,528,145,40],"merchantShopItem[4]":[1097,528,145,40],"merchantShopItem[5]":[1242,528,145,40]},"1097x617":{"mainInterfaceInventory":[7,272,35,35],"inventoryItemsTab":[633,186,188,14],"inventorySearchContent":[461,205,361,12],"inventoryInvItem[1,1]":[456,245,59,59],"inventoryUseButton":[359,323,62,18],"inventoryInvClose":[798,158,25,25],"dialogueSkipDialogue":[423,428,354,66],"dialogueChoicesFrame":[296,525,505,29],"dialogueChoice[1 of 2]":[296,525,228,29],"merchantShopCloseButton":[1026,189,17,17],"merchantShopItem[1]":[497,396,109,30],"merchantShopItem[2]":[606,396,109,30],"merchantShopItem[3]":[715,396,109,30],"merchantShopItem[4]":[824,396,109,30],"merchantShopItem[5]":[933,396,109,30]},"2293x960":{"mainInterfaceInventory":[10,419,58,58],"inventoryItemsTab":[1294,264,330,24],"inventorySearchContent":[993,297,632,20],"inventoryInvItem[1,1]":[984,366,103,103],"inventoryUseButton":[814,504,108,31],"inventoryInvClose":[1585,216,43,43],"dialogueSkipDialogue":[951,665,551,102],"dialogueChoicesFrame":[754,816,786,45],"dialogueChoice[1 of 2]":[754,816,354,45],"merchantShopCloseButton":[2145,240,34,34],"merchantShopItem[1]":[1081,656,219,60],"merchantShopItem[2]":[1300,656,219,60],"merchantShopItem[3]":[1519,656,219,60],"merchantShopItem[4]":[1738,656,219,60],"merchantShopItem[5]":[1957,656,219,60]},"1440x1080":{"mainInterfaceInventory":[10,501,36,36],"inventoryItemsTab":[830,379,247,18],"inventorySearchContent":[605,405,473,15],"inventoryInvItem[1,1]":[599,457,77,77],"inventoryUseButton":[472,559,81,23],"inventoryInvClose":[1048,343,32,32],"dialogueSkipDialogue":[540,735,504,94],"dialogueChoicesFrame":[360,873,720,41],"dialogueChoice[1 of 2]":[360,873,324,41],"merchantShopCloseButton":[1346,383,22,22],"merchantShopItem[1]":[652,654,143,40],"merchantShopItem[2]":[795,654,143,40],"merchantShopItem[3]":[938,654,143,40],"merchantShopItem[4]":[1081,654,143,40],"merchantShopItem[5]":[1224,654,143,40]},"1280x960":{"mainInterfaceInventory":[9,442,35,35],"inventoryItemsTab":[738,336,219,16],"inventorySearchContent":[538,359,420,13],"inventoryInvItem[1,1]":[532,405,69,69],"inventoryUseButton":[420,496,72,21],"inventoryInvClose":[931,304,29,29],"dialogueSkipDialogue":[480,653,448,83],"dialogueChoicesFrame":[320,776,640,37],"dialogueChoice[1 of 2]":[320,776,288,37],"merchantShopCloseButton":[1196,341,20,20],"merchantShopItem[1]":[579,583,127,35],"merchantShopItem[2]":[706,583,127,35],"merchantShopItem[3]":[833,583,127,35],"merchantShopItem[4]":[960,583,127,35],"merchantShopItem[5]":[1087,583,127,35]},"1707x720":{"mainInterfaceInventory":[10,315,43,43],"inventoryItemsTab":[964,198,248,18],"inventorySearchContent":[738,224,475,15],"inventoryInvItem[1,1]":[732,276,77,77],"inventoryUseButton":[605,378,81,23],"inventoryInvClose":[1183,162,32,32],"dialogueSkipDialogue":[707,499,413,77],"dialogueChoicesFrame":[559,612,590,34],"dialogueChoice[1 of 2]":[559,612,266,34],"merchantShopCloseButton":[1596,180,26,26],"merchantShopItem[1]":[798,492,164,45],"merchantShopItem[2]":[962,492,164,45],"merchantShopItem[3]":[1126,492,164,45],"merchantShopItem[4]":[1290,492,164,45],"merchantShopItem[5]":[1454,492,164,45]},"1067x600":{"mainInterfaceInventory":[6,264,35,35],"inventoryItemsTab":[616,181,183,14],"inventorySearchContent":[449,200,351,12],"inventoryInvItem[1,1]":[444,239,57,57],"inventoryUseButton":[350,315,60,18],"inventoryInvClose":[777,154,24,24],"dialogueSkipDialogue":[411,416,345,64],"dialogueChoicesFrame":[288,510,492,28],"dialogueChoice[1 of 2]":[288,510,222,28],"merchantShopCloseButton":[997,184,17,17],"merchantShopItem[1]":[483,385,106,29],"merchantShopItem[2]":[589,385,106,29],"merchantShopItem[3]":[695,385,106,29],"merchantShopItem[4]":[801,385,106,29],"merchantShopItem[5]":[907,385,106,29]},"1097x686":{"mainInterfaceInventory":[7,306,35,35],"inventoryItemsTab":[633,221,188,14],"inventorySearchContent":[461,240,361,12],"inventoryInvItem[1,1]":[456,280,59,59],"inventoryUseButton":[359,358,62,18],"inventoryInvClose":[798,193,25,25],"dialogueSkipDialogue":[412,474,385,71],"dialogueChoicesFrame":[274,580,549,31],"dialogueChoice[1 of 2]":[274,580,248,31],"merchantShopCloseButton":[1026,224,17,17],"merchantShopItem[1]":[497,431,109,30],"merchantShopItem[2]":[606,431,109,30],"merchantShopItem[3]":[715,431,109,30],"merchantShopItem[4]":[824,431,109,30],"merchantShopItem[5]":[933,431,109,30]},"1152x864":{"mainInterfaceInventory":[7,395,35,35],"inventoryItemsTab":[664,303,198,15],"inventorySearchContent":[484,324,379,12],"inventoryInvItem[1,1]":[479,365,62,62],"inventoryUseButton":[378,447,65,19],"inventoryInvClose":[838,274,26,26],"dialogueSkipDialogue":[432,588,404,75],"dialogueChoicesFrame":[288,699,576,33],"dialogueChoice[1 of 2]":[288,699,260,33],"merchantShopCloseButton":[1077,307,18,18],"merchantShopItem[1]":[522,524,115,32],"merchantShopItem[2]":[637,524,115,32],"merchantShopItem[3]":[752,524,115,32],"merchantShopItem[4]":[867,524,115,32],"merchantShopItem[5]":[982,524,115,32]},"1500x1000":{"mainInterfaceInventory":[10,460,38,38],"inventoryItemsTab":[865,332,257,19],"inventorySearchContent":[630,359,493,16],"inventoryInvItem[1,1]":[623,413,80,80],"inventoryUseButton":[492,520,84,24],"inventoryInvClose":[1092,294,33,33],"dialogueSkipDialogue":[563,687,525,97],"dialogueChoicesFrame":[375,831,750,43],"dialogueChoice[1 of 2]":[375,831,338,43],"merchantShopCloseButton":[1402,337,23,23],"merchantShopItem[1]":[679,620,149,41],"merchantShopItem[2]":[828,620,149,41],"merchantShopItem[3]":[977,620,149,41],"merchantShopItem[4]":[1126,620,149,41],"merchantShopItem[5]":[1275,620,149,41]}}''')
AUTO_NAMES = {
    "inventory": "mainInterfaceInventory",
    "items_tab": "inventoryItemsTab",
    "search": "inventorySearchContent",
    "result": "inventoryInvItem[1,1]",
    "use": "inventoryUseButton",
    "inv_close": "inventoryInvClose",
    "dialog_skip": "dialogueSkipDialogue",
    "open_shop": "dialogueChoice[1 of 2]",
    "shop_close": "merchantShopCloseButton",
}
_SIZES = {tuple(int(v) for v in k.split("x")): boxes for k, boxes in GUI_BOXES.items()}
_FRAMES = {
    "merchantShop": lambda w, h: (0.95 * w - min(w / 2, h * 1.15), h / 2 - min(w / 2, h * 1.15) / 4.6,
                                  min(w / 2, h * 1.15)),
    "dialogue": lambda w, h: (w / 2 - min(w / 2, h * 0.27 * 3.031) / 2, 0.625 * h, min(w / 2, h * 0.27 * 3.031)),
}


def auto_box(name, cw, ch):
    """(left, top, right, bottom) — 로블록스 창 안쪽 좌표"""
    own = (cw, ch)
    size = own if own in _SIZES else min(
        _SIZES, key=lambda s: (round(abs(s[0] / s[1] - cw / ch), 2), abs(s[1] - ch)))
    l, t, bw, bh = _SIZES[size][name]
    if own not in _SIZES:
        if name.startswith("inventory"):          # 가운데 창, 너비 기준으로 커짐
            s = cw / size[0]
            y = lambda v: ch / 2 + (v - size[1] / 2) * s
            return l * s, y(t), (l + bw) * s, y(t + bh)
        frame = next((f for k, f in _FRAMES.items() if name.startswith(k)), None)
        if frame:
            (fl, ft, fw), (ol, ot, ow) = frame(*size), frame(cw, ch)
            k = ow / fw
            return ol + (l - fl) * k, ot + (t - ft) * k, ol + (l + bw - fl) * k, ot + (t + bh - ft) * k
    sx, sy = cw / size[0], ch / size[1]
    return l * sx, t * sy, (l + bw) * sx, (t + bh) * sy


def auto_point(key, cw, ch):
    l, t, r, b = auto_box(AUTO_NAMES[key], cw, ch)
    return (l + r) / 2, (t + b) / 2


def size_note(cw, ch):
    return "정확히 일치" if (cw, ch) in _SIZES else "비슷한 크기에서 비율 계산"


def find_green_choice(hwnd, colour="green"):
    """대화 선택지 중 초록(Open Shop) / 빨강(나가기) 버튼 화면 좌표, 없으면 None"""
    import numpy as np
    x0, y0, cw, ch = RobloxWindow.client_rect(hwnd)
    l, t, r, b = auto_box("dialogueChoicesFrame", cw, ch)
    box = {"left": int(x0 + l), "top": int(y0 + t), "width": max(1, int(r - l)), "height": max(1, int(b - t))}
    with screen_grabber() as s:
        img = np.asarray(s.grab(box), dtype=np.int32)       # BGRA
    bl, g, rd = img[..., 0], img[..., 1], img[..., 2]
    main, a, c = (g, rd, bl) if colour == "green" else (rd, g, bl)
    mask = (main >= 120) & (main > a + 40) & (main > c + 40)
    if mask.sum() < 30 or mask.sum() > 0.1 * mask.size:
        return None
    ys, xs = np.nonzero(mask)
    order = np.argsort(xs)
    xs, ys = xs[order], ys[order]
    cuts = np.nonzero(np.diff(xs) > 12)[0] + 1
    groups = np.split(np.arange(len(xs)), cuts)
    big = max(groups, key=len)
    return int(box["left"] + xs[big].mean()), int(box["top"] + ys[big].mean())


def screen_grabber():
    import mss
    return mss.MSS() if hasattr(mss, "MSS") else mss.mss()


# ================= 상점 판매 목록 읽기 (OCR) =================
# 아이템 이름 목록은 MMacro merchant.py 의 KNOWN_ITEMS 참고. 목록에 없으면 읽은 글자를 그대로 씀.
KNOWN_ITEMS = [
    "Void Coin", "Lucky Penny", "Gear A", "Gear B", "Mixed Potion",
    "Lucky Potion", "Lucky Potion L", "Lucky Potion XL",
    "Speed Potion", "Speed Potion L", "Speed Potion XL",
    "Fortune Spoid I", "Fortune Spoid II", "Fortune Spoid III",
    "Random Potion Sack", "Stella's Star", "Stella's Candle",
    "Rune of Wind", "Rune of Frost", "Rune of Rainstorm", "Rune of Hell",
    "Rune of Galaxy", "Rune of Corruption", "Rune of Nothing", "Rune of Everything",
    "Strange Potion I", "Strange Potion II", "Oblivion Potion",
    "Potion of Bound", "Merchant Tracker", "Heavenly Potion", "Strange Controller II",
]
RARITY_RE = re.compile(r"(?i)\b(?:un)?c[o0]mm[o0]n\b|\br[ao]re\b|\bep[il1]c\b|\blegend[ao]ry\b|\bmyth[il1]c[ao]l\b|"
                       r"\bexclusive\b|\blimited\b")
_ocr, _ocr_lock = None, threading.Lock()


def _ocr_engine():
    global _ocr
    if _ocr is None:
        import logging
        logging.getLogger("RapidOCR").setLevel(logging.WARNING)
        from rapidocr import RapidOCR
        _ocr = RapidOCR()
    return _ocr


def _norm(t):
    t = t.lower().replace("1", "i").replace("0", "o").replace("|", "i")
    return re.sub(r"\s+", " ", re.sub(r"[^a-z' ]", " ", t)).strip()


def identify_item(text):
    """OCR 글자 -> 아이템 이름 (가장 비슷한 것, 0.8 이상이고 애매하지 않을 때), 못 찾으면 None"""
    from difflib import SequenceMatcher
    bare = RARITY_RE.sub(" ", text).strip()
    tt = _norm(bare).replace(" ", "")
    if not tt:
        return None
    scores = []
    for name in KNOWN_ITEMS:
        c = _norm(name).replace(" ", "")
        if c == tt:
            return name
        r = max(SequenceMatcher(None, c, tt).ratio(), SequenceMatcher(None, c, tt[:len(c)]).ratio())
        scores.append((r, len(c), name))
    if sum(1 for n in KNOWN_ITEMS if _norm(n).replace(" ", "").startswith(tt)) > 1:
        return None                                         # 잘려서 읽힘: "Stella's" -> Star? Candle?
    scores.sort(reverse=True)
    (r1, _, best), (r2, _, second) = scores[0], scores[1]
    if r1 < 0.8:
        return None
    base = lambda n: re.sub(r"\s+(I{1,3}|L|XL)$", "", n)
    if r1 - r2 < 0.03 and base(best) != base(second):      # 두 아이템 사이에서 애매함
        return None
    m = re.match(r"^(.*\S)\s+(I{1,3})$", best)
    if m:                                                   # I / II / III 는 끝부분으로 다시 확인
        tail = re.search(r"\b([il|1]{1,3})\s*$", bare, re.I)
        if tail:
            cand = f"{m.group(1)} {'I' * len(tail.group(1))}"
            if cand in KNOWN_ITEMS:
                return cand
    for suffix in ("XL", "L"):                              # Lucky/Speed Potion L / XL
        if re.search(r"\b%s\s*$" % suffix, bare, re.I):
            cand = f"{base(best)} {suffix}"
            if cand in KNOWN_ITEMS:
                return cand
    return best


def read_shop_items(rgb):
    """캡처한 로블록스 화면(RGB numpy) -> [(아이템 이름, 확실한지)] 슬롯 순서대로"""
    import numpy as np
    ch, cw = rgb.shape[:2]
    out = []
    with _ocr_lock:
        eng = _ocr_engine()
        for i in range(1, 6):
            l, t, r, b = (int(round(v)) for v in auto_box(f"merchantShopItem[{i}]", cw, ch))
            crop = rgb[max(0, t):min(ch, b), max(0, l):min(cw, r)]
            if crop.size == 0:
                continue
            crop = np.ascontiguousarray(np.repeat(np.repeat(crop, 2, axis=0), 2, axis=1))   # 2배 확대
            res = eng(crop[..., ::-1].copy())          # BGR
            txts = [x for x in (res.txts or ()) if x and x.strip()]
            raw = " ".join(txts)
            if not raw.strip():
                continue
            name = identify_item(raw)
            if name:
                out.append((name, True))
            else:
                clean = re.sub(r"\s+", " ", RARITY_RE.sub(" ", raw)).strip()
                if clean:
                    out.append((clean, False))
    return out


class WinInput:
    """SendInput 으로 진짜 마우스 이동/클릭, 스캔코드 키 입력 (로블록스가 인식하는 방식)"""
    MOVE, LDOWN, LUP, ABS, VDESK = 0x0001, 0x0002, 0x0004, 0x8000, 0x4000
    KEYUP, UNICODE, SCANCODE = 0x0002, 0x0004, 0x0008

    def __init__(self):
        from ctypes import wintypes
        ULONG_PTR = ctypes.c_size_t

        class MOUSEINPUT(ctypes.Structure):
            _fields_ = [("dx", wintypes.LONG), ("dy", wintypes.LONG), ("mouseData", wintypes.DWORD),
                        ("dwFlags", wintypes.DWORD), ("time", wintypes.DWORD), ("dwExtraInfo", ULONG_PTR)]

        class KEYBDINPUT(ctypes.Structure):
            _fields_ = [("wVk", wintypes.WORD), ("wScan", wintypes.WORD), ("dwFlags", wintypes.DWORD),
                        ("time", wintypes.DWORD), ("dwExtraInfo", ULONG_PTR)]

        class HARDWAREINPUT(ctypes.Structure):
            _fields_ = [("uMsg", wintypes.DWORD), ("wParamL", wintypes.WORD), ("wParamH", wintypes.WORD)]

        class _U(ctypes.Union):
            _fields_ = [("mi", MOUSEINPUT), ("ki", KEYBDINPUT), ("hi", HARDWAREINPUT)]

        class INPUT(ctypes.Structure):
            _anonymous_ = ("u",)
            _fields_ = [("type", wintypes.DWORD), ("u", _U)]

        self.INPUT, self.MI, self.KI = INPUT, MOUSEINPUT, KEYBDINPUT
        self.u32 = user32()
        self.u32.SendInput.argtypes = [wintypes.UINT, ctypes.POINTER(INPUT), ctypes.c_int]
        self.u32.SendInput.restype = wintypes.UINT
        self.refused = False

    def _send(self, inp):
        n = self.u32.SendInput(1, ctypes.byref(inp), ctypes.sizeof(inp))
        if not n:
            self.refused = True
        return bool(n)

    # ---- 마우스 ----
    def _abs(self, x, y):
        vx, vy, vw, vh = (self.u32.GetSystemMetrics(i) for i in (76, 77, 78, 79))
        return round((x - vx) * 65535 / max(1, vw - 1)), round((y - vy) * 65535 / max(1, vh - 1))

    def move(self, x, y):
        dx, dy = self._abs(x, y)
        return self._send(self.INPUT(type=0, mi=self.MI(dx=dx, dy=dy, mouseData=0,
                                                         dwFlags=self.MOVE | self.ABS | self.VDESK)))

    def glide(self, x, y, steps=12, travel=0.25):
        sx, sy = RobloxWindow.cursor()
        for i in range(1, steps + 1):
            t = i / steps
            e = 1 - (1 - t) ** 3
            self.move(int(sx + (x - sx) * e), int(sy + (y - sy) * e))
            time.sleep(travel / steps)
        time.sleep(0.12)
        self.move(x + 1, y)          # 마지막 미세 이동: 호버 갱신
        time.sleep(0.05)
        self.move(x, y)
        time.sleep(0.12)

    def click(self, x, y):
        self.glide(x, y)
        dx, dy = self._abs(x, y)
        self._send(self.INPUT(type=0, mi=self.MI(dx=dx, dy=dy, mouseData=0,
                                                  dwFlags=self.MOVE | self.ABS | self.VDESK | self.LDOWN)))
        time.sleep(0.07)
        self._send(self.INPUT(type=0, mi=self.MI(dx=0, dy=0, mouseData=0, dwFlags=self.LUP)))

    # ---- 키보드 ----
    def key(self, vk, up=False):
        sc = self.u32.MapVirtualKeyW(vk, 0)
        flags = self.SCANCODE | (self.KEYUP if up else 0)
        if vk in (0x25, 0x26, 0x27, 0x28, 0x2D, 0x2E, 0x24, 0x23, 0x21, 0x22):
            flags |= 0x0001   # EXTENDEDKEY
        return self._send(self.INPUT(type=1, ki=self.KI(wVk=0, wScan=sc, dwFlags=flags)))

    def tap(self, vk, hold=0.08):
        self.key(vk)
        time.sleep(hold)
        self.key(vk, up=True)
        time.sleep(0.05)

    def type_text(self, text):
        for ch in text:
            for up in (False, True):
                self._send(self.INPUT(type=1, ki=self.KI(wVk=0, wScan=ord(ch),
                                                          dwFlags=self.UNICODE | (self.KEYUP if up else 0))))
            time.sleep(0.03)

    def vk_of(self, name):
        """'F2', 'f', '1' -> 가상키 코드"""
        name = (name or "").strip()
        if not name:
            return None
        m = re.fullmatch(r"[fF](\d{1,2})", name)
        if m and 1 <= int(m.group(1)) <= 24:
            return 0x6F + int(m.group(1))
        if len(name) == 1:
            r = self.u32.VkKeyScanW(name)
            return (r & 0xFF) if r != -1 else None
        return None


class ShopCapture:
    """기록된 위치로 Merchant Teleporter -> 상점 열기 -> 캡처 -> 닫기"""

    def __init__(self, log):
        self.log = log
        self.lock = threading.Lock()
        self.abort = threading.Event()
        self.last_rgb = None

    def run(self, cfg, merchant, only_step=None):
        if not self.lock.acquire(blocking=False):
            self.log("상점 캡처가 이미 진행 중이에요")
            return None
        try:
            return self._run(cfg, merchant, only_step)
        finally:
            self.lock.release()

    def _sleep(self, s, speed):
        end = time.time() + s * speed
        while time.time() < end:
            if self.abort.is_set():
                raise InterruptedError
            time.sleep(0.03)

    def _run(self, cfg, merchant, only_step):
        import mss
        import mss.tools
        from pynput import keyboard as kbmod

        sc = cfg["shop"]
        pts = sc.get("points", {})            # 직접 기록한 위치 (있으면 자동 위치보다 우선)
        h = RobloxWindow.find()
        if not h:
            self.log("상점 캡처 실패: 로블록스 창이 없어요")
            return None

        speed = max(0.5, float(sc.get("speed", 1.0)))
        inp = WinInput()
        self.abort.clear()
        prev = RobloxWindow.foreground()
        was_min = RobloxWindow.is_minimized(h)
        pause, resume = inp.vk_of(sc.get("pause_key")), inp.vk_of(sc.get("resume_key"))

        def target(key):
            x0, y0, w, hgt = RobloxWindow.client_rect(h)
            if key in pts:
                fx, fy = pts[key]
                return int(x0 + fx * w), int(y0 + fy * hgt)
            if key == "open_shop":
                g = find_green_choice(h)
                if g:
                    return g
            ax, ay = auto_point(key, w, hgt)
            return int(x0 + ax), int(y0 + ay)

        def click(key):
            if RobloxWindow.foreground() != h:
                RobloxWindow.activate(h)
            inp.click(*target(key))
            if inp.refused:
                raise PermissionError("윈도우가 입력을 거부함 (로블록스가 관리자 권한으로 실행 중이면 "
                                      "이 프로그램도 '관리자 권한으로 실행' 하세요)")

        png = None
        step = "로블록스 창 앞으로 가져오기"
        listener = kbmod.Listener(on_press=lambda k: self.abort.set() if k == kbmod.Key.esc else None)
        listener.start()
        try:
            if not RobloxWindow.activate(h):
                x0, y0, w, hgt = RobloxWindow.client_rect(h)
                inp.click(x0 + w // 2, y0 + 5)
            self._sleep(0.5, speed)

            if only_step:                     # 클릭 테스트
                click(only_step)
                return None

            self.log(f"{merchant} 상점 캡처 중… (중단: ESC)")
            if pause:
                inp.tap(pause)
                self._sleep(0.8, speed)
            step = "인벤토리 열기"
            click("inventory")
            self._sleep(1.2, speed)
            click("items_tab")
            self._sleep(0.6, speed)
            step = "아이템 검색"
            click("search")
            self._sleep(0.2, speed)
            click("search")
            self._sleep(0.3, speed)
            inp.key(0x11)                     # Ctrl+A, Backspace
            inp.tap(0x41)
            inp.key(0x11, up=True)
            inp.tap(0x08)
            inp.type_text(sc.get("search_text") or "merchant teleporter")
            self._sleep(1.2, speed)
            step = "Merchant Teleporter 사용"
            click("result")
            self._sleep(0.6, speed)
            click("use")
            self._sleep(0.6, speed)
            click("inv_close")
            self._sleep(3.0, speed)           # 순간이동
            step = "상인에게 말 걸기"
            inp.tap(0x45, 0.12)
            self._sleep(1.5, speed)
            for _ in range(4):                # "클릭해서 넘기기" -> 선택지가 뜰 때까지
                if "open_shop" not in pts and find_green_choice(h):
                    break
                click("dialog_skip")
                self._sleep(0.8, speed)
            step = "Open Shop 누르기"
            click("open_shop")
            self._sleep(3.5, speed)           # 상점 페이드인
            x0, y0, w, hgt = RobloxWindow.client_rect(h)
            with screen_grabber() as s:
                shot = s.grab({"left": x0, "top": y0, "width": w, "height": hgt})
                png = mss.tools.to_png(shot.rgb, shot.size)
                import numpy as np
                self.last_rgb = np.frombuffer(shot.rgb, np.uint8).reshape(shot.size[1], shot.size[0], 3)
            step = "상점 닫기"
            click("shop_close")
            self._sleep(0.8, speed)
            for _ in range(3):                # 상점을 닫아도 대화창이 남을 수 있음 -> 빨간 버튼(나가기)
                red, green = find_green_choice(h, "red"), find_green_choice(h)
                if not (red and green and green[0] < red[0]):
                    break
                inp.click(*red)
                self._sleep(0.6, speed)
        except InterruptedError:
            self.log("상점 캡처: ESC로 중단됨")
            png = None
        except Exception as e:
            self.log(f"상점 캡처 실패 ({step} 단계): {e}")
            png = None
        finally:
            listener.stop()
            try:
                if resume and not only_step:
                    inp.tap(resume)
                if not only_step:
                    if was_min:
                        RobloxWindow.minimize(h)
                    elif prev and prev != h:
                        user32().SetForegroundWindow(prev)
            except Exception:
                pass
        return png


# ================= 감시 스레드 =================
class Watcher(threading.Thread):
    def __init__(self, get_cfg, log, on_new_biome=None):
        super().__init__(daemon=True)
        self.get_cfg, self.log = get_cfg, log
        self.on_new_biome = on_new_biome
        self.on_server = None
        self.last_server = "start"
        self.stop_evt = threading.Event()
        self.db, self.cache = None, None
        self.logs = LogTracker(lambda: self.get_cfg().get("server_link", ""))
        self.posted = {}
        self.errs = {}
        self.shop = ShopCapture(log)

    def run(self):
        self.log("감시 시작")
        while not self.stop_evt.is_set():
            try:
                cfg = self.get_cfg()
            except Exception:                 # 설정을 바꾸는 순간과 겹치면 다음 차례에 다시
                self.stop_evt.wait(0.2)
                continue
            self.guard("로그", self.tick_log, cfg)
            self.guard("캐시", self.tick_cache, cfg)
            self.stop_evt.wait(cfg.get("poll_sec", 1.0))
        self.log("감시 중지")

    def guard(self, name, fn, cfg):
        try:
            fn(cfg)
            self.errs[name] = False
        except Exception as e:
            if not self.errs.get(name):
                self.log(f"[{name} 오류] {type(e).__name__}: {e}")
                self.errs[name] = True

    def server_state(self):
        return self.logs.state()

    def allowed(self, cfg, ev):
        """알림을 보낼지 + 안 보낼 때 이유.
        내 브섭 = 내 링크로 알림 / 공섭 = [공섭] + 그 서버 링크 / 남의 브섭·따라 들어온 서버 = 안 보냄"""
        ev["server"] = "private" if ev.get("mine") else "public"
        if not ev.get("job"):
            return False, "게임 밖"
        if ev["kind"] == "present":
            return False, "들어왔을 때 이미 있었음"
        if ev.get("mine"):
            return True, ""
        if ev.get("in_private"):
            return False, "내 브섭으로 확인 안 됨 — 내 서버면 ‘내 서버로 접속’으로 들어와 주세요"
        if ev.get("followed"):
            return False, "링크·친구 따라 들어간 서버"
        return True, ""

    def tick_cache(self, cfg):
        if not cfg["webhook_url"]:
            return
        path = find_db()
        if not path:
            if not self.errs.get("nodb"):
                self.log("로블록스 캐시를 찾지 못했어요 (로블록스를 한 번 실행해 주세요)")
                self.errs["nodb"] = True
            self.db = None
            return
        if path != self.db:
            self.db, self.cache = path, MerchantCacheTracker(path)
        for m in self.cache.poll():
            self.merchant_arrived(cfg, self.logs.cache_event(m))

    def tick_log(self, cfg):
        biomes, merchants, opened = self.logs.poll()
        state = self.server_state()
        if state != self.last_server:
            self.last_server = state
            if self.on_server:
                self.on_server(state)
        for ev in merchants:
            self.merchant_arrived(cfg, ev)
        if not cfg["weather_webhook_url"]:
            return
        for ev in biomes:
            b = ev["name"]
            if b not in cfg["biomes"]:
                self.log(f"새 날씨 {b} → 날씨 설정에 추가됨")
                if self.on_new_biome:
                    self.on_new_biome(b)
                continue
            if not cfg["biomes"][b].get("alert"):
                continue
            ok, why = self.allowed(cfg, ev)
            if not ok:
                self.log(f"날씨 {b} (안 보냄: {why})")
                continue
            self.log(f"날씨 {_tag(ev)}{b}")
            threading.Thread(target=send_biome, args=(cfg, b, self.log, ev), daemon=True).start()

    def merchant_arrived(self, cfg, ev):
        m = ev["name"]
        if not cfg["webhook_url"] or not cfg["merchants"].get(m, {}).get("alert"):
            return
        key = (m, ev["job"])                       # 같은 서버의 같은 상인은 한 번만
        if time.time() - self.posted.get(key, 0) < cfg["repeat_sec"]:
            return
        self.posted[key] = time.time()
        ok, why = self.allowed(cfg, ev)
        if not ok:
            self.log(f"{m} 감지 (안 보냄: {why})")
            return
        self.log(f"{_tag(ev)}{m} 도착!")
        threading.Thread(target=self.merchant_job, args=(cfg, m, ev), daemon=True).start()

    def merchant_job(self, cfg, m, ev):
        send_merchant(cfg, m, self.log, ev)
        sc = cfg["shop"]
        if IS_WIN and sc["merchants"].get(m):
            png = self.shop.run(cfg, m)
            if png:
                items = self.read_items(self.shop.last_rgb)
                send_shop_image(cfg, m, png, self.log, items, ev)

    def read_items(self, rgb):
        if rgb is None:
            return None
        try:
            return read_shop_items(rgb)
        except ImportError:
            self.log("이 버전엔 아이템 이름 읽기(OCR)가 없어요 — 사진만 보내요")
            return None
        except Exception as e:
            self.log(f"판매 목록 글자 읽기 실패: {e}")
            return None


# ================= GUI =================
# 창·작업 표시줄 아이콘 (32px, 128px PNG)
ICON_32 = """
iVBORw0KGgoAAAANSUhEUgAAACAAAAAgCAYAAABzenr0AAAFO0lEQVR42sVXW2xUVRRd+5xzp/NqO/RpSx+YGDWYIDJEfMVp+RHR
KEbhw5j4iI+QmPDhI4bElEaN/hg14YeExJgoxiIlBIkCkjIGXw0joDK0vHzglL6mnZl25s7MvedsPzoqH9AHFFyf9+5z1z77rLXP
vsA8gpkJ/xeYWQBAIpFYNjIy8lLpmZxpnZrPnX/Y0eGtrKjoZuBg6RVdiwQIgCQit/9E/KNAMNiaSqUGrlnpDx/eYgHA1/u+esO4
LjOzTiaTr5Yqo64q+ZYtU+Td2z9bN/DXOdZa55mZk8nk81c9gZ6eHgUA3V2f3Bnr/cEuFPI6n88XSwmsuzBm3jXQ09Oj2tvb3d27
d9waKg/tam5d5CWSxnWLYmrnwsz2W2quao/FYmr58uXOFzt3Lq0sr9xbU1tbWxlaYLR2BRHpqUiNeU2go6NDtLW1CSJyATj793/Z
FvT5u5RStY0LmzURSWb+N15KybNNQMxEDACdnZ2mvb3d3bx5c/BYLLapKlS132hT29jUaiyPRzpFB0T/WZ6IrLl4eEbs2dN9Y3Wo
/qFQ1YIXpBA3JEdH0NTSytU1tZQ49yeaWlrBzGBm1+fzqbGxsZerq6vfZWZVqtrc0LV2rQSAN1/f+OjB/fsO98WP59Pj45xOjfPQ
4KBbyOcNM3P/iTifOX2Ki8Ui53I253I5h5k5lUp9MFsbXjTg+OLFDABHjv36R7yv/7bGhga6+aabnMVLlsimllaZs20AjELeRlVN
DbTWYDYQJAgAhBArMEs1XvIIIpGIikaj7n0rV25oaWp8X0qpQ5UV0uf3wx8MQgZCuK6uDvfecycWNjVDaw3btiGEYCmlGRsbW9LQ
0HBiShJkLkcD1NHRQSuqqqxvfj/T5/X6FoHZWJYUpMqwJ/o9RkeGccP1i7D6/lV4YPUqtLa0AIALQA0PD2+tr69/biYdTOcCBiBW
b9hQINDnfp8XUpCRBIxnJpDNZWEJQt/Jfrz19jtY8+havPLaRvzwY68yxpi6urqnM5nM3UTkTnctT2vDeDzOAEhIccAYDbAWggiJ
4VHY2SyYAAKjvDyIdDqFj7dtw+NPPWPWPfGk271zl8jmctuYuQmAudSwMq1KF0+JkbPZ/Emvx3IEseUYw4nzg2S0C6gysGG4xgER
cUV5uRFSydiRo55D336H8NJbK8O3LVnzRmfn5q6uLnkxUdJMrZeIeP369QsaFgROeaWoHs0W+IsDh4gEQVkW8tks8vakEVIJpSwY
NmctT9kOy+vf/Uvvd78ASF12K/6nu2mtC6xNXnnLMDCUYNcYqqisQj43CWlZ2mN8Urtumll3KuatfT8fnbhw/YVtek4a+AeBQIAF
gRmEgaERlPl80K4DXSy6lscjSaifBMu7Tvf1vdff3z8RiUQUAMnMNB35rBMYHh62lLI86ayNZHoCSim4xYLr8fmV4zh7k4N/tZ0+
HY+Hw2ELAEWjUbd03nxFtyEzg4gQAAJKCf9AIom841KgzOuW+YPKzk4ciB85/GDJ+zIWizlzbfvTVmDTpk0EAMGQr5wB77mhEUgp
tZRC2dnJI8djvY+UdirmNATMdR6oKQ9V2wVHjYyntbKUmsykB1ODiTUAJgDIyyWfjQYEAAT93vqxTBZ2wWHtFHP5yfTD58+f/xNT
t+Zlk89ahA5T49B4xhhjVNGefPa3U6d6I5GIwvbtV0Q+6yOYsAsNo6mMyGXS7547e/LTcDhsRaNRB1cbJT/jscfWbbtl6bIfAYi1
U2W/Zj+hAgDCt9/xYnNzc+NcxrirhXkn/xt3z5Da3DefFgAAAABJRU5ErkJggg==
"""
ICON_128 = """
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
"""

# 배경 그림 (프로그램 파일 안에 넣어둠 — 파일 하나만 옮겨도 그림이 나옴)
BG_IMAGE = """
/9j/4AAQSkZJRgABAQAAAQABAAD/2wBDAAMCAgMCAgMDAwMEAwMEBQgFBQQEBQoHBwYIDAoMDAsKCwsNDhIQDQ4RDgsLEBYQERMU
FRUVDA8XGBYUGBIUFRT/2wBDAQMEBAUEBQkFBQkUDQsNFBQUFBQUFBQUFBQUFBQUFBQUFBQUFBQUFBQUFBQUFBQUFBQUFBQUFBQU
FBQUFBQUFBT/wAARCAJYAlgDASIAAhEBAxEB/8QAHwAAAQUBAQEBAQEAAAAAAAAAAAECAwQFBgcICQoL/8QAtRAAAgEDAwIEAwUF
BAQAAAF9AQIDAAQRBRIhMUEGE1FhByJxFDKBkaEII0KxwRVS0fAkM2JyggkKFhcYGRolJicoKSo0NTY3ODk6Q0RFRkdISUpTVFVW
V1hZWmNkZWZnaGlqc3R1dnd4eXqDhIWGh4iJipKTlJWWl5iZmqKjpKWmp6ipqrKztLW2t7i5usLDxMXGx8jJytLT1NXW19jZ2uHi
4+Tl5ufo6erx8vP09fb3+Pn6/8QAHwEAAwEBAQEBAQEBAQAAAAAAAAECAwQFBgcICQoL/8QAtREAAgECBAQDBAcFBAQAAQJ3AAEC
AxEEBSExBhJBUQdhcRMiMoEIFEKRobHBCSMzUvAVYnLRChYkNOEl8RcYGRomJygpKjU2Nzg5OkNERUZHSElKU1RVVldYWVpjZGVm
Z2hpanN0dXZ3eHl6goOEhYaHiImKkpOUlZaXmJmaoqOkpaanqKmqsrO0tba3uLm6wsPExcbHyMnK0tPU1dbX2Nna4uPk5ebn6Onq
8vP09fb3+Pn6/9oADAMBAAIRAxEAPwD9UKKKKACiiigAooooAKKKKACiiigAooooAKKKKACiiigAooooAKKKKACiiigAooooAKzd
Xf7iVpViXEvnXDt2oN6SvIhmfy49lO0+H+OoX/eXNaSJsFB2SfKgeoqe71Dv30GKH1m3N3v3v/AtWbyby4/96sG/m8v5E/hpNnXS
p3Ks032q530s3+q2Uy2T+P8AvVYhh8yVP97+VZnpPQ0rZPIiRP7tL/y0oShKo4yqf+Pl/wDeqeobX/WmrD0FSG0kP7vf/tNS0+gB
6VzHiH9xc/8AAf6mulSsDxVD+8hf+8pWkyqPxk1SWz/wf3arw/v7ZP8AbjFSQ/63/eX+VI2JarX9n9utnT+P+F/9qrNFAIh028+1
W3z/AH1+WT/eFWZv4HrPmT7Dc/af+WEnyyfXsa0EoEzn/ENn5ke//K1c0q8+3WML/wAf3W/3h1p14n7p0f59v/jy96ztHT7LczW2
/fG37yN/7woNDZeH7bbPbOm/d/496ivMtb0r+yr7yf8Alg3zRv8A7P8AiOhr1B/76Vh+J9K/tK2/66fNH/syen0aqIRyWg68+lX3
nffT7sif3h/iO1d7cwpd23nQ/OjLu/8A1V5S6Okvz/I6t8yf3WrrvBPiFE/0C5f5G/1b/wB0+n0PagbL8yVBXQX9h5nzp9/+5/er
BdKCkxtc1r2iPHL9ss/+BQ/1FdHvop3A4tLn7XFvT761dtpvMj30a3on2SR7+z+5/wAtIv6iqFncpBHv/gb5v92kQa2+h/nqDz6T
zqAILCb7JJ9jf7n/ACz/AMKuPWffw7496f6+P5lq3bXKXdskyf5NAXuNesfWLD90lyn31+9/jW5SbKszZzaP58e+h/8AVed/y0X7
1Me2/s3Unh/5YN80dTf6uT/pm3ytQIsJ88e+pkf+OqcP+iSeT/A33asJ/rdlQUixRSbKWgCF0/7+LVm2m8+L/bWqz/63/e+X/Co9
+yXzk/4FQOxo3MPmfOn31op6TeZHvoqyD6hooooPnAooooAKKKKACiiigAooooAKKKKACiiigAooooAKKKKACiiigAooooAKKKKA
ILyby7Z3rG+5FWjqr/Ii/wB5qybx9kSUmdtCOg6wh8yXf/drTqvZpsiqWZ6ZUneRXn/1VIlR3L0qUF8vulXUpv8Ax2sF08//AIE1
X7+bzJNn95qjRP4/9ms2d9P3Ild/3eyrFmn7z/gP9agf/W1chT/0EUjSb90tU1KSpEqjnKdn/rH/AN2rD/wVFb9f+A1Y2UFNjKZ/
yyen0qUEiJWV4kT/AEaF/wC7J/OtO2f93/u/LVXXod+mzf7OG/I0FwdpoydKffY/7rFf61O//oLbqo6O/wDrk/4F+XFaL1J0vRsn
/wBZ89NpLP8AjSpKBEbwpPG6P9xqgs/3H7l/4fuv/eFWKimh8z5/41+7QCH3Kfx1kJCn2n7N/HF+/tv90/eStlH8+KsPWEf5LlP9
fbNu/wAaBo1oX8uTZTJofMieH+9/46e1SQumpWyTQ/3d3/1qlT9/FQI878W6b/y+J/uzp/X+hrlkm8iSvVdYtv43+dJflk/2v/1i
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
/P3203+vi/v/APLQf/W70y8h8iXelLqum+X/AKTbfJPF8yv/AHW/z1qazvE1W23/AHH+7In91v8APSggqOiXcWx03p/Elco8L6Vf
PbP/AKj+F66x4fsnz/8AfVV9V01NStv9v70b/wCfWgsxUT+ClsP9Xs/55fL/AIfpVa2m/gf78VWf+Wm/+8tWQSPQlLQlBBm68n+j
Q3Kf8svvf7pqjv8A3if7Xy10c0KT2zp/Ay7a5rY/l7P44v6UElr/AJaVPbf3Ki/uPUv3KACZE/76pUouu1FBQ1P9bsoom+SRHoqA
Pq2iiirPmgooooAKKKKACiiigAooooAKKKKACiiigAooooAKKKKACiiigAooooAKgvPktn/3anqrf/8AHt+VBS+JGKn+tf8A4DVm
171Wi/1T/wC9/SrNt/qnqD0Zliq97/BViobj+CrMo/Ec9cpm9f8A66fyq1N+8vn/AN0VXvP9a/8AvGpx/wAfM34fyqD0X0Llr3qZ
/wCP/Pao7b/VCp/+Wf8AwE0HGzHT/j5mT+8ppbN/3ez+7Uf3L3f/ALVPm/cXv+w1B2F2H/7Go/uU6CnTJ+8/3qDDqVblPMi/3als
3/d/7tJUNm+yXZ/nNBp8SZcuU8uX/eqGrrp59t/u1SqzOL/Akh/dyVV1628vZcp9+rCJ+82VcuYfPtnR6gOa00zPhdJ4kf8AgauK
1Wz+w3Lp/A1dLYO9pK9s/wDvLVXxPZ+fbecn+9/jQdlP3J26MLC5+1WyP/H91vqOtTTJ58Wx/wDdb6H/AOvWHolzsufJ/wCev/oQ
/wARW9/n8KC5LlkU7D/V+S/34qV/kqDUn+w3KXP/AAFv8/SrH+vj3p/vLQUXIX8yLfTqq2aOkmz+Bq1EhoMnoZd/YJPG8L/clWuX
tpntZfsb/wDAfw/zxXcTJ5lcn4ns/Mj+0w/fX/INDNKc/smhpV5/B/wJf61vI/mV57Dfv5aXKfwt8ye//wBl/Ou20q8S7iR0fekn
zLQKoiHWIf3W/wDg+63+6e/4GuRv7D7dbTWc38Xy/wC61egTQ+Z9/wDzmuOv7byLl4f7v/jw7H8v5UmTFnlGz7JI8M394r/utTJr
b7XH/wBN4v8A0H/EVv8AjbTfLuftKfcn+Vv98f4iuctrnyPn/jX/AMepgT6bfva3KOj7J1/8er0Gwv01KL7TD8k6/e/z6V59qVh/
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
/wDZVzZ6l9xFk8iT/cb/AAbBpPQ6Irm9063/AI+4v9tazb+w+3Wzwv8A5aizv/8AvutSZPtcW9PvrTMv4cjzyaGbTrn5/wCH/wAe
q/bXnnx7P71bGq2CX0f+7/30tcjNvsZaDsT5h2pW3kXP+w1VUd4JEdPvrWvC6alF5L/JPWW6bJf92g0N2z1JNStkmR6kmh3x1y00
z6Vcpcp/qJ/vJ/dfv/jXQaVqSXcaJv8A916CGUrmH/x2nWFz58f2Z/8AgL1p3ltWNeQ+RJvSgDE8Q6I/+uT78VReG9b8j/Q5v+PV
vu/9M3/wrpfO+3R+cn+vj+9XL69o/l/6Zbf6j/lqn/PNv8KCTp/9XJv/ALtO17Tf7VsftMP8P3krmtH1t4/9Guf4fl/4D/npXX6V
N5cuz+Bv/QqAOV01/wDlj/d+7XcaVef25Y7Jv9fH/nNc94k0r7JL9sh/h/gp+iXnkXKTJ/wKgzZZ1izeP99/HF8rVdd99t/vKP1q
eH/ic+c7/wB3y2/3qjhh8i2tkf8Ah+9+FWScFrH/ABJvFDv9yOfEn59f1FaN/D9qsn/3dy1n+P5t+ron922Df+PmpfD159r01Ef7
8Xy1BaKWlTfwf8Bb+lXNKm/0l7Z/uSrWc6fZb50/2qXzvI2TJ/yybd+VAXLqW3nxeS/+7/wIVWs5vLvoX/4C38q05v8Aj5d0/i/e
fnWbqSeRcpN/z1/mKsDbdN//AH1XL3ieRqX+e1dX/rLbf/s7qwPEkPl3ttN/z0/rQQymlSwVGlSr/rUoJFmTfE9FS0UAfUFFFFB8
4FFFFABRRRQAUUUUAFFFFABRRRQAUUUUAFFFFABRRRQAUUUUAFFFFABVPUP9alXKqah/BQVH4ijny7lP9pT+lMvP3ciPRc/u/Jf+
7J/PipL9N8VB2rdDE/1tTVVT54t/9371Wt9QDOV1X93qM3+1hvz61esLnzIv/HaZ4kh/1M3/AGzb8elZ9nN5ctB6SXPTRuo+yRH/
ALrVHN+4uXT/ADzR/rP+BUty++OGb/tm34UHNtIbc/v7Gb/Z/wD11j6PNvsv+ubOv61po/30rB0r9xqV/bf7QkX/AHTQdFOOjNLU
rbz7b/dauU0S5+w315bf8t4J9y/7r812afPvT+9XmPiH7TpXj9LmH/l5ttzJ/DJtP/16TNqet0dJqXh7zP8AiZWHyeb/AKyL3q9o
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
bPYyfY9S/ff887j+9VP7M8EqQo/nIq/Lv+9j61YElnN+8f8Az3roHrn4f3cr/wC6a66zhSC2+2XP3P8Almn/AD0b/CgViF4fskWz
/lpLhv8AdFXbz/S7Hf8A5+b/AOyFZD3Lve/P99o/5GtrTf8ASrZ4f9l1/wDZhQM5fXk/eW0396P/AOvWa9amt/8AHjD/ANMpf0as
rfQZMsR/6pP92imI/wC6Sigg+p6KKKD58KKKKACiiigAooooAKKKKACiiigAooooAKKKKACiiigAooooAKKKKACiiigDHuv9b/31
VO/PnxeT/wA9MrWhfHZc1nX/APrYf94t+lJnoUuhFpr+dpWx/vw/0qjZv9kvXT+DdVy2/wBF1f8A2Llf/HhVDVUeC+3/AOeP/rVJ
2Q3ce5bf/iXXu9PuN/LvV3Zn9z/B95foaiT/AE6y2fxrTNNm3x+T/HH936dxQZv8UU7+Hy5N/wDz0/nVWZP3f+7/ACP/ANetq5hS
ePZ/wJayUT+B/wDdb8aDenLmXmSWFz/BVyZPLrIh/cSf7a1qQvv+T/nn/wCgGgJqzueffE628uXStST5HgZ4d/8AvfMP1H61seHt
STWdI2f3l/8A1/kan8eaV/avhbUrZP8AXxr5sf8Avod38hXlng/xJ/Yd98/+ol/rQb0/ejY9bs5vt2mvDN/r7b93J/j+VX9Km+5v
/wCucn1HSsVLnyNShvE/1FyoVq1rb/RLnZ/BL/kUIwrQOiSoby5+yWzv8ibf434VfrS2z+ZH89VtYmto7L/SU875vli25aRu2BVn
Ajw74o/Eh9Gubb/hHrC4v52z/pdxGRBL/uDrJz3+7XkCeKpvE9y9/rdzNf3S/di/hjx+gH0r6B1LwZqvjvV7n7fD9ghl+WS4/ijT
/nnH6t6noKw9V+BVnHrem6VYfubWTC3rp/FEp3bM+rd/wrI9SEoxtrqczoWj+KvFX9mwzf6Bp1zs+zQw8LGjZ+c/gvT869Jf4RpY
2SfY0fYvzN/z3Zv7+e/0r1C20qGDyf3P+r+7/s8YH6cVppbUHPUxj0PGraG/sfn2f2kn/Pxb8Tr/AL69/wCdamj68k/+pm/3k/xB
r0DUvD0N7++h/wBGuv8Anqn9R3FcXrfhiGeX/T0+wXX/ACzvrfj/AD9DVFwxManxFj7TDdff+SuU1jw8mjXv2mw/0Z5W89f7jOOo
I9/WtC503VdD+d0/tK1X/ltD9/8AFf8ACkhubbXLF0R//wBYqTsjbo9DoET+2LG2m/u/yNZHzwXqOn7mdf8AvmRe4Iq/4Sm8u2e2
/wCef3f900zXofssnnf8C/8A1VRK3cehr2155/8A8RUk0KSfcrm/Of76fI6/5/8A11tWF+l9Fv8AuTr8rf71O5nKnyla/sEuo9lz
Dv8A/Ql+hrm7zTZtK+f57m1/vovzL9R/UflXeP8AP8j1nzabNB88L7/9ikVCoclDeb9jp/32lXYdQ/v1NeaDDdyu8P8Aod1/F/db
6r/XrWTc+dpv/H4mz/psnKf/AFvxoNrxkbL7H+5Wbc2CP86fI/8A4631pkM38aPVv7T5n36BWOevIfM/c3Kf59jXGa94DSeV5rb+
L+5/7Ovf6jmvULm2SeP5/nSsWazmtf8AbSrE1c8803xDeeHPJhv981r91X67f+Bd/wCddjYeJ7a7j+R9/wDsPx+tLc6bZ6r/AK5N
jt/3y39K5688Kzab/wAef76D+5/geo/Wgj3kaV/NDqVz/Anmr80W7Ncnqum/2b9z57X+H/Z9jWnsSP8A29v3k/jX/H6ipU2T/wC3
QJ6mRZ3Pl/uZv9R/f/55/wD1q1raZ7Gs680d4Pnh/wC/P+FQ21y8HyP9z+5/FHQZ7Hd6brEOpRfZtS+dP7/8S1G/hub7cj20yfZW
/j6/p60aD4Vv9cjR4U8mBv8Al4m4/IdTXfabpVn4Stvvvcz/AN9/vfl2qC739TAsPCsOnf6fqv8AD/q7f+Jvr/hVC/1J9SuX+58v
yqifw1Z1jVf7RldPtOyf/wAcX29jWLDC9rv3ps+ahFMcj/8AEyh/2o5P6Vv6JN5F9/3xJ+Rwf51ze/8A4mVh/wBtF/Stuwf/AE5P
+mvy/nVgV/FVn9l+3p/zzbd+uf5Vzddp4tTz/n/5+bT/AMeAxXE/8soX/vKKDNkqf6pKKcn+qoqxH1RRRRUHzgUUUUAFFFFABRRR
QAUUUUAFFFFABRRRQAUUUUAFFFFABRRRQAUUUUAFFFFAGfqX9+s508yX/gP860dSf7if3lP6VSoO6l8Jm6rC/wBm3p/rIv3i/hTN
U/0q2hmT/lsu78a0XrHmieCO7s/44W8+P6VB1xfvIdpdz9z/AL5qzf8A+iyJeQ/8CrOhdPM/2Jf8itaHZPFsm+43ytQXU0dyy+z7
N9pT/eaqGpQ/8tk/4FUmmzPBK9tN/D/48tWEh8vfbfwfw/Q/4UGHwMw7yH/ltT0m8vZN/d+Vv901PND5e+H/AIFVVE2fJ/eqTsXv
IvTJ5nz/AOeK+edb0r+zvEF5Yf8APKQrH9D80f6HFe92c337Z/4fu/h/9avOPi1onl3NnqsP/XCT/eXlf6iqCHuysR+APEPn239j
3j/P/wAuzv8A3v7ld9Zzfarb+5PbV4hc/wCl7LmH2b5K9J8JeLf7ViTf/wAhGNfm/wCm6f40G7R6HZ3PmbHq/wDZv4/vu38dc7ps
32S92P8A6i5/1f8AsvXWWj/wUHkVVyMcltspPsafaUm2fOuf1xn+VWqKDluJspafRQSM2VDc2cN3G6TIjo38L1ZooA5K50G50r57
D99D/wA+7/0/z+dYV/oOla/L5yf6BqP/AD2h+R/8Gr0esvUtBttR+f8A1M3/AD1T+vrQddOty7nm9m954Z19Ev3S5gl/5eE43I3q
PZv510HiSwTUdNdKpeLdKvP7N2XP77y/mjuE/kf/AK/51f8ADdyl9pKb/vr+7k/3h/nNB6inzJVOpiWH+l6bD/z3j/d/8CFFmn2W
587+BvlkR/51mXlnqWj63efZoftNq/7zYn319cDv+FPh8SW2q/6l/nX5ZE6Mv1HX60HRe52STeX8j1HbX6T7/wDZ+Vv73Ht/Ws3T
b/8A5Yv9+P8A9BqnrcPl3KXMNz9mdv8A0If/AFqDLlOnkSGf/Wpv/wBv+Jarzab/ANtk/wBusHTdbvI/kuUS5g/5+IePzWuhtrxP
4H/4B/8AWp8xk1KBg3nhhE+e2f7G/wDc6p+X+GKybm2ubT/j5TZ/tpyn+frXe+dDP9/5P/QahksP7lIpVbbnFw76k37K3Lzw9D99
N9t/ufd/LpVJ7CaD+Df/ALcX+HX+dBupxZj3Om20+9/uP/fT+o6VT/sqaP7nzp/sf4V0iQwz/fhT/vmpUsLOP/ljD/3zQO5xE1hb
T/Jcwp/7N+fWs258JOn/AB4PNN/6M/Mf1r1L+zbP7/2aL/vmpJr+zsY/300Vsn+2wFWZ83ked6P4A1XUf+Pl/saf9PGHf8l/xrst
K8DaVp2x5oftk6/8trjHy/QdBUM3jD/nwtnm/wCmsvyJ+H8R/Kuf1u51LUov+Pn5/wDd+Rf+A/4moIs2dFrHi2w03/lsmz/nt/Cv
+NcXrfjD+1f3Nm/7tv8Alr/E3+FYd54bv7r/AI+Xhuf7r7ijL9O1czN4e1W0ud6Q/d/jhkH9DVht0On+eCrlheefvTf8lcnDqWsQ
SbNjv/11jrVh1iZN/nab/wB+aLCubVymy+sP+uh/lWh53kSwv/dZG/WuUfXke+sN8MqbZ/ubfauptkm1H/U2Fx/vuuxfzNBodHrc
Pn6TbP8A88pHi/PpXDaPYTajFDDCm91Xb/s8eprvvJ/4lFylz9xdk/5da5C/8SJ89tpqfZrX8magTFm+zaN8ibLm9/v/APLOH6ep
orNhhef+CigzPqeiiig+cCiiigAooooAKKKKACiiigAooooAKKKKACiiigAooooAKKKKACiiigAooooAy9XbEkL/AN3NV0T+CrOo
/wDHwn+7VZH2RI/935aDth8CEmheqOpJ/o1teJ9+P5ZPp3rUSakfY++H+8tBalaxx1m6fvof+eDeX/VT+Va1tN/n3rDmP9l+KEs5
fuXMe1X/APQf14/GtZH8j5P87qyPSkr28y1cp5myZP8AXxfe/wBpKtJN58e9Pvr/AOPDvVWF/wCNKds+yyps+433f9lvSqOWS6Fm
5h8+Pf8A5xWXND/B/drYs5vM3pVO8h8uXfSYU5290x7l3g2XKffj+9+H/wBao/E+mw6zolzbfwSruV/5H8K0Jk3xVV01/Pt5of8A
ng3/AI43+FM6f7x4bZo9jK9s/wAkisd3+y3cfnXS+ANN8/xSmz/nmf8AgPIq54z8MeRqX2xP+Wvyyf747/8AAh+tbnwls0kvbm5/
55Yj/qf6UG9SdoOR1F5Z5E1vN99f8hx/nrWnoOpPP+5m/wCPqP8A8iej1f1LTftUaOn+uj/8eHcfjWTNZ+RKkyf59vrQebzxqRt1
OpR/MqWs2zud+z/a+6/97/69X6Dga5R9FMp9BIUUUUAMop9MoAY6ZribjSzoGt4h/wCPK9+6v/PKRe30I6V3NUdVsPt1k8P/AAJX
/ukdKDelU5JeRxPip3tLZLyFHfyPmbZ97b3/AE/lWB9m0fX4vtKP/pX/AD2h+SWP69/zrsv9fE6Onz/dZP51x9/4es7q9/fb4bqL
7txF8j7fr3/GrPS6EO+50q+h875/+ec3/PQeh963NS0pNc0h4f8Anqu6N/7rdjWXqWm6xa23kun9q2v3luIfknj9yvRvfFS+G9VS
7/0bf/uo/G1/SoN1LmR5/barc6bfPbTTTQurGu20rXvt0Xk3Ox5/+Wbp/wAtP/r1V8eeG/3f9pInnfwz/wB5fR/6VxH2lIJPvun/
AE2Tj8/eg0vc9Jm8Q/2VL++eXZ/C8q5X8xzWhbeLbD773KQ/7e7cv/1vxrmLO/8A7VsXhmdPtX+78snvj+f51yt4k0Er7ETf/c3b
KAajI9sttVS6iR0dJkb+OJsr/hUqfZp/9/8AKvniG/e1uf3P2vR7pv8AltF+73fllG/EV09t4z1ux+/9n1VP+/Ev9VP5CrMuRdz1
2bTUk/2/9+qF5o80cb+Tv3/99/4Vx1n8WrOD5Lz7Xpv/AF9x5T/vpcj+VdPYeM7bUY/9Gmt7lP78Umf5VAWmjHuUuXl2XOpX1t/s
IojX8wCf1qC28PWFpL50MKTP/wA9pm8xvzauo/tuGf8AgepHvLb+NE/75FBtd9jm7+F54vkR9/8AsfxVmpvT76On/Aa7PztNgjea
bZCi/wAf8NUrnxPokH3Lm3m/z9KBc/SxzLp5nybN9QTaDNPF8if9910f/CYWH8CRP+f/AMTWff8Ajywtf4If+/ZP+FAe92Me28H/
AN+83/7CLWrbeCYfvpC//A+Kyn+J0yf6mHZ/3wn+JqjeeMNV1iL77/N/c+VfzqxXOjvLPStH8n7Tc28M275UTl2qpqXjNIPktof+
BzVx15prz31h8+x2n+rdPetyG2hg/wBt1/jflqgLm54eea+sbz7T/wAt4HX/AArgIU8iSaHZ86t9967zw9N/p2z+9j9ciuV1VEg1
K5R/n6SL/I1ZEiu9zN/foqN6KDI+raKKKD58KKKKACiiigAooooAKKKKACiiigAooooAKKKKACiiigAooooAKKKKACiiigDM1D/j
5/4DVb/lp99Pmqe//wCPh/wqB0oO2C91FTUtSh06L98kz/8AXKN5On+6DWN/wnmjwSpvmlT/AH7aQf0rpE/f/P8A8Bb61ZhhR43+
Tf8ArUGqlCK99fieZePPE+i6jZ27215/pkEny/K44P4evNWX8baJdW1s73iQzso3JtPXv2rtb/w9YXsTyy2du/8Ae/divN9BSHRv
Ec2j3MKeSzfuZXX/AL5/MfrWT5kz06EqVSnonePmdFZ+JNNe5REv7d93+1W/vT+P7jVlOiJ/Bs8v/pmP/rVbtvs0nyP/AF/+vWiO
eol2Kmsak+iD7Z9/7Mw8/wD2ozwXH061tzbL62R/4G/rVDUnT7N/x4XF5/D+6aM7gfqRXLeG/ENzp3nab/Zt7cvaSbVT5Nyxn7u7
J60XsSo88LrdHTJ/cf761nSTJp2rQzf8sZ/lk/z+tXHm8zZM8Nxbbv8AllMqH+TVDfwpPbff/wBr/VmmaJlDxVprz/O/+ob93J/Q
1b+HVnbaVE9m/wDx9Mxb/rpnn+VWppodf0nyUf70Yjk+XHPam21hDdfPD+5uoPl2fxYHT8u35UEzlzU+R6HaAYqB7NJN/wDtVU0r
UvP/AHM3yXUf3v8AaHqPatKg8h80WYqJ/Z1z5L/6mT/Oa00d4R/fp1zbJPFseqdtI8Ev2ab/ALZv/eoNL8/qaNFRJ8lS0GQ+iiig
AplPplABTHp9MegDntatvIuftP8ABJ97/e/+uKwtStv3iXP/AAH/AArtry2+1Wzwv/F/46e1cmn/AC2hm/65yf7J/wAKs9KjLnjy
k2lXPn22z+OOsjxV4b/tH/TLb5Lpf7n8WP61Ys5v7Ovfn/3WrdoC8qctDmtKvE1zTXhuf9d/q50/r+Ncvf8Ahiz+2vbX8O/+7cJw
3/166nVdHexvv7Ss/wDton96q+sQpqtl51t/rF+7/Uf570HVfn2PNfEOmzeGJfkm861/hfoy/wCFWrZIfEFsnz7L5fuzfwyf5/8A
1VW8SXM13conz/uvl/Gsu2huYLn9zC/zfwbfkag3i/smhbQzQXMyTJ935dj1a/s22k+fZsf+/Fx/9ardhfpqsSQ3kM0L/wDLO4/j
j/3/APGnPptzaS/3/wDgQ2t9Km5pyWM65025j/1LpN/v/I3+FYF5YQpJvvLD7M//AD92/wC7/Va7ZIX/ALif9/E/xp/2OZ/4E/7+
J/jVGZheBvt99evCmt3Cfu90fnYmXjr15roNV03xP5T/AGa/sbny/wB5/q3jb5eccZHIrDe2/wCEc1u2uYURP3n7z94g+VuG/ir0
uwmT5N//AKEKguPunmOt+IdYsY7mwufKf5f4Jz908jtXNTeJ5oJEh+zfwht7yfwsM16D4t8Pfa7b7T8m+0Yxt8w+ZO1efarYeZHb
Tfuk2q8H+sT+E5Xv6GrIl7p0X2bUpLaGZPsiJPGJF/eOeD+VN1LTXj+zPcv5331+RSn9c1oeGN99oFg7vD+7Uxt+8H8Jputp/qf3
0Pyyf3vUH2qCrXRV0HyU+0oltD/Ayv5eW9O+a1L+Z/3Pz/wms3SkSC5/1yfvI39e2D6Vdvf9an/XIVZJkzO/9v2H+ysjfpXQQf6q
seHyZNfT5/uwH5PKPethNn9//wAd/wDr0AT6O+zUv93ZWH4wh8jW0f8Avb1/I/8A161NK2fbt+9/vf571U8ebPtKO+//AFhX5Mfx
DP8ASgmfwmNRTIdn9x/++qKsxPrCiiioPnwooooAKKKKACiiigAooooAKKKKACiiigAooooAKKKKACiiigAooooAKKKR6AMm5/4+
TUT/AD0ffkf/AHqEoPQWwJ+4l/2G+X8e1aKJ5FtWfs8/5KvpvMWx/vrQZVOhB53lyon96uI+Ivhvz7L7Zbf6+2+b5PvbO/5da665
/wBb89SlPt1t/trUNXNqVR0ZqaOV8Makmv6JDd/8t1/dzJ7/AP1+tLMnlyf+g1zU0L+C/Enkw/udPv8A/V/9M3/z+hrsbbZdx/P9
/wDiX/PrUxPSmuT31rFhDN+7rnPENm/9pQ39t8jsvly/7Sf4qefpmt7Z5Fzs/wAtS3Nt58Wz/vn/AHu1OxEJcjv3G6be/btN+fZ5
8f8ArE/2qR/3n3K5+a8e1l+3w/8ALL5Z4fbv+XWt62mSf98j/I39f8aZbjyFfwzpbx3+qaj/AMsTII0i/wBj1/76zXSfJ/BWR/ak
2mxpFDCk0H/fD/4Gn2Gv298bnYksL23zSI6/dH9fwoOSUJtufQv3Nt5myaH5LqL7r/zB9jWlYX630f8AcmX5ZE/un/PQ1gQ+LdHu
pfs0OpWjzr96LzAH/I81e2P5iXNt99f/ACIvp/hQc8oaao3ahubaG6j2PUdhfw3se9P+Bf3lPcH6VaoObYz0hmg+4+//AGJf6Gp4
bxPuOnkv/t/41K6Un3/v0D3JafUCQ7PufJT0oIJKZRRQAUyh6KCxtc54ks/IlTUt+zau2b5c+Yv4dxXR1DeQpPbOj/xUFwlySTON
dIb62heF9+5d0b/3l9KuWczz2yfP935fnX/69ZcKf2HfTWf/AC6/8s/+mZ9Poe1aMP8Ax8/73/j3/wBerPRkuaPNEsOk3l7PO/8A
IYrAhT+x714Xf9xJ/wCOtXRu/kV41458TvqWrbLab9xA3yv/AHmHegVHm5vIt/EuwfTrn7fC7/ZZf9Z8x/dt/wDXrl9Htvtf76b+
L/VpXonhbUofEekfY9ST/WLt2P8A56GsbUtK/se9e2/g/hf+8KDtWhlf2bDJ/Bsf+F0pbbUptH/0a8RJrVv++fw9KvbH/wCelK8K
Pv3pv3f36B8xL5O+Lzrb/SYP/H4/rQjp/B89U0s7mx/fWD/9sf8AP8jVi2mh1KT5/wDQL7/xyT6jtQUZ2vWCXdtv+q/5/Guv8Pal
/auk2dz/ABtGN3+8OD+tc5rG+CymhmTyX/h/utj0NS/D2b/QZrb/AJ5Sbl/3WH+NJko7KaFPtPzojpPH/wCPL/8AWrh/iv4bhtdI
S/s08n94nmJ+mfyrvL9P9BSb/ngwb8KZ4k0r+3PC95bf894Dt/3sZH61KCfwnmHgaZ49Nubb+7OWX/gX/wBcVoar/wAeX/bRK53w
Hc/3/wCJiv5oD/MV0Osf8ez/AO8lWLoZ+m/8hKH/AIGv5g1r33+tT/rmlZFn+7uYf+ugrUvv9b+VBCKGgp5/iC8f+7sj/Ot9/k3/
AOyxrM8GQ/vL+b+9P/If/Xq/qr+RFc/560FfZK+j/wDs26jxsm+2m/2Wjb+lSaOn7ql8Tp5ltef9cA35c0E9DlbZ6Kr2b0UEn17R
RRQfOBRRRQAUUUUAFFFFABRRRQAUUUUAFFFFABRRRQAUUUUAFFFFADEp9MSn0AFRTPsiqWqepTbLZ/8Ad/nQWleSMtH/AI6kSoKt
Qpv+SoO9lm2h/jqaY7LhKlhSql+/l73/ALq1ZyfHIS5RJ/nqCHZBJ/vfeqCzm8+PyX/4DUm+g25baGZ4t8PQ65ZbH+T+6/8Azzfs
a53SryaT5H+TUIP3cie46/mPmFd3C6SRbHrB1LR0+0vcon7/AI+f+9t6VnY7KFXT2cybfDdW3+flaod/30/u1WSbf++T7/8Ay0T+
97090f5Hh+equactihf2fl3vnf8APT7yf3v/ANYrmLm/m8K3yJ/zD5M+R/d290/A9K7H+0ob6N7Z/kdfvJ/EtYmpWCalbfZpk85N
25f9k+uaR0Q8y9pWpQ6lbedD/wDs1bkfyNk0P8P3v9oV5hbar/witz+5mfvHJb3H3uP0/wAa7rR9bh1WLzoX/wB5P+eZpMqx5z8Y
PB/7yHW7OH5G+Wf/ANlP9K43R/Fuq6H8lhqVxbf7HmZX8jmvou/s7a+0m5s3TfBKp/I9R/UV80axo82latc2c334G+//AM9F7P8A
lVoyvc9m+EvxFufEGpXMN+kST7QzTQ8LKOm/H94d/b6V7UlfIPgzXv8AhHNfsL9/uRyfvP8Acbhv0r6l0fW7PUbKF7OZLmBvuvE2
eKk4cRTvaUTaxRUSTJVW71i2spESaZEeT/Vp/E30HWg4rSZfoqBJd/8ABsqSgLD6KiooCw6m0U6gYU2mu9G+gDnvE+mpPGlz/d+V
v6H8KwJprlLbzofvwf6yL+GRO/8AiK7yZEnidH+41cbf/wDEuudj/wDXP/ez93/CrO/Dy+wQzX9trFs9n53ztH/A3zxqe/096821
7wTc6bc7/wDj5sl+ZnT+oqv4zs7zQPEiPbO6PL81tKn8I/ufhXWeHvFr+Uiar++f/n4iX+a/4VB3RjY5eF5o5fOh+R/4a7Gwv7bx
Vpv2ab5Lpfu/Wr1/o+m6z++tnT/fh/qK5ubRLnSr7zofnT/Y/vfSgshms5rW5eGb761Hsre3p4gttk3yXsX3f9r2rJeF/uOnz1YC
JSXNtDdffT/gf8X51IiVIiUEFBPtOmx7Nn2+1/uP/DUeg20NpfTTWb/63/lk/wB7j/PatfZ+6f8A3a5N/wDj5f8Az0qCkz0r7Z58
TwzQ+TuXb/s9PWp9Em/4ltt/s/L/AN88VQ017+S2+TZcp91kf73FTWD20HnWyTfZp/PPyP78/Sg0djym503+w/Emqw/88rnzI/8A
dbn+tauq/wDHs/8AvJU/xCheDxJbTOn+vttu9P8AZP8A9eotS/48k/3h+gqyDLh/4+bb/roK1L99m96zLD/j9tv97+VT+IZvLif/
AD70EGz4Mh/4lG//AJ7yPJ+uKd4h/dxP/tMlaOiW32TTbOH+7GPzrM8VP+8T/e/kKgt6Bpr/ALurF+nn+cn96ML+lVdH+e2/Krs3
/Hy34fyqyDzu2fZ8lFPuU8jUpk/2jRQZH2DRRRQfPhRRRQAUUUUAFFFFABRRRQAUUUUAFFFFABRRRQAUUUUAFFFFADE/1VPpiU+g
ArH1eb92n+038qu382yLZ/G3y1map/x8wp/dWg6aMfeTIIa1rBP46zYU/wDHq3ETZHspI0rT+yENZesP/B/ewta1c9q83+kP/s/1
oZnRV5kVt+/uUrUuIfMH/oX1rN0UeZLM/wDwGtL++9COir8RQd3jl3/xrWj8l3b/ACVSmTfH5yfP/hUdtc+XJTBq6utzKvLb7Dc/
J/wH/CnI6ffT7jfwf8862dStkvrben/7JrAh/wC+HqDppz54+ZX1W2f/AFyJv/vJ/eWqGxLHZNbO/kS/wdVrZhuU/wBS/wC5/wDZ
f/saxtStnsZH/wCeEv3k/qKDrpvocx4w0e2u/wDT98XkNiOffn/gL/0rnbCG/wBDufOtpov9n9+Pu/3CK73/AFm/f88cv/kRf8a8
z8W2z2N9smT/AEX/AJZ3Cfe//WKEb2/A9N8MeJH1n/XWz206/iv4Guf+LXh5PsKaxbQ/v4PlnT/pkf8A4k/oa4Kz8YTeGLn5JvOR
v+WqV6v4b8Tw+LdJfen/AEz/AOulGxh8Z4Pcw+X++T7jU2zd7SXfDNNbP/0xkKfyIrqtV0qbw5qVzZ3KJcwfeg3/AHmiPT/Cs130
2f8A5dnT/P1rYlrsy5beKtS+5NrGp/8AgW/+Ne0fCPTba70SHVH/ANJum8xftFwxkl+/0y2TivA3Sw/20/Ouk8N+OdV8KxOmm3kX
kN8zRTLvX+lZ8pnUi3G0T6eorwR/jfr3/PG0/wC/Z/8Aiq3vDfxp8yRE1VNm7/lsn3ak4fYTPXaKr2d5DfW6TQvvRqsUHO1YKKdU
b0CI6KKY7+X87/coNRbm5SCJ3f8Ahrw/xn4hm8W62miWz7P+ekv/ADzC+n0rZ+J3xCe1/wBAsP8Aj6b/AMhj++fevHP9J8P31nra
Pv8As0n7/wD6aI33qD08NRt7z3PbNieJ9A8l/wDkJ2nzf73/AOvv71yUPyRVsed9lvbbUrZ96S42/wC1np/30Ksa3YQz/wDEys/9
RP8A6xP+eb1Zv8JkI7x/OnyVpJrE3lbJn87/AH/8etZ9ORKB3NCa/mk2fJv2/wBz+H3FWvtKar9/5Lpf/IlZ/wDtp/kVJ9/Y/wD3
y9TYLjvJqTZV2F/tf/Xf+L/a9/rTHhqiGipsrk9Stv3tyn+/XaolczrabL5/9r5qAOw8N3PmRv8A7qN+Yq1DZpPfX6TJv3MjfP8A
7lZXhtPLvXT/AGf/AK9bdm//ABMr/wD3Y/5VBocZ450pLW2sLlHf5ZCux+V5Gfr2rC1J98ab02fN/Su08eJv8Pv/ANMp0b9cf1rj
L99kUP41YmVLP/j+TZ/CppLxP7R1uG2T+KRF/qf0FSWCeZczTf3cL/WtDwTZ/bvFFzN/zyX/AMef/wCtmgDrHTy65fxN/wAfyf59
K6iZ/Mld/wC81cf4kf8A07/gRb8qhBIu6On+g1NM/wDpM3+9RYJstkpn+slm/wB41YHH+IYfI1d/9rEn50VZ8Zw/6TbTf3l2/lRQ
YPc+r6KKKD54KKKKACiiigAooooAKKKKACiiigAooooAKKKKACiiigApHpaR/wDVUACUj8CnVnarcbI/KTq1BUVd2IIn+3Xu/wDg
Wql+++5m/wC+a07OHyLZ3rKhh+1XNB3U2rvsjR0qH+N/+A1qUyBBDFt/u0+g4py55XGOdgritSm8+X/x6us1J9lk/wDtfLXHbPtd
9sT+JqhndhFvM3dKh8iyT++1WJqX/Vx7E/hqN6sN22Rb/snz/wDfVRzQ+X++T7jUTfPJDD/eap/OWCTZ/wAsf4qgrb1KiXnkS7/4
PuslJqVnv/0yH/gX+0tNv7byI96fcqvYX3kS+S/3Jf8Ax2gtR+3AimhS7i/3fuv/ABL/AJ9KZE/mf6Hffxfdf+Fvp/hVy5t/sMm/
+Bv/AB2muiTxbHT/AIB/hQbKX3HMarpU2nSf34G/j/vf/XrK1LTYdcsXtn/i/j/utXaP+4tvJvP31l/DL/FF/v8A+NYOpaU8Er7P
8rQdlOrze6zwu88K3MmrPYbNiL95/wDnn9P6V1Xhuwm8M3NtNC/+o/g/hkQ/e/Hv9a7HUrNJ4t//AC3X/wAerm5pkjjff9xf/Has
bj/KavxI03/hINAS/s/ne0/ef70R+8P615Yief8Avk/4F/jXo3gDxC91czWdz/qGb93/ALp6frwfrXPeLdE/4RjW/Jh/1EvzQf1S
hEs5h6jR6uXNtv8Anhqk6VZg0TQzPVrf5n8H/fFUZv3Hyf3aelz5ce+gD1j4ReNv7Nvf7KvJv9Flb9w7/wALf3P8K9tR/Mr42huX
81HR9n8VfR3wx8bJ4m0lIZv+QhbfLJ/tehrE5a1O/vo72iioLm7SCPe77EoOKwr/ACf7FeZ/Ev4iJpsX2Czfzrr/ANB9z/QVneP/
AIqb99no77/71x/Cv09TXlT7/nd33u38b87qD0aVG3vTFd3u7l3mmd3ZvMb+81PvP39s6fwN8rfjUGzy/wDfp/nb/kqztudT8Mbz
7d4fudBuX/fWP+rf/pmfu/keK6nR7/7JvhuU3wS/u5ov615Tompf2B4os7//AJYS/uJ/9xv8DXqt5bbL3f8AwS/NUFPUjv8ATXsb
nZ9+Bvmjl/vLTErZs5oXtvsdz/qP+Wb/APPM/wCFULmzmtZPJmT5/wD0KrMrgiU3Z5H+43/jp/8Ar1MiVJsoGCfJVyGbz/8A4j+9
VFP7j/8AAX/p9amRKATsWHT+5XM69D/pKf7tdF5/+f8AH/GsnXk8yWGoLL+lfu9Sh/2oh/Ktm0/5CV//ANs/5VjWHz3Nh/tLW5Yf
8fN5/vBfySkwWxjeOP8AkX7z/tn/AOhrXCar/rYf93+dd748/wCRfvP+2f8A6MWvPtSf97N/s4j/AM/nTQMLD/jx/wBudj+vArr/
AArYf2bpt/ef895Dt/3V+QVz9hZvPqVtCn/LL95+XT9a7i/RLHTba2T/ADt/+vQBno9cbrb77n/tn/PmuuuX8u2d/wDZrkNS/wCP
l/8AvmrEzfT5PJ/3U/kKpwvVlH/0G2f/AKYj9KrQp+6oGZviqHzNNhf+7IP14oq5rCefpNyiff2n8xzRSRm0fSdFFFM+bCiiigAo
oooAKKKKACiiigAooooAKKKKACiiigAooooAKY9Ppj0ANmm8iOs+GHz5Hmf+GrE37z5/++alRPIj2UGqfKvMgvH8ux/3qNNtvLi3
/wAbU+ZPPkRKuUA5e7YKKKKDIxPEFz+62LWRo9tvuXm/u1PrE3nyUqfuLbyf++qg9amuSkl1Zb87f8ifc/ioeooU8umXM3lxVZFv
eH2H+tmuf7q//qqvfzeXF/vVNc/6LZQw/wAbfM1ZV/N+82f3ag1prmlzE1nqXl/uX/1H/oNMv9N8v99D9z/0GqE032SJ5v7v/oRq
nD4k/sq2hhm+dGbb/tLSudXs3e8DotE1VNRj+xzff/5Z0s1s9rvR/wD9n6VlzWCfJc2fz7vm+T+ldFYXiaxb/P8A8fMf/j1M5qnu
e+tnv5FDzv8AP+NUJofI+T/lh/c/u/7n/wAT+VX7mze1+dPuf+g//WqCb9/Fseg0h5GJf2f/AAP/AGP8K4fxV4M/tWL7Tbff/wDR
mPUV6DJZ3MEn7n/SYP4ov8D2NQ3KJJ/x7f6/+JH/APZ/8aDrTPC7C/exuf8AbX73+16iu01hP+Ex8N/J891B/H/e9P8AvofrUXjP
wZ/bMr3NgmzUV/1lv/z090qj4J1L7Dvhud/y/wCsT+Lb3/I/N+dWPbSRz+mv5cTo/wDD/fp01n+9+0/wVoeP9Ne1vvOh+5P/AHPf
/Gqr3if2bv8A7y1ZnsYuzz5f96m3L/cSp4f3EW+q3+sk/wB6gyJrO28+VK3rOa80q5S5s5ntpl/5bLVSwdLH/bdq1fv/AH0rNmyi
dTbfGbWILbybm2S5nX/ltu2fpg1z3iHxzqviaPZczbIP+eUXy1m3Nt5fz1UpWFyxXQZUiJ/y2/55/wDoVIn7z5Kfc/wIn3F/8ebv
VFleq6VM/wDqt9U4X8urMmWLm2SeN0/2f/Hq9D8H6x/bHhuHf/r7T923+fyrhE+etDwTf/2V4oe2f/j1vV2/j2rNmsOx6ND/AHP+
+auJNvi8mb7i/df+KP8A+t7VBs8v/gNSf5b/ABpkDHh8j/4tPutTqds/8epyJQSR+Tv+R6bv2fJN/wABl/xqxsp2ygLjESsrWE2S
Qon+fpWwls8f+pf/AIA9ZdzN5+r2yP8AJ+8oBCaPN5n2N0/hkrqdN/5eX/vTn9MCuN8PQ+RcvD/zynrs7P5Lb/eZ2/M1mzUyvHKf
8SCb/rpGv/j4rzXf9ruf+2jyflwK9G8fzeX4bmf/AKaR/wA68001Hktn2fflxCv+frQhHd+A7D7X51+/8TfL9FrQ1WbzLlP9lf58
1rWdh/YfhtIfuOyiP865t38+V3piXvFbUn/0b/eb+XNc5fw+XJ/wEfyra1j+BP8AZH/jxqhrP+t/KqQmT2Z36Qn+zvWo0o0p/wDi
W3if7O78+KdTLHQUVG7+XKn/AHzRSuQfRtFFFM+aCiiigAooooAKKKKACiiigAooooAKKKKACiiigAooooAKg/1/+5T/AL9D/wBy
gsYn7z56d/y0p33Kjf8A1f8AvUAJbHfuerFMRfLjxT6CWFVb+Xy7d/77fKtWqzNRm/ef7tBdNc0kYzw/6TvqVPnqREef/P3aR5kt
Yv8APzVB6V7+6Pf9xVWzT7Xc/wCx978un61BNN59W3m+w6bv/j/qf/rUDasvMq3Nz5987/wQ/wCf51m/6z56sTfuLZE/jb5m/pUP
+ri+eg66asZeqvvkhh/7aN/SsW5T7VqSQ/wR1fmm/wBdM/8A+z7VTs08uJ5n/wCWvzfhUnfD3Ylyz1KbTpH2P/vf7Vb1peJfSJcW
j+Vcx/wVyKP5lSfaXg2OnyPu++n8NBnUpRl6nqdtNDqNvv8AuP8AxJWReWD2sn+x/wCg1z2ieLfMudlz/o11/DL/AASV3MMyX0f9
x/7v+FUeRKMqEvI5y5tvPi++6f7aferjrnXrzTr7ybyHznX/AJbJ8kmP5GvQLyze0+dPuVz3iTSv7Rsd8P8Ar1+7/te1B10pqRkJ
relX0sMP2yJL1vuwv8j/AIZ4z7Zrn/E+j/2lc/bLb/j9g+9/00/3x2PvWVf2008exPvr93f/AHqoWfi2a0/c3++5dfl3p8ksf0P9
DVnTt5mxpth9usX02/TZ8u6Df/d7j/gPauEv4XS5e2/55fLXWWfiR5PO/wBJt7m1Vv3dw/yeVJ6P/d+uKi1uz03Uo31KH7Qk6/u7
mL/nhKP74/kelBEtTjrn95Js/gWpra23/On/AH3/AHaktkttSk2QvNs/64fr96tuztofkh3v/ueX+p5psziuYisLPyPn/jrQ8nZ/
rvv/ANz/ABqXzra0/wBTvmf+/tARf1rLudVT+BN/+27ZpG3uoS5m/gT53qps2UvnTT/fqSgzE3+RFv8A42+7/simPQib5Pnp1BZV
1D/j2qqlWL/95Iif3f60zZ5f/Av5f/XqzBlj/wBlxTLz5Njp9+Nv8/rUiJ+7f8KkdPP+T+8tQaRPUtKvP7Vsra5/56r/AOPd6u7P
7n364/4dalvsbmz/AOeTeYv+63X9a7RKBPSQifvPuVJspv8Aq5d/8Dfe/wB71/xq0iUEMh2U/ZU+yl2UCItlc/bfv9bT8a6Gb93b
O/8As1gaIn/Eymf+7HQCI7P9x4pvE/vL5n6V1yf6pK43f/xW2z/ZC12yVmzePwnKfEib/iQbP70kf6n/AOtWP4D0T7dq0P8AzxtP
vf71X/Gz7/Jf+BZzJ/3yhA/U11PgnR/7H0CHf8k8/wC8k/H/AOtTJm7IZ4tvP9Jhtv8Anmplb8eB/WudT5Klv7z7dezXP/PRvl/3
RwKrXL+Xs/76/OguCtFGTf3Pn6ls/wBrd+XA/rTtYh/dJ/u1m6JN/aUtzef89Z38v/cX5R/U/jW9fp/o3+7QCMOzm8iKb+5t2/mR
ir1c9rG9NNv9n39ob8nBrcsLlL62hmT/AJaqG/OrIQtyj/Zn2ffX5vy5oq1RQVc+haKKKD5gKKKKACiiigAooooAKKKKACiiigAo
oooAKKKKACiiigAplFFACTdKT78n+7Rv/e0sPSgskooplBA2abZHWZ9m8z55qu3Lon332baxdS1LfHsh/wC+qTOqjFvYbfX6eZ5M
P8P3v7tZ8zvQifuvkqN38v8A32qT04QUSS2h8+5RP+BN9B/iat3mye5RG+5F8zVJpqfut/8AwL8B0qGaZIP9+T71BnfmmUJpvPkd
/wC9WbqUzp+5T77f+Oj1rXe/hjj+/wD5FcxNf/arl5v733U/kKk76Sv00KV588qWyf8AAqfcv+62UsKfvHff/s/4n86Y81B1jUhq
q82//c3H/D/Gk1K58uP5H+eT5V/z7VHC9skaffoKI5tn33rY8PeMLnTdkM376D/x6OsWaa28r7jvVF79E+5Cn/fVUc9SMZ7ntmm6
rDqsX30+b7v91qr3mneX/wAe3/Arf/CvJNK1i8tJd8OxP9j+Fq9H0HxbDfRJDc/f/wDHl+nrVnmToype9DY8/wDHKTQXLzQo++T+
+uNprzfVf9F+eZ/37f6v+p/wr6U8Q6Zba3bbLlPtMH/PWLiX/wCv9K8Y8a/DW8SSa8024/teH+JIl/exf7ydaEaRrXj5nmVg81jJ
vhfZ/e/w989813fhLxDbaj+5m/0Ofb5cksX3do+7/wB89vy6dOJ/s25u/k2PDBu/j+834V0dh4Y/dJv/AHO3+D/GrNILmND7Mljc
3KXMPkzrJtaW3X5ZD7x+/t+VS/2bePFvSHzoP7lv8/59/wAxWhczJJpPzp+/gxB9o/2f4f6r+ArH86a0+5vhf++jVBtsU7mbfJsf
+H+Co6108T3n3LlLe/T/AKe49/6jBqVLzRJ/9do72z/9OlyR+jA0GbMamb615odE+/8AadRtv7vnRxybvyYGiaz0qxl/5CUyT/7d
of3f5N1/lQIz/wDUfJ/H/wCg+1LUyW1h/wA/8r/7lof6uKbc/Zn2Q2yTTPL/AH2Ef8s/zoHcyf8AXyvM/wBz/wBC9B/ntS/PJ87/
AMVS3kySS7Lb/Uxfd/2vU/j/ACqOrMy3/wAuP/Av5UqJ9x/pTrn/AFkMP/AmqC/vPssX+233f9moLNPwZf8A2Hxb5O/5J8x/99dP
1r1ZK+f9NuXtdbs5v4/MH86+iESgb+FAiUQ/u5dj/wDAf8PwqTZT3h8+L/PytQZXH7KWiF/4H++v3qfsoJKGpP5djNWXoh/4+X+i
1c15/Ltk/wBr+lYFnqX2HSXm/jZj+lBcQ0H/AE7xjf3P/LOLf+mF/wAa7bf5Ebv/AHfu1yngCweDTZrl/vzyfy/+ua6C/fZF/wCP
NUHR/dMb+zf7c8QWdt/ywtl8yf8APgfif0rqfE9/9h0l9n+sl/dr/X9KboOlf2dbO7/8fVz+8k/oPwFc74h1L7Xev/cj+Vf60Gfx
z8jP/wBZsT/gNYfjPUv7N025f+OX9xH+PH6DNbtt/qt/+zXnPjm8fUdXtrb/AJYR/wAzwfyFUjWbsje8Np5GiWez/nnuro4f38X+
9WJYbP7Nh2fwqF/Lg1rWb+ZF/u0yUcxr0PkRXKf3ozUXg+88yxe2/wCeDf8Ajrc1teJ7Pz7Z3T+Ja4rQb/7LqUL/APLOT93J+PT9
aX2SXpI7yik+5RUln0TRRRVny4UUUUAFFFFABRRRQAUUUUAFFFFABRTKfQAUUym0FjqfUHz07e//ADzoAk2UtV/tP/TF6X7T/sP/
AN8UE2kSU+qv2n/pi9O85/8AnjQVYsU138uovn/3Kxr+8+1/Ij/Iv8f96gqFPnZBfv8AapN803yL92JP61Rmm/uJ/wB90s02yqjp
+82f99Vlc9inT5SZHf8AjohT7Vc/7H+c/pTZn2RUlt8kf3/9Z8v4dTVGj+Fmk82yy/ueZ/6CKwbmbzJd7/8A7NWNSvPtcnyfc/hr
A1K5/wCWKffapbNKNIivLz7XLsT7n8VRPvjiTZ9+T5Y/6vTrOz8yXZv+T70j0nnefcvc/wAH+rj/AN2qOz+6Mf8AcRpCn3Fqtcze
Rbb/AP0OpX+T53+5XPaxfvdSeSn8VSaFa2mfUb6abf8AIvy1sQpTNNsNlsn9z7zf71aMMP8A47VGRXmsEgtkTYnzfeqrsTzfk/1a
1oTTffeoLCzeT/2Z/wC7QQSQ23l/cp83k2sXnXL/APAP/r/0FQ3+qw2nyW3/AAL/AOue30H4muG8Q63c337mz+d5fl3/AMMae1WZ
s25vjNeQal/oab7WL73+f8a63TfHOj+Ktk0z/YL3/prlPyYcj9RXkFnoKQf9Nv8A0H8q1oYUSgw9lc9X1hNNvov+JxbbJvux6hwf
/IqcH/gQFczrfha7tLf7RbH7Zp//AD1i5/PFYdhqt5Y/6mbZH/c/hb69q1bbXtnzpC9nN/ftGKfoOP0oNIw5PhKejol1c/Zn+5cq
YP8AgR+7+TgViXn7v5Nn7j+JP4oW/wA9D+Fd15L3Vt51ykSf9PFxH5L/AJpg/pVTWNNsIJP7Vh8q8e5zKu+5SODn73uw3UDvY4f7
BN/B9z++/wDD9arzX8NrJsh/fP8A3/4a17mZ9V/0aa8tLb/pjF+8Vfbav3l+vNYF/YWcfyabvvH/AOm3yf8AftR1+hOaDNkb3mz9
99+6/wCWb/8APP3+vp+dXNKsH1G2muXfZBH95/73sPeqmlWz6zcw22/Z5jbfTbXU+JPJ0aK2022+597/AICP8TVgjn0qZ/8ARLZ/
+e8q/wDfKH+rfyqS2s/P/ff8sF/8eb0qHWH/AHuz/vr/AHqgoopV6wh8yRP9n5qpwpWlv+yWP+3JVmSIXf8AezTf8BWqP2aa7uUT
+98zP/drQhh8+VE/gX73+yBWvDbeXE77Kgs5O5h8i5s3+n86+gNKfz7GF/8AZFeFX/8AB/s17ro8Oyxh/wB0UA9i5T0SnbKfQYkU
0P8AGn31/wDHl9Kcj74t9TVVmTy/3yf8CT+tBJyvjO88v5P7q/zrm7zfdxQ2yfxYX/H9aseLbz7Xcwp/z3k/8dHNWvB9h9uvnvH/
ANRB8q/7T/8A1qTOmCO2022/s6xhtv8Anmvzf73eprGz+3XvnP8Acj+b8e1ORHn2IlayIljbf7tZhKVtt2Z3iHUvsNtsT78tcI9X
9Y1J9SvXf+Bfu1TqjWMeREGq36adpr/39u6vJdevHkl2f8t2/r1rsPGesbI/+uv3f90V5zM/mS1aMqs+h6P4Vv0u7LZ/eXzP6N/4
8M/jXS2D7Ja8l0fVXsfnT78Deeqf3h0kH8jXpmm3iX1tDcw/cl+ZaAg7mxcp5kTp/drzHWLP+zdSeH+BvmX6H/CvUoZvuPXO+LdB
/tG23w/6+D95H/teooLkhuj3/wBuskd/vr8rfhRXN6DqX2W5/uI3yt/jRUCufXtFFFWfMhRRRQAUUUUAFFFFABRRRQAUmylooAZU
e/y6nqNos0Fi0379R76d59AWJKKKKAG1Vufn2J/e/kKsPUcMW+V3/wCA0DXcnRKkopHoMzM1W8/5Yp99vvP/AHRWFM/l1rXkP/A9
33qybm2qGeph0kVN9JD/AOhUPQ71J6JBc/vJURKfeP8AwJ/D8tNh/v8A8dRUFEDzeX/wL7tZXk+fe7If9e3/AI7/AJ71fv3/AHvk
w/PdP/47UP8Ax6n7Hbf6/wD5b3H932oSNlp6kdzs/wCPC2+4v+vl/pVZ/wB3/wCypVn7N5cexPuf3/7zVPDZ+X++moKvYwr/AP2/
/wBlax4bP959pf8Ai+7/ALtbF4n9pXP+wv8ArP6J/jU0Nm8n8Gz/AG34WqG5hZw/6MlTTfJ8lOeZIPufP/ufd/M1i3/iG2g/j3/7
EX+PU0GdyxND/f8Auf8AoX9P51V1LVftcf2aH/UL97+BP8WrBvPEM0/3Pk/36zXmeT77u9WI0rm/hj/cp/pP6RL+Hes2n/fp6bP9
+goZVmGwef8A3P8Ab4qNJv7nyVWudV8j77u9AG5DDYWn/HzNv/2Iv8ar3/jmz0r5LC2RH/76b8TWAmj6r4j/AOPaH9x+S/8AfR4/
Wr1t4Gs7TZ/aWpJ/1xtFz/48ePyosZc3YyL/AF6/1z78z7P9itjTbC81LwtDDDDveyu9q/8AXKX/AOzX/wAeq7qWmw2tt/xJ7BE/
vS3Db3/w/Sux8M232XRLmHej6jcwv5ctx/q96jdGNvpkVZhL+8cx4k8PW3hnwlNNCm+6l2L5v+2fSuN0HyZ73yb/AGJa/ekd/Re3
1zV7xVqv+kw2z3L386runlf+83YL0AArJSwmntppk/5ZY/4Ex7fWg0N6z/5CX2xE2Qwfv/O/55ov/PT+/n/vqmXn2nXL7zvk/f8A
3ZU5Tb6Z9h2ODUc1zssk0e2+fo13N/z0k/ufh/OtfQbP+yvnh+Td/rP+mn17GoBIktoUtLZE/gj/AM5rmLn9/cu9dZrHk/Znd/8A
Rt3y/ulyv/fPX8j+FYD6b5//AB7bLn/ri2f04b9KEVUK1nbeZJT7mb7Vc7P4IvlrQe2fTbb7j72/2TS6PYeR++f/APdj1P8ASgzs
W7az8iPZ/G33v8Pwqxs/g+lSJ/8As1Zhtv3sP4tQUclfw/vf+A17ppqeXbJ/sxj+VeK3Kb73Z/ekSP8AMivc7NKCKnwj6NlS7KY9
BgN2Vn383l1ZmufIid3fZXAa34qfVdS/srR0+03sv8f8EP8AtufQfrQVBGHNZzeI/GXk2f3IPlaX/nnn7x/oPevTrCwhsbaG2tk+
RflVKoeFfDcPhjTfsyO9zOzbp7h/vTOf88CuqsLPyPnf7/8A6DUbnRfkJLCz+yxf7bferB8T6r/yxStHWNS8j/Rof9e3zM//ADzH
rXHXL+f/AOy0DpQv78ivWff3P/Ltv+997/ZUVPqV+ljbO7/8Brjdbv8A7JpLv/y3u/lX/ZT/AOvQaydjmtbv/wC1dSmm/wCWH3Y/
90VlPWhbWz30uz/K1qp4bhjieZ97ov8AB/eb0rY42uY5yzhm83zofvxfN/s+4/EV2fhi/SxkSFP+PG5+aD/Zbun1rnrmb+D7iVDb
XP2WX+/A2NyfxKR0ce4oHDQ9is3/AIP4G+7Vl0rl9H1j7XbI6Pv/AM9f/rV0ltc+fF/trUHWcN4t0f7Dc/aYfuSfe/Giuyv7NL62
eF/uMu2ilcix7/RRRTPlwooooAKKKKACiiigAooooAKKZspNlBZJRUXzUm6X0/SgAmTNNp+9/wDnnRQBH/q/46dvpP8AgFFBQkn+
xUyJsjqLZUm+glklI9RPc4qJ7l6BJSK8yVl36P8A99VqXNz5cfzv8lc/f6r5kv7n/vuoZ30VJjfsbx/7f+5zWbc7/wC46bqvzX/m
ff8Ak/3PvVTmv3eX5PkRf4P71SelDm6j9nl1XvLl4/3KfPPJ93/E0ybWE+5sR3/v/wB2pdNsPP8AnmSX5v4P8fb2osVfl1ZWtrOb
7lt87t/rLj+iVr2fhj91/crStm+yj7if8A4qLUvEltpsfzv/AN98LWpzSqzl8IkPh6GOXe9Z2r/2an7n55n/ALlcp4j+LUMEX+hp
9p/2+iV5/eeLdS1H99Nc7PM/gh4oLhCb96TPTrnWLDQ/ufZ7b9Xrk9V8bJJ/qfnf+/NXF+c70/7G/wDH8n+/QdKRZvNYub7/AF0z
v/6DVbf5n3KPJRP9unpQah5P996lqez025u/9TbPN/uLmuq0r4dX93895Mlmn9z77/4D86gzc4xOOq7puiX+qy/6HZzTJ/f24T8z
xXq2leANHsdj/ZvtL/37j5/0+7XRPD+62bKsxdbsjxa58HzR/wCuufk/i8nn9aRNBs4PnS285/78vz/p0/SvYpoYfK+eFH/4CKks
9KSQb5oUT/Y20Ee27njP2DUrv/Uw3E3+wimprfwbrE33NNuP++a9z+SCL5Ko3k00kb+S+ygx9tJ9DxiHwTqs978ls/7v73+z+tLq
um63o8kL7H/cMJ9j/wCzXrkIh0qyd/8A9pmrz/xVNearbXPkpvup/wB3Gn93/wCtig6IvnPJtbtktNSudnzx+Ydr/wCyeR+lXUea
10S2d/k3f6hP4pGbq/5Vs634SS1stk37694/fJ93pWXbWz31ym/5/KURx/7IFWUl0JNE0ry/n/8AH66RP9VRDCiRIifw02aZIInd
/wDVr81QdKVomP4hufPkhtv7v/oRpttYJBHvf+H/ANCos7aa6uXuXT55Pu/7P+RTb9/Pk8lH/cR/6x6DL+8WLZHnkR9/7vd8qbj8
3/1hVp7nzP8AP3mqvDvk/wBiRl/79p6fWr0MKfc2UEEtmn8b/wDAavp/7LVTZSTXOy2m/wCejfKv48UF2M/QbN77xBYJ/wBN/Mb/
AID83+Fe0Wv+qNeeeD7OG0uZrl3+6vl/n/8AqrqbnxJDaxbIUeZ/yWoRlUXMbdYet+J7DR4n3zb5F/g/u/U9BXGeLvHk0H7nzt87
f8ulpw34tWLo/gzVfFWy51Kb7Hp33vJT+L8+v+8fwqzNUye51XW/iFc/ZtNf7NZf8tLj+FR/X2ru/DfhWw8K2P2awT55G3SSv8zz
N6k/07VoabpsOnWyW1nD5KL/AAJ/M+/vWxDbIn/xdQbfAJYW2z53+/8A+g0mq6r9hi2J887fdSszW/FUOm/6Nbfvrpv/AB2qlhD5
ET3l4++f71AlT5tZFbUn+yReTv3zz/NK9Y7zJHG7v8iLT5rn7Xcu/wB/dXJ+KtY8z/QLb533bf8Aeb0/Cg6XoV7y8/tzUtn3LWL5
pP8AZQdvxrldbv31nUv3P+7Gn+zWlrE39lWKabD888vzXL/XtUGm2fkfO/3/AP0GrOZ+9oXdH03ZshT7/wDE/wDM/QVbvP3n3P8A
Ux/d/wAajtpvvon8X8vSraW3/Pb/AL4/ioLsc89n9q/gp01hbWkXz/J/7NWrcv5HyJ/3x/CtY80L3Vz/AH3oM+Uh028/sa985N/2
Jvvd9vvXeWGpI+x4XrDs9KSCL/bqpqVz/Yez7N++dv8Al3/mQe1BqtD1DTUttVj2b/Juv4f7re1FcRoPie21H5EfZOv/ACxfh1oq
Cz6joooqz5QKKKKACiiigAooooAKKKKACiiigAooooAKKKKACmbKfUTv/An36CyG5k8n/fqj5zz/AH/kf/0GtJIf79VLy23/APxd
BpTcTOe8mT/ltvqRLx/K3/JWfc23kSPsm3v/AHHqF9V8v/XJ8/8Asf4VNz0fZ3XuotXN55nzzb4YP92qV5NbSf6mZof+2dSKj+Z5
0zokH/owfSqU3k+b/n+tI2hBFe5uUgid6oQ+dff6n7n/AI81NeH7dc/ffyF/2a1Ps3kR70uXdP4k2ja1B1beo+z0q2tfnmffN/cT
nbT7zxJDp3yfZnd/7if5xQlzD9xE2VUvJn+fYn/fdBko8798yNR8WX7yP/x7wp/d3I239a5S/ebVdn2/Ure5/wCmO7P6KtdRNZpJ
/rvn/RaWGGGD7iIn+5SudEYcpxV5pqXeyGGwfYv9zeN3/fWKgm0fy4v9Sm//AG5BXcbKytYs9n+pTyXb/vps0xvQ5v8Asqb/AJ+b
e2/4C5b/ANBrV03wZ9u+d7mbyP7/AJGN3/fR/pW/4b8Bvdfvrz/e2f4/4V3H9leZFsf5EX+D+9VnO6sUefJ4Js/7k03++2F/Qf1r
Zs/Cthafctof++f8c11Kaan+/VmHTUj+/wDPQZuqjNs9NSP7iVpJbeX/ALdWPuUUHO5cw2oHm/ufO/8AsVK8O+nw239ygnmIoYf4
3+d//HVqz5j1Olns+/SvsoMue5Teo5tkce9/4asTPsirEd/7Yk/uWq/+PUG0FzehF8+s3Pz/ACQLUepIkHkoibEVa1URIItifcrm
fE+tppttNc/ff7scP95v8KDohv5HEfEK5/0mG2h/18n3v9kCqem2H2S2pbOF7v8A0m5+efzCzP7tj/CtL7kVQdsV9oqvVO8tnu7l
Lb/gTf7NXJv9Ej+0um92+WOH+8auWdsmnWM1zM+/+KR/7x9KB7mVqsyaVZeSn+vk/j/upXPJ/A+z/rhD/eb++ammebXNSf8AuN/3
yq0+/hfzE2fcX7tWjFu5cs/3cX99/wCL/arRhhrJsPO/75rRR/770AiV5vLqjNf+ZJ/49+XT9abNfwz3P+xTYdKvNRvv9DhfZtC+
lBoXLC8+w2P753m3f8sU5b8qds1XX5fJtt9nB/ci5l/Fui10eieBvIi/0yb/ALYw/wBWrq7azhsYvJhRIU/uVNyDldB+Htno2yab
/SZ//Hd38yfc11mzzKc7pH996oXmtpax/wBz9XakWarzQ2MX75//AIquP1jxz5+9LP8A3V/u/X3rkvEnip9Sufse/wD7d0b5frI3
f/dH41qeFdE+3S+dN86L/wCPUCikbHhjR3k/0y5/i+7v/nVjxDqXmS/Y4f4f9Z/hWpeXiWNt8n32+7XHareJaRPN/lqSKZV17WE0
qy+T7/8AjXLWcP8AZVt/aV5/x+y/6tP+eYqW2RL65fVbz/jyj/1aP/y0b1+npVHWLx9Sl3v8m7/0H0rQzbKtnD58r3j/AH2+7/jV
9E8z5E+d2qNEd/krUs4fL/32oIH21t5H+3P/AOg0X9z5HyJ87/xPUt5N9h+RP9e33v8AZrORP43qDYh8nz6vW1slp/v1H538EP8A
33UNzeJY/J/rrpv881ZKVi3eX6WsX9+Zvup/erES2eeV5pvndvvU9EeeXe/zu1W/kgi+egoqzabDPs3p86/dfoy/jRUVzqv/ADxo
oM+aJ9h+dT99N2Unk0HzZLRUHz07e/tQBLRTN9O30EC0Um+loAKKKKACiiigAooqNpk/v0FklMd/L+9VWa//ALlU/Omf5/v0FKm2
aG95/ufcpxeG1HzvtrO33Mn8eyovs39999Bp7PzLU2tw/wDLH56oS3lzdf7CU90SD/Yqrc3Oz/f/APQag6KdNfZRQv7OH+//AL1S
WMMN3c73RG/2arPcvJ8ifO9SQ77X/Yfbt30He0+XfUZfO73Du9Z1z/c/jatbZv8Ak+//ALH9aq/Y3813/wC+f9kUmOm7FeG2RIqX
fvqxsqN6Rtcj2bKru/mVPseSX+/UqWH996Cr8pnPDT00r+/8lb9no80/3E8lP771pppttY/PN87/AO3/AIU0jnliUtNzmrPSnn/1
MP8AwP8A+vU7+GEjuUd3Tf8A3/8A9ddF9pd/9TD/AMDeqs9o89wnnP8Ad/g6Voc3tZyY2F4bWPybZN/+1UtPRE8z/dpnku/3P/H6
CByPQ71P9m/vu9U7m8RPki/4E9BK996D/uUkL/avuf8AfdVLaF7uX562IYfIjoHL3PURLbZ9/wCerENMp/3KDnZHM9Vnfy6kmmSO
Pe71zeq6k938ifJD/d/vUG9Knz+gy/v31GTyYfuf+hVfhh8iJET+Gq+m2HkfO/32/wDHRVm8uUtYv8/rQdT/AJY7FTVb/wCw2z/3
/wCH/E+1eXaleTazc/f/AHa/x/5/StXxPrc2qy+TD/qP7/8Ae9/p6Csr5LSL0qDrp07fESpst4tn/fNSQ2fmfvpvuUWFn5/75/8A
gNajp/f+4v3qDoIYbPzP3038P/kNf8fWsTW/tM+z9y/kfwwp6epron2T7N7oif8ALNN1Oh2fx3Nuj/8AXSgzbOSsNKfy3SGh9BvJ
/wDlj/49XUa9qttp0SXNteW73UX3oUz++Q9U6Yz3FSJr1nPbJNDcpNu/jePH9asze1zl/wCyrn/UpbPU/wDwjd/P8myGFG/2vm/l
W3/bFha/vpr/AO9/AkH3qeniSGP7ib/9zef/AGWoHYg0rwHZ2mx5n3v/ALHH5966e2SG0j2Jsh/2Ermn8YJ/BZ3E3/AT/UCpP7ev
J4v3Om/99tj+WaCjpnufL+5/hVa5v9kXnTTJCn5fqa5h7nWL778yW3+xFHlvzP8AhVf/AIQlL6Xzryaab/rtJv8A/rU7ED9V8f2F
p8ltvv5/9j7v5/4VyWt63qV9bP8Aaf8ARk/55Jxuz29a3te1jRPCMXk20Kfbdv8A3z9a5vRLO81++S/vPv8A/LtD/wA81P8AH9TS
LLnhjw28kvz/AH2+9/hXpltDDptj/c21V0qwSxjRP7v3nqrrGpJJ/wBcFpblbFXVdV+/M9ca/wDxUFy/nfJZRf6z/a9v8a07x/Pi
865+RP8Almn+z/fP9Kxrm58yNEh+SD/0KtCSjr1//aVykKfJarjalVPnu9S2f3W/lS2G+7vd/wDtVq2dskHz/wAbfeoMdyWGHyIq
kh/0T5/4/wCH/Z96hvLl44/kTe7YVazdV1tLH9zD++uv4n/hWgr4S3c3kNj9/wDfTt/BUSXKT/fdP++q5h5nk+d3+dqkhhef/cp2
Mee5uXOq+X+5s/8Av7VRH/4G7fef+9VL7T/BDT9/l0iuY0HvEgrPubx56qPc76g86iwnO5e30VReairIufddFFFQeAFFFFACbKbs
p9FADNlJsqSigsi2UzZVimUE3Idn/TSm+T/t1YptBdyHyf8Abo8hKm+WigLkWxP7lJsqaqF5eeXQXFSkSP8AJVC5v0T/AD8tZ95q
X+3vrOd/P+/U3PQp0P5izNqTyf8Asv8AjVb556nS23/O9WUTy6R0+7D4QsUSCRH/ALtW/s39oyO70tnYefLv/wCWdamzZQjjq1Pe
03M37Hs/cp8/97+9UNz8/wAn8f8AD2rbhh/77/ipXhST7/z1Zh7XU5p7N0/gqr9m3/8AxFdK+jwn50d4f92qP2a5sZd6fvk/3anl
OmNa/XUgs9IeT/pilakNhbWPz/8Aj71W/tj/AGNn61YhWGf53m31RlUlN77DJr93+S2SiHTX+/N87/7daEPkp9zZU1Bz+0tokZ/z
/wBzZUM3zyPVxqp0GiBEqS2T77/3qa9VL+82fuYf+BUF2c9A1K//AOWMP/AmqjbWzzy0ttC88uxK2YYUgi2JUGzcafurcWGFII6k
op6fJVnLcFj2Cq95cpbxb3f5KLy8SCN3euW1LUvP+d/+ApQbUqUp+hJf6l9q+/8AIn8KU2wtvMk85/8AgNVrO2+1y73+4taF5f8A
kR/J/wDsig7np7kSW5vPI+T+P/PNcTret/bovk+e1/8ARp/+JH61LeXj30b/APPl/E/8U7en0rHuX8z/AD8v4VBvSpFN5k/jf/7K
ks7N7uXe/wDwFP71SQwvJL8ib6vaDp1zYm5ebZDZf89d33SegH1/Sg6rGhbWfl/7G37z/wB32qjrdzv/ANGT5E/z1rUmuf3fkomx
P7lUNK03z9S8l/325v0NBm3Yzv8AhFdknz+c71qWGgwx/wDLt/337V2Wg2iT6SnnfPNEzwyfL/Gny/r1p9zp3n/JbWdw7/33+Rf1
qzgdc5R/BltJ8720L/7HWsLWLa20O+2fY98F3ny4U4eOb8f4G/Q13Wqvf2kSW29HuZPljt7f77fj/WqcHw7ufs0z3jxXk9zHtk/6
Zr6J9PWof901jWitZsxdK0FNOi/0yF/tTf7O6OP2GP8ACr/9lefH+53/APbGT+lULC5vLWWazv033Vo3lyP/AHl/hk+jL+ua2U2f
fTfVIcpGVc215af65Hf/AH1rn0mmk8QbP4Psn/tSul1Kzh1L5385J/8AYndP5HFc/No//EyvP9PuIfs1tG3neZn7xbrntxUM6KVr
O7NaG58j7/yf7dZHirxh/Zv+gWH+k6i3/fuAer/4VgXPie8voprOzufkVf8Aj+8vY3HXZ/8AFVzuiWz6lK9sn7mxVv3n/Tb6t3Na
GfL5kuleHv7VvvtM3+k/N8z/APPd/T/d9fWvS9Ns/sMX/Tdvvf7NU9Ns0tY0fZs2r+7T+6Km87zPuf8A7VQamhc3KeX9/wCRaxbl
PM/0m5/1C/NHD/e9z/QVqOiWsXnXP3/7lcT4h8Q/bpJtn+oi+ZqCTJ1jWH1zW/JT/UQfe/2jViP/AFUlZmgwv++m/jb5m/H/AOti
ugdPIsX/ANqrM1qVLCw+yWzv/s//AFqkT5KtOmy2/Jf6mqjv5cdQV8Jla9qXkbIYf9ft3b/7qmucqS/m+3X0z/8AfNT21nsj86at
jlerGw2f8b/cptzf/wACfc/9CqO5v/P+RPkSq9BFyXzqrzXLvSPUdArhvpnmPRT6oCN6Kk2UVIH3rRRRUHiBRRSb6AFopm+n0AFF
FFADKPmp9FAEez/bpPJqWigdyLZTXpLm8SH/AH6yrm5ef7//AHxQawg5E1zqX8EP/fdZdzNU6QvP9ypPsaQ/O/z7aDthyQMr7H/f
+Spba2/jqZh50lT7Kg3cyu6Un36lenQw+ZQTzGnp/wDqqtbKbbJ5caVLVnmyfNJhSolCJUlBAx6q1dqo6UDiZ/2BHuX3/wAXzU9L
Dyf4Em/36lufk2P/AHW/Q1boN3NjId4/5Y7P92rFNp1BzspTVTSrdz3qqj7N+/8AhoOuPwkd5N5EX+3WdDC88uyrE2+eXf8A3q0b
a28iL/boNr8kfMLa2SCPYlSU+q2/zPuUGBMlRX94lrbu70TXKWke932ItclqWqvfS/3EX7tBrSpc8vIdqWpef87/APAUrPtoft0n
+xQkO/79Pmv0gifZ/D/47UHp/D7sS7c3iWMf+7/3yv1rnXuX1Xe7/JZL97/pp/nsKgm36r++ufksl/8AIn+NVr+/37ET5IF+6n+e
9WXTpjry/wDP/wBiP+FP7q1XhtnuvkSizs5r6T/2d66ezsEtLb+5B/f/AIpGrI6G+UisNKSCP/0Kb+9Ud+6PbPDs/cbduz6/1qxN
eb/9hF+6lYNtePPqV/C//LJkZfo6f4g1RG5PbQvHGiO+91/j/vf5FdT4Ms99y83+zXO+Q9dtpWzSrLfN8n/s1WcteXuvuWrZEsdX
uYV/5e1Fx/wNflb9NhqO51iaST7NpqedP/E/8CfjVHUhNrGy5T/RoYG+/wDxMh4b9P5Vvw2ENrGn2b9zt/8AHvrQeY7Q33M7StE+
yedcu/2nUGb95K/8h6Ctz79V/Juf78X/AHyf8aalncv9+8f/ALZRgfzzQZSfNq2Y3iKzTS7221sJvSD9xep13QMev/AG+b6Zpmq6
XYWtz50N5FZv/c3DY34Vr3Ojw3e9JnmmRvvb5Dt/LgVzWkN/YFtNYfZ0fULT935u3/ln/BI5+n5kUGlN+epS1LWIbWOFP7KlvJ5P
9X5K7Fk9/mwcep5rlrzTbO6ur+51u5+zQR+R/o9ux2SZ3YHrIf8AGtrV/E0Mckotf+Jje/xXEv8Aqvx9f9xePU1wOsPNfXs00032
nUZMfvv+eSY9Og9qhnp0jP1tP7Yvvs1nbfYNPX+Dqzf9dD3Pt0FdFo+mwwWyfJ8i/d/xNSaVpX2S23zf8BT+pq6ifa/9iP8Av/3q
DrSGfPdS7EqxNNDpUX9+eqt/qqad+5tvnn/9B+tcPrHiF5JXSF97t96b/CgTfKWfEOt3Oo3P2aF977qyNSSGCNLP7/8Ay0n/ANrH
ar9nZvY23nP/AMfUv3f9ketZ2mw/a753f7m79B/9erMmbGm23l2yf3/vN/vGrMyefLbQ/wB6T+VSJUmlQ+fq+/8A54R/+PN/9ag0
RHrHyS7ErntYvPItnT+NvlrY1W83yzTfwVzc37yXe/8Ar/8A0WtJESKcNslj++f7/wD6DWfc3Lz1dmT+0fufcWqTwvH8j1ockiOm
vUmzfUNz8nyVRI2io99N30EE1QvMkdM+eT7lW7azSOgsZDbTT0Vqx/7FFSacsT7P86apESapEqTZUHit+REkNSrFipKKDO4UUUUC
CiiigAooqB5v7lA7Ervsqhc3j/wUPveo0heT7lBvGMY+9IhqaGwef7/yJVyGzSP/AG6s0BKr/KVJtkEexKyrx/M+Sr8z1T2b6DWn
oV0Ty6dU/k76f9jqDbniVER56uwpTvJq1DZ/36sxlUHp+8+5UqJsp9FByhRRRQQFQPU9RvQNELp5nyVHZv8Autn935as1Ruf3Fyk
38H3WoNVroW6KX79Rv8AJQIq3L/vKqP/AOOf+hVbqrcv5cVB1xJraHZ87/fqcvVW2m8z5KfcvQK3vDXfzJNlS/JBHUCfJWLqV/58
v+wtBpGnzyt0K+sal9q/9l/2axprlIPnep387zfufO3+en+NU5oYdNk3v++uv9vlY/woPQVo+7ErzXjyfO++GBvup/HJ9Khmmhg+
S5+//DaJ/wCzmqb6k88rvDv+b71w/wB5vp6Cod6QUGyiTTTTX33/AJP/AEFfpU1nYeZ/uf33/pTbOwmn+d/kT+5/E3+FdFDZpY7H
m/4DDUGmwttZoltvf5E/ufxSVFeXnmff/wCApVW81XfL87/P/crOe5muvuJsT++/9BQL/EWZrmsVNShg8SfxzPPbbdkK+Y+9H44H
sa2ofCX9q7HvJpkg/ubtnmfgP8ai1vTbDQ9X0dLCH7NtneCRk/i3oev5VLHGcNuptabeIlv8lmyXX/TbB2/gM/zrf0rSnvpPtNy7
/wDxX/1qpeFtH8+T7TN/qV/g/vV2danlV6tnyx3IvJTy9mz5Nu3Z7Uyzf/RkR/vx/L+X/wBarFRonlyv/tUHCSU6qlzfw2v3/vt9
1E5ZvoKxprm51wun/Hhp6/LJsb97If7gI6e+KBWuTar4jzK9nYfvp1+86c+X/T8+K4G/tpvN/fTf63/Xww/d2n++3WQ5/D2rqL+a
HSrbybZPJT+GL+p9a4bXtY+yReSnz3U/+d5oPSoU7GVqWpeXJ9mtk/1f/fK/57CptE037L/pM3zzt82x/wC9/ff+gqPTdN2ff+d/
vLv/AJmtV3SD53+/UM9JQJXTzPnesvUtY/5Y23/An/u1U1XWH+5v2f3v9muL1jW/P/0a2+5/6MoQpS5SfWNY/wCWNs/+8/8AeqDR
LDfL503+oi/8eqvbab/33W/bJ/B/BF/6FVma97UbqUzpYu7/AOvl+Vf9mk0q28i2/wB6mX/+l3yQ/wAEf/oR/wDrVof8s6AHw/vK
0bBPsmk3N5/HLnb+PAqGzs/tcvk/3vl/x/Sr3i2ZLG2trZP97/gI4FQaxOOufnl2J/D/AB/3axNVuU+eGGtO8m+y2zv/AJ3Gub/2
6tHLUZZtpvIqF/n/AOBUb6XfVmJHM/kRVnVPNN58tQPVEkb1Cn7/AOSrHk76tQokFAEtnZ7Iqm+SCoXvP7lMf56kdx7zeZRUfk+Z
8iUUFWPumn1FTkqDxB9FFFBAUVEZUSmedQOxYqJ5qZS7KCrETu70nkPVnyakoHzFZLb+/VjZS0UEN8wVBc0PNUezfQUkV3h8ylit
Hcc1fp9BXtJFdIUgp+zfUtFBFxmzZT6KKCQooooAKKKKACo3qSonegsKjmTzIvnqSoHmSP8AjoGkVYZntJPJm+5/C9WZpv7nz1Bc
zI8VV4XeD5/4KDo5L69S5N8kXz1QT9/LVjZ5/wB+nw7P4KBr3fUq+T5ElQvNs/j+f+5Wk6Q/x1j6rqn2LekSeSn9/bj9aDSPNOWx
Dfu//LaZLOD/AMfasC/1uHTv+PaHzn/vy1Ff3m/e/wB/d92ued3u/wD49QenTpWJLnxDczybE+//AM8YV71VdJvv3L/8A/z1NWra
w+yRfuU/3pf/AK9Sp9mkk/13nT/9MV3t/gKDoUSgltNP9xNn/oVa+laP5cn3POn/AD21bs0SD7if9tZuaZf+IYdOi2Q/xf8AfUjU
B7xp/udKi+d087/b/wAOtY9zfw+bvmea5f8Auf6tP6mst5pp/nmf52+9/hUkKeZ9+gi3mTb/AD4vkRIU/uRLt/8Arn8TWvo9h+93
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
"""


def write_error_log(exc=None, val=None, tb=None):
    import traceback
    try:
        os.makedirs(DATA_DIR, exist_ok=True)
        with open(os.path.join(DATA_DIR, "error.log"), "a", encoding="utf-8") as f:
            f.write(f"\n[{datetime.now():%Y-%m-%d %H:%M:%S}] v{APP_VERSION}\n")
            f.write("".join(traceback.format_exception(exc, val, tb)) if exc else traceback.format_exc())
    except Exception:
        pass


# ================= 부팅 시 자동 실행 (현재 사용자 시작 프로그램 등록) =================
RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
RUN_NAME = "HanusSolsRadar"


def autostart_command():
    if getattr(sys, "frozen", False):
        return f'"{sys.executable}" --autostart'
    pyw = os.path.join(os.path.dirname(sys.executable), "pythonw.exe")
    return f'"{pyw if os.path.exists(pyw) else sys.executable}" "{os.path.abspath(__file__)}" --autostart'


def autostart_get():
    """등록된 실행 명령 (없으면 None)"""
    if not IS_WIN:
        return None
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as k:
            return winreg.QueryValueEx(k, RUN_NAME)[0]
    except OSError:
        return None


def autostart_set(on):
    import winreg
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as k:
        if on:
            winreg.SetValueEx(k, RUN_NAME, 0, winreg.REG_SZ, autostart_command())
        else:
            try:
                winreg.DeleteValue(k, RUN_NAME)
            except FileNotFoundError:
                pass


_MUTEX = None


def _other_instances():
    """이 프로그램의 다른 실행 (exe / pyw). exe 한 개는 프로세스 두 개라서 내 부모·자식은 뺌"""
    try:
        import psutil
    except ImportError:
        return []
    me = psutil.Process()
    skip = {me.pid, me.ppid()} | {c.pid for c in me.children(recursive=True)}
    found = []
    for p in psutil.process_iter(["pid", "name", "cmdline"]):
        try:
            if p.info["pid"] in skip:
                continue
            name = (p.info["name"] or "").lower()
            args = " ".join(p.info["cmdline"] or []).lower()
            if name == "hanussolsradar.exe" or (name.startswith("python") and "hanussols" in args and ".pyw" in args):
                found.append(p)
        except Exception:
            pass
    return found


def already_running():
    """이미 켜져 있으면 물어봄: 켜져 있는 걸 끄고 새로 열지 / 켜져 있는 창을 보여줄지.
    True = 이번 실행은 그냥 끝냄 (두 개가 같이 돌면 알림이 겹치고 렉이 걸림)"""
    global _MUTEX
    if not IS_WIN:
        return False
    k = ctypes.WinDLL("kernel32", use_last_error=True)
    k.CreateMutexW.restype = ctypes.c_void_p
    k.CreateMutexW.argtypes = [ctypes.c_void_p, ctypes.c_bool, ctypes.c_wchar_p]
    _MUTEX = k.CreateMutexW(None, False, "Local\\HanusSolsRadar")
    if ctypes.get_last_error() != 183:          # ERROR_ALREADY_EXISTS
        return False
    u = user32()
    u.FindWindowW.restype = ctypes.c_void_p
    u.FindWindowW.argtypes = [ctypes.c_wchar_p, ctypes.c_wchar_p]
    u.PostMessageW.argtypes = [ctypes.c_void_p, ctypes.c_uint, ctypes.c_void_p, ctypes.c_void_p]
    u.MessageBoxW.argtypes = [ctypes.c_void_p, ctypes.c_wchar_p, ctypes.c_wchar_p, ctypes.c_uint]
    h = u.FindWindowW(None, APP_NAME)
    if "--autostart" in sys.argv:               # 부팅 자동 실행인데 이미 켜져 있음 -> 조용히 끝냄
        return True
    answer = u.MessageBoxW(None, f"{APP_NAME}가 이미 켜져 있어요.\n\n"
                                 "켜져 있는 걸 끄고 지금 이걸로 새로 열까요?\n"
                                 "(아니요 = 켜져 있는 창을 보여줘요)",
                           APP_NAME, 0x4 | 0x20 | 0x40000)      # 예/아니요 · 물음표 · 맨 위
    if answer != 6:                             # 아니요 -> 켜져 있는 창 보여주기
        if h:
            u.ShowWindow(h, 9)
            u.SetForegroundWindow(h)
        return True
    # 예 -> 켜져 있는 걸 정상 종료(설정 저장)시키고, 안 꺼지면 강제로 끔
    others = _other_instances()
    if h:
        u.PostMessageW(h, 0x10, None, None)     # WM_CLOSE
    try:
        import psutil
        _, alive = psutil.wait_procs(others, timeout=6)
        for p in alive:
            p.kill()
        psutil.wait_procs(alive, timeout=3)
    except ImportError:
        time.sleep(3)
    return False


def run_gui():
    if already_running():
        return
    import tkinter as tk
    from tkinter import ttk
    from tkinter import font as tkfont

    # ---------------- 테마 (핑크 · 아이보리) ----------------
    IVORY = PINK = PINK_DARK = PINK_SOFT = TEXT = MUTED = LINE = ""
    PALETTES = {
        True: dict(IVORY="#FFF8F1", PINK="#E58BA2", PINK_DARK="#C9607C", PINK_SOFT="#F8DDE4",
                   TEXT="#5B4A50", MUTED="#A58F98", LINE="#EFD9DF"),        # 꾸미기 켜짐: 핑크 · 아이보리
        False: dict(IVORY="#F4F4F4", PINK="#4A7FD6", PINK_DARK="#2F5FAF", PINK_SOFT="#E1EAF8",
                    TEXT="#222222", MUTED="#8A8A8A", LINE="#D6D6D6"),       # 꾸미기 꺼짐: 기본
    }

    def set_palette(fancy):
        nonlocal IVORY, PINK, PINK_DARK, PINK_SOFT, TEXT, MUTED, LINE
        c = PALETTES[bool(fancy)]
        IVORY, PINK, PINK_DARK, PINK_SOFT = c["IVORY"], c["PINK"], c["PINK_DARK"], c["PINK_SOFT"]
        TEXT, MUTED, LINE = c["TEXT"], c["MUTED"], c["LINE"]

    def pick(root, *names):
        fams = set(tkfont.families(root))
        return next((n for n in names if n in fams), "TkDefaultFont")

    def hoverable(cv, items, on_click, on_enter=None, on_leave=None):
        for it in items:
            cv.tag_bind(it, "<Button-1>", lambda e: on_click())
            cv.tag_bind(it, "<Enter>", lambda e: (cv.config(cursor="hand2"), on_enter and on_enter()))
            cv.tag_bind(it, "<Leave>", lambda e: (cv.config(cursor=""), on_leave and on_leave()))

    class Toggle:
        """네모 체크박스 (캔버스에 그려서 배경 그림 위에 투명하게 올라감)"""
        def __init__(s, cv, cx, cy, var, px, command=None):
            s.cv, s.var, s.cmd = cv, var, command
            r = px(8)
            s.box = cv.create_rectangle(cx - r, cy - r, cx + r, cy + r, outline=PINK, width=1, fill="#FFFFFF")
            s.mark = cv.create_line(cx - r * 0.55, cy - r * 0.05, cx - r * 0.12, cy + r * 0.45,
                                    cx + r * 0.6, cy - r * 0.5, fill=PINK, width=max(2, px(2)),
                                    capstyle="round", joinstyle="round")
            hoverable(cv, (s.box, s.mark), s.click)
            var.trace_add("write", lambda *_: s.draw())
            s.draw()

        def click(s):
            s.var.set(not s.var.get())
            if s.cmd:
                s.cmd()

        def draw(s):
            on = bool(s.var.get())
            s.cv.itemconfig(s.mark, state="normal" if on else "hidden")

    class Pill:
        """네모 버튼"""
        def __init__(s, cv, x, y, w, h, text, command, font, primary=False):
            s.cv = cv
            s.shape = cv.create_rectangle(x, y, x + w, y + h, outline=PINK, width=1)
            s.label = cv.create_text(x + w / 2, y + h / 2, text=text, font=font)
            s.select(primary)
            hoverable(cv, (s.shape, s.label), command,
                      lambda: cv.itemconfig(s.shape, fill=s.hover), lambda: cv.itemconfig(s.shape, fill=s.fill))

        def select(s, on):
            s.fill, s.hover = (PINK, PINK_DARK) if on else ("#FFFFFF", PINK_SOFT)
            s.cv.itemconfig(s.shape, fill=s.fill)
            s.cv.itemconfig(s.label, fill="#FFFFFF" if on else PINK_DARK)

        def config(s, text=None, **_):
            if text is not None:
                s.cv.itemconfig(s.label, text=text)

    class CanvasText:
        def __init__(s, cv, item):
            s.cv, s.item = cv, item

        def config(s, text=None, foreground=None, **_):
            if text is not None:
                s.cv.itemconfig(s.item, text=text)
            if foreground is not None:
                s.cv.itemconfig(s.item, fill=foreground)

    def make_background(W, H):
        """배경 그림을 연하게 깐 이미지. 실패하면 None (그림 없이 실행)"""
        try:
            import base64
            import io
            from PIL import Image
            base = Image.new("RGB", (W, H), IVORY)
            art = Image.open(io.BytesIO(base64.b64decode(BG_IMAGE))).convert("RGB")
            k = max(W / art.width, H / art.height)
            art = art.resize((max(W, round(art.width * k)), max(H, round(art.height * k))), Image.LANCZOS)
            left, top = art.width - W, (art.height - H) // 2            # 그림의 오른쪽(얼굴)을 살림
            base = Image.blend(base, art.crop((left, top, left + W, top + H)), 0.28)
            buf = io.BytesIO()
            base.save(buf, "PNG")
            return tk.PhotoImage(data=base64.b64encode(buf.getvalue()), format="png")   # Tk 기본 PNG 지원
        except Exception:
            write_error_log()
            return None

    def apply_ttk_theme(root, body):
        st = ttk.Style(root)
        try:
            st.theme_use("clam")
        except tk.TclError:
            pass
        st.configure(".", background=IVORY, foreground=TEXT, font=(body, 9), bordercolor=LINE,
                     lightcolor=IVORY, darkcolor=IVORY, focuscolor=PINK_SOFT)
        st.configure("TButton", background="#FFFFFF", foreground=PINK_DARK, padding=(10, 4), relief="flat")
        st.map("TButton", background=[("active", PINK_SOFT), ("pressed", PINK_SOFT)])
        st.configure("TCheckbutton", background=IVORY, indicatorbackground="#FFFFFF", indicatorforeground="#FFFFFF",
                     indicatormargin=3, upperbordercolor=LINE, lowerbordercolor=LINE)
        st.map("TCheckbutton", indicatorbackground=[("selected", PINK), ("active", PINK_SOFT)],
               background=[("active", IVORY)])
        st.configure("TEntry", fieldbackground="#FFFFFF", insertcolor=PINK)
        st.configure("TSpinbox", fieldbackground="#FFFFFF", arrowcolor=PINK_DARK, background=PINK_SOFT)
        st.configure("TCombobox", fieldbackground="#FFFFFF", arrowcolor=PINK_DARK, background=PINK_SOFT)
        st.map("TCombobox", fieldbackground=[("readonly", "#FFFFFF")], foreground=[("readonly", TEXT)],
               selectbackground=[("readonly", "#FFFFFF")], selectforeground=[("readonly", TEXT)])
        st.configure("TLabelframe", background=IVORY)
        st.configure("TLabelframe.Label", background=IVORY, foreground=PINK_DARK)

    class App:
        def __init__(self, root):
            self.root = root
            self.cfg = load_config()
            self.watcher = None
            self.weather_win = None
            self.shop_win = None
            self.history = []
            self.server_status = ("현상태: 시작 전", None)
            self.server_status_key = "stopped"
            self.container = None
            root.title(APP_NAME)
            root.resizable(False, False)
            try:   # 창·작업 표시줄 아이콘 (새로 여는 창에도 같이 적용)
                self.icons = [tk.PhotoImage(data="".join(d.split())) for d in (ICON_128, ICON_32)]
                root.iconphoto(True, *self.icons)
            except Exception:
                pass
            root.report_callback_exception = self.on_error
            self.build()
            root.protocol("WM_DELETE_WINDOW", self.close)
            threading.Thread(target=self.cleanup_old_flags, daemon=True).start()

        def build(self):
            root = self.root
            fancy = self.cfg.get("fancy", True)
            set_palette(fancy)
            root.configure(bg=IVORY)
            self.container = tk.Frame(root, bg=IVORY, bd=0, highlightthickness=0)
            self.container.pack()
            parent = self.container

            S = max(1.0, root.winfo_fpixels("1i") / 96.0)      # 화면 배율(125%, 150%) 대응
            px = lambda v: int(round(v * S))
            self.px = px
            body = pick(root, "Malgun Gothic", "맑은 고딕", "Noto Sans CJK KR", "Noto Sans CJK JP", "Segoe UI")
            apply_ttk_theme(root, body)
            F = lambda size, *style: (body, size, *style)
            self.fonts = {"body": body}

            W, H, M = px(560), px(650), px(18)
            cv = tk.Canvas(parent, width=W, height=H, highlightthickness=0, bd=0, bg=IVORY)
            cv.pack()
            self.bg_img = make_background(W, H) if fancy else None
            if self.bg_img:
                cv.create_image(0, 0, image=self.bg_img, anchor="nw")
            elif fancy:
                self.log("배경 그림을 불러오지 못했어요 (error.log 참고)")
            self.cv = cv

            cv.create_text(M, px(30), text=APP_NAME, anchor="w", fill=PINK_DARK, font=F(15, "bold"))
            self.fancy_var = tk.BooleanVar(value=fancy)
            fx = W - M - px(8)
            self.fancy_toggle = Toggle(cv, fx, px(30), self.fancy_var, px, self.toggle_fancy)
            cv.create_text(fx - px(14), px(30), text="미소녀 모드", anchor="e", fill=MUTED, font=F(8))
            cv.create_text(W - M, px(50), text=f"v{APP_VERSION}", anchor="e", fill=MUTED, font=F(7))

            ix, iw = px(150), W - M - px(150)
            self.entries = {}
            for i, (key, label, hide) in enumerate([("webhook_url", "상인 웹훅 URL", True),
                                                     ("roblox_name", "계정 이름", False),
                                                     ("server_link", "비공개 서버 링크", False)]):
                y = px(72) + i * px(32)
                cv.create_text(M, y, text=label, anchor="w", fill=TEXT, font=F(9))
                e = tk.Entry(parent, relief="flat", bd=0, bg="#FFFFFF", fg=TEXT, insertbackground=PINK,
                             highlightthickness=1, highlightbackground=PINK_SOFT, highlightcolor=PINK,
                             font=F(9), show="•" if hide else "")
                e.insert(0, self.cfg[key])
                cv.create_window(ix, y, window=e, anchor="w", width=iw, height=px(24))
                self.entries[key] = e

            cols = {"알림": px(310), "@everyone": px(395), "판매목록": px(480)}
            for name, x in cols.items():
                cv.create_text(x, px(176), text=name, fill=MUTED, font=F(8))
            self.m_vars, self.shop_vars, self.toggles = {}, {}, []
            for i, m in enumerate(MERCHANTS):
                y = px(202) + i * px(28)
                cv.create_text(M, y, text=m, anchor="w", fill=TEXT, font=F(10, "bold"))
                a = tk.BooleanVar(value=self.cfg["merchants"][m]["alert"])
                p = tk.BooleanVar(value=self.cfg["merchants"][m]["ping"])
                sv = tk.BooleanVar(value=self.cfg["shop"]["merchants"].get(m, False))
                self.toggles += [Toggle(cv, cols["알림"], y, a, px), Toggle(cv, cols["@everyone"], y, p, px),
                                 Toggle(cv, cols["판매목록"], y, sv, px, self.shop_toggled)]
                self.m_vars[m] = (a, p)
                self.shop_vars[m] = sv
            cv.create_text(M, px(296), text="@everyone 횟수", anchor="w", fill=TEXT, font=F(9))
            self.count_var = tk.StringVar(value=str(self.cfg["ping_count"]))
            self.count = tk.Spinbox(parent, from_=1, to=10, width=3, textvariable=self.count_var, relief="flat",
                                    bd=0, bg="#FFFFFF", fg=TEXT, buttonbackground=PINK_SOFT,
                                    highlightthickness=1, highlightbackground=PINK_SOFT, highlightcolor=PINK,
                                    font=F(9), justify="center")
            cv.create_window(ix, px(296), window=self.count, anchor="w", width=px(52), height=px(24))

            by, bh = px(326), px(28)
            Pill(cv, M, by, px(100), bh, "웹훅 테스트", self.test, F(9))
            Pill(cv, M + px(108), by, px(100), bh, "상태 확인", self.diagnose, F(9))
            self.start_btn = Pill(cv, W - M - px(120), by, px(120), bh, "▶ 시작", self.toggle, F(9, "bold"), True)
            self.auto_var = tk.BooleanVar(value=bool(autostart_get()))
            Toggle(cv, cols["알림"], px(296), self.auto_var, px, self.autostart_toggled)
            cv.create_text(cols["알림"] + px(14), px(296), text="부팅 시 자동 실행", anchor="w",
                           fill=TEXT, font=F(9))
            self.server_lbl = CanvasText(cv, cv.create_text(M, px(372), text=self.server_status[0],
                                                            anchor="w", fill=MUTED, font=F(9)))
            Pill(cv, W - M - px(120), px(360), px(120), px(24), "내 서버로 접속", self.join_mine, F(8))

            self.logbox = tk.Text(parent, relief="flat", bd=0, bg="#FFFFFF", fg=TEXT, font=F(9), wrap="word",
                                  highlightthickness=1, highlightbackground=PINK_SOFT, padx=px(6), pady=px(4),
                                  state="disabled", selectbackground=PINK_SOFT, selectforeground=TEXT, cursor="arrow")
            cv.create_window(M, px(390), window=self.logbox, anchor="nw", width=W - 2 * M, height=px(170))
            self.logbox.tag_configure("time", foreground=MUTED)
            self.logbox.tag_configure("normal", foreground=TEXT)
            self.logbox.tag_configure("arrive", foreground=PINK_DARK, font=F(9, "bold"))
            self.logbox.tag_configure("weather", foreground=PINK)
            self.logbox.tag_configure("error", foreground="#C0504D")

            half = (W - 2 * M - px(8)) // 2
            Pill(cv, M, px(572), half, bh, "날씨 설정", self.open_weather, F(9))
            Pill(cv, M + half + px(8), px(572), half, bh, "상점 캡처 설정", self.open_shop, F(9))
            cv.create_text(W / 2, px(628), text="Developed by Hanu", fill=PINK, font=F(8))

            if self.watcher:
                self.start_btn.config(text="■ 중지")
            self.server_lbl.config(text=self.server_status[0], foreground=self.server_status[1] or MUTED)
            self.logbox.configure(state="normal")
            for stamp, msg, tag in self.history:
                self.logbox.insert("end", stamp + "  ", "time")
                self.logbox.insert("end", msg + "\n", tag)
            self.logbox.see("end")
            self.logbox.configure(state="disabled")

        def toggle_fancy(self):
            self.read_form()
            self.cfg["fancy"] = bool(self.fancy_var.get())
            save_config(self.cfg)
            self.root.after(10, self.rebuild)

        def rebuild(self):
            for w in (self.weather_win, self.shop_win):
                if w and w.winfo_exists():
                    w.destroy()
            self.container.destroy()
            self.build()

        def mini_toggle(self, parent, var):
            px = self.px
            c = tk.Canvas(parent, width=px(24), height=px(22), bg=IVORY, highlightthickness=0, bd=0)
            Toggle(c, px(12), px(11), var, px)
            return c

        def theme_window(self, w):
            w.configure(bg=IVORY)
            self.root.update_idletasks()
            w.geometry(f"+{self.root.winfo_x() + self.root.winfo_width() + 12}+{self.root.winfo_y()}")

        def on_error(self, exc, val, tb):
            write_error_log(exc, val, tb)
            self.log(f"오류: {val} (error.log 에 기록됨)")

        # ---- 예전 설정 정리 / 내 서버 등록 ----
        def cleanup_old_flags(self):
            """예전 버전(v1.0~1.2)이 넣은 채팅 로그 설정 지우기 — 로블록스가 거부하는 설정이라 의미 없음"""
            try:
                if remove_old_flags():
                    self.log("예전 버전의 채팅 로그 설정을 지웠어요 (로블록스가 막는 설정이었어요)")
            except Exception:
                write_error_log()

        def show_server(self, server):
            """server: LogTracker.state() 튜플 / None / 'stopped'(감시 전)"""
            self.server_status_key = server
            ok, bad = "#5E9E78", "#C0607A"
            if server == "stopped":
                text, color = "현상태: 시작 전", None
            elif not server or not server[0]:
                text, color = "현상태: 게임 밖", None
            else:
                _, mine, followed, _private, in_private = server
                if mine:
                    text, color = "현상태: 내 브섭", ok
                elif in_private:
                    text, color = ("현상태: 다른 브섭 (알림 안 함)" if self.cfg.get("server_link")
                                   else "현상태: 브섭 · 내 링크 없음 (알림 안 함)"), bad
                elif followed:
                    text, color = "현상태: 따라 들어간 서버 (알림 안 함)", bad
                else:
                    text, color = "현상태: 공섭", ok
            self.server_status = (text, color)
            self.root.after(0, lambda: self.server_lbl.config(text=text, foreground=color or MUTED))

        def join_mine(self):
            """입력한 내 브섭 링크로 로블록스를 열고, 그렇게 들어간 서버를 내 서버로 봄"""
            cfg = self.read_form()
            link = cfg.get("server_link", "").strip()
            if not link_codes(link) or not link.lower().startswith("https://"):
                self.log("‘비공개 서버 링크’에 내 서버 링크를 먼저 넣어주세요 (roblox.com/share?code=… 형식)")
                return
            if not self.watcher:
                self.toggle()
                if not self.watcher:
                    return
            self.watcher.logs.expect_mine()
            target = deep_link(link) or link
            try:
                if IS_WIN:
                    try:
                        os.startfile(target)
                    except OSError:
                        os.startfile(link)       # 로블록스 주소를 못 열면 브라우저로
                else:
                    import webbrowser
                    webbrowser.open(link)
            except Exception as e:
                self.log(f"링크를 열지 못했어요 ({e})")
                return
            self.log("내 서버로 들어가는 중이에요. 2분 안에 들어간 서버를 내 서버로 봐요")

        def shop_toggled(self):
            self.cfg["shop"]["merchants"] = {m: v.get() for m, v in self.shop_vars.items()}
            save_config(self.cfg)

        # ---- 날씨 창 ----
        def open_weather(self):
            if self.weather_win and self.weather_win.winfo_exists():
                self.weather_win.lift()
                return
            w = tk.Toplevel(self.root)
            self.theme_window(w)
            w.title("날씨 설정")
            w.resizable(False, False)
            self.weather_win = w
            f = ttk.Frame(w, padding=12)
            f.grid()
            ttk.Label(f, text="날씨 웹훅 URL").grid(row=0, column=0, sticky="w")
            self.weather_entry = ttk.Entry(f, width=52, show="•")
            self.weather_entry.insert(0, self.cfg["weather_webhook_url"])
            self.weather_entry.grid(row=0, column=1, columnspan=5, pady=2, sticky="w")
            ttk.Label(f, text="비워두면 날씨 알림을 보내지 않아요.", foreground="gray").grid(
                row=1, column=0, columnspan=6, sticky="w")
            names = list(self.cfg["biomes"])
            half = (len(names) + 1) // 2
            for side in range(2):
                c = side * 3
                ttk.Label(f, text="날씨").grid(row=2, column=c, sticky="w", pady=(8, 0))
                ttk.Label(f, text="알림").grid(row=2, column=c + 1, pady=(8, 0))
                ttk.Label(f, text="@everyone").grid(row=2, column=c + 2, padx=(0, 16), pady=(8, 0))
            self.b_vars = {}
            for i, b in enumerate(names):
                side, row = divmod(i, half)
                c = side * 3
                opt = self.cfg["biomes"][b]
                a = tk.BooleanVar(value=opt["alert"])
                p = tk.BooleanVar(value=opt["ping"])
                ttk.Label(f, text=b).grid(row=3 + row, column=c, sticky="w")
                self.mini_toggle(f, a).grid(row=3 + row, column=c + 1, padx=4, pady=1)
                self.mini_toggle(f, p).grid(row=3 + row, column=c + 2, padx=(4, 16), pady=1)
                self.b_vars[b] = (a, p)
            af = ttk.Frame(f)
            af.grid(row=4 + half, column=0, columnspan=6, pady=(10, 0))
            for text, idx, val in [("알림 전체 켜기", 0, True), ("알림 전체 끄기", 0, False),
                                   ("@everyone 전체 켜기", 1, True), ("@everyone 전체 끄기", 1, False)]:
                ttk.Button(af, text=text, command=lambda i=idx, v=val: [vs[i].set(v) for vs in self.b_vars.values()]
                           ).pack(side="left", padx=3)
            bf = ttk.Frame(f)
            bf.grid(row=5 + half, column=0, columnspan=6, pady=(6, 0))
            ttk.Button(bf, text="저장", command=self.save_weather).pack(side="left", padx=4)
            ttk.Button(bf, text="날씨 웹훅 테스트", command=self.test_weather).pack(side="left", padx=4)
            w.protocol("WM_DELETE_WINDOW", lambda: (self.save_weather(), w.destroy()))

        def add_biome(self, b):
            if b not in self.cfg["biomes"]:
                self.cfg["biomes"][b] = {"alert": False, "ping": False}
                save_config(self.cfg)
                if self.weather_win and self.weather_win.winfo_exists():
                    self.save_weather()
                    self.weather_win.destroy()
                    self.open_weather()

        def save_weather(self):
            if self.weather_win and self.weather_win.winfo_exists():
                self.cfg["weather_webhook_url"] = self.weather_entry.get().strip()
                self.cfg["biomes"].update({b: {"alert": a.get(), "ping": p.get()} for b, (a, p) in self.b_vars.items()})
                save_config(self.cfg)

        def test_weather(self):
            self.save_weather()
            cfg = self.read_form()
            if not cfg["weather_webhook_url"].startswith("https://"):
                self.log("날씨 웹훅 URL을 입력하세요")
                return
            threading.Thread(target=send_test, args=(cfg, cfg["weather_webhook_url"], "날씨", self.log),
                             daemon=True).start()

        # ---- 상점 캡처 창 ----
        def open_shop(self):
            if self.shop_win and self.shop_win.winfo_exists():
                self.shop_win.lift()
                return
            sc = self.cfg["shop"]
            w = tk.Toplevel(self.root)
            self.theme_window(w)
            w.title("상점 캡처 설정")
            w.resizable(False, False)
            self.shop_win = w
            f = ttk.Frame(w, padding=12)
            f.grid()
            r = 0
            ttk.Label(f, text="켜고 끄기는 메인 화면의 '판매목록' 칸에서 해요.\n"
                              "실행 중엔 마우스·키보드를 잠깐 써요 (Merchant Teleporter 필요, 중단: ESC).",
                      foreground="gray", justify="left").grid(row=r, column=0, columnspan=4, sticky="w", pady=(0, 6))
            r += 1
            ttk.Label(f, text="동작 속도 배율").grid(row=r, column=0, sticky="w")
            self.shop_speed = ttk.Spinbox(f, from_=0.5, to=3.0, increment=0.25, width=6)
            self.shop_speed.set(sc.get("speed", 1.0))
            self.shop_speed.grid(row=r, column=1, sticky="w")
            ttk.Label(f, text="(느린 PC면 1.5~2)", foreground="gray").grid(row=r, column=2, columnspan=2, sticky="w")
            r += 1
            ttk.Label(f, text="오토 일시정지 키").grid(row=r, column=0, sticky="w")
            self.shop_pause = ttk.Entry(f, width=8)
            self.shop_pause.insert(0, sc.get("pause_key", ""))
            self.shop_pause.grid(row=r, column=1, sticky="w")
            ttk.Label(f, text="재개 키").grid(row=r, column=2, sticky="e")
            self.shop_resume = ttk.Entry(f, width=8)
            self.shop_resume.insert(0, sc.get("resume_key", ""))
            self.shop_resume.grid(row=r, column=3, sticky="w")
            r += 1
            ttk.Label(f, text="예: F2 / F3  (오토에 단축키가 있을 때만, 없으면 비워두기)", foreground="gray").grid(
                row=r, column=0, columnspan=4, sticky="w")
            r += 1
            self.points_lbl = ttk.Label(f, text=self.points_text(), justify="left")
            self.points_lbl.grid(row=r, column=0, columnspan=4, sticky="w", pady=6)
            r += 1
            tf = ttk.Frame(f)
            tf.grid(row=r, column=0, columnspan=4, sticky="w", pady=(0, 4))
            ttk.Label(tf, text="클릭 테스트").pack(side="left")
            self.test_step = ttk.Combobox(tf, state="readonly", width=38,
                                          values=[label for _, label, _ in SHOP_STEPS])
            self.test_step.current(0)
            self.test_step.pack(side="left", padx=4)
            ttk.Button(tf, text="눌러보기", command=self.click_test).pack(side="left")
            r += 1
            bf = ttk.Frame(f)
            bf.grid(row=r, column=0, columnspan=4, pady=(4, 0))
            ttk.Button(bf, text="위치 미리보기", command=self.preview_points).pack(side="left", padx=4)
            ttk.Button(bf, text="직접 기록", command=self.record_points).pack(side="left", padx=4)
            ttk.Button(bf, text="기록 지우기", command=self.clear_points).pack(side="left", padx=4)
            ttk.Button(bf, text="지금 테스트", command=self.shop_test).pack(side="left", padx=4)
            ttk.Button(bf, text="저장", command=self.save_shop).pack(side="left", padx=4)
            w.protocol("WM_DELETE_WINDOW", lambda: (self.save_shop(), w.destroy()))

        def points_text(self):
            pts = self.cfg["shop"].get("points", {})
            mine = sum(1 for key, _, _ in SHOP_STEPS if key in pts)
            return f"버튼 위치: 자동 {len(SHOP_STEPS) - mine}개 · 직접 기록 {mine}개"

        def clear_points(self):
            self.cfg["shop"]["points"] = {}
            save_config(self.cfg)
            if self.shop_win and self.shop_win.winfo_exists():
                self.points_lbl.config(text=self.points_text())
            self.log("직접 기록한 위치를 지웠어요 (전부 자동 위치 사용)")

        def preview_points(self):
            """로블록스 화면에 클릭할 위치를 표시한 사진을 저장하고 열기"""
            if not IS_WIN:
                self.log("윈도우에서만 돼요")
                return
            import mss
            import mss.tools
            import numpy as np
            h = RobloxWindow.find()
            if not h:
                self.log("로블록스 창이 없어요")
                return
            x0, y0, cw, ch = RobloxWindow.client_rect(h)
            with screen_grabber() as s:
                img = np.array(s.grab({"left": x0, "top": y0, "width": cw, "height": ch}))[..., :3][..., ::-1].copy()
            pts = self.cfg["shop"].get("points", {})
            for n, (key, label, _) in enumerate(SHOP_STEPS, start=1):
                if key in pts:
                    x, y = pts[key][0] * cw, pts[key][1] * ch
                    col = (255, 200, 0)
                else:
                    x, y = auto_point(key, cw, ch)
                    col = (255, 0, 80)
                x, y = int(x), int(y)
                for d in range(-14, 15):
                    for t in (-1, 0, 1):
                        if 0 <= y + t < ch and 0 <= x + d < cw:
                            img[y + t, x + d] = col
                        if 0 <= y + d < ch and 0 <= x + t < cw:
                            img[y + d, x + t] = col
            path = os.path.join(DATA_DIR, "shop_points_preview.png")
            mss.tools.to_png(img.tobytes(), (cw, ch), output=path)
            self.log("위치 미리보기를 열었어요 (빨강=자동, 노랑=직접 기록)")
            try:
                os.startfile(path)
            except Exception:
                pass

        def save_shop(self):
            if not (self.shop_win and self.shop_win.winfo_exists()):
                return
            sc = self.cfg["shop"]
            try:
                sc["speed"] = max(0.5, min(3.0, float(self.shop_speed.get())))
            except ValueError:
                sc["speed"] = 1.0
            sc["pause_key"] = self.shop_pause.get().strip()
            sc["resume_key"] = self.shop_resume.get().strip()
            save_config(self.cfg)

        def record_points(self):
            if not IS_WIN:
                self.log("윈도우에서만 돼요")
                return
            from pynput import keyboard as kbmod
            steps = list(SHOP_STEPS)
            state = {"i": 0, "pts": dict(self.cfg["shop"].get("points", {}))}
            win = tk.Toplevel(self.root)
            self.theme_window(win)
            win.title("위치 기록")
            win.attributes("-topmost", True)
            win.resizable(False, False)
            fr = ttk.Frame(win, padding=12)
            fr.grid()
            title = ttk.Label(fr, font=("Malgun Gothic", 11, "bold"))
            title.grid(row=0, column=0, columnspan=3, sticky="w")
            ttk.Label(fr, justify="left", text=(
                "로블록스에서 실제로 진행하면서(인벤토리 열기 → 검색 → … → 상점 열기)\n"
                "해당 버튼 위에 마우스를 올리고  F8  을 누르세요.\n"
                "F8 은 위치만 기록해요. 버튼은 직접 클릭해서 다음 화면으로 넘어가세요.")).grid(
                row=1, column=0, columnspan=3, sticky="w", pady=6)

            def show():
                if state["i"] >= len(steps):
                    finish()
                    return
                key, label, need = steps[state["i"]]
                title.config(text=f"{state['i'] + 1}/{len(steps)}  {label}")
                skip_btn.state(["!disabled"] if not need else ["disabled"])

            def record():
                h = RobloxWindow.find()
                if not h:
                    self.log("로블록스 창이 없어요")
                    return
                x0, y0, w, hgt = RobloxWindow.client_rect(h)
                cx, cy = RobloxWindow.cursor()
                if not (x0 <= cx < x0 + w and y0 <= cy < y0 + hgt):
                    self.log("마우스가 로블록스 창 밖에 있어요")
                    return
                key = steps[state["i"]][0]
                state["pts"][key] = [round((cx - x0) / w, 5), round((cy - y0) / hgt, 5)]
                state["i"] += 1
                show()

            def skip():
                state["pts"].pop(steps[state["i"]][0], None)
                state["i"] += 1
                show()

            def finish():
                listener.stop()
                self.cfg["shop"]["points"] = state["pts"]
                save_config(self.cfg)
                if self.shop_win and self.shop_win.winfo_exists():
                    self.points_lbl.config(text=self.points_text())
                self.log("위치 기록 완료")
                win.destroy()

            skip_btn = ttk.Button(fr, text="건너뛰기", command=skip)
            skip_btn.grid(row=2, column=0, sticky="w")
            ttk.Button(fr, text="취소", command=lambda: (listener.stop(), win.destroy())).grid(row=2, column=1)
            listener = kbmod.Listener(on_press=lambda k: self.root.after(0, record) if k == kbmod.Key.f8 else None)
            listener.start()
            win.protocol("WM_DELETE_WINDOW", lambda: (listener.stop(), win.destroy()))
            show()

        def click_test(self):
            self.save_shop()
            cfg = self.read_form()
            key = SHOP_STEPS[self.test_step.current()][0]
            threading.Thread(target=ShopCapture(self.log).run, args=(cfg, "Jester", key), daemon=True).start()

        def shop_test(self):
            self.save_shop()
            cfg = self.read_form()
            if not IS_WIN:
                self.log("윈도우에서만 돼요")
                return
            m = next((m for m, on in cfg["shop"]["merchants"].items() if on), "Jester")

            def job():
                cap = ShopCapture(self.log)
                png = cap.run(cfg, m)
                items = None
                if png and cap.last_rgb is not None:
                    try:
                        items = read_shop_items(cap.last_rgb)
                        self.log("판매 목록: " + (", ".join(n for n, _ in items) if items else "(못 읽음)"))
                    except Exception as e:
                        self.log(f"판매 목록 글자 읽기 실패: {e}")
                if png and cfg["webhook_url"].startswith("https://"):
                    send_shop_image(cfg, m, png, self.log, items)
                elif png:
                    path = os.path.join(DATA_DIR, "shop_test.png")
                    with open(path, "wb") as fp:
                        fp.write(png)
                    self.log("웹훅이 없어서 캡처를 shop_test.png 로 저장했어요")
            threading.Thread(target=job, daemon=True).start()

        # ---- 공통 ----
        def read_form(self):
            for k, e in self.entries.items():
                self.cfg[k] = e.get().strip()
            self.cfg["merchants"] = {m: {"alert": a.get(), "ping": p.get()} for m, (a, p) in self.m_vars.items()}
            try:
                self.cfg["ping_count"] = max(1, min(10, int(self.count.get())))
            except ValueError:
                self.cfg["ping_count"] = 3
            save_config(self.cfg)
            return json.loads(json.dumps(self.cfg))

        def log(self, msg):
            stamp = time.strftime("%H:%M:%S")
            if "도착" in msg:
                tag = "arrive"
            elif "실패" in msg or "오류" in msg or "없어요" in msg:
                tag = "error"
            elif msg.startswith("날씨 "):
                tag = "weather"
            else:
                tag = "normal"

            def add():
                self.history = (self.history + [(stamp, msg, tag)])[-300:]
                self.logbox.configure(state="normal")
                self.logbox.insert("end", stamp + "  ", "time")
                self.logbox.insert("end", msg + "\n", tag)
                self.logbox.see("end")
                self.logbox.configure(state="disabled")
            self.root.after(0, add)

        def diagnose(self):
            lines = []
            try:
                if self.watcher:
                    t = self.watcher.logs
                else:
                    t = LogTracker(lambda: self.cfg.get("server_link", ""))
                    t.poll()
                lines.append(f"날씨 {t.current}" if t.current else "날씨 기록 없음")
                if not t.in_game:
                    lines.append("게임 밖")
                else:
                    lines.append("내 브섭" if t.mine else "다른 브섭" if t.in_private else "공섭")
                    if t.how:
                        lines.append(t.how)
            except Exception as e:
                lines.append(f"로그 읽기 실패 ({e})")
            path = find_db()
            lines.append("캐시 ✔" if path else "캐시 ✖")
            if IS_WIN:
                lines.append("로블록스 창 " + ("✔" if RobloxWindow.find() else "✖"))
            self.log(" · ".join(lines))

        def toggle(self):
            if self.watcher:
                self.watcher.stop_evt.set()
                self.watcher.shop.abort.set()
                self.watcher = None
                self.start_btn.config(text="▶ 시작")
                self.show_server("stopped")
                return
            self.save_weather()
            self.save_shop()
            cfg = self.read_form()
            if not cfg["webhook_url"] and not cfg["weather_webhook_url"]:
                self.log("웹훅 URL을 입력하세요")
                return
            off = [n for n, k in (("상인", "webhook_url"), ("날씨", "weather_webhook_url")) if not cfg[k]]
            if off:
                self.log(f"{'·'.join(off)} 웹훅이 비어 있어 그 알림은 꺼져요")
            self.watcher = Watcher(lambda: json.loads(json.dumps(self.cfg)), self.log,
                                   lambda b: self.root.after(0, self.add_biome, b))
            self.watcher.on_server = self.show_server
            self.watcher.start()
            self.start_btn.config(text="■ 중지")

        def test(self):
            cfg = self.read_form()
            if cfg["webhook_url"].startswith("https://"):
                threading.Thread(target=send_test, args=(cfg, cfg["webhook_url"], "상인", self.log),
                                 daemon=True).start()
            else:
                self.log("상인 웹훅 URL을 입력하세요")

        def autostart_toggled(self):
            on = self.auto_var.get()
            if not IS_WIN:
                self.log("자동 실행은 윈도우에서만 돼요")
                return
            try:
                autostart_set(on)
            except OSError as e:
                self.log(f"자동 실행 설정 실패 ({e})")
                self.auto_var.set(bool(autostart_get()))
                return
            self.log("컴퓨터를 켜면 자동으로 켜지고 감시를 시작해요 (작업 표시줄에 내려가 있어요)" if on
                     else "부팅 시 자동 실행을 껐어요")

        def autostart_launch(self):
            """부팅 때 자동으로 켜진 경우: 감시 시작 + 창은 작업 표시줄로"""
            if self.cfg.get("webhook_url") or self.cfg.get("weather_webhook_url"):
                if not self.watcher:
                    self.toggle()
            self.root.iconify()

        def close(self):
            self.save_weather()
            self.save_shop()
            self.read_form()
            if self.watcher:
                self.watcher.stop_evt.set()
                self.watcher.shop.abort.set()
            self.root.destroy()

    if IS_WIN:
        # 작업 표시줄에서 파이썬이 아닌 이 프로그램 아이콘으로 보이게
        try:
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("Hanu.SolsRadar")
        except Exception:
            pass
        # 프로그램(exe)을 옮겼으면 자동 실행 경로도 새 위치로
        cur = autostart_get()
        if cur and cur != autostart_command():
            try:
                autostart_set(True)
            except OSError:
                pass
    root = tk.Tk()
    app = App(root)
    if "--autostart" in sys.argv:
        root.after(1500, app.autostart_launch)
    root.mainloop()


def selftest():
    """빌드된 exe 안에 배경 이미지·OCR 모델이 제대로 들어갔는지 확인 (CI 용)"""
    out = []
    try:
        import base64
        import io
        from PIL import Image
        Image.open(io.BytesIO(base64.b64decode(BG_IMAGE))).load()
        out.append("asset ok")
        import numpy as np
        _ocr_engine()(np.full((64, 256, 3), 255, np.uint8))
        out.append("ocr ok")
        out.append(f"items {identify_item('0blivion Potlon')}")
        import psutil
        out.append(f"psutil ok ({len(psutil.pids())} procs)")
        ok = True
    except Exception as e:
        out.append(f"FAIL {type(e).__name__}: {e}")
        ok = False
    with open(os.path.join(BASE_DIR, "selftest.txt"), "w", encoding="utf-8") as f:
        f.write("\n".join(out) + "\n" + ("PASS" if ok else "FAIL") + "\n")
    sys.exit(0 if ok else 1)


def show_fatal(msg):
    """창이 뜨기 전에 실패했을 때도 이유가 보이게 (pyw 는 검은 창이 없어서 그냥 조용히 꺼짐)"""
    if IS_WIN:
        try:
            ctypes.windll.user32.MessageBoxW(None, msg, APP_NAME, 0x10 | 0x40000)
            return
        except Exception:
            pass
    print(msg, file=sys.stderr)


# ================= pyw 로 켰을 때 부품 자동 설치 =================
CORE_PKGS = {"requests": "requests", "pynput": "pynput", "mss": "mss", "numpy": "numpy",
             "PIL": "pillow", "psutil": "psutil"}
OCR_PKGS = ["rapidocr", "onnxruntime"]          # 판매 목록 글자 읽기 (최신 파이썬엔 없을 수 있음 -> 없어도 실행)


def _missing(pkgs):
    import importlib.util
    out = []
    for mod, pip_name in pkgs.items():
        try:
            if importlib.util.find_spec(mod) is None:
                out.append(pip_name)
        except (ImportError, ValueError):
            out.append(pip_name)
    return out


def _console_python():
    """pythonw.exe 옆의 python.exe (pip 는 이걸로 돌림)"""
    exe = sys.executable
    if exe.lower().endswith("pythonw.exe"):
        alt = exe[:-len("pythonw.exe")] + "python.exe"
        if os.path.exists(alt):
            return alt
    return exe


def _run_quiet(args, timeout):
    import subprocess
    try:
        r = subprocess.run(args, capture_output=True, text=True, timeout=timeout, errors="replace",
                           creationflags=0x08000000 if IS_WIN else 0)      # 검은 창 안 띄움
        return r.returncode == 0, (r.stdout or "") + (r.stderr or "")
    except Exception as e:
        return False, f"{type(e).__name__}: {e}"


def ensure_packages():
    """pyw 로 켰는데 필요한 부품이 이 파이썬에 없으면, 처음 한 번 자동으로 설치하고 다시 켬.
    True = 그대로 실행 / False = 여기서 끝 (다시 켰거나 실패 안내를 띄움)"""
    if getattr(sys, "frozen", False):           # exe 는 부품이 이미 들어 있음
        return True
    import importlib.util
    if importlib.util.find_spec("tkinter") is None:
        show_fatal("이 파이썬에는 화면 부품(tkinter)이 없어서 켤 수 없어요.\n\n"
                   f"파이썬: {sys.executable}\n\n"
                   "파이썬을 다시 설치할 때 'tcl/tk and IDLE'을 체크하거나, exe 를 실행해 주세요.")
        return False
    need = _missing(CORE_PKGS)
    if not need:
        return True
    import tkinter as tk
    py = _console_python()
    result = {"ok": False, "out": ""}
    root = tk.Tk()
    root.title(APP_NAME)
    root.resizable(False, False)
    tk.Label(root, text="처음 한 번만 필요한 부품을 설치하고 있어요.", font=("맑은 고딕", 11, "bold"),
             padx=24, pady=14).pack()
    status = tk.StringVar(value="설치 중… (1~3분, 인터넷 필요)")
    tk.Label(root, textvariable=status, font=("맑은 고딕", 9), fg="#888888", padx=24).pack(pady=(0, 16))
    root.protocol("WM_DELETE_WINDOW", lambda: None)   # 설치 중엔 닫기 막음

    def work():
        if not _run_quiet([py, "-m", "pip", "--version"], 60)[0]:        # pip 가 없는 파이썬
            root.after(0, status.set, "설치 도구(pip) 준비 중…")
            _run_quiet([py, "-m", "ensurepip", "--upgrade"], 300)
        root.after(0, status.set, "부품 설치 중… " + ", ".join(need))
        ok, out = _run_quiet([py, "-m", "pip", "install", "--disable-pip-version-check", *need], 1200)
        if ok:
            root.after(0, status.set, "글자 읽기(OCR) 부품도 설치해 보는 중… (안 돼도 괜찮아요)")
            _run_quiet([py, "-m", "pip", "install", "--disable-pip-version-check", *OCR_PKGS], 900)
        result.update(ok=ok, out=out)
        root.after(0, root.destroy)

    threading.Thread(target=work, daemon=True).start()
    root.mainloop()
    if not result["ok"]:
        tail = "\n".join([ln for ln in result["out"].strip().splitlines() if ln.strip()][-4:])
        show_fatal("부품 설치에 실패했어요.\n\n" + tail[-600:] + "\n\n"
                   "인터넷 연결을 확인하고 다시 열어보거나, exe 를 실행해 주세요.")
        return False
    import subprocess                            # 새로 깐 부품을 쓰려면 다시 켜야 함
    subprocess.Popen([sys.executable, os.path.abspath(__file__), *sys.argv[1:]])
    return False


if __name__ == "__main__":
    if "--selftest" in sys.argv:
        selftest()
    if not ensure_packages():
        sys.exit(0)
    try:
        run_gui()
    except Exception as e:
        write_error_log()
        show_fatal(f"실행 중 오류가 나서 꺼졌어요.\n\n{type(e).__name__}: {e}\n\n"
                   f"자세한 내용: {os.path.join(DATA_DIR, 'error.log')}")
        raise
