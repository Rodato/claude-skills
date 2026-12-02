---
name: jornada
description: Cierre y arranque del día de trabajo de Daniel, mirando TODO lo suyo y no un solo repo. De noche ("cierro por hoy", "terminé por hoy", "buenas noches", "me voy a dormir", "wrap up", "qué hago mañana") revisa todos los repos de ~/Dev, Todoist, el calendario, el correo y Slack, avisa lo que puede perderse y deja máximo 3 prioridades para mañana marcadas con la etiqueta `foco` en Todoist, cada una con evidencia, primer paso y cómo saber que quedó lista. De mañana ("buenos días" a secas, "por dónde arranco", "qué hago hoy", "en qué iba") retoma esas 3 y las contrasta con lo que cambió en la noche. También con /jornada. Puede ser general o de un solo proyecto o universo: «/jornada Aly», «cierro Tranqui por hoy», o sola dentro del repo de un proyecto (ahí el alcance es su universo entero); «jornada general» vuelve a todo. No es para dejar la bitácora de un proyecto al terminar un trabajo (eso es `proyectos`) ni para listar todo lo pendiente ("qué tengo pendiente" también es `proyectos`).
---

# Jornada: cerrar el día y arrancar el siguiente

Un ritual de cierre: de noche se junta evidencia, se cierran los cabos sueltos y se eligen máximo tres prioridades; de mañana se retoman y se revisa si siguen en pie. Inspirada en `dream-queue` de [claude-code-templates](https://github.com/davila7/claude-code-templates) (Daniel Avila), adaptada a que el trabajo de Daniel cruza muchos repos, clientes, correo y Slack, y ya tiene un sistema de tareas.

## Dónde queda cada cosa

No se crea ningún archivo nuevo. Todo cae en lo que ya existe:

| Qué | Dónde |
|---|---|
| Las 3 prioridades | Todoist: etiqueta `foco` + un comentario «Foco AAAA-MM-DD» en cada una |
| Lo hecho hoy, decisiones, callejones sin salida | La nota del proyecto (`## Hecho`, `## Notas`), con la skill `proyectos` |
| Riesgos en los repos | Solo en el chat: `scripts/repos.py` los recalcula cada vez |

`LOCAL.md` (si existe, no se versiona) trae las rutas, IDs y el comando exacto para la máquina de Daniel. Leerlo primero.

## Alcance: general o de un proyecto

La jornada mira todo (general) o un solo proyecto. Se decide en este orden:

1. **Lo que dice Daniel**: «/jornada Aly», «cierro Aly por hoy» o «jornada de Tranqui» → ese proyecto; «jornada general» o «de todo» → general.
2. **La carpeta de la sesión**: si la sesión arrancó dentro del repo de un proyecto, el alcance es **su universo entero**. Por ejemplo, desde el repo del bot de Aly se revisa todo Aly: bot, panel, reportes y evals.
3. Si no, general.

Para resolverlo, antes que nada: `python3 <skill-dir>/scripts/repos.py --notas <vault> --proyecto "<nombre o carpeta>" --solo-alcance` (tarda menos de 1 s). Imprime las notas del alcance, sus secciones de Todoist, sus repos, los **términos** con que se reconoce lo suyo y la ruta de sus reuniones. El nombre puede ser:

- un universo: todas sus ramas vivas;
- una rama: «Aly dashboard», «apapachar»;
- un proyecto suelto.

Si el script dice «general», se sigue general. Si sale con código 2 (el nombre no existe o es ambiguo), esa es la única pregunta de la jornada, con las opciones que imprimió.

Qué cambia en la jornada de un proyecto:

- **Repos**: `repos.py` con `--proyecto` revisa solo los suyos y, en GitHub, solo sus PRs, revisiones e issues.
- **Todoist**: solo sus secciones. `find-sections` en el proyecto de Todoist que indica el alcance da el `sectionId` de cada una, y con él se hace `find-tasks`. Las búsquedas por fecha y por etiqueta son globales: se filtran por esas secciones.
- **Calendario, correo, Slack y Drive**: las mismas consultas de la noche. El alcance decide qué entra, no qué se consulta. Entra lo que nombra un término del alcance o a alguien que aparece en sus tareas, sus notas o sus reuniones. Lo dudoso queda fuera.
- **Reuniones**: las notas de Granola de la ruta del alcance, filtradas como dice el script, con fecha dentro de la ventana. Los acuerdos y lo que Daniel dijo que haría cuentan como evidencia.
- **Fuera de <alcance>**: una sola línea, sacada de las mismas consultas, con lo de otros proyectos que vence hasta mañana (o ya venció) y las reuniones de mañana, por nombre. Así un proyecto no tapa un incendio de otro. El resto de afuera queda para la jornada general.
- **Bitácora**: solo las notas del alcance.

## Reglas

- **Evidencia, no recuerdo.** Cada prioridad apunta a algo revisado hoy: un commit, un PR, un correo, un mensaje de Slack, un evento del calendario, una tarea de Todoist o algo que Daniel dijo en esta sesión (`(de la conversación)`). Lo que sale de la memoria sin volver a revisarlo se marca `(de memoria, sin revisar)` o se deja fuera.
- **Los repos solo se leen.** Nada de commit, push, stash, fetch, rebase ni borrar ramas durante la jornada. Un riesgo se reporta con el comando que lo arregla y **no se corre**: si Daniel dice que sí, se corre en la sesión; si lo va a correr él, va al portapapeles con `pbcopy`. Crear un repo remoto exige preguntar antes si va a Rodato o a Estudio-Plural.
- **Lo único que se escribe**: la etiqueta `foco` (en un proyecto, solo en las tareas de sus secciones) y sus comentarios, cerrar en Todoist lo que la evidencia ya resolvió, y la bitácora de los proyectos (vía `proyectos`). `foco` **no toca fecha ni prioridad**: en `proyectos` P1 significa fecha dura y las fechas salen solo de la evidencia.
- **Máximo tres** por jornada. El resto va a «Estacionado», con nombre, para que deje de ocupar la cabeza.
- **`foco` por alcance.** La jornada general pone y quita `foco` en todas las tareas, y quedan tres en total. La de un proyecto solo pone y quita `foco` en las tareas de sus secciones; las de otros proyectos no se tocan. Si con las de afuera quedan más de tres, decirlo en una línea («con las de afuera quedan 5 con foco»): la próxima jornada general las deja en tres.
- **Fechas absolutas** (`2026-12-01`, nunca «mañana» dentro de Todoist). Hora de Bogotá. Antes de las 05:00 la noche sigue siendo del día anterior y «mañana» es la fecha de hoy.
- **Corto.** La respuesta cabe en una pantalla. Máximo **una** pregunta por jornada, y solo si falta algo grande que no está en ningún lado (una fecha, una promesa a alguien). El «¿Las reparto?» de la mañana no cuenta.
- **Un saludo con un pedido no es una jornada.** «Buenos días, revisa X» es un pedido: se atiende X. La jornada corre cuando el saludo va solo o cuando Daniel pregunta por dónde arrancar.
- **Modo:** lo dicen sus palabras («cierro» → noche, «arranco» → mañana). Si no, la hora: desde las 15:00, noche; antes, mañana.

## Noche

### 1. Juntar evidencia

Todo en paralelo:

1. **Repos**: `python3 <skill-dir>/scripts/repos.py --desde "24 hours ago" --notas <vault> --gh`, más `--proyecto "<nombre>"` si es de un proyecto (comando exacto en `LOCAL.md`). Si el último «Foco» tiene más de un día, ampliar `--desde` hasta esa fecha. Imprime: riesgo **alto** (operaciones a medias, repos sin remoto, trabajo sin commit o sin subir de hace más de 7 días, commits que Vercel rechazaría), **medio** (en curso, stashes, worktrees con cambios), archivos nuevos sin seguir, la actividad de Daniel, la **bitácora atrasada** (commits más nuevos que la nota del proyecto) y GitHub (PRs propios, revisiones pedidas, issues, CI rojo en la rama principal).
2. **Todoist**: `find-tasks` con `labels: ["foco"]` (lo de anoche), `find-tasks-by-date` con `startDate: "today"`, `daysCount: 3` y `limit: 50` (vencidas y próximos 3 días) y `find-completed-tasks` de hoy con el `responsibleUser` de `LOCAL.md`.
3. **Calendario**: `list_events` de mañana y pasado, con `eventType: ["DEFAULT", "OUT_OF_OFFICE"]`, una vez por **cada** calendario de `LOCAL.md` (sin `calendarId` solo sale el principal). Si `LOCAL.md` dice que el principal trae bloques espejo de los otros, no contarlos dos veces: vale el evento original.
4. **Correo**, tres consultas. El pendiente se cierra por lo que se ve, no por recuerdo: Daniel manda borradores sin avisar.
   - **Quién espera**: `search_threads` con `newer_than:2d -in:sent -category:promotions -category:social` y `view: THREAD_VIEW_SUMMARY` (con el conector de Gmail, `category:primary` devuelve vacío aunque haya correo). No leer hilos enteros salvo que uno vaya a ser prioridad. Un hilo cuyo último mensaje es de Daniel no espera nada de él; para verlo, `get_thread` con `messageFormat: "MINIMAL"`.
   - **Qué salió**: `search_threads` con `in:sent newer_than:2d` y `view: THREAD_VIEW_SUMMARY`. Solo esto prueba que un correo se envió.
   - **Qué sigue en borrador**: `list_drafts` con `query: "newer_than:7d"` (trae destinatarios y fecha). Solo esto prueba que algo sigue en borrador; si no aparece en ninguna de las dos, se dice así.
5. **Slack**, dos consultas con `slack_search_public_and_private`, `filters: "after:<ayer>"` y `sort: "timestamp"`:
   - **DMs**: `channel_types: "im,mpim"`.
   - **Menciones en canales**: `channel_types: "public_channel,private_channel"` y `keywords: ["<@USUARIO>"]`, con el usuario de `LOCAL.md` (el ID entre `<@…>` es lo que encuentra las menciones).

   En las dos: alguien espera a Daniel si el último mensaje de la conversación o del hilo no es suyo. Lo que Daniel ya respondió sirve para «Ya resuelto».
6. **Drive**, dos consultas con `search_files`, `excludeContentSnippets: true` e `includeRichMetadata: true`:
   - **Le asignaron algo**: `query: "followUp = 'any'"`, `pageSize: 50`. Cuenta solo lo que tiene `lastCommentedTime` dentro de la ventana: el resto son asignaciones viejas que nadie cerró (hay de 2024).
   - **Qué se movió**: `query: "modifiedTime > '<ayer>T00:00:00-05:00'"`, `orderBy: "modifiedTime desc"`, `pageSize: 20`. Sirve para cerrar tareas de «enviar», «compartir» o «revisar el documento X».
7. **Reuniones** (solo en la jornada de un proyecto): ver «Alcance».
8. **Esta sesión**: qué se pidió, qué quedó hecho, qué se decidió y por qué, qué se intentó y falló (un callejón anotado le ahorra una hora a mañana) y qué dijo Daniel que iba a hacer.

### 2. Cerrar cabos

Cada hallazgo va en un solo grupo:

- **Riesgo esta noche**: lo alto del script. En el chat, primero, con su comando.
- **Alguien espera a Daniel**: correo o DM sin respuesta, revisión pedida, PR propio con CI rojo.
- **Fechas en 72 h**: tareas con fecha y reuniones del calendario que piden preparación. Si mañana hay un bloque «Fuera de la oficina», decirlo.
- **En curso**: lo que se movió hoy (commits, sesión) y se va a enfriar.
- **Importante, no urgente**: lo que sirve a la meta grande de un proyecto activo.
- **Ya resuelto**: tareas abiertas que la evidencia cierra (correo en `in:sent`, PR mergeado, DM o hilo respondido, documento compartido o comentario resuelto en Drive). Un borrador no cierra nada. Se cierran en Todoist (`complete-tasks`) y se dicen en una línea.
- **Estacionado**: el resto, con nombre.
- **Hecho hoy**: una línea por proyecto.

Una tarea vencida hace días no gana sola: o hay evidencia de hoy de que sigue viva, o va a Estacionado con la pregunta de si se cierra o se le cambia la fecha.

### 3. Elegir las tres

En este orden de precedencia:

1. Lo que **vence mañana o ya venció y sigue vivo**, incluidas las reuniones que piden preparación.
2. **Alguien bloqueado esperando a Daniel**: desbloquear a otro suele ganarle al trabajo propio.
3. Un **riesgo** que cuesta algo real mañana (un deploy, un entregable, trabajo de otra persona). Si no cuesta nada mañana, queda en «Riesgo» con su comando y Daniel decide.
4. **En curso**, con el contexto más fresco de hoy.
5. **Importante, no urgente**, para que no espere para siempre.

Empate: gana el primer paso más corto. Las tareas `esperando` no son foco salvo que la acción sea perseguir («escribirle a X»). Las `claude` sí: su primer paso es el pedido que Daniel me hace.

Para cada una:

- **Qué**: verbo + objeto, igual al título de la tarea («Responder la revisión del PR #42», no «lo del PR»).
- **Por qué ahora**: una frase, con la evidencia.
- **Primer paso**: algo de menos de 15 minutos que la arranca: el archivo que se abre, el comando, el mensaje que se responde, o la frase que me dice Daniel («corre los tests del exportador»). Es la línea más importante: convierte el plan en movimiento a las 8 a. m.
- **Listo cuando**: cómo se sabe que terminó.

Si una prioridad no existe en Todoist, crearla en su sección con las reglas de `proyectos`. Si nada merece ser prioridad, decirlo: «mañana está abierto» le gana a una tarea inventada.

### 4. Dejarlo en Todoist y en las notas

1. Si la etiqueta `foco` no existe, crearla (`add-labels`, color `red`).
2. Quitar `foco` de las que lo tenían y no siguen (en un proyecto, solo las de sus secciones), y ponérsela a las elegidas. `update-tasks` **reemplaza todas las etiquetas**: mandar las que ya tenía la tarea más (o menos) `foco`.
3. Un comentario en cada elegida (`add-comments`, `notifyUsers: ["none"]`). En la jornada de un proyecto, su nombre va después de «Foco» («Foco Aly 2026-12-01 …»):

   ```
   Foco 2026-12-01 (escrito 2026-11-30 22:10)
   Por qué ahora: …
   Primer paso: …
   Listo cuando: …
   ```

4. **Bitácora**: para cada proyecto con actividad hoy (la sección «Bitácora atrasada» del script, la sesión, lo cerrado en Todoist), hacer el cierre de `proyectos`: línea en `## Hecho`, decisiones y callejones en `## Notas` cuando valgan, `## En qué vamos`, `actualizado:`. Regenerar el tablero una sola vez al final.

### 5. Responder y parar

Así, nada más:

```
Jornada de <alcance> (<por qué: lo dijiste | la carpeta>; para todo, «jornada general»).
Riesgo esta noche:
- <repo>: <qué> → `<comando>` (no corrido)

Mañana (2026-12-01):
1. <Qué>. Primer paso: <…>
2. …
3. …

Estacionado: <corto, separado por comas>
Cerré en Todoist: <tarea> (<evidencia>)
Bitácora al día: <proyectos>; tablero regenerado.
Fuera de <alcance>: <lo que vence hasta mañana y las reuniones de mañana>
Jornada cerrada.
```

La primera línea y la de «Fuera de» van solo en la jornada de un proyecto. Omitir las líneas vacías. Si un riesgo o un PR viejo ya salió anoche y sigue igual, agregar «si es a propósito, lo paso a ignorar» (`~/.config/jornada/ignorar.txt`: un repo, una ruta de un repo o un PR `dueño/repo#N`; formato en el encabezado del script). Terminar siempre con «Jornada cerrada.» y no ofrecer arrancar nada ahora.

## Mañana

Primero se resuelve el alcance, como de noche.

1. Leer las tareas con `foco` y el último comentario «Foco …» de cada una (`find-comments`). En un proyecto, solo las de sus secciones. En la general, si hay más de tres (porque una jornada de proyecto agregó), quedarse con tres por la precedencia de la noche y quitarle `foco` al resto.
2. Correr el script con `--desde` en la hora del comentario («2026-11-30 22:10») y `--proyecto` si es de un proyecto, repetir las consultas de la noche (calendario de hoy en todos los calendarios; correo, enviados y borradores; DMs y menciones; Drive) desde esa hora, y mirar lo completado en Todoist desde anoche. Slack acepta la hora exacta (`after`, en Unix); Gmail y Drive van por fecha, así que lo anterior a la hora del comentario se descarta a mano.
3. Marcar cada prioridad: **sigue**, **ya está** (con la evidencia: se cierra en Todoist y se le quita `foco`) o **cambió** (qué cambió). Si algo nuevo le gana a una por la precedencia de arriba, entra y la otra sale; actualizar etiquetas y comentarios.
4. Responder:

   ```
   Hoy (2026-12-01):
   1. <Qué> (sigue | cambió: …). Primer paso: <…>
   2. …
   3. …
   Nuevo desde anoche: <solo si algo entró o salió>
   Fuera de <alcance>: <lo que vence hoy y las reuniones de hoy>
   Reparto: 1 → <sesión>, 2 → <sesión>; la 3 queda aquí. ¿Las reparto?
   ```

   En un proyecto, la primera línea es «Hoy en <alcance> (2026-12-01):» y lleva la de «Fuera de»; en la general, no. La línea de «Reparto» sale del paso 5.

   Sin más preguntas que la del reparto: que Daniel arranque.
5. **Repartir**: solo en la jornada general y solo si `LOCAL.md` trae los comandos de las sesiones por proyecto. Cada prioridad se manda a la sesión de su proyecto, para que un Claude la trabaje allá mientras esta sesión queda libre.
   - **Destino**: la sesión cuyo `universo` es el de la nota del proyecto (lista en `LOCAL.md`). Si no tiene sesión, queda aquí.
   - **Qué se reparte**: solo las prioridades cuyo primer paso es trabajo para Claude. Si es algo que solo hace Daniel (una llamada, firmar), queda aquí.
   - **Una sesión, un encargo**: dos prioridades de la misma sesión van juntas, en orden, porque dos Claude en el mismo repo se pisan.
   - **Antes de proponerlo**, mirar el estado de las sesiones (comando en `LOCAL.md`). Si el Claude de una sesión destino está trabajando (`working`), decirlo en la línea de «Reparto» y no abrir otro encima salvo que Daniel lo pida. Si el estado marca una cuenta equivocada (pasa tras reiniciar el Mac), decirlo en una línea.
   - **Con el «sí»**: abrir en cada sesión una pestaña «Foco <n>» con un encargo que una sesión sin contexto pueda arrancar:

     ```
     Prioridad de hoy (jornada 2026-12-01): <Qué>.
     Tarea en Todoist: «<título>» (sección «<sección>»). Su último comentario «Foco …» trae por qué ahora, el primer paso y cuándo queda lista: leelo primero.
     Primer paso: <…>
     Entrá por la nota del proyecto como siempre. Al terminar, dejá la bitácora con `proyectos` y cerrá o comentá la tarea en Todoist.
     ```

     Responder una línea por sesión con dónde quedó cada una. Lo que pase allá se sigue allá: si Daniel pregunta cómo va, se mira el estado.

Si no hay ninguna tarea con `foco` (en el alcance), decirlo en una línea y hacer la noche en versión corta (pasos 1 a 4, ventana de 24 h) para dejar las tres de hoy.

## Antes de cerrar, revisar

- ¿Una sesión nueva, sin memoria de hoy, podría arrancar la prioridad 1 solo con la tarea y su comentario?
- ¿Cada prioridad tiene evidencia y un primer paso de menos de 15 minutos?
- ¿Hay algo presentado como hecho que es una suposición? Marcarlo o quitarlo.
- ¿Se tocó algo en un repo? Deshacerlo.
