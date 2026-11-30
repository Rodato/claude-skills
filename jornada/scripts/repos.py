#!/usr/bin/env python3
"""Revisa todos los repos git bajo una carpeta y dice qué puede perderse o quedó a medias.

Solo lee: nunca hace commit, push, stash, fetch, rebase ni escribe en los repos
(corre git con GIT_OPTIONAL_LOCKS=0 para que `status` tampoco toque el índice).

Uso:
  python3 repos.py [--raiz ~/Dev] [--desde "24 hours ago"] [--notas VAULT] [--gh]

  --desde   ventana para "tu actividad" (cualquier fecha que entienda `git log --since`).
  --notas   carpeta de notas de proyecto con frontmatter `carpeta:`, `estado:` y
            `actualizado:`. Etiqueta cada repo con su proyecto y avisa cuando la
            nota quedó atrás de los commits.
  --gh      suma tus PRs abiertos, las revisiones que te piden, los issues asignados
            y el CI de la rama principal de los repos con actividad (necesita `gh`).

Ignorar: ~/.config/jornada/ignorar.txt (o $JORNADA_IGNORAR). Una regla por línea:
  mi-repo                  el repo entero (igual se nombra en el resumen)
  mi-repo:datos/           los cambios y archivos nuevos bajo esa ruta del repo
"""
import argparse
import json
import os
import re
import subprocess
import time
from datetime import date, datetime
from pathlib import Path

SALTAR = {"node_modules", "venv", "__pycache__", "dist", "build"}
DIAS_OLVIDO = 7  # más viejo que esto ya no es "en curso": es algo olvidado
ENV = {**os.environ, "GIT_OPTIONAL_LOCKS": "0", "GIT_TERMINAL_PROMPT": "0"}


def sh(args, timeout=15):
    try:
        r = subprocess.run(args, capture_output=True, text=True, timeout=timeout, env=ENV)
    except (subprocess.TimeoutExpired, FileNotFoundError):
        return None
    # solo rstrip: `status --porcelain` empieza con espacio cuando el cambio no está en el índice
    return r.stdout.rstrip() if r.returncode == 0 else None


def git(repo, *args):
    return sh(["git", "-C", str(repo), *args])


def dias_desde(epoch):
    return int((time.time() - epoch) // 86400)


# ---------------------------------------------------------------- entrada


def buscar_repos(raiz, profundidad=3):
    repos = []
    for dirpath, dirnames, _ in os.walk(raiz):
        p = Path(dirpath)
        if (p / ".git").is_dir():
            repos.append(p)
        if len(p.relative_to(raiz).parts) >= profundidad:
            dirnames[:] = []
        else:
            dirnames[:] = sorted(d for d in dirnames if not d.startswith(".") and d not in SALTAR)
    return repos


def leer_ignorar():
    f = Path(os.environ.get("JORNADA_IGNORAR", Path.home() / ".config/jornada/ignorar.txt"))
    repos, rutas = set(), {}
    if f.exists():
        for linea in f.read_text(encoding="utf-8").splitlines():
            linea = linea.split("#", 1)[0].strip()
            if not linea:
                continue
            if ":" in linea:
                repo, ruta = linea.split(":", 1)
                rutas.setdefault(repo.strip().rstrip("/"), []).append(ruta.strip())
            else:
                repos.add(linea.rstrip("/"))
    return repos, rutas


def leer_notas(vault):
    notas = []
    if not vault:
        return notas
    vault = Path(os.path.expanduser(vault))
    for f in sorted(vault.glob("*.md")) + sorted(vault.glob("Archivo/*.md")):
        texto = f.read_text(encoding="utf-8", errors="ignore")
        m = re.match(r"^---\n(.*?)\n---", texto, re.S)
        if not m:
            continue
        fm = {}
        for linea in m.group(1).splitlines():
            if ":" in linea:
                k, v = linea.split(":", 1)
                fm[k.strip()] = v.split("#")[0].strip().strip("\"'")
        carpeta = fm.get("carpeta", "")
        slug = fm.get("repo", "").lower()
        if not carpeta.startswith(("~", "/")) and "/" not in slug:
            continue
        notas.append({
            "nombre": f.stem,
            "carpeta": Path(os.path.expanduser(carpeta)).resolve() if carpeta.startswith(("~", "/")) else None,
            "repo": slug if "/" in slug else None,
            "estado": fm.get("estado", "?"),
            "actualizado": fm.get("actualizado", ""),
        })
    return notas


def notas_del_repo(repo, slug, notas):
    """Por `repo:` (owner/nombre en GitHub) o, si no, por `carpeta:`."""
    def coincide(n):
        if slug and n["repo"] == slug.lower():
            return True
        c = n["carpeta"]
        return c is not None and (c == repo or c.is_relative_to(repo) or repo.is_relative_to(c))
    return [n for n in notas if coincide(n)]


def plural(n, uno, varios):
    return f"{n} {uno if n == 1 else varios}"


# ---------------------------------------------------------------- análisis


def git_path_existe(repo, nombre):
    p = git(repo, "rev-parse", "--git-path", nombre)
    return bool(p) and (Path(p) if os.path.isabs(p) else repo / p).exists()


def analizar(repo, raiz, desde, emails, email_vercel, rutas_ignoradas):
    nombre = str(repo.relative_to(raiz))
    r = {"repo": repo, "nombre": nombre, "alto": [], "medio": [], "info": [], "nuevos": 0}
    ignorar = rutas_ignoradas.get(nombre, [])

    rama = git(repo, "symbolic-ref", "--quiet", "--short", "HEAD") or "HEAD suelto"
    remotos = (git(repo, "remote") or "").split()
    upstream = git(repo, "rev-parse", "--abbrev-ref", "--symbolic-full-name", "@{u}")
    r.update(rama=rama, remotos=remotos)

    # operaciones a medias
    a_medias = [et for nom, et in [("rebase-merge", "rebase"), ("rebase-apply", "rebase"),
                                   ("MERGE_HEAD", "merge"), ("CHERRY_PICK_HEAD", "cherry-pick"),
                                   ("REVERT_HEAD", "revert")] if git_path_existe(repo, nom)]
    if a_medias:
        r["alto"].append(f"{' y '.join(sorted(set(a_medias)))} a medias")

    # cambios sin commit y archivos nuevos
    cambios, nuevos = [], []
    for linea in (git(repo, "status", "--porcelain=v1", "--untracked-files=normal") or "").splitlines():
        cod, ruta = linea[:2], linea[3:]
        if " -> " in ruta:
            ruta = ruta.split(" -> ", 1)[1]
        ruta = ruta.strip('"')
        if any(ruta.startswith(i) for i in ignorar):
            continue
        (nuevos if cod == "??" else cambios).append(ruta)
    r["nuevos"] = len(nuevos)

    # commits que no están en ningún remoto
    if not remotos:
        total = int(git(repo, "rev-list", "--count", "--branches") or 0)
        if total or cambios:
            r["alto"].append(f"sin remoto: sus {total} commits existen solo en este Mac")
    else:
        solo_locales = {}
        for b in (git(repo, "for-each-ref", "--format=%(refname:short)", "refs/heads") or "").split():
            n = int(git(repo, "rev-list", "--count", b, "--not", "--remotes") or 0)
            if n:
                solo_locales[b] = n
        if solo_locales:
            fechas = [int(x) for x in (git(repo, "log", "--branches", "--not", "--remotes", "--format=%ct") or "").split()]
            dias = dias_desde(min(fechas)) if fechas else 0
            ramas = ", ".join(f"`{b}` ({n})" for b, n in solo_locales.items())
            txt = f"commits sin subir en {ramas}; el más viejo, de hace {plural(dias, 'día', 'días')}"
            (r["alto"] if dias > DIAS_OLVIDO else r["medio"]).append(txt)
            # Vercel solo despliega commits cuyo autor es miembro del team
            if (repo / ".vercel").is_dir() and email_vercel:
                autores = set((git(repo, "log", "--branches", "--not", "--remotes", "--format=%ae") or "").split())
                otros = sorted(autores - {email_vercel})
                if otros:
                    r["alto"].append(f"repo de Vercel con commits sin subir firmados por {', '.join(otros)}: Vercel rechazaría el deploy")

    if cambios:
        mtimes = []
        for c in cambios:
            try:
                mtimes.append((repo / c).stat().st_mtime)
            except OSError:
                pass
        dias = dias_desde(min(mtimes)) if mtimes else None
        txt = f"{plural(len(cambios), 'cambio', 'cambios')} sin commit en `{rama}`"
        if dias is not None:
            txt += f"; el más viejo, de hace {plural(dias, 'día', 'días')}"
        (r["alto"] if dias is not None and dias > DIAS_OLVIDO else r["medio"]).append(txt)

    if (repo / ".vercel").is_dir() and email_vercel:
        local = git(repo, "config", "--local", "user.email")
        if local and local != email_vercel:
            r["alto"].append(f"repo de Vercel con user.email local {local}: sus commits no se desplegarían")

    stashes = (git(repo, "stash", "list", "--format=%cs") or "").split()
    if stashes:
        r["medio"].append(f"{len(stashes)} stash{'es' if len(stashes) > 1 else ''}; el más viejo, del {min(stashes)}")

    wt = git(repo, "worktree", "list", "--porcelain") or ""
    sucios = []
    for ruta in [l[9:] for l in wt.splitlines() if l.startswith("worktree ")][1:]:
        n = len((git(ruta, "status", "--porcelain") or "").splitlines())
        if n:
            sucios.append(f"`{Path(ruta).name}` ({n})")
    if sucios:
        r["medio"].append(f"{plural(len(sucios), 'worktree', 'worktrees')} con cambios sin commit: {', '.join(sucios)}")

    if upstream:
        atras = int(git(repo, "rev-list", "--count", f"HEAD..{upstream}") or 0)
        if atras:
            fh = Path(git(repo, "rev-parse", "--git-path", "FETCH_HEAD") or "")
            fh = fh if fh.is_absolute() else repo / fh
            cuando = datetime.fromtimestamp(fh.stat().st_mtime).strftime("%Y-%m-%d") if fh.exists() else "?"
            r["info"].append(f"`{rama}` está {plural(atras, 'commit', 'commits')} atrás de `{upstream}` (último fetch: {cuando})")

    # tu actividad en la ventana
    autor = [a for e in emails for a in ("--author", e)]
    log = git(repo, "log", "--branches", "--remotes", "--no-merges", "--fixed-strings", *autor,
              f"--since={desde}", "--format=%h|%cs|%s") or ""
    r["mios"] = [l.split("|", 2) for l in log.splitlines() if l.count("|") >= 2]

    # para el CI en GitHub
    url = git(repo, "remote", "get-url", "origin") or ""
    m = re.search(r"github\.com[:/]([^/]+/[^/]+?)(?:\.git)?/?$", url)
    r["slug"] = m.group(1) if m else None
    por_defecto = (git(repo, "symbolic-ref", "--quiet", "--short", "refs/remotes/origin/HEAD") or "").removeprefix("origin/")
    if not por_defecto:
        for b in ("main", "master"):
            if git(repo, "show-ref", "--verify", "--quiet", f"refs/remotes/origin/{b}") is not None:
                por_defecto = b
                break
    r["rama_principal"] = por_defecto or None
    return r


# ---------------------------------------------------------------- GitHub

Q_PRS = """query($q:String!){search(query:$q,type:ISSUE,first:30){nodes{... on PullRequest{
number title isDraft reviewDecision updatedAt repository{nameWithOwner}
commits(last:1){nodes{commit{statusCheckRollup{state}}}}}}}}"""
Q_ITEMS = """query($q:String!){search(query:$q,type:ISSUE,first:20){nodes{
... on PullRequest{number title updatedAt repository{nameWithOwner} author{login}}
... on Issue{number title updatedAt repository{nameWithOwner}}}}}"""


def gh_buscar(query, q):
    out = sh(["gh", "api", "graphql", "-f", f"query={query}", "-f", f"q={q}"], timeout=25)
    if out is None:
        return None
    try:
        return json.loads(out)["data"]["search"]["nodes"]
    except (ValueError, KeyError, TypeError):
        return None


def seccion_github(con_actividad):
    print("\n## GitHub")
    if sh(["gh", "auth", "status"], timeout=15) is None:
        print("gh sin sesión o sin red: PRs, issues y CI sin revisar.")
        return
    prs = gh_buscar(Q_PRS, "is:pr is:open author:@me archived:false")
    print("### Tus PRs abiertos")
    if prs is None:
        print("(no se pudo consultar)")
    elif not [p for p in prs if p]:
        print("(ninguno)")
    for p in prs or []:
        if not p:
            continue
        nodos = p["commits"]["nodes"]
        ci = ((nodos[0]["commit"].get("statusCheckRollup") or {}).get("state") if nodos else None) or "sin CI"
        borrador = " [borrador]" if p["isDraft"] else ""
        print(f"- {p['repository']['nameWithOwner']}#{p['number']}{borrador} «{p['title']}» · CI: {ci}"
              f" · revisión: {p['reviewDecision'] or 'ninguna'} · {p['updatedAt'][:10]}")
    for titulo, q in [("Te piden revisión", "is:pr is:open review-requested:@me archived:false"),
                      ("Issues asignados", "is:issue is:open assignee:@me archived:false")]:
        print(f"### {titulo}")
        items = gh_buscar(Q_ITEMS, q)
        if items is None:
            print("(no se pudo consultar)")
        elif not [i for i in items if i]:
            print("(ninguno)")
        for i in items or []:
            if i:
                de = f" de {i['author']['login']}" if i.get("author") else ""
                print(f"- {i['repository']['nameWithOwner']}#{i['number']} «{i['title']}»{de} · {i['updatedAt'][:10]}")
    print("### CI en la rama principal (repos con actividad tuya)")
    hubo = False
    for r in con_actividad:
        if not (r["slug"] and r["rama_principal"]):
            continue
        out = sh(["gh", "run", "list", "-R", r["slug"], "--branch", r["rama_principal"], "--limit", "5",
                  "--json", "workflowName,conclusion,status,createdAt"], timeout=25)
        try:
            runs = json.loads(out) if out else []
        except ValueError:
            runs = []
        ultimo = {}
        for run in runs:  # vienen del más nuevo al más viejo: quedarse con el último de cada workflow
            ultimo.setdefault(run["workflowName"], run)
        for wf, run in ultimo.items():
            if (run.get("conclusion") or "") in ("failure", "timed_out", "cancelled", "action_required", "startup_failure"):
                hubo = True
                print(f"- {r['slug']} `{r['rama_principal']}`: «{wf}» {run['conclusion']} ({run['createdAt'][:10]})")
    if not hubo:
        print("(nada fallando)")


# ---------------------------------------------------------------- salida


def etiqueta(r):
    if not r["notas"]:
        return ""
    nombres = ", ".join(n["nombre"] for n in r["notas"])
    estados = sorted({n["estado"] for n in r["notas"]})
    return f" [{nombres} · {'/'.join(estados)}]"


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--raiz", default=os.environ.get("JORNADA_RAIZ", "~/Dev"))
    ap.add_argument("--desde", default="24 hours ago")
    ap.add_argument("--notas", default=os.environ.get("JORNADA_NOTAS"))
    ap.add_argument("--gh", action="store_true")
    ap.add_argument("--email-vercel", default=None,
                    help="autor que acepta Vercel; por defecto, el user.email global de git")
    a = ap.parse_args()

    raiz = Path(os.path.expanduser(a.raiz)).resolve()
    email_global = sh(["git", "config", "--global", "user.email"]) or ""
    email_vercel = a.email_vercel or email_global
    repos_ignorados, rutas_ignoradas = leer_ignorar()
    notas = leer_notas(a.notas)

    resultados, ignorados = [], []
    for repo in buscar_repos(raiz):
        nombre = str(repo.relative_to(raiz))
        if nombre in repos_ignorados:
            ignorados.append(nombre)
            continue
        emails = sorted({e for e in (email_global, git(repo, "config", "user.email")) if e})
        r = analizar(repo, raiz, a.desde, emails, email_vercel, rutas_ignoradas)
        r["notas"] = notas_del_repo(repo, r["slug"], notas)
        resultados.append(r)

    con_algo = [r for r in resultados if r["alto"] or r["medio"] or r["nuevos"]]
    print(f"# Repos · {datetime.now():%Y-%m-%d %H:%M} · actividad desde «{a.desde}»")
    print(f"{len(resultados) + len(ignorados)} repos en {a.raiz} · {len(con_algo)} con algo pendiente"
          + (f" · ignorados: {', '.join(ignorados)}" if ignorados else ""))

    for nivel, titulo in [("alto", "Alto: puede perderse o ya se olvidó"), ("medio", "Medio: en curso o guardado a un lado")]:
        print(f"\n## {titulo}")
        filas = [r for r in resultados if r[nivel] and (nivel == "alto" or not r["alto"])]
        for r in filas:
            print(f"- {r['nombre']}{etiqueta(r)} — " + " · ".join(r["alto"] + r["medio"] + r["info"]))
        if not filas:
            print("(nada)")

    solo_nuevos = [r for r in resultados if r["nuevos"] and not r["alto"] and not r["medio"]]
    print("\n## Solo archivos nuevos sin seguir (puede ser basura o algo que falta en .gitignore)")
    print(" · ".join(f"{r['nombre']} ({r['nuevos']})" for r in solo_nuevos) or "(nada)")

    solo_info = [r for r in resultados if r["info"] and not r["alto"] and not r["medio"]]
    if solo_info:
        print("\n## Para saber")
        for r in solo_info:
            print(f"- {r['nombre']}{etiqueta(r)} — " + " · ".join(r["info"]))

    con_actividad = [r for r in resultados if r["mios"]]
    print(f"\n## Tu actividad desde «{a.desde}»")
    for r in con_actividad:
        h, fecha, asunto = r["mios"][0]
        print(f"- {r['nombre']}{etiqueta(r)}: {plural(len(r['mios']), 'commit', 'commits')}; "
              f"el último, {h} del {fecha} «{asunto}»")
    if not con_actividad:
        print("(sin commits tuyos en la ventana)")

    if notas:
        print("\n## Bitácora atrasada (commits más nuevos que la nota del proyecto)")
        atrasadas = []
        for r in con_actividad:
            ultimo = max(f for _, f, _ in r["mios"])
            if r["notas"] and all(n["actualizado"] < ultimo for n in r["notas"]):
                fechas = ", ".join(f"«{n['nombre']}» {n['actualizado'] or 'sin fecha'}" for n in r["notas"])
                atrasadas.append(f"- {r['nombre']}: último commit {ultimo}; nota {fechas}")
            elif not r["notas"]:
                atrasadas.append(f"- {r['nombre']}: tiene commits tuyos y ninguna nota lo nombra en `carpeta:` ni en `repo:`")
        print("\n".join(atrasadas) or "(al día)")

    if a.gh:
        seccion_github(con_actividad)


if __name__ == "__main__":
    main()
