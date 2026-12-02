"""Offline writing helper: Google's Gemma 4 running on this computer through llama.cpp (llama-server).
Nothing is installed with the program. The first time, the engine (llama.cpp, about 30 MB) and the model (Gemma, 2.8 or 4.6 GB) are downloaded
into the program's data folder; after that it works without internet and nothing you write leaves the computer."""
import json
import os
import re
import subprocess
import sys
import threading
import time
import urllib.request
import zipfile

MODELS = {
    "light": ("Gemma 4 E2B (light, 2.8 GB, for weak laptops)", "ggml-org/gemma-4-E2B-it-GGUF", "gemma-4-E2B-it-Q4_0.gguf", 2841481184),
    "good": ("Gemma 4 E4B (better, 4.6 GB, needs 8 GB RAM)", "ggml-org/gemma-4-E4B-it-GGUF", "gemma-4-E4B-it-Q4_0.gguf", 4590807392),
    "strong": ("Gemma 4 26B (strong, 14.6 GB, needs 24 GB RAM, still quick)", "ggml-org/gemma-4-26B-A4B-it-GGUF", "gemma-4-26B-A4B-it-Q4_0.gguf", 14618145824),
    "max": ("Gemma 4 31B (strongest, 18 GB, needs 32 GB RAM or a big graphics card)", "ggml-org/gemma-4-31B-it-GGUF", "gemma-4-31B-it-Q4_0.gguf", 17992313088),
    "ultra": ("Gemma 4 26B high quality (26.9 GB, needs 48 GB RAM)", "ggml-org/gemma-4-26B-A4B-it-GGUF", "gemma-4-26B-A4B-it-Q8_0.gguf", 26859860992),
    "qwen8": ("Qwen 3 8B (5 GB, needs 8 GB RAM)", "unsloth/Qwen3-8B-GGUF", "Qwen3-8B-Q4_K_M.gguf", 5027784512),
    "qwen14": ("Qwen 3 14B (9 GB, needs 16 GB RAM)", "unsloth/Qwen3-14B-GGUF", "Qwen3-14B-Q4_K_M.gguf", 9001753984),
    "qwen30": ("Qwen 3 30B-A3B (18.6 GB, needs 32 GB RAM)", "unsloth/Qwen3-30B-A3B-GGUF", "Qwen3-30B-A3B-Q4_K_M.gguf", 18556686912),
}
GPU_MODE = "auto"                # "auto" = use the graphics card when its engine is installed and the card is found; "off" = processor only
_gpu = {"bad": False, "info": "unset"}
PREFERRED = ""                   # the model chosen in Menu > Models (set by the program from its settings)
IDLE_STOP = 600                  # seconds without use before the engine is stopped to give the memory back

_lock = threading.RLock()
_proc = {"p": None, "port": 0, "model": "", "used": 0.0}


def root():
    d = os.path.join(os.environ.get("APPDATA") or os.path.expanduser("~"), "MCP_XA_Energy", "local_ai")
    os.makedirs(os.path.join(d, "bin"), exist_ok=True)
    os.makedirs(os.path.join(d, "models"), exist_ok=True)
    return d


def ram_gb():
    try:
        if sys.platform == "win32":
            import ctypes

            class MS(ctypes.Structure):
                _fields_ = [("l", ctypes.c_ulong), ("load", ctypes.c_ulong), ("total", ctypes.c_ulonglong), ("avail", ctypes.c_ulonglong),
                            ("a", ctypes.c_ulonglong), ("b", ctypes.c_ulonglong), ("c", ctypes.c_ulonglong), ("d", ctypes.c_ulonglong), ("e", ctypes.c_ulonglong)]
            s = MS()
            s.l = ctypes.sizeof(MS)
            ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(s))
            return s.total / 2 ** 30
        with open("/proc/meminfo") as f:
            for ln in f:
                if ln.startswith("MemTotal"):
                    return int(ln.split()[1]) / 2 ** 20
    except Exception:
        pass
    return 8.0


def recommended():
    g = ram_gb()
    for k in ("max", "strong", "good", "light"):                # the strongest model that runs well here: fully on the card, or fitting the memory
        lv = fit(k)[0]
        if k == "max" and lv != "gpu":
            continue
        if lv == "gpu" or (lv == "cpu" and k != "max"):
            return k
    return "light"


def model_path(key):
    return os.path.join(root(), "models", MODELS[key][2])


def model_ready(key):
    p = model_path(key)
    return os.path.isfile(p) and os.path.getsize(p) >= MODELS[key][3] * 0.999


def gpu_server_path():
    exe = "llama-server.exe" if sys.platform == "win32" else "llama-server"
    for dp, _dn, fn in os.walk(os.path.join(root(), "bin_gpu")):
        if exe in fn:
            return os.path.join(dp, exe)
    return ""


def gpu_usable():
    return GPU_MODE != "off" and not _gpu["bad"] and bool(gpu_server_path())


def gpu_info(refresh=False):
    """The best graphics card the GPU engine can see: {'name', 'total_mb', 'free_mb'}, or None. (Asked from the engine itself, once.)"""
    if _gpu["info"] != "unset" and not refresh:
        return _gpu["info"]
    info = None
    sp = gpu_server_path()
    if sp:
        try:
            kw = {"stdout": subprocess.PIPE, "stderr": subprocess.STDOUT, "cwd": os.path.dirname(sp), "timeout": 60}
            if sys.platform == "win32":
                kw["creationflags"] = 0x08000000
            out = subprocess.run([sp, "--list-devices"], **kw).stdout.decode("utf-8", "replace")
            best = None
            for ln in out.splitlines():
                m = re.match(r"^\s*(\w+?\d*):\s*(.+?)\s*\((\d+)\s*MiB,\s*(\d+)\s*MiB free\)", ln)
                if m and not m.group(1).upper().startswith("CPU"):
                    d = {"name": m.group(2), "total_mb": int(m.group(3)), "free_mb": int(m.group(4))}
                    if best is None or d["total_mb"] > best["total_mb"]:
                        best = d
            info = best
        except Exception:
            info = None
    _gpu["info"] = info
    return info


RAM_NEED = {"light": 4, "good": 8, "strong": 24, "max": 32, "ultra": 48, "qwen8": 8, "qwen14": 16, "qwen30": 32}      # GB of memory for running a model on the processor


def gpu_guess():
    """The graphics card as Windows lists it (name and video memory), so the size check works before the engine is downloaded. {'name','total_mb'} or None."""
    if sys.platform != "win32":
        return None
    try:
        import winreg
        best = None
        base = r"SYSTEM\CurrentControlSet\Control\Class\{4d36e968-e325-11ce-bfc1-08002be10318}"
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, base) as k:
            i = 0
            while True:
                try:
                    sub = winreg.EnumKey(k, i)
                except OSError:
                    break
                i += 1
                try:
                    with winreg.OpenKey(k, sub) as sk:
                        name = str(winreg.QueryValueEx(sk, "DriverDesc")[0])
                        try:
                            mem = int(winreg.QueryValueEx(sk, "HardwareInformation.qwMemorySize")[0])
                        except Exception:
                            mem = int(winreg.QueryValueEx(sk, "HardwareInformation.MemorySize")[0])
                        if isinstance(mem, int) and mem > 0 and (best is None or mem > best["total_mb"] * 2 ** 20):
                            best = {"name": name, "total_mb": int(mem / 2 ** 20)}
                except Exception:
                    continue
        return best
    except Exception:
        return None


def card():
    """The graphics card to plan with: the engine's own reading when the GPU engine is installed, otherwise Windows' list. {'name','total_mb','free_mb'} or None."""
    gi = gpu_info() if gpu_server_path() else None
    if gi:
        return gi
    g = gpu_guess()
    if g:
        g = dict(g)
        g["free_mb"] = int(g["total_mb"] * 0.92)            # Windows keeps a part of it for the screen
    return g


def fit(key):
    """How this model would run on this computer: (level, text). Levels: 'gpu' fully on the card (fast), 'part' split with the processor, 'cpu', 'no' too big."""
    size_mb = MODELS[key][3] / 2 ** 20
    need = size_mb + 700
    g = card()
    ram = ram_gb()
    if GPU_MODE != "off" and g and g["free_mb"] >= need:
        return "gpu", "Fits fully in your graphics card (%s, %.0f GB video memory): fast." % (g["name"], g["total_mb"] / 1024)
    if ram >= RAM_NEED[key]:
        if GPU_MODE != "off" and g and g["free_mb"] >= 3000 and size_mb > g["free_mb"]:
            return "part", "Too big for the %.0f GB graphics card alone: part runs on the card, the rest on the processor (works, slower)." % (g["total_mb"] / 1024)
        return "cpu", "Runs on the processor (%.0f GB memory): works, slower." % ram
    return "no", "Too big for this computer: it needs about %d GB of memory%s." % (RAM_NEED[key], " or a graphics card with %.0f GB video memory" % (need / 1024 + 0.5) if True else "")


def _gpu_layers(key, attempt=0):
    """How many layers to put on the graphics card for this model (0 = processor only). Everything when the model fits, else as many as fit."""
    if not gpu_usable():
        return 0
    gi = gpu_info()
    if not gi or attempt > 1:
        return 0
    need = MODELS[key][3] / 2 ** 20 + 700                    # the model, plus room for the working memory
    n = 99 if gi["free_mb"] >= need else max(1, int(48 * max(0.0, gi["free_mb"] - 900) / (MODELS[key][3] / 2 ** 20)))
    return n if attempt == 0 else max(1, n // 2 if n < 99 else 30)


def server_path():
    exe = "llama-server.exe" if sys.platform == "win32" else "llama-server"
    for dp, _dn, fn in os.walk(os.path.join(root(), "bin")):
        if exe in fn:
            return os.path.join(dp, exe)
    env = os.environ.get("MOT_LLAMA_SERVER")
    return env if env and os.path.isfile(env) else ""


def installed():
    """The key of the model that is ready to use (the recommended one first), or ''."""
    if not server_path():
        return ""
    for k in (PREFERRED, recommended(), "strong", "good", "light"):
        if k in MODELS and model_ready(k):
            return k
    return ""


# ------------------------------------------------------------------ downloads
def _get(url, timeout=30):
    return urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "MCP-Practice-Suite"}), timeout=timeout)


FALLBACK_TAG = "b11785"          # a release known to have the Windows build, used when GitHub's list cannot be read


def _engine_url(kind="cpu"):
    """The newest llama.cpp release that really has a build for this computer. ('releases/latest' on that project is not a build, so the list is searched.)"""
    import platform
    arm = platform.machine().lower() in ("arm64", "aarch64")
    if kind == "gpu":
        pats = [r"bin-win-vulkan-x64\.zip$"] if sys.platform == "win32" else [r"bin-ubuntu-vulkan-x64\.(zip|tar\.gz)$"]
    elif sys.platform == "win32":
        pats = [r"bin-win-cpu-%s\.zip$" % ("arm64" if arm else "x64"), r"bin-win-avx2-x64\.zip$"]
    else:
        pats = [r"bin-ubuntu-x64\.(zip|tar\.gz)$"]
    try:
        rels = json.load(_get("https://api.github.com/repos/ggml-org/llama.cpp/releases?per_page=20"))
        for rel in rels:
            if rel.get("draft") or rel.get("prerelease"):
                continue
            names = {a["name"]: a["browser_download_url"] for a in rel.get("assets", [])}
            for p in pats:
                for n, u in names.items():
                    if n.startswith("llama-") and re.search(p, n):
                        return u
    except Exception:
        pass
    if kind == "gpu":
        return "https://github.com/ggml-org/llama.cpp/releases/download/%s/llama-%s-bin-win-vulkan-x64.zip" % (FALLBACK_TAG, FALLBACK_TAG) if sys.platform == "win32" else ""
    if sys.platform == "win32":
        return "https://github.com/ggml-org/llama.cpp/releases/download/%s/llama-%s-bin-win-cpu-%s.zip" % (FALLBACK_TAG, FALLBACK_TAG, "arm64" if arm else "x64")
    return ""


def download_engine(progress=None, kind="cpu"):
    """llama.cpp's own Windows build from its GitHub releases: the processor build, or kind='gpu' for the Vulkan build (NVIDIA, AMD and Intel cards)."""
    if (gpu_server_path() if kind == "gpu" else server_path()):
        return
    url = _engine_url(kind)
    if not url:
        raise RuntimeError("no Windows build of the engine was found on the llama.cpp release page")
    tmp = os.path.join(root(), "engine_gpu.zip" if kind == "gpu" else "engine.zip")
    _fetch(url, tmp, 0, progress, "Downloading the graphics-card engine" if kind == "gpu" else "Downloading the AI engine")
    dest = os.path.join(root(), "bin_gpu" if kind == "gpu" else "bin")
    os.makedirs(dest, exist_ok=True)
    with zipfile.ZipFile(tmp) as z:
        z.extractall(dest)
    os.remove(tmp)
    if kind == "gpu":
        _gpu.update(bad=False, info="unset")
    sp = gpu_server_path() if kind == "gpu" else server_path()
    if sp and sys.platform != "win32":
        os.chmod(sp, 0o755)
    if not sp:
        raise RuntimeError("the engine download did not contain llama-server")


def _fetch(url, dest, size, progress, label):
    """Download through 32 connections at once, with resume: a stopped download carries on where it ended."""
    import fastdl

    def prog(got, total, sp):
        if progress:
            progress("%s: %d%% (%.0f of %.0f MB, %.1f MB/s)" % (label, 100 * got / max(1, total), got / 1e6, total / 1e6, sp / 1e6), got / max(1, total))
    fastdl.download(url, dest, prog, size=size)


def download_model(key, progress=None):
    if model_ready(key):
        return
    _l, repo, fn, size = MODELS[key]
    _fetch("https://huggingface.co/%s/resolve/main/%s" % (repo, fn), model_path(key), size, progress, "Downloading " + _l.split(" (")[0])


def setup(key, progress=None):
    download_engine(progress)
    download_model(key, progress)


# ------------------------------------------------------------------ the engine
def _free_port():
    import socket
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


def stop():
    with _lock:
        p = _proc["p"]
        _proc["p"] = None
        if p and p.poll() is None:
            try:
                p.terminate()
                p.wait(5)
            except Exception:
                try:
                    p.kill()
                except Exception:
                    pass


def start(key=None, _try=0):
    with _lock:
        key = key or installed()
        if not key:
            raise RuntimeError("the offline AI is not set up yet")
        p = _proc["p"]
        if p and p.poll() is None and _proc["model"] == key and _proc.get("gpu", 0) == (1 if _gpu_layers(key, _try) else 0):
            _proc["used"] = time.time()
            return _proc["port"]
        stop()
        port = _free_port()
        ngl = _gpu_layers(key, _try)
        exe = gpu_server_path() if ngl else server_path()
        cmd = [exe, "-m", model_path(key), "--host", "127.0.0.1", "--port", str(port), "-c", "8192", "-t", str(max(2, (os.cpu_count() or 4) - 1)),
               "-np", "1", "--no-webui", "--jinja", "--reasoning", "off"]
        if _proc.get("plain"):
            cmd = cmd[:-2]                                    # an older engine without the --reasoning switch
        if ngl:
            cmd += ["-ngl", str(ngl)]                         # the graphics card does the work
        kw = {"stdout": subprocess.DEVNULL, "stderr": subprocess.DEVNULL, "cwd": os.path.dirname(exe)}
        if sys.platform == "win32":
            kw["creationflags"] = 0x08000000                    # no black console window
        _proc.update(p=subprocess.Popen(cmd, **kw), port=port, model=key, used=time.time(), gpu=1 if ngl else 0)
        t0 = time.time()
        while time.time() - t0 < 180:
            if _proc["p"].poll() is not None:
                if ngl:                                       # the card could not take it: fewer layers on it, then the processor alone
                    if _try >= 1:
                        _gpu["bad"] = True
                    return start(key, _try + 1)
                if not _proc.get("plain") and time.time() - t0 < 10:
                    _proc["plain"] = True
                    return start(key)
                raise RuntimeError("the offline AI engine stopped while starting (is there enough free memory?)")
            try:
                if json.load(_get("http://127.0.0.1:%d/health" % port, 3)).get("status") == "ok":
                    break
            except Exception:
                time.sleep(0.7)
        else:
            stop()
            if ngl:
                _gpu["bad"] = True
                return start(key, 2)
            raise RuntimeError("the offline AI engine took too long to start")
        threading.Thread(target=_idle_watch, daemon=True).start()
        return port


def _idle_watch():
    while True:
        time.sleep(30)
        with _lock:
            p = _proc["p"]
            if not p or p.poll() is not None:
                return
            if time.time() - _proc["used"] > IDLE_STOP:
                stop()
                return


def chat(system, user, max_tokens=1500, temperature=0.2):
    port = start()
    body = json.dumps({"messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
                       "max_tokens": max_tokens, "temperature": temperature, "top_p": 0.9, "stream": False,
                       "chat_template_kwargs": {"enable_thinking": False}}).encode()
    req = urllib.request.Request("http://127.0.0.1:%d/v1/chat/completions" % port, data=body, headers={"Content-Type": "application/json"})
    with _lock:
        _proc["used"] = time.time()
    r = json.load(urllib.request.urlopen(req, timeout=600))
    with _lock:
        _proc["used"] = time.time()
    out = (r["choices"][0]["message"].get("content") or "").strip()
    return re.sub(r"^```\w*\n|\n```$", "", out).strip()


def chat_stream(system, user, on_token, max_tokens=700, temperature=0.4):
    """Like chat(), but every piece of text is handed to on_token(text) the moment Gemma writes it, so the email appears while it is being written."""
    port = start()
    body = json.dumps({"messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
                       "max_tokens": max_tokens, "temperature": temperature, "top_p": 0.9, "stream": True, "cache_prompt": True,
                       "chat_template_kwargs": {"enable_thinking": False}}).encode()
    req = urllib.request.Request("http://127.0.0.1:%d/v1/chat/completions" % port, data=body, headers={"Content-Type": "application/json"})
    out = []
    with urllib.request.urlopen(req, timeout=600) as r:
        for raw in r:
            line = raw.decode("utf-8", "ignore").strip()
            if not line.startswith("data:"):
                continue
            data = line[5:].strip()
            if data == "[DONE]":
                break
            try:
                piece = json.loads(data)["choices"][0]["delta"].get("content") or ""
            except Exception:
                continue
            if piece:
                out.append(piece)
                on_token(piece)
            with _lock:
                _proc["used"] = time.time()
    return "".join(out)


_warming = {"on": False}


def prewarm():
    """Starts the engine in the background and loads the model into memory, so that the first email is written at once."""
    key = installed()
    if not key or _warming["on"]:
        return
    p = _proc["p"]
    if p and p.poll() is None:
        return
    _warming["on"] = True

    def go():
        try:
            start(key)
        except Exception:
            pass
        _warming["on"] = False
    threading.Thread(target=go, daemon=True).start()


import atexit
atexit.register(stop)

_AF = set("die en is nie van het 'n dit vir met op wat ek jy ons hulle my jou sal kan gaan wil moet ook maar by aan om te as sy hy daar hier asseblief dankie baie groete voorgelegde tekeninge sal word".replace("'n", "").split())


def looks_afrikaans(text):
    w = re.findall(r"[a-zA-Zà-ÿ]+", text.lower())
    if len(w) < 4:
        return False
    return sum(1 for x in w if x in _AF and x not in ("is", "an", "om", "my", "as", "op", "by", "en", "te", "hy", "sy", "kan", "sal", "word", "wat", "ek", "ons")) + \
        sum(1 for x in w if x in ("nie", "het", "die", "jy", "hulle", "asseblief", "dankie", "baie", "groete", "ook", "maar", "vir", "dit")) >= max(2, len(w) // 8)
