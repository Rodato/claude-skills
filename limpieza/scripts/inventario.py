#!/usr/bin/env python3
"""Inventario de la skill `limpieza`. Solo LEE: no borra, no mueve, no mata procesos.

Modo sesión: lo que dejó esta sesión de Claude Code (y las anteriores de la misma
cadena de /clear, si terminaron hace menos de --encadenar-horas).

    inventario.py sesion --scratchpad RUTA [--sesion ID] [--encadenar-horas 12] [--sin-drive]

Modo general: lo que se acumula en el Mac aunque no sea de esta sesión.

    inventario.py general [--dev ~/Dev] [--dias 30] [--scratchpad RUTA]

Regla de oro del modo sesión: solo cuenta lo que NACIÓ durante la sesión (fecha de
creación, st_birthtime), nunca lo que solo se modificó. Lo que ya existía no es basura
de la sesión aunque la sesión lo haya tocado.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import time
from pathlib import Path

HOME = Path.home()
H = str(HOME)
UID = os.getuid()
CONFIG = Path(os.environ.get("CLAUDE_CONFIG_DIR") or HOME / ".claude")
TMP_CLAUDE = os.path.realpath(f"/private/tmp/claude-{UID}")


def real(p) -> str:
    return os.path.realpath(os.path.expanduser(str(p)))


# Nunca son candidatos, ni en modo sesión ni en modo general.
PROTEGIDOS = [real(HOME / p) for p in (
    ".ssh", ".gnupg", ".claude", ".claude-plural", ".config", ".codex",
    ".cache/whisper", ".cache/huggingface", ".cache/codex-runtimes", "Library",
)]
NOMBRE_PROTEGIDO = re.compile(
    r"^\.env|\.(pem|key|p12|kdbx|sqlite3?|db)$|^id_(rsa|ed25519|ecdsa)|^LOCAL\.md$|credential|secret",
    re.I,
)
DEPENDENCIAS = {"node_modules", ".venv", "venv"}
BUILD = {".next", ".turbo", "dist", "build", "__pycache__", ".pytest_cache", ".mypy_cache",
         ".ruff_cache", ".parcel-cache"}
NO_DESCENDER = DEPENDENCIAS | BUILD | {".git", "site-packages", ".cache"}

EXT: dict[str, str] = {}
for _cat, _exts in {
    "audio": "m4a mp3 ogg oga opus wav aiff aif flac aac amr caf",
    "video": "mp4 mov webm mkv avi m4v",
    "imagen": "png jpg jpeg heic webp gif svg tif tiff bmp avif",
    "documento": "pdf docx doc xlsx xls pptx ppt key pages numbers odt ods odp epub",
    "texto": "md txt csv tsv json jsonl srt vtt html log xml yaml yml",
    "comprimido": "zip tar gz tgz 7z rar dmg pkg",
    "código": "py js ts tsx jsx mjs cjs sh css scss tex ipynb rs go rb java swift",
    "modelo": "bin gguf onnx safetensors pt ckpt",
    "datos": "parquet feather pkl h5 npy sqlite db",
}.items():
    for _e in _exts.split():
        EXT[_e] = _cat
MEDIA = {"audio", "video"}


def interno(p: str) -> bool:
    """Sockets y carpetas de trabajo de Claude Code en /tmp: nunca son de Daniel."""
    return bool(re.match(r"^/private/tmp/(cc-|claude-)", p))


def protegido(p: str) -> bool:
    return any(p == q or p.startswith(q + "/") for q in PROTEGIDOS) or bool(
        NOMBRE_PROTEGIDO.search(os.path.basename(p)))


def corta(p: str) -> str:
    return "~" + p[len(H):] if p == H or p.startswith(H + "/") else p


def hs(n: float) -> str:
    for u in ("B", "KB", "MB", "GB", "TB"):
        if n < 1000 or u == "TB":
            return f"{n:.0f} {u}" if u in ("B", "KB") or n >= 100 else f"{n:.1f} {u}"
        n /= 1000
    return f"{n:.1f} TB"


def nacimiento(st) -> float:
    return getattr(st, "st_birthtime", st.st_mtime)


def fecha(t: float) -> str:
    return dt.datetime.fromtimestamp(t).strftime("%Y-%m-%d %H:%M")


def tamano(p: str) -> int:
    try:
        if os.path.isdir(p) and not os.path.islink(p):
            r = subprocess.run(["du", "-sk", p], capture_output=True, text=True, timeout=120)
            return int(r.stdout.split()[0]) * 1024 if r.stdout else 0
        return os.lstat(p).st_size
    except Exception:
        return 0


def categoria(p: str, es_dir: bool) -> str:
    nombre = os.path.basename(p)
    if es_dir:
        if nombre in DEPENDENCIAS:
            return "dependencias"
        if nombre in BUILD:
            return "build"
        return "carpeta"
    ext = nombre.rsplit(".", 1)[-1].lower() if "." in nombre else ""
    cat = EXT.get(ext, "otro")
    if ext in ("srt", "vtt") or "transcrip" in nombre.lower():
        return "transcripción"
    if ext in ("txt", "json"):
        base = os.path.join(os.path.dirname(p), nombre.rsplit(".", 1)[0])
        for sib in (base, base.rsplit(".", 1)[0]):
            for e in ("m4a", "mp3", "ogg", "opus", "wav", "mp4", "mov", "webm"):
                if os.path.exists(f"{sib}.{e}"):
                    return "transcripción"
    return cat


def raiz_git(p: str) -> str | None:
    d = p if os.path.isdir(p) else os.path.dirname(p)
    while d.startswith(H) and d != H:
        if os.path.exists(os.path.join(d, ".git")):
            return d
        d = os.path.dirname(d)
    return None


def estado_git(p: str) -> str:
    root = raiz_git(p)
    if not root:
        return "sin repo"
    rel = os.path.relpath(p, root)
    if rel == ".":
        return "es el repo"
    try:
        r = subprocess.run(["git", "-C", root, "ls-files", "--", rel], capture_output=True,
                           text=True, timeout=20)
        if r.stdout.strip():
            return "en git"
        r = subprocess.run(["git", "-C", root, "check-ignore", "-q", "--", rel], timeout=20)
        return "ignorado" if r.returncode == 0 else "sin commit"
    except Exception:
        return "?"


# ---------------------------------------------------------------- transcripts

def leer_jsonl(path):
    try:
        with open(path, errors="ignore") as f:
            for linea in f:
                try:
                    yield json.loads(linea)
                except Exception:
                    continue
    except OSError:
        return


def epoch(ts: str) -> float | None:
    try:
        return dt.datetime.fromisoformat(ts.replace("Z", "+00:00")).timestamp()
    except Exception:
        return None


def texto_resultado(c) -> str:
    if isinstance(c, str):
        return c
    if isinstance(c, list):
        return "\n".join(b.get("text", "") for b in c if isinstance(b, dict))
    return ""


class Sesion:
    def __init__(self, sid: str, path: Path):
        self.sid, self.path = sid, path
        self.inicio = self.fin = None
        self.cwd = None
        self.padres: list[str] = []
        self.usos: list[dict] = []
        self.resultados: list[str] = []
        self._ids_limpieza: set[str] = set()  # las salidas del propio inventario no son evidencia
        archivos = [path] + sorted((path.parent / sid / "subagents").glob("*.jsonl"))
        for i, a in enumerate(archivos):
            self._leer(a, principal=(i == 0))

    def _leer(self, path, principal):
        for d in leer_jsonl(path):
            t = epoch(d["timestamp"]) if d.get("timestamp") else None
            if t and principal:
                self.inicio = t if self.inicio is None else min(self.inicio, t)
                self.fin = t if self.fin is None else max(self.fin, t)
            if principal and d.get("cwd") and not self.cwd:
                self.cwd = d["cwd"]
            if principal and d.get("type") == "derived-from":
                for s in d.get("sessions") or []:
                    if s.get("via") in ("clear", "compact") and s.get("id"):
                        self.padres.append(s["id"])
            msg = d.get("message")
            c = msg.get("content") if isinstance(msg, dict) else None
            if not isinstance(c, list):
                continue
            for b in c:
                if not isinstance(b, dict):
                    continue
                if b.get("type") == "tool_use":
                    if "inventario.py" in json.dumps(b.get("input") or {}, ensure_ascii=False):
                        self._ids_limpieza.add(b.get("id"))
                    self.usos.append({"name": b.get("name", ""), "input": b.get("input") or {},
                                      "cwd": d.get("cwd") or self.cwd or H, "ts": t})
                elif b.get("type") == "tool_result" and b.get("tool_use_id") not in self._ids_limpieza:
                    self.resultados.append(texto_resultado(b.get("content"))[:200_000])


def buscar_transcript(sid: str) -> Path | None:
    fs = sorted(CONFIG.glob(f"projects/*/{sid}.jsonl"))
    return fs[0] if fs else None


def trabajo_propio(s: Sesion) -> int:
    """Usos de herramientas que no son la limpieza misma."""
    return sum(1 for u in s.usos if u["name"] not in ("ToolSearch", "Skill")
               and "inventario.py" not in json.dumps(u["input"], ensure_ascii=False))


def cargar_cadena(sid: str, horas: float, modo: str = "auto") -> list[Sesion]:
    p = buscar_transcript(sid)
    if not p:
        sys.exit(f"No encontré el transcript de la sesión {sid} en {CONFIG}/projects.")
    actual = Sesion(sid, p)
    if modo == "no" or (modo == "auto" and trabajo_propio(actual) >= 2):
        return [actual]
    cadena, vistos = [actual], {sid}
    cola = [(x, actual.inicio) for x in actual.padres]
    while cola:
        pid, inicio_hijo = cola.pop(0)
        if pid in vistos:
            continue
        vistos.add(pid)
        pp = buscar_transcript(pid)
        if not pp:
            continue
        s = Sesion(pid, pp)
        if s.fin and inicio_hijo and s.fin >= inicio_hijo - horas * 3600:
            cadena.append(s)
            cola.extend((x, s.inicio) for x in s.padres)
    return cadena


# ---------------------------------------------------------- rutas en comandos

ABS_RE = re.compile(r"""(?<![\w.:/-])((?:~|/Users|/private|/tmp|/Volumes)/[^\s"'`<>|;,()\[\]{}]+)""")
QUOTED_RE = re.compile(r"""["'`]((?:~|/Users|/private|/tmp|/Volumes)/[^"'`\n]+)["'`]""")
ASIG_RE = re.compile(
    r"""(?:^|[\s;&|(])(?:export\s+)?([A-Za-z_]\w*)=(?:"([^"\n]*)"|'([^'\n]*)'|([^\s;&|'"]+))""")
REMOTO_RE = re.compile(r"^[\w.-]+:(?!//)")


def expandir(cmd: str, cwd: str) -> str:
    vars_ = {"HOME": H, "PWD": cwd}
    for m in ASIG_RE.finditer(cmd):
        v = m.group(2) or m.group(3) or m.group(4) or ""
        if v and len(v) < 500:
            vars_[m.group(1)] = v

    def rep(m):
        return vars_.get(m.group(1) or m.group(2), m.group(0))

    for _ in range(2):
        cmd = re.sub(r"\$\{(\w+)\}|\$(\w+)", rep, cmd)
    return cmd


def segmentos(cmd: str):
    for linea in cmd.split("\n"):
        for seg in re.split(r"&&|\|\||;|\|", linea):
            seg = seg.strip()
            if seg:
                yield seg


def tokens(seg: str) -> list[str]:
    try:
        return shlex.split(seg)
    except ValueError:
        return seg.split()


def norm(p: str, cwd: str) -> str:
    return os.path.normpath(os.path.join(cwd, os.path.expanduser(p)))


def rutas_regex(texto: str) -> set[str]:
    out = set()
    for rx in (ABS_RE, QUOTED_RE):
        for m in rx.finditer(texto):
            out.add(os.path.normpath(os.path.expanduser(m.group(1).rstrip(".:"))))
    return out


def rutas_bash(cmd: str, cwd: str) -> set[str]:
    cmd = expandir(cmd, cwd)
    out = rutas_regex(cmd)
    cur = cwd
    for seg in segmentos(cmd):
        toks = tokens(seg)
        if not toks:
            continue
        if toks[0] in ("cd", "pushd") and len(toks) > 1:
            cur = norm(toks[1], cur)
            out.add(cur)
            continue
        for t in toks:
            if "=" in t:
                t = t.split("=", 1)[1]
            elif t.startswith("-"):
                continue
            t = t.strip("()[]{},")
            if not t or len(t) > 400 or "://" in t or REMOTO_RE.match(t) or "$" in t:
                continue
            if t.startswith(("/", "~")):
                out.add(os.path.normpath(os.path.expanduser(t)))
            elif "/" in t or re.search(r"\.[A-Za-z0-9]{1,5}$", t):
                out.add(norm(t, cur))
    return out


def strings(obj):
    if isinstance(obj, str):
        yield obj
    elif isinstance(obj, dict):
        for v in obj.values():
            yield from strings(v)
    elif isinstance(obj, list):
        for v in obj:
            yield from strings(v)


def rutas_uso(uso: dict) -> set[str]:
    if uso["name"] == "Bash":
        return rutas_bash(str(uso["input"].get("command", "")), uso["cwd"])
    out = set()
    for s in strings(uso["input"]):
        if s.startswith(("/", "~")) and "\n" not in s and len(s) < 1024:
            out.add(os.path.normpath(os.path.expanduser(s)))
        elif len(s) < 200_000:
            out |= rutas_regex(s)
    return out


REGLAS_BASH = [
    (r"\b(curl|wget|yt-dlp|gdown|aria2c)\b", "descarga"),
    (r"whisper", "whisper"),
    (r"\b(ffmpeg|sox|afconvert)\b|\bsay\b[^\n]*\s-o\s", "conversión"),
    (r"screencapture|--screenshot|pdftoppm|--headless", "pantallazo"),
    (r"\bcodex\s+exec\b", "codex"),
    (r"\b(unzip|ditto\s+-x)\b|\btar\s+-?\w*x", "extraído"),
    (r"\bgit\s+clone\b", "clonado"),
    (r"\b(npm|pnpm|yarn|bun)\s+(i|install|ci|add)\b", "npm"),
    (r"\bpip3?\s+install\b|\buv\s+(pip|sync|add|venv)\b|-m\s+venv\b", "pip"),
]


def etiquetas_uso(uso: dict) -> set[str]:
    n = uso["name"]
    if n == "Bash":
        cmd = str(uso["input"].get("command", ""))
        return {tag for rx, tag in REGLAS_BASH if re.search(rx, cmd)}
    if n == "Write":
        return {"escrito"}
    if n in ("Edit", "NotebookEdit"):
        return {"editado"}
    if n == "SendUserFile":
        return {"mandado a Daniel"}
    low = n.lower()
    if "slack" in low and "upload" in low:
        return {"slack"}
    if "gmail" in low and "download" in low:
        return {"adjunto de gmail"}
    if "gmail" in low and any(x in low for x in ("draft", "send", "reply", "forward")):
        return {"gmail"}
    if "google_drive" in low and "download" in low:
        return {"bajado de drive"}
    if "google_drive" in low and any(x in low for x in ("create_file", "update_file")):
        return {"drive (conector)"}
    if "chrome" in low and "upload" in low:
        return {"subido en chrome"}
    if "artifacts" in low and "publish" in low:
        return {"artefacto"}
    if "upload" in low:
        return {"subido"}
    return set()


# ------------------------------------------------------------------- rclone

VALOR_RCLONE = {"--drive-root-folder-id", "--drive-import-formats", "--drive-export-formats",
                "--include", "--exclude", "--filter", "--files-from", "--include-from",
                "--exclude-from", "--transfers", "--checkers", "--log-file", "--log-level",
                "--config", "--max-age", "--min-age", "--max-size", "--min-size", "--bwlimit",
                "--stats", "--order-by", "--backup-dir", "--suffix", "--drive-team-drive",
                "--drive-impersonate"}


def rclone_mapeos(cmd: str, cwd: str) -> list[dict]:
    res = []
    cmd = expandir(cmd, cwd)
    cur = cwd
    for seg in segmentos(cmd):
        toks = tokens(seg)
        if not toks:
            continue
        if toks[0] in ("cd", "pushd") and len(toks) > 1:
            cur = norm(toks[1], cur)
            continue
        if "rclone" not in toks:
            continue
        i = toks.index("rclone")
        if i + 1 >= len(toks) or toks[i + 1] not in ("copy", "copyto", "move", "moveto", "sync"):
            continue
        sub, pos, flags, j = toks[i + 1], [], [], i + 2
        while j < len(toks):
            t = toks[j]
            if t.startswith("-"):
                if "=" not in t and t in VALOR_RCLONE and j + 1 < len(toks):
                    flags += [t, toks[j + 1]]
                    j += 2
                    continue
                flags.append(t)
            elif not re.match(r"^\d?>", t):
                pos.append(t)
            j += 1
        if len(pos) < 2:
            continue
        src, dst = pos[0], pos[1]
        if REMOTO_RE.match(dst) and not REMOTO_RE.match(src):
            res.append({"dir": "subida", "local": norm(src, cur), "sub": sub, "remoto": dst,
                        "flags": flags})
        elif REMOTO_RE.match(src) and not REMOTO_RE.match(dst):
            res.append({"dir": "bajada", "local": norm(dst, cur), "sub": sub, "remoto": src,
                        "flags": flags})
    return res


def flags_drive(flags: list[str]) -> list[str]:
    out, i = [], 0
    while i < len(flags):
        f = flags[i]
        if f in ("--drive-root-folder-id", "--drive-team-drive") and i + 1 < len(flags):
            out += [f, flags[i + 1]]
            i += 2
            continue
        if f.startswith(("--drive-root-folder-id=", "--drive-team-drive=")) or f == "--drive-shared-with-me":
            out.append(f)
        i += 1
    return out


def rclone_lsjson(target: str, flags: list[str]):
    try:
        r = subprocess.run(["rclone", "lsjson", target, *flags], capture_output=True, text=True,
                           timeout=45)
        return json.loads(r.stdout) if r.returncode == 0 else None
    except Exception:
        return None


def verificar_subida(m: dict) -> str:
    local, sub, remoto = m["local"], m["sub"], m["remoto"]
    fl = flags_drive(m["flags"])
    convertido = any("import-formats" in f for f in m["flags"])
    if not os.path.exists(local):
        return ""
    if not shutil.which("rclone"):
        return "sin rclone para verificar"
    if os.path.isdir(local):
        try:
            r = subprocess.run(["rclone", "check", local, remoto, "--one-way", "--size-only", *fl],
                               capture_output=True, text=True, timeout=120)
        except Exception:
            return "no pude verificar"
        return "✔ todo está en Drive" if r.returncode == 0 else "✗ en Drive faltan archivos"
    destino = remoto if sub in ("copyto", "moveto") else remoto.rstrip("/") + "/" + os.path.basename(local)
    if convertido:
        padre, _, nombre = destino.rpartition("/")
        if not padre:
            padre, nombre = destino.split(":", 1)[0] + ":", destino.split(":", 1)[1]
        tallo = nombre.rsplit(".", 1)[0]
        lista = rclone_lsjson(padre, fl)
        if lista is None:
            return "no pude verificar"
        ok = any(e.get("Name", "").rsplit(".", 1)[0] == tallo for e in lista)
        return "✔ está en Drive (convertido)" if ok else "✗ no lo encuentro en Drive"
    lista = rclone_lsjson(destino, fl)
    if not lista:
        return "✗ no lo encuentro en Drive" if lista == [] else "no pude verificar"
    remoto_size = lista[0].get("Size", -1)
    local_size = os.path.getsize(local)
    if remoto_size == local_size:
        return "✔ en Drive, mismo tamaño"
    return f"✗ en Drive pesa distinto ({hs(remoto_size)} vs {hs(local_size)})"


# ----------------------------------------------------------------- procesos

DEV_RE = re.compile(r"next (dev|start)|vite|http\.server|uvicorn|streamlit|flask run|"
                    r"npm run|pnpm (run|dev)|bun (run|dev)|serve\b|gunicorn|--headless", re.I)


def tabla_ps():
    r = subprocess.run(["ps", "-x", "-o", "pid=,ppid=,lstart=,command="], capture_output=True,
                       text=True)
    filas = {}
    for linea in r.stdout.splitlines():
        p = linea.split()
        if len(p) < 8:
            continue
        try:
            t = time.mktime(time.strptime(" ".join(p[2:7]), "%a %b %d %H:%M:%S %Y"))
        except ValueError:
            continue
        filas[int(p[0])] = {"ppid": int(p[1]), "inicio": t, "cmd": " ".join(p[7:])}
    return filas


def puertos():
    out = {}
    try:
        r = subprocess.run(["lsof", "-nP", "-iTCP", "-sTCP:LISTEN", "-a", "-u", str(UID)],
                           capture_output=True, text=True, timeout=20)
    except Exception:
        return out
    for linea in r.stdout.splitlines()[1:]:
        p = linea.split()
        if len(p) >= 9 and p[1].isdigit():
            out.setdefault(int(p[1]), set()).add(p[8].rsplit(":", 1)[-1])
    return out


def cwd_de(pid: int) -> str:
    try:
        r = subprocess.run(["lsof", "-a", "-p", str(pid), "-d", "cwd", "-Fn"], capture_output=True,
                           text=True, timeout=10)
        for linea in r.stdout.splitlines():
            if linea.startswith("n"):
                return linea[1:]
    except Exception:
        pass
    return "?"


def procesos(desde: float, hasta: float, scratch: str | None) -> list[dict]:
    filas = tabla_ps()
    ports = puertos()
    claude = int(os.environ.get("CLAUDE_PID") or 0)
    propios, p = set(), os.getpid()
    while p in filas and p not in propios:
        propios.add(p)
        p = filas[p]["ppid"]

    def desciende(pid):
        vistos = set()
        while pid in filas and pid not in vistos:
            if pid == claude:
                return True
            vistos.add(pid)
            pid = filas[pid]["ppid"]
        return False

    out = []
    for pid, f in filas.items():
        if pid in propios or pid == claude or not desde <= f["inicio"] <= hasta:
            continue
        cmd = f["cmd"]
        if cmd.startswith(("/Library/", "/System/", "/usr/libexec/", "/usr/sbin/")):
            continue
        if re.search(r"caffeinate|\(security\)|\bmcp\b|modelcontextprotocol|shell-snapshots/", cmd):
            continue  # ayudantes de Claude Code y la shell que envuelve cada comando
        if re.match(r"^(\S*/)?(claude|codex|kimi)\b", cmd) or "/.local/share/claude/" in cmd \
                or "@openai/codex" in cmd:
            continue  # otras sesiones de agentes: son de Daniel, nunca se paran
        hijo = claude and desciende(pid)
        notable = pid in ports or (scratch and scratch in cmd) or DEV_RE.search(cmd)
        if "/Applications/" in cmd and not ("--headless" in cmd or (scratch and scratch in cmd)):
            continue
        if not (hijo and notable) and not (notable and pid in ports) and not (scratch and scratch in cmd):
            continue
        out.append({"pid": pid, "inicio": f["inicio"], "cmd": cmd, "puertos": sorted(ports.get(pid, [])),
                    "cwd": cwd_de(pid), "de_esta_sesion": bool(hijo)})
    return sorted(out, key=lambda x: x["inicio"])


GLOBAL_RE = [
    (r"\bbrew\s+(install|reinstall)\b", "brew"),
    (r"\bnpm\s+(i|install|add)\b.*(\s-g\b|--global)", "npm global"),
    (r"\b(pipx|uv\s+tool)\s+install\b", "pipx / uv tool"),
    (r"\b(cargo|go|gem)\s+install\b", "cargo / go / gem"),
    (r"\bpip3?\s+install\b.*(--user|--break-system-packages)", "pip global"),
]


def instalaciones_globales(sesiones: list[Sesion]) -> list[str]:
    out = []
    for s in sesiones:
        for u in s.usos:
            if u["name"] != "Bash":
                continue
            cmd = str(u["input"].get("command", ""))
            for seg in segmentos(cmd):
                toks = tokens(seg)
                while toks and (toks[0] == "sudo" or re.match(r"^\w+=", toks[0])):
                    toks = toks[1:]
                if not toks or os.path.basename(toks[0]) not in (
                        "brew", "npm", "pipx", "uv", "cargo", "go", "gem", "pip", "pip3"):
                    continue
                seg = " ".join(toks)
                for rx, tag in GLOBAL_RE:
                    if re.match(rx.replace(r"\b", "", 1), seg) or re.search("^" + rx, seg):
                        out.append(f"{tag}: {seg[:140]}")
                if (toks and toks[0] in ("pip", "pip3") and len(toks) > 1 and toks[1] == "install"
                        and "activate" not in cmd):
                    out.append(f"pip fuera de un venv: {seg[:140]}")
    return list(dict.fromkeys(out))


# --------------------------------------------------------------- modo sesión

def recorrer(raices: list[str], desde: float, hasta: float, prof: int = 4, limite: int = 80_000):
    nacidos, vistos, n = [], set(), 0
    for raiz in raices:
        pila = [(raiz, 0)]
        while pila and n < limite:
            d, depth = pila.pop()
            try:
                clave = (os.stat(d).st_dev, os.stat(d).st_ino)  # ~/Dev/aly y ~/Dev/Aly son la misma
            except OSError:
                continue
            if clave in vistos:
                continue
            vistos.add(clave)
            try:
                it = os.scandir(d)
            except OSError:
                continue
            with it:
                for e in it:
                    n += 1
                    p = e.path
                    if protegido(p) or interno(p):
                        continue
                    try:
                        st = e.stat(follow_symlinks=False)
                    except OSError:
                        continue
                    if not (e.is_dir(follow_symlinks=False) or e.is_file(follow_symlinks=False)):
                        continue  # sockets, fifos, symlinks
                    nacio = desde <= nacimiento(st) <= hasta
                    if e.is_dir(follow_symlinks=False):
                        if nacio:
                            nacidos.append((p, True))
                        elif e.name not in NO_DESCENDER and depth + 1 < prof:
                            pila.append((p, depth + 1))
                    elif nacio:
                        nacidos.append((p, False))
    return nacidos


def trae_anteriores(d: str, desde: float, tope: int = 5000) -> bool:
    n = 0
    for root, dirs, files in os.walk(d):
        dirs[:] = [x for x in dirs if x not in NO_DESCENDER]
        for f in files:
            n += 1
            if n > tope:
                return False
            try:
                if nacimiento(os.lstat(os.path.join(root, f))) < desde:
                    return True
            except OSError:
                pass
    return False


def parece_proyecto(d: str) -> bool:
    marcas = {".git", "README.md", "package.json", "pyproject.toml", "requirements.txt", "CLAUDE.md"}
    try:
        nombres = set(os.listdir(d))
    except OSError:
        return False
    if nombres & marcas:
        return True
    codigo = 0
    for root, dirs, files in os.walk(d):
        dirs[:] = [x for x in dirs if x not in NO_DESCENDER] if root.count("/") - d.count("/") < 2 else []
        codigo += sum(1 for f in files if categoria(os.path.join(root, f), False) == "código")
        if codigo >= 2 or set(files) & marcas:
            return True
    return False


def raiz_recorrible(p: str) -> bool:
    if p in (H, "/") or protegido(p) or interno(p):
        return False
    if p.startswith(H + "/."):  # ~/.npm, ~/.cache, ~/.Trash…: cachés y configuración
        return False
    if any(parte in NO_DESCENDER for parte in p.split("/")):
        return False
    if p == TMP_CLAUDE or p.startswith(TMP_CLAUDE + "/"):
        return False
    if p.startswith(H + "/"):
        return True
    return p.startswith(("/private/tmp/", "/Volumes/"))


def modo_sesion(a):
    sid = a.sesion or os.environ.get("CLAUDE_CODE_SESSION_ID")
    if not sid:
        sys.exit("Falta el ID de la sesión: --sesion o la variable CLAUDE_CODE_SESSION_ID.")
    cadena = cargar_cadena(sid, a.encadenar_horas, a.cadena)
    desde = min(s.inicio for s in cadena if s.inicio) - 30
    hasta = max(s.fin for s in cadena if s.fin) + 300
    scratch = real(a.scratchpad) if a.scratchpad else None

    menciones: set[str] = set()
    vistas: set[str] = set()
    etiquetas: dict[str, set[str]] = {}
    por_nombre: dict[str, set[str]] = {}
    mapeos: list[dict] = []
    corpus_partes: list[str] = []
    for s in cadena:
        for u in s.usos:
            rs = {real(r) for r in rutas_uso(u)}
            tags = etiquetas_uso(u)
            menciones |= rs
            for r in rs:
                etiquetas.setdefault(r, set()).update(tags)
            if u["name"] == "Bash":
                mapeos += rclone_mapeos(str(u["input"].get("command", "")), u["cwd"])
            for st in strings(u["input"]):
                if len(st) < 300 and "/" not in st and re.search(r"\.\w{2,5}$", st):
                    por_nombre.setdefault(st, set()).update(tags)
            corpus_partes.append(json.dumps(u["input"], ensure_ascii=False))
        for r in s.resultados:
            vistas |= {real(x) for x in rutas_regex(r)}
            corpus_partes.append(r)
    corpus = "\n".join(corpus_partes)
    for m in mapeos:
        m["local"] = real(m["local"])
        etiquetas.setdefault(m["local"], set()).add(
            "subido a Drive" if m["dir"] == "subida" else "bajado de Drive")

    # Dónde buscar lo que nació: carpetas nombradas, cwd de cada sesión, Descargas y Escritorio.
    raices = {real(HOME / "Downloads"), real(HOME / "Desktop")}
    raices |= {real(s.cwd) for s in cadena if s.cwd}
    raices |= {m for m in menciones | vistas if os.path.isdir(m)}
    raices = sorted(r for r in raices if raiz_recorrible(r))
    nacidos = dict(recorrer(raices, desde, hasta))
    for m in menciones | vistas:  # rutas nombradas fuera de las raíces (p. ej. /private/tmp/x.wav)
        if m in nacidos or protegido(m) or interno(m) or m.startswith(H + "/."):
            continue
        if not (os.path.isfile(m) or os.path.isdir(m)) or os.path.islink(m):
            continue
        if scratch and (m == scratch or m.startswith(scratch + "/")):
            continue
        if m.startswith(TMP_CLAUDE + "/") or m in (H, "/"):
            continue
        try:
            if desde <= nacimiento(os.lstat(m)) <= hasta:
                nacidos[m] = os.path.isdir(m)
        except OSError:
            pass
    unicos, inodos = {}, set()
    for p_, d_ in sorted(nacidos.items()):
        try:
            k = (os.stat(p_).st_dev, os.stat(p_).st_ino)
        except OSError:
            continue
        if k not in inodos:
            inodos.add(k)
            unicos[p_] = d_
    nacidos = unicos
    # Si nació una carpeta y también algo adentro, queda solo la carpeta.
    dirs_nacidas = sorted(p for p, d in nacidos.items() if d)
    def dentro_de_otra(p):
        return any(p != d and p.startswith(d + "/") for d in dirs_nacidas)
    nacidos = {p: d for p, d in nacidos.items() if not dentro_de_otra(p)}

    from concurrent.futures import ThreadPoolExecutor
    pool = ThreadPoolExecutor(max_workers=4)
    futuros = {}
    if not a.sin_drive:
        for m in mapeos:
            if m["dir"] == "subida" and os.path.exists(m["local"]) and any(
                    m["local"] == p_ or m["local"].startswith(p_ + "/") for p_ in nacidos):
                futuros[(m["local"], m["remoto"])] = pool.submit(verificar_subida, m)
    items, sin_rastro, en_git, codigo_sin_commit = [], [], 0, {}
    for p, es_dir in nacidos.items():
        nombre = os.path.basename(p)
        nombrado = p in menciones or (es_dir and any(m.startswith(p + "/") for m in menciones))
        visto = p in vistas or (es_dir and any(m.startswith(p + "/") for m in vistas))
        # Un nombre suelto solo cuenta si es distintivo (largo o con números): «CLAUDE.md» o
        # «fuentes» salen en cualquier conversación; «Kit_borrador_2026-11-23.docx», no.
        distintivo = re.search(r"\.\w{2,5}$", nombre) and (len(nombre) >= 14 or re.search(r"\d", nombre))
        por_nom = (distintivo and nombre in corpus) or "/".join(p.split("/")[-3:]) in corpus
        cat = categoria(p, es_dir)
        if not (nombrado or visto or por_nom):
            if cat not in ("código", "otro", "texto", "carpeta") or p.startswith(real(HOME / "Downloads")) \
                    or p.startswith(real(HOME / "Desktop")):
                sin_rastro.append((p, es_dir, cat))
            continue
        git = estado_git(p)
        if git == "en git":
            en_git += 1
            continue
        if git == "sin commit" and cat == "código":
            codigo_sin_commit.setdefault(raiz_git(p), []).append(p)
            continue
        tags = set()
        for r, t in etiquetas.items():
            if r == p or (es_dir and r.startswith(p + "/")):
                tags |= t
        tags |= por_nombre.get(nombre, set())
        verifs = []
        for m in mapeos:
            if m["dir"] == "subida" and (m["local"] == p or (es_dir and m["local"].startswith(p + "/"))):
                fut = futuros.get((m["local"], m["remoto"]))
                v = fut.result() if fut else ("sin verificar (--sin-drive)" if a.sin_drive else "")
                if v:
                    rel = "" if m["local"] == p else os.path.relpath(m["local"], p) + ": "
                    verifs.append(f"{rel}{v} ({m['remoto']})")
        verif = "; ".join(dict.fromkeys(verifs))
        notas = []
        if es_dir and trae_anteriores(p, desde):
            notas.append("¡trae archivos anteriores a la sesión!")
        if es_dir and cat == "carpeta" and parece_proyecto(p):
            notas.append("parece un proyecto (código, README o git): es trabajo")
        items.append({"ruta": p, "dir": es_dir, "cat": cat, "git": git, "tam": tamano(p),
                      "tags": sorted(tags), "verif": verif, "atrib": ("la sesión lo usó" if nombrado else "salió en una salida" if visto
                                else "coincide el nombre"),
                      "notas": notas})

    # ---- salida
    s0 = cadena[0]
    extra = f" (+{len(cadena) - 1} anterior(es) por /clear)" if len(cadena) > 1 else ""
    print(f"SESIÓN {s0.sid[:8]}{extra} · {fecha(desde + 30)} → {fecha(hasta - 300)[11:]} · cwd {corta(s0.cwd or '?')}")
    print(f"Recorrí: {', '.join(corta(r) for r in raices)}\n")

    if scratch and os.path.isdir(scratch):
        n_arch, notables = 0, []
        for root, dirs, files in os.walk(scratch):
            for f in files:
                n_arch += 1
                fp = os.path.join(root, f)
                c = categoria(fp, False)
                if c in ("documento", "video", "audio", "imagen", "comprimido", "datos", "transcripción"):
                    tags = etiquetas.get(real(fp), set()) | por_nombre.get(f, set())
                    notables.append((tamano(fp), fp, c, tags))
        print(f"SCRATCHPAD {corta(scratch)} · {hs(tamano(scratch))} · {n_arch} archivos")
        for sz, fp, c, tags in sorted(notables, reverse=True)[:10]:
            print(f"  {hs(sz):>8}  {c:<13} {', '.join(sorted(tags)) or '-':<28} {os.path.relpath(fp, scratch)}")
        if len(notables) > 10:
            print(f"  … y {len(notables) - 10} documentos o medios más")
        print()
    elif scratch:
        print(f"SCRATCHPAD {corta(scratch)} · no existe o está vacío\n")

    print(f"NACIÓ EN LA SESIÓN Y LA CONVERSACIÓN LO NOMBRA ({len(items)})")
    if not items:
        print("  (nada)")
    for it in sorted(items, key=lambda x: -x["tam"]):
        extra = [*it["tags"]] + ([it["verif"]] if it["verif"] else []) + it["notas"]
        tipo = it["cat"] + ("/" if it["dir"] else "")
        print(f"  {hs(it['tam']):>8}  {tipo:<13} {it['git']:<10} {corta(it['ruta'])}")
        print(f"            {it['atrib']}; {'; '.join(extra) if extra else 'sin otra evidencia'}")
    if en_git:
        print(f"  + {en_git} archivo(s) nuevos que ya están en git: no se tocan")
    for repo, archivos in codigo_sin_commit.items():
        print(f"  + {len(archivos)} archivo(s) de código sin commit en {corta(repo or '?')}: trabajo, no se tocan")
    print()

    if sin_rastro:
        print(f"NACIÓ DURANTE LA SESIÓN PERO SIN RASTRO EN LA CONVERSACIÓN ({len(sin_rastro)}): otra sesión o Daniel, no tocar")
        for p, es_dir, cat in sorted(sin_rastro)[:15]:
            print(f"  {hs(tamano(p)):>8}  {cat + ('/' if es_dir else ''):<13} {corta(p)}")
        if len(sin_rastro) > 15:
            print(f"  … y {len(sin_rastro) - 15} más")
        print()

    procs = procesos(desde, hasta, scratch)
    print(f"PROCESOS QUE ARRANCARON DURANTE LA SESIÓN ({len(procs)})")
    for pr in procs:
        quien = "de esta sesión" if pr["de_esta_sesion"] else "¿otra sesión?"
        pts = f" :{','.join(pr['puertos'])}" if pr["puertos"] else ""
        print(f"  pid {pr['pid']}{pts} · {quien} · {fecha(pr['inicio'])[11:]} · cwd {corta(pr['cwd'])}")
        print(f"      {pr['cmd'][:150]}")
    if not procs:
        print("  (ninguno)")
    print()

    glob_ = instalaciones_globales(cadena)
    if glob_:
        print("INSTALACIONES FUERA DE UN ENTORNO (preguntar antes de desinstalar)")
        for g in glob_:
            print(f"  {g}")
        print()


# --------------------------------------------------------------- modo general

CACHES = [
    ("npm", "~/.npm/_cacache", "npm cache clean --force"),
    ("pnpm", "~/Library/Caches/pnpm", "pnpm store prune"),
    ("pnpm store", "~/Library/pnpm/store", "pnpm store prune"),
    ("pip", "~/Library/Caches/pip", "python3 -m pip cache purge"),
    ("uv", "~/.cache/uv", "uv cache prune"),
    ("uv", "~/Library/Caches/uv", "uv cache prune"),
    ("Homebrew", "~/Library/Caches/Homebrew", "brew cleanup --prune=all"),
    ("Yarn", "~/Library/Caches/Yarn", "yarn cache clean"),
    ("bun", "~/.bun/install/cache", "bun pm cache rm (desde un proyecto con bun.lock)"),
    ("go", "~/Library/Caches/go-build", "go clean -cache"),
    ("Playwright", "~/Library/Caches/ms-playwright", "revisar: navegadores de versiones viejas"),
    ("Puppeteer", "~/.cache/puppeteer", "revisar: navegadores de versiones viejas"),
    ("Xcode DerivedData", "~/Library/Developer/Xcode/DerivedData", "trash (se regenera al compilar)"),
]
INFO_PROTEGIDOS = [
    ("modelos de whisper", "~/.cache/whisper"),
    ("modelos de Hugging Face", "~/.cache/huggingface"),
    ("runtimes de Codex", "~/.cache/codex-runtimes"),
]


def evidencia_global(nombres: list[str], dias: int) -> dict[str, set[str]]:
    """Busca cada nombre en los transcripts recientes y devuelve qué herramientas lo tocaron."""
    out = {n: set() for n in nombres}
    if not nombres:
        return out
    corte = time.time() - dias * 86400
    archivos = [p for p in Path(real(CONFIG / "projects")).glob("*/*.jsonl") if p.stat().st_mtime >= corte]
    archivos += [p for p in Path(real(CONFIG / "projects")).glob("*/*/subagents/*.jsonl")
                 if p.stat().st_mtime >= corte]
    for f in archivos:
        try:
            texto = f.read_text(errors="ignore")
        except OSError:
            continue
        presentes = [n for n in nombres if n in texto]
        if not presentes:
            continue
        for linea in texto.splitlines():
            hits = [n for n in presentes if n in linea]
            if not hits:
                continue
            try:
                d = json.loads(linea)
            except Exception:
                continue
            c = (d.get("message") or {}).get("content") if isinstance(d.get("message"), dict) else None
            if not isinstance(c, list):
                continue
            for b in c:
                if not isinstance(b, dict) or b.get("type") != "tool_use":
                    continue
                uso = {"name": b.get("name", ""), "input": b.get("input") or {}, "cwd": d.get("cwd") or H}
                s = json.dumps(uso["input"], ensure_ascii=False)
                for n in hits:
                    if n in s:
                        out[n] |= etiquetas_uso(uso) or {"nombrado"}
                        if uso["name"] == "Bash":
                            for m in rclone_mapeos(str(uso["input"].get("command", "")), uso["cwd"]):
                                if m["dir"] == "subida" and os.path.basename(m["local"]) == n:
                                    out[n].add("subido a Drive (sin verificar)")
    return out


def listar_carpeta(d: str, dias: int):
    if not os.path.isdir(d):
        return
    entradas = []
    for e in os.scandir(d):
        if e.name.startswith(".") or protegido(e.path):
            continue
        try:
            st = e.stat(follow_symlinks=False)
        except OSError:
            continue
        entradas.append((tamano(e.path), e.path, e.is_dir(follow_symlinks=False), nacimiento(st)))
    if not entradas:
        return
    ev = evidencia_global([os.path.basename(p) for _, p, _, _ in entradas], dias)
    total = sum(x[0] for x in entradas)
    print(f"{corta(d).upper()} · {hs(total)} · {len(entradas)} elementos")
    for sz, p, es_dir, nac in sorted(entradas, reverse=True):
        edad = int((time.time() - nac) // 86400)
        tags = ", ".join(sorted(ev.get(os.path.basename(p), set()))) or "sin rastro en sesiones"
        cat = categoria(p, es_dir) + ("/" if es_dir else "")
        print(f"  {hs(sz):>8}  {cat:<13} {edad:>4} d  {os.path.basename(p)}")
        print(f"            {tags}")
    print()


def scratchpads_viejos(actual: str | None):
    if not os.path.isdir(TMP_CLAUDE):
        return
    candidatos = []
    for proj in os.scandir(TMP_CLAUDE):
        if not proj.is_dir():
            continue
        for e in os.scandir(proj.path):
            if e.is_dir(follow_symlinks=False) and proj.name != "bash-edit-diff":
                candidatos.append(e.path)
    sid = os.environ.get("CLAUDE_CODE_SESSION_ID", "")
    filas = []
    for c in candidatos:
        ultimo, notables, n = 0.0, [], 0
        for root, dirs, files in os.walk(c):
            dirs[:] = [x for x in dirs if x not in ("node_modules", ".venv", ".git")]
            for f in files:
                n += 1
                if n > 20_000:
                    break
                fp = os.path.join(root, f)
                try:
                    st = os.lstat(fp)
                except OSError:
                    continue
                ultimo = max(ultimo, st.st_mtime)
                if categoria(fp, False) in ("documento", "video", "audio", "datos"):
                    notables.append((st.st_size, f))
        esta = (actual and actual.startswith(c + "/")) or os.path.basename(c) == sid
        # Una sesión puede estar en uso aunque su scratchpad no cambie: manda el transcript.
        transcripts = list(Path(real(CONFIG / "projects")).glob(f"*/{os.path.basename(c)}.jsonl"))
        ultimo_t = max((t.stat().st_mtime for t in transcripts), default=0)
        activa = time.time() - max(ultimo or os.lstat(c).st_mtime, ultimo_t) < 6 * 3600
        filas.append((tamano(c), c, esta, activa, ultimo, sorted(notables, reverse=True)[:4]))
    total = sum(f[0] for f in filas)
    print(f"SCRATCHPADS DE SESIONES ({corta(TMP_CLAUDE)}) · {hs(total)}")
    for sz, c, esta, activa, ultimo, notables in sorted(filas, reverse=True):
        if sz < 1_000_000 and not notables:
            continue
        estado = "ESTA SESIÓN" if esta else ("activa (<6 h)" if activa else
                                             f"quieta desde {fecha(ultimo)[:10] if ultimo else '?'}")
        docs = (" · adentro: " + ", ".join(n for _, n in notables)) if notables else ""
        print(f"  {hs(sz):>8}  {estado:<24} {os.path.relpath(c, TMP_CLAUDE)}{docs}")
    print()


def escanear_dev(dev: str, prof: int = 5):
    deps, grandes = [], []
    for root, dirs, files in os.walk(dev):
        depth = root[len(dev):].count(os.sep)
        sigue = []
        for d in dirs:
            full = os.path.join(root, d)
            if os.path.islink(full):
                continue
            if d in DEPENDENCIAS or d in (".next", ".turbo", ".parcel-cache"):
                if d in (".venv", "venv") and not os.path.exists(os.path.join(full, "pyvenv.cfg")):
                    continue
                deps.append(full)
                continue
            if d in NO_DESCENDER:
                continue
            sigue.append(d)
        dirs[:] = sigue if depth < prof else []
        for f in files:
            fp = os.path.join(root, f)
            try:
                if os.lstat(fp).st_size >= 50_000_000:
                    grandes.append(fp)
            except OSError:
                pass
    return deps, grandes


MANIFIESTOS = {
    "node_modules": ("package-lock.json", "pnpm-lock.yaml", "yarn.lock", "bun.lockb", "bun.lock"),
    ".venv": ("uv.lock", "requirements.txt", "requirements-dev.txt", "pyproject.toml", "Pipfile.lock", "setup.py"),
}
MANIFIESTOS["venv"] = MANIFIESTOS[".venv"]


def ultimo_commit(root: str | None) -> float | None:
    if not root:
        return None
    try:
        r = subprocess.run(["git", "-C", root, "log", "-1", "--format=%ct"], capture_output=True,
                           text=True, timeout=10)
        return float(r.stdout.strip()) if r.stdout.strip() else None
    except Exception:
        return None


def modo_general(a):
    dev = real(a.dev)
    scratch = real(a.scratchpad) if a.scratchpad else None
    print(f"LIMPIEZA GENERAL · {fecha(time.time())} · evidencia de los transcripts de los últimos {a.dias} días\n")
    listar_carpeta(real(HOME / "Downloads"), a.dias)
    listar_carpeta(real(HOME / "Desktop"), a.dias)
    scratchpads_viejos(scratch)

    deps, grandes = escanear_dev(dev)
    filas = []
    for d in deps:
        padre, nombre = os.path.dirname(d), os.path.basename(d)
        root = raiz_git(padre)
        uc = ultimo_commit(root)
        dias_q = int((time.time() - uc) // 86400) if uc else None
        if nombre in MANIFIESTOS:
            man = [m for m in MANIFIESTOS[nombre] if os.path.exists(os.path.join(padre, m))]
            if nombre == "node_modules" and not man and os.path.exists(os.path.join(padre, "package.json")):
                man = ["solo package.json"]
        else:
            man = ["build"]
        py = ""
        cfg = os.path.join(d, "pyvenv.cfg")
        if os.path.exists(cfg):
            m = re.search(r"^version(?:_info)?\s*=\s*(\S+)", open(cfg).read(), re.M)
            py = f" · Python {m.group(1)}" if m else ""
            if m and m.group(1).startswith("3.9"):
                py += " (rehacer con el Python de Homebrew)"
        filas.append((tamano(d), d, dias_q, man, py))
    print(f"DEPENDENCIAS Y BUILDS EN {corta(dev)} · {hs(sum(f[0] for f in filas))}")
    for sz, d, dias_q, man, py in sorted(filas, reverse=True):
        if sz < 20_000_000:
            continue
        q = f"último commit hace {dias_q} d" if dias_q is not None else "sin git"
        reg = ("se rehace con " + ", ".join(man)) if man else "SIN manifiesto: no se rehace solo"
        print(f"  {hs(sz):>8}  {os.path.relpath(d, dev):<48} {q} · {reg}{py}")
    print()

    if grandes:
        print(f"ARCHIVOS DE MÁS DE 50 MB EN {corta(dev)} (fuera de dependencias)")
        for fp in sorted(grandes, key=lambda x: -os.lstat(x).st_size):
            print(f"  {hs(os.lstat(fp).st_size):>8}  {estado_git(fp):<10} {os.path.relpath(fp, dev)}")
        print()

    print("CACHÉS DE PAQUETES (se regeneran solas)")
    vistos = set()
    for nombre, ruta, cmd in CACHES:
        r = real(ruta)
        if r in vistos or not os.path.exists(r):
            continue
        vistos.add(r)
        sz = tamano(r)
        if sz > 5_000_000:
            print(f"  {hs(sz):>8}  {nombre:<18} {cmd}")
    for nombre, ruta in INFO_PROTEGIDOS:
        if os.path.exists(real(ruta)):
            print(f"  {hs(tamano(real(ruta))):>8}  {nombre:<18} NO se toca (bajarlo de nuevo exige preguntar)")
    if shutil.which("docker"):
        print("  docker instalado: mirar `docker system df` si el demonio está corriendo")
    print()
    r = subprocess.run(["df", "-h", "/System/Volumes/Data"], capture_output=True, text=True)
    print("DISCO\n  " + (r.stdout.strip().splitlines()[-1] if r.stdout.strip() else "?"))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="modo", required=True)
    s = sub.add_parser("sesion")
    s.add_argument("--scratchpad", help="scratchpad de esta sesión (sale en el system prompt)")
    s.add_argument("--sesion", help="ID de la sesión (por defecto $CLAUDE_CODE_SESSION_ID)")
    s.add_argument("--cadena", choices=("auto", "si", "no"), default="auto",
                   help="incluir las sesiones anteriores de la cadena de /clear. auto: solo si esta "
                        "sesión todavía no hizo nada más que la limpieza")
    s.add_argument("--encadenar-horas", type=float, default=12,
                   help="con cadena: solo las que terminaron hace menos de esto")
    s.add_argument("--sin-drive", action="store_true", help="no verificar las subidas con rclone")
    g = sub.add_parser("general")
    g.add_argument("--dev", default="~/Dev")
    g.add_argument("--dias", type=int, default=30, help="ventana de transcripts para buscar evidencia")
    g.add_argument("--scratchpad", help="scratchpad de esta sesión, para no proponerlo")
    a = ap.parse_args()
    (modo_sesion if a.modo == "sesion" else modo_general)(a)


if __name__ == "__main__":
    main()
