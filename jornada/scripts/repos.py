#!/usr/bin/env python3
"""Revisa todos los repos git bajo una carpeta y dice qué puede perderse o quedó a medias.

Solo lee: nunca hace commit, push, stash, fetch, rebase ni escribe en los repos
(corre git con GIT_OPTIONAL_LOCKS=0 para que `status` tampoco toque el índice).

Uso:
  python3 repos.py [--raiz ~/Dev] [--desde "24 hours ago"] [--notas VAULT] [--gh]
                   [--proyecto NOMBRE|CARPETA [--solo-alcance]]

  --desde   ventana para "tu actividad" (cualquier fecha que entienda `git log --since`).
  --notas   carpeta de notas de proyecto con frontmatter `carpeta:`, `estado:` y
            `actualizado:`. Etiqueta cada repo con su proyecto y avisa cuando la
            nota quedó atrás de los commits.
  --gh      suma tus PRs abiertos, las revisiones que te piden, los issues asignados
            y el CI de la rama principal de los repos con actividad (necesita `gh`).
  --proyecto  limita todo a un proyecto (necesita --notas). Acepta el nombre de un
            universo (todas sus ramas vivas), el de un proyecto, o una carpeta: si
            la carpeta está dentro del repo de un proyecto, el alcance es su
            universo entero; si no es de ninguno, sigue general. Las notas llevan
            `universo:`, `proyecto:`, `ambito:`, `cliente:` y, opcional,
            `buscar:` (términos extra separados por comas: personas, dominios).
  --solo-alcance  imprime el alcance (notas, secciones de Todoist, repos,
            términos, reuniones) y termina, sin revisar los repos. Sale con
            código 2 si el nombre no existe o es ambiguo.

Ignorar: ~/.config/jornada/ignorar.txt (o $JORNADA_IGNORAR). Una regla por línea:
  mi-repo                  el repo entero (igual se nombra en el resumen)
  mi-repo:datos/           los cambios y archivos nuevos bajo esa ruta del repo
  dueño/repo#12            ese PR o issue de GitHub (igual se cuenta en el resumen)
"""
import argparse
import json
import os
import re
import subprocess
import sys
import time
import unicodedata
from datetime import date, datetime, timedelta
from pathlib import Path

SALTAR = {"node_modules", "venv", "__pycache__", "dist", "build"}
DIAS_OLVIDO = 7  # más viejo que esto ya no es "en curso": es algo olvidado
DIAS_PR_QUIETO = 30  # un PR sin movimiento desde hace más que esto va en una sola línea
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


def hace(dias):
    return "de hoy" if dias == 0 else "de ayer" if dias == 1 else f"de hace {dias} días"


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
    repos, rutas, prs = set(), {}, set()
    if f.exists():
        for linea in f.read_text(encoding="utf-8").splitlines():
            if linea.lstrip().startswith("#"):
                continue
            linea = re.sub(r"\s+#.*", "", linea).strip()  # comentario al final, sin tocar el `#` de un PR
            if not linea:
                continue
            if re.fullmatch(r"[\w.-]+/[\w.-]+#\d+", linea):
                prs.add(linea.lower())
            elif ":" in linea:
                repo, ruta = linea.split(":", 1)
                rutas.setdefault(repo.strip().rstrip("/"), []).append(ruta.strip())
            else:
                repos.add(linea.rstrip("/"))
    return repos, rutas, prs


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
        ruta = re.search(r"Ruta para agentes: `([^`]+)`", texto)
        # todas las notas cuentan para el alcance; las que no traen `carpeta:` ni `repo:` no casan con ningún repo
        if "proyecto" not in fm and fm.get("tipo") != "universo":
            continue  # el tablero y otras notas de sistema
        notas.append({
            "nombre": f.stem,
            "proyecto": fm.get("proyecto") or f.stem,
            "universo": fm.get("universo") or f.stem,
            "tipo": fm.get("tipo", ""),
            "ambito": fm.get("ambito", ""),
            "cliente": fm.get("cliente", ""),
            "buscar": fm.get("buscar", ""),
            "reuniones": ruta.group(1) if ruta else None,
            "carpeta": Path(os.path.expanduser(carpeta)).resolve() if carpeta.startswith(("~", "/")) else None,
            "repo": slug if "/" in slug else None,
            "estado": fm.get("estado", "?"),
            "actualizado": fm.get("actualizado", ""),
            "guardada": f.stat().st_mtime,  # `actualizado:` solo trae el día; la hora sale de aquí
        })
    return notas


def dentro(ruta, carpeta):
    """`ruta` es `carpeta` o está debajo, sin distinguir mayúsculas (el disco del Mac no las distingue)."""
    r, c = [p.casefold() for p in ruta.parts], [p.casefold() for p in carpeta.parts]
    return r[:len(c)] == c


def notas_del_repo(repo, slug, notas):
    """Por `repo:` (owner/nombre en GitHub) o, si no, por `carpeta:`."""
    def coincide(n):
        if slug and n["repo"] == slug.lower():
            return True
        c = n["carpeta"]
        return c is not None and (dentro(c, repo) or dentro(repo, c))
    return [n for n in notas if coincide(n)]


def slug_de(repo):
    url = git(repo, "remote", "get-url", "origin") or ""
    m = re.search(r"github\.com[:/]([^/]+/[^/]+?)(?:\.git)?/?$", url)
    return m.group(1) if m else None


# ---------------------------------------------------------------- alcance


def normalizar(texto):
    t = unicodedata.normalize("NFKD", texto)
    t = "".join(c for c in t if not unicodedata.combining(c))
    return re.sub(r"[^a-z0-9]+", " ", t.casefold()).strip()


def resolver_alcance(valor, notas):
    """Devuelve el alcance ({tipo, nombre, notas, motivo}) o None si queda general.
    Sale con código 2 si el nombre no existe o es ambiguo."""
    proyectos = [n for n in notas if n["tipo"] != "universo"]
    vivos = [n for n in proyectos if n["estado"] != "cerrado"]

    def nota_universo(u):
        return next((n for n in notas if n["tipo"] == "universo" and normalizar(n["universo"]) == normalizar(u)), None)

    def proyecto(n, motivo):
        return {"tipo": "proyecto", "nombre": n["proyecto"], "notas": [n],
                "nota_universo": nota_universo(n["universo"]), "motivo": motivo}

    def universo(u, motivo):
        ramas = [n for n in vivos if normalizar(n["universo"]) == normalizar(u)]
        ramas = ramas or [n for n in proyectos if normalizar(n["universo"]) == normalizar(u)]
        propia = nota_universo(u)
        if len(ramas) == 1 and not propia:
            return proyecto(ramas[0], motivo)
        return {"tipo": "universo", "nombre": u, "notas": ramas, "nota_universo": propia, "motivo": motivo}

    if valor.startswith(("/", "~", ".")):
        ruta = Path(os.path.expanduser(valor)).resolve()
        casan = [n for n in proyectos if n["carpeta"] and dentro(ruta, n["carpeta"])]
        if not casan:
            return None
        hondo = max(len(n["carpeta"].parts) for n in casan)  # la carpeta más específica
        casan = [n for n in casan if len(n["carpeta"].parts) == hondo]
        universos = sorted({n["universo"] for n in casan})
        if len(universos) > 1:
            print(f"Alcance ambiguo: {ruta} es de {', '.join(universos)}. Pásame el nombre.")
            sys.exit(2)
        return universo(universos[0], f"por la carpeta {ruta}")

    q = normalizar(valor)
    todos_u = sorted({n["universo"] for n in notas})
    vivos_u = sorted({n["universo"] for n in vivos})
    exactos = [u for u in todos_u if normalizar(u) == q]
    if exactos:
        return universo(exactos[0], "por nombre")
    exactos = [n for n in proyectos if q in (normalizar(n["proyecto"]), normalizar(n["nombre"]))]
    if exactos:
        return proyecto(exactos[0], "por nombre")

    patron = re.compile(r"\b" + re.escape(q))  # que empiece palabra: «ev» no casa con «revestidos»
    sub_u = {u for u in vivos_u if patron.search(normalizar(u))}
    sub_p = [n for n in vivos if patron.search(normalizar(n["proyecto"])) or patron.search(normalizar(n["nombre"]))]
    sueltos = [n for n in sub_p if n["universo"] not in sub_u]
    if len(sub_u) == 1 and not sueltos:
        return universo(sub_u.pop(), "por nombre")
    if not sub_u and len(sub_p) == 1:
        return proyecto(sub_p[0], "por nombre")
    if not sub_u and not sub_p:
        print(f"Ningún proyecto vivo se llama «{valor}». Universos: {', '.join(vivos_u)}")
    else:
        opciones = [f"{u} (universo)" for u in sorted(sub_u)] + [f"{n['proyecto']} (de {n['universo']})" for n in sueltos]
        print(f"Alcance ambiguo: «{valor}» puede ser {', '.join(opciones)}. Pásame el nombre exacto.")
    sys.exit(2)


def terminos(alcance):
    """Palabras para reconocer lo del proyecto en correo, Slack, calendario y Drive."""
    vistos, salida = set(), []
    for n in alcance["notas"]:
        crudos = [n["universo"], n["proyecto"], n["repo"].split("/")[1] if n["repo"] else ""]
        crudos += re.split(r"\s*[·,/]\s*", n["cliente"]) + re.split(r"\s*,\s*", n["buscar"])
        crudos += [n["carpeta"].name] if n["carpeta"] else []
        for t in crudos:
            t = t.strip()
            if t and t not in ("—", "-", "?") and t.casefold() not in vistos:
                vistos.add(t.casefold())
                salida.append(t)
    return salida


def imprimir_alcance(alcance):
    a = alcance
    print(f"# Alcance: {a['tipo']} {a['nombre']} ({a['motivo']})")
    print("Notas: " + ", ".join(f"{n['nombre']} ({n['estado']})" for n in a["notas"]))
    secciones = {}
    for n in a["notas"]:
        if n["estado"] == "cerrado":
            continue
        donde = {"plural": "Plural", "personal": "Personal"}.get(n["ambito"], n["ambito"] or "?")
        extra = " (pausado: sus tareas viven en la nota)" if n["estado"] == "pausado" else ""
        secciones.setdefault(donde, []).append(f"«{n['proyecto']}»{extra}")
    print("Todoist: " + (" · ".join(f"{p} › {', '.join(s)}" for p, s in secciones.items()) or "(ninguna sección)"))
    repos = []
    for n in a["notas"]:
        if n["carpeta"] or n["repo"]:
            fila = f"{str(n['carpeta']).replace(str(Path.home()), '~') if n['carpeta'] else '(sin carpeta)'}" \
                   + (f" ({n['repo']})" if n["repo"] else "")
            if fila not in repos:
                repos.append(fila)
    print("Repos: " + (", ".join(repos) or "(ninguno)"))
    print("Términos: " + ", ".join(terminos(a)))
    rutas, filtro = [], ("universo", a["nombre"]) if a["tipo"] == "universo" else ("proyecto", a["nombre"])
    for n in a["notas"]:
        if n["reuniones"] and n["reuniones"] not in rutas:
            rutas.append(n["reuniones"])
    u = a.get("nota_universo")
    if u and u["reuniones"] and (a["tipo"] == "universo" or not rutas) and u["reuniones"] not in rutas:
        rutas.append(u["reuniones"])
    print("Reuniones: " + (" · ".join(f"`{r}`" for r in rutas) + f" (filtrar por `{filtro[0]}: {filtro[1]}`)"
                           if rutas else "(sin ruta en las notas)"))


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
            txt = f"commits sin subir en {ramas}; el más viejo, {hace(dias)}"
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
            # un archivo borrado no tiene fecha: la carpeta que lo tenía cambió al borrarlo
            p = repo / c
            while not p.exists() and p != repo:
                p = p.parent
            try:
                mtimes.append(p.stat().st_mtime)
            except OSError:
                pass
        dias = dias_desde(min(mtimes)) if mtimes else None
        txt = f"{plural(len(cambios), 'cambio', 'cambios')} sin commit en `{rama}`"
        if dias is not None:
            txt += f"; el más viejo, {hace(dias)}"
        # los archivos nuevos suelen ser el trabajo de verdad (un módulo entero sin `git add`)
        if nuevos:
            muestra = ", ".join(f"`{n}`" for n in nuevos[:3]) + (" …" if len(nuevos) > 3 else "")
            txt += f" · {plural(len(nuevos), 'archivo nuevo', 'archivos nuevos')} sin seguir: {muestra}"
        (r["alto"] if dias is not None and dias > DIAS_OLVIDO else r["medio"]).append(txt)

    if (repo / ".vercel").is_dir() and email_vercel:
        local = git(repo, "config", "--local", "user.email")
        if local and local != email_vercel:
            r["alto"].append(f"repo de Vercel con user.email local {local}: sus commits no se desplegarían")

    stashes = (git(repo, "stash", "list", "--format=%cs") or "").split()
    if stashes:
        r["medio"].append(f"{len(stashes)} stash{'es' if len(stashes) > 1 else ''}; el más viejo, del {min(stashes)}")

    wt = git(repo, "worktree", "list", "--porcelain") or ""
    sucios, de_agentes = [], 0
    for ruta in [l[9:] for l in wt.splitlines() if l.startswith("worktree ")][1:]:
        n = len((git(ruta, "status", "--porcelain") or "").splitlines())
        if not n:
            continue
        # los que deja Claude Code al aislar un subagente: restos de una sesión, no trabajo en curso
        if "/.claude/worktrees/agent-" in ruta:
            de_agentes += 1
        else:
            sucios.append(f"`{Path(ruta).name}` ({n})")
    if sucios:
        r["medio"].append(f"{plural(len(sucios), 'worktree', 'worktrees')} con cambios sin commit: {', '.join(sucios)}")
    if de_agentes:
        r["info"].append(f"{plural(de_agentes, 'worktree', 'worktrees')} de subagentes (`.claude/worktrees/agent-*`) "
                         "con cambios sin commit: restos de sesiones de Claude Code")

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
              f"--since={desde}", "--format=%h|%cs|%ct|%s") or ""
    r["mios"] = [l.split("|", 3) for l in log.splitlines() if l.count("|") >= 3]

    # para el CI en GitHub
    r["slug"] = slug_de(repo)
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


def ref(item):
    return f"{item['repository']['nameWithOwner']}#{item['number']}"


def sin_ignorados(items, ignorados, slugs=None):
    """Saca los nulos, lo ignorado y, si hay alcance, lo de otros repos.
    Devuelve lo que queda y cuántos se ignoraron."""
    vivos = [i for i in items or [] if i]
    if slugs is not None:
        vivos = [i for i in vivos if i["repository"]["nameWithOwner"].lower() in slugs]
    quedan = [i for i in vivos if ref(i).lower() not in ignorados]
    return quedan, len(vivos) - len(quedan)


def seccion_github(con_actividad, prs_ignorados, slugs=None):
    print("\n## GitHub")
    if sh(["gh", "auth", "status"], timeout=15) is None:
        print("gh sin sesión o sin red: PRs, issues y CI sin revisar.")
        return
    limite = (date.today() - timedelta(days=DIAS_PR_QUIETO)).isoformat()
    prs = gh_buscar(Q_PRS, "is:pr is:open author:@me archived:false")
    print("### Tus PRs abiertos")
    vivos, n_ign = sin_ignorados(prs, prs_ignorados, slugs)
    quietos = [p for p in vivos if p["updatedAt"][:10] < limite]
    if prs is None:
        print("(no se pudo consultar)")
    elif not vivos:
        print("(ninguno)")
    for p in vivos:
        if p in quietos:
            continue
        nodos = p["commits"]["nodes"]
        ci = ((nodos[0]["commit"].get("statusCheckRollup") or {}).get("state") if nodos else None) or "sin CI"
        borrador = " [borrador]" if p["isDraft"] else ""
        print(f"- {ref(p)}{borrador} «{p['title']}» · CI: {ci}"
              f" · revisión: {p['reviewDecision'] or 'ninguna'} · {p['updatedAt'][:10]}")
    if quietos:
        print(f"- Sin movimiento hace más de {DIAS_PR_QUIETO} días: "
              + ", ".join(f"{ref(p)} ({p['updatedAt'][:10]})" for p in quietos))
    if n_ign:
        print(f"- ({plural(n_ign, 'PR ignorado', 'PRs ignorados')} en ignorar.txt)")
    for titulo, q in [("Te piden revisión", "is:pr is:open review-requested:@me archived:false"),
                      ("Issues asignados", "is:issue is:open assignee:@me archived:false")]:
        print(f"### {titulo}")
        items = gh_buscar(Q_ITEMS, q)
        vivos, n_ign = sin_ignorados(items, prs_ignorados, slugs)
        if items is None:
            print("(no se pudo consultar)")
        elif not vivos:
            print("(ninguno)")
        for i in vivos:
            de = f" de {i['author']['login']}" if i.get("author") else ""
            print(f"- {ref(i)} «{i['title']}»{de} · {i['updatedAt'][:10]}")
        if n_ign:
            print(f"- ({n_ign} en ignorar.txt)")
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


def nota_al_dia(n, dia, epoch):
    """`actualizado:` solo trae el día: si es el mismo del commit, decide la hora en que se guardó la nota."""
    if n["actualizado"] != dia:
        return n["actualizado"] > dia
    return n["guardada"] >= epoch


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
    ap.add_argument("--proyecto", default=None, help="nombre de un universo o proyecto, o una carpeta")
    ap.add_argument("--solo-alcance", action="store_true")
    ap.add_argument("--email-vercel", default=None,
                    help="autor que acepta Vercel; por defecto, el user.email global de git")
    a = ap.parse_args()

    raiz = Path(os.path.expanduser(a.raiz)).resolve()
    email_global = sh(["git", "config", "--global", "user.email"]) or ""
    email_vercel = a.email_vercel or email_global
    repos_ignorados, rutas_ignoradas, prs_ignorados = leer_ignorar()
    notas = leer_notas(a.notas)

    alcance = None
    if a.proyecto:
        if not notas:
            print("--proyecto necesita --notas (las notas dicen qué repos son de cada proyecto).")
            sys.exit(2)
        alcance = resolver_alcance(a.proyecto, notas)
        if alcance:
            imprimir_alcance(alcance)
        else:
            print(f"# Alcance: general (la carpeta {a.proyecto} no es de ningún proyecto)")
        if a.solo_alcance:
            return
        print()
    en_alcance = {id(n) for n in alcance["notas"]} if alcance else None

    resultados, ignorados = [], []
    for repo in buscar_repos(raiz):
        nombre = str(repo.relative_to(raiz))
        slug = slug_de(repo)
        suyas = notas_del_repo(repo, slug, notas)
        if en_alcance is not None and not any(id(n) in en_alcance for n in suyas):
            continue
        if nombre in repos_ignorados:
            ignorados.append(nombre)
            continue
        emails = sorted({e for e in (email_global, git(repo, "config", "user.email")) if e})
        r = analizar(repo, raiz, a.desde, emails, email_vercel, rutas_ignoradas)
        r["notas"] = suyas
        resultados.append(r)

    con_algo = [r for r in resultados if r["alto"] or r["medio"] or r["nuevos"]]
    print(f"# Repos · {datetime.now():%Y-%m-%d %H:%M} · actividad desde «{a.desde}»")
    print(f"{len(resultados) + len(ignorados)} repos"
          + (f" de {alcance['nombre']}" if alcance else f" en {a.raiz}")
          + f" · {len(con_algo)} con algo pendiente"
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
        h, fecha, _, asunto = r["mios"][0]
        print(f"- {r['nombre']}{etiqueta(r)}: {plural(len(r['mios']), 'commit', 'commits')}; "
              f"el último, {h} del {fecha} «{asunto}»")
    if not con_actividad:
        print("(sin commits tuyos en la ventana)")

    if notas:
        print("\n## Bitácora atrasada (commits más nuevos que la nota del proyecto)")
        atrasadas = []
        for r in con_actividad:
            epoch = max(int(ct) for _, _, ct, _ in r["mios"])
            dia = datetime.fromtimestamp(epoch).strftime("%Y-%m-%d")
            if r["notas"] and not any(nota_al_dia(n, dia, epoch) for n in r["notas"]):
                fechas = ", ".join(
                    f"«{n['nombre']}» {n['actualizado'] or 'sin fecha'}"
                    + (f" (guardada {datetime.fromtimestamp(n['guardada']):%H:%M})" if n["actualizado"] == dia else "")
                    for n in r["notas"])
                atrasadas.append(f"- {r['nombre']}: último commit {datetime.fromtimestamp(epoch):%Y-%m-%d %H:%M}; nota {fechas}")
            elif not r["notas"]:
                atrasadas.append(f"- {r['nombre']}: tiene commits tuyos y ninguna nota lo nombra en `carpeta:` ni en `repo:`")
        print("\n".join(atrasadas) or "(al día)")

    if a.gh:
        slugs = None
        if alcance:
            slugs = {n["repo"] for n in alcance["notas"] if n["repo"]} | {r["slug"].lower() for r in resultados if r["slug"]}
        seccion_github(con_actividad, prs_ignorados, slugs)


if __name__ == "__main__":
    main()
