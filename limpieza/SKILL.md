---
name: limpieza
description: Limpieza al cerrar una sesión de trabajo con Claude. Manda a la Papelera lo que la sesión dejó y ya no sirve (scratchpad, descargas que ya se usaron, fotos o documentos que ya se mandaron o se subieron a Drive, audios y transcripciones que solo servían para saber qué se dijo, conversiones intermedias, venvs y paquetes de prueba) y para los servidores que quedaron corriendo. Cada borrado lleva evidencia: o es basura que se rehace sola, o hay una copia verificada en otra parte. Lo que es la única copia no se borra sin un sí. Úsala cuando Daniel diga "limpiemos", "hagamos aseo", "borrá lo que sobra", "limpiá lo de esta sesión", "cierro la sesión", o con /limpieza. Con "limpieza general", "a fondo" o "liberá espacio" revisa además Descargas, Escritorio, scratchpads viejos, node_modules/.venv/.next de ~/Dev y las cachés de paquetes. No es el cierre del día (eso es `jornada`) ni la bitácora del proyecto (eso es `proyectos`).
---

# Limpieza: que la sesión no deje basura

Una sesión deja rastros: pantallazos de verificación, el audio que se bajó para transcribirlo y su transcripción, el adjunto que se descargó para leerlo, el PDF que ya se subió a Drive, el venv de una prueba, el `next dev` que sigue corriendo. Nada de eso hace falta después, ocupa disco y deja datos personales regados. Esta skill los encuentra, prueba que se pueden borrar y los manda a la Papelera.

`LOCAL.md` (si existe, no se versiona) trae lo propio de esta máquina: el remoto de Drive, la carpeta de proyectos, qué está cerrado y qué datos son sensibles. Leerlo primero.

## Las cuatro clases

Todo lo que encuentra el inventario cae en una sola clase. Ante la duda, es **original**.

| Clase | Qué es | Qué se hace |
|---|---|---|
| **Basura** | Se rehace solo o era un paso intermedio: el scratchpad, conversiones (el `.wav` sacado de un `.ogg`, frames, pantallazos de verificación), builds (`.next`, `__pycache__`), venvs y `node_modules` de pruebas, servidores de desarrollo. | Papelera sin preguntar. |
| **Copia** | El original vive en otra parte y está **verificado**: adjunto bajado de Gmail (el correo sigue ahí), archivo bajado de Drive o de una URL, lo que se subió a Drive (el inventario lo compara con rclone), lo que se mandó por Slack o por correo (está en enviados o en un borrador). | Papelera sin preguntar, diciendo dónde queda la copia. |
| **Ya usado** | Servía para saber algo y ya se supo: la transcripción y el audio bajado para hacerla, una tabla de prueba, la respuesta de Codex. | Papelera si lo que importaba ya quedó en la conversación, en la nota del proyecto o en un entregable. Si no, primero se asienta con `proyectos`. |
| **Original** | La única copia: grabaciones y fotos de Daniel, entregables que no han salido, datos que no se pueden volver a bajar, trabajo sin commit, carpetas que parecen un proyecto, venvs sin manifiesto. | No se toca sin un sí. Se ofrece subirlo a Drive antes. |

«Mandado a Daniel» (SendUserFile) solo cuenta como copia para pantallazos y vistas previas. Un entregable que Daniel tiene en el celular puede ser la única copia en el computador: preguntar.

## Lo que nunca se toca

- Lo que **ya existía** antes de la sesión. En modo sesión solo cuenta lo que *nació* durante la sesión (fecha de creación, no de modificación); el script ya filtra así.
- Lo que está **en git**. Lo nuevo sin commit dentro de un repo es trabajo, salvo intermedios obvios (pantallazos, logs) o lo que ignora `.gitignore` y creó la sesión.
- **Secretos y configuración**: `.env*`, llaves, credenciales, `LOCAL.md`, `~/.ssh`, `~/.config`, `~/.claude*`.
- **Modelos** (`~/.cache/whisper`, `~/.cache/huggingface`, runtimes de Codex): volver a bajarlos exige preguntar antes.
- **iCloud y los vaults de Obsidian** (`~/Library/Mobile Documents`) y los transcripts de las sesiones.
- **Bases de datos locales** (`.sqlite`, `.db`) y datos de programas con PII: preguntar.
- **Lo de otras sesiones o de Daniel**: lo que el inventario marca «sin rastro en la conversación», los scratchpads activos (menos de 6 h) y los procesos marcados «¿otra sesión?». Nunca otras sesiones de Claude, Codex o Kimi.
- **La Papelera no se vacía**: eso lo decide Daniel.

## Cómo se borra

- **Archivos y carpetas**: `trash <ruta> [<ruta>…]` (`/usr/bin/trash`, viene con macOS 15 o más nuevo). Van a la Papelera y se recuperan desde Finder con «Devolver». Nunca `rm` sobre archivos de Daniel.
- **Dependencias y builds que se rehacen** (`node_modules`, `.venv`, `.next` con lockfile o manifiesto): `rm -rf`. En la Papelera no liberarían espacio, y se reconstruyen con `npm ci`, `bun install`, `uv sync` o `pip install -r`. Sin manifiesto son originales.
- **Cachés de paquetes**: con su propio comando, que el inventario imprime (`npm cache clean --force`, `pnpm store prune`, `brew cleanup --prune=all`…).
- **Procesos**: `kill <pid>` (sin `-9` a la primera), solo los que el inventario marca «de esta sesión» y ya no se usan.
- **Instalaciones globales** (`brew install`, `npm -g`, `pip --user`): solo con un sí, porque otra cosa puede depender de ellas.
- **Siempre rutas absolutas escritas completas**, entre comillas, nunca `$VAR/…`: Claude Code bloquea `rm` con variables porque una vacía lo vuelve `rm -rf /`, y con `trash` el riesgo es el mismo.

## Modo sesión (por defecto)

1. **Inventario**:

   ```bash
   python3 <skill-dir>/scripts/inventario.py sesion --scratchpad <scratchpad de esta sesión>
   ```

   El scratchpad sale en el system prompt; la sesión, de `$CLAUDE_CODE_SESSION_ID`. Si esta sesión arrancó con `/clear` y todavía no ha hecho nada más que la limpieza, el script incluye solo la sesión anterior de la cadena (`--cadena si|no` para forzarlo). Verificar las subidas a Drive con rclone tarda unos 30 s; `--sin-drive` las salta.

   Imprime el scratchpad (con los documentos y medios que tiene adentro), lo que nació en la sesión y la conversación nombra (tamaño, tipo, estado en git y evidencia), lo que nació sin rastro, los procesos que arrancaron durante la sesión y las instalaciones fuera de un entorno.

2. **Clasificar** cada ítem en las cuatro clases. La evidencia del script es una pista y el recuerdo de la sesión manda: lo que la sesión no recuerda haber creado no se toca. La atribución viene en tres grados: «la sesión lo usó» (fuerte), «salió en una salida» (la sesión lo vio, quizá no lo creó) y «coincide el nombre» (débil). Las notas «trae archivos anteriores a la sesión» y «parece un proyecto» lo vuelven original.

   Para que algo cuente como **copia** hay que verla:
   - Drive: el ✔ del inventario. Con ✗ o «no pude verificar», es original.
   - Correo: `search_threads` con `in:sent filename:<nombre>`, o `list_drafts`.
   - Slack: el resultado de la subida en la conversación.
   - Descargas: la conversación muestra de dónde salió (el mensaje de Gmail, la URL, el archivo de Drive).

3. **Borrar** la basura, las copias y lo ya usado con `trash`, en una sola tanda. Parar los procesos de la sesión que ya no se usan.

4. **Responder** en una pantalla, sin haber preguntado antes de lo anterior:

   ```
   A la Papelera (12 · 340 MB)
   - scratchpad: pantallazos de verificación y el audio convertido
   - informe_borrador.pdf y .docx: en Drive, mismo tamaño
   - next dev en :3000 (pid 1234): parado

   Se queda
   - generar.js: código sin commit en el repo

   ¿Lo borro?
   - entrevista.m4a (65 MB): es la única copia; ¿lo subo a Drive antes?
   ```

   Máximo una pregunta, y solo por lo original. Si no hay nada que limpiar, una línea.

## Modo general («limpieza general», «a fondo», «liberá espacio»)

1. **Inventario**:

   ```bash
   python3 <skill-dir>/scripts/inventario.py general --scratchpad <scratchpad de esta sesión>
   ```

   Tarda unos 25 s: busca cada elemento de Descargas y Escritorio en los transcripts de los últimos 30 días (`--dias`) para saber si alguna sesión lo subió, lo mandó o lo bajó. `--dev` cambia la carpeta de proyectos (por defecto `~/Dev`).

2. **Armar un plan** con tamaños, de mayor a menor ahorro:
   - **Cachés de paquetes**: basura. Playwright: solo los navegadores de versiones que ya ningún proyecto usa.
   - **Dependencias y builds** de repos sin commits en 30 días o de proyectos cerrados (memoria, vault): basura si se rehacen. En los repos activos, solo los `.next`. Los worktrees viejos de `.claude/worktrees` se ofrecen enteros con `git worktree remove`, y solo si no tienen cambios sin commit.
   - **Scratchpads quietos** (más de 6 h): basura. Si adentro hay documentos personales (cédulas, registros civiles, declaraciones), borrarlos es lo bueno: son copias regadas en `/tmp`.
   - **Descargas y Escritorio**: copia o basura solo con evidencia (subido, mandado, instalador ya instalado, `.zip` ya extraído). Lo que dice «sin rastro en sesiones» es de Daniel: original.
   - **Archivos grandes** en `~/Dev` fuera de git: datos crudos que se pueden volver a bajar son copia solo si el script que los baja está en el repo; si no, originales.
   - **venvs con Python 3.9**: ofrecer rehacerlos con el Python de Homebrew.

3. **Aquí sí se pregunta antes**, porque no es lo de la sesión: una sola pregunta con el plan y el total («¿Le doy? Libera unos 6 GB»). Daniel puede sacar ítems.

4. **Ejecutar y reportar** cuánto se liberó (`df -h /System/Volumes/Data` antes y después; lo que va a la Papelera se libera al vaciarla) y qué quedó y por qué.

## Al final

- Nada de commits, push ni notas, salvo lo que pida la clase «ya usado».
- Si algo se fue por error: Finder → Papelera → «Devolver». Lo que salió con `rm -rf` (dependencias y builds) se rehace con su manifiesto.
