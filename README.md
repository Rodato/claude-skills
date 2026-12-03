# claude-skills

Skills personales para [Claude Code](https://claude.com/claude-code) — recetas y flujos que reuso en mis proyectos.

Cada carpeta es una skill: un `SKILL.md` (con frontmatter `name` + `description`) más archivos de apoyo (`templates/`, `references/`). Se instalan copiándolas a `~/.claude/skills/` y se invocan con `/<nombre>`.

## Skills

- **[`adversarial/`](./adversarial)** — Loop de revisión adversarial *cross-vendor*. Después de construir un cambio, dispara agentes de coding de otros labs (OpenAI **Codex** + Moonshot **Kimi**) en modo headless a "romperlo", arbitra sus hallazgos contra el código real (verifica, deduplica, descarta falsos positivos), los presenta para aprobación, y arregla + re-testea. La diversidad de proveedor caza bugs que una revisión de la misma familia se pierde. Requiere los CLIs `codex` y `kimi` instalados y autenticados.
- **[`bot-dashboard/`](./bot-dashboard)** — Receta y convenciones para dashboards de monitoreo de bots de WhatsApp sobre Supabase/Postgres con Streamlit: capa de datos, factory de charts, KPIs, estilo y gotchas.
- **[`escucha-social/`](./escucha-social)** — Receta para escuchas sociales en X que terminan en un `.docx` defendible: diseño de keywords con anclaje por país, captura por ventanas vía Apify, clasificación LLM sobre taxonomía cerrada, y un reporte que separa **lo medido** de **la lectura**, declara su propia cobertura y desglosa las cifras gruesas antes de que alguien las cite. Trae los módulos genéricos ya portables (`_common.py`, `cobertura.py`, helpers de docx, gráficas a 300 dpi).
- **[`jornada/`](./jornada)**: cierre y arranque del día. De noche revisa todos los repos de una carpeta (lo que no tiene commit, lo que no se ha subido, stashes, worktrees, PRs y CI), además de Todoist, el calendario, el correo y Slack. Deja máximo 3 prioridades para mañana, cada una con evidencia, primer paso y cómo saber que quedó lista. De mañana las retoma y las contrasta con lo que cambió. Inspirada en `dream-queue` de [claude-code-templates](https://github.com/davila7/claude-code-templates), pero sin archivos por repo: el plan queda en Todoist. Trae `scripts/repos.py`, que solo lee.
- **[`limpieza/`](./limpieza)**: limpieza al cerrar una sesión. Encuentra lo que la sesión dejó (scratchpad, descargas, audios y transcripciones, conversiones, venvs de prueba, servidores corriendo), separa la basura y las copias verificadas (lo subido a Drive se compara con rclone) de lo que es la única copia, y manda a la Papelera solo lo primero. Solo cuenta lo que *nació* durante la sesión, nunca lo que ya existía. Con «limpieza general» revisa además Descargas, scratchpads viejos, dependencias de proyectos quietos y cachés de paquetes. Trae `scripts/inventario.py`, que solo lee.
- **[`rendimiento-web/`](./rendimiento-web)** — Auditoría de rendimiento web (sobre todo Next.js en Vercel) que mide antes de tocar, compara bytes de producción contra el build local en el navegador real, mira lado a lado antes de cambiar un formato de imagen o fuente, y entrega un informe que dice también qué se revisó y **no** se tocó, y por qué. Trae scripts para pesar una página (JS, CSS, fuentes, precargas y caché), medirla dentro de Chrome y comparar WebP contra AVIF como los codifica Next.

## Instalación

```bash
git clone https://github.com/Rodato/claude-skills.git
cp -r claude-skills/adversarial ~/.claude/skills/
# luego: /adversarial en Claude Code
```

---
Daniel Otero · [danielotero.dev](https://danielotero.dev)
