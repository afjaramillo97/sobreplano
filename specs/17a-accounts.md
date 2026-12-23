# SPEC 17a — Cuentas: ingreso sin contraseña, "Mi cuenta" y cupo del asesor

> **Estado:** implementado (2026-12-23; encendido y revisado en producción, PR #90 y PR de cierre. Quince de los dieciséis criterios: falta repetir en un Android la cuenta de Gmail con código)
> **Depende de:** SPEC 12, SPEC 15b, SPEC 16
> **Fecha:** 2026-12-22
> **Objetivo:** Que una persona pueda crear su cuenta en menos de un minuto, con Google o con un código de 6 dígitos a cualquier correo, sin contraseña; que vea, descargue y borre lo que Sobreplano guarda de ella; y que el asesor dé más preguntas a quien tiene cuenta, sin cerrar nada de lo que hoy es público.

El SPEC 17 va en dos partes. Esta es la base. El **17b** (seguir proyectos, búsquedas guardadas, alertas y datos sincronizados) es la razón principal para registrarse y se escribe contra las tablas y la sesión de este.

## Por qué existe este spec

- Quien compra sobre planos decide en meses, y hoy Sobreplano no puede avisarle nada: no sabe a quién.
- El asesor cuesta dinero y todos tienen el mismo límite: 30 preguntas al día por IP (`settings.py:72`) y 0,20 USD al día para todo el sitio (`settings.py:29`).
- La investigación (`claude/Registro perfil y personalización de usuarios.md`, `claude/Correo autorización y leads compartidos.md` y la estrategia del 22 dic) concluye lo mismo que hacen Zillow, Redfin y Finca Raíz: **mirar es libre; se pide cuenta para guardar, avisar o usar más**.

### Qué se puede hacer

| Sin cuenta, como hoy | Con cuenta |
| --- | --- |
| Buscar, mapa, fichas, precios e histórico | Lo mismo |
| Calculadora, comparación, `/normas/` | Lo mismo |
| Ir a la constructora, WhatsApp, recorridos | Lo mismo |
| **10** preguntas al asesor al día por conexión | **30** preguntas al día por cuenta, y prioridad cuando el presupuesto del día se acaba |
| Perfil de subsidio en el navegador | Lo mismo (guardarlo en la cuenta llega en el 17b) |

**Regla del producto:** nunca un muro al entrar, nunca una ventana que se abre sola y nunca una respuesta ya escrita que se oculta. La invitación aparece antes de pedir algo, no después de haberlo recibido.

## Alcance

**Entra:**

- ingreso y registro en una sola ventana, con Google y con código por correo;
- `accounts`, la autorización `account` v1 y la política v3;
- `/cuenta/`: nombre, permisos, descargar mis datos, cerrar sesión, borrar mi cuenta;
- verificación del token en la API y `/me`;
- cupo del asesor por cuenta, reserva del presupuesto y aviso antes de la pregunta que pasa del cupo;
- totales diarios de invitaciones y de cuentas creadas, sin identificar a nadie.

**Fuera:**

- Seguir proyectos, búsquedas, alertas, notas y sincronización: SPEC 17b.
- Contraseñas, enlaces mágicos, Apple, Facebook, Microsoft, SMS, WhatsApp y passkeys.
- One Tap de Google: es una ventana que se abre sola y haría que cada visita llamara a Google.
- Cambiar el correo de la cuenta. Por ahora: crear otra y borrar la anterior.
- Ligar las conversaciones del asesor a la cuenta: siguen anónimas y se borran a los 7 días.
- Contacto con constructoras (SPEC 20) y personalización (SPEC 18).
- Borrar cuentas inactivas: la primera cumpliría 24 meses en 2029. Va a `docs/backlog.md`.

## Contexto del código

- `web/worker/bridge.ts:37`: el Worker reenvía solo `content-type` y `accept`; `:57`: solo deja pasar GET, HEAD y cuatro POST; `:176`: todo POST que no sea `/events` exige Turnstile.
- `src/sobreplano/interface/api/rate_limit.py:107`: `RateLimiter.check` identifica al cliente por el HMAC de su IP. `:169`: `limit_advisor`.
- `src/sobreplano/application/ask_advisor.py:45`: un solo tope de presupuesto para todos.
- `src/sobreplano/interface/api/routes/advisor.py:179`: `check_advisor_turn` corre **después** de contar la petición, así que un 404, 409 o 503 hoy gasta una pregunta.
- `src/sobreplano/domain/consent.py:32`: `SubjectKind` solo tiene `anon`, con la nota "an account from SPEC 17".
- `src/sobreplano/infrastructure/db/consent_repository.py:78`: `latest` busca por `subject_ref` y finalidad **sin mirar `subject_kind`**, y `routes/consents.py:28` acepta cualquier `purpose_code`. Con cuentas, alguien que conociera el id de otra persona podría registrar un evento a su nombre: se cierra aquí.
- `web/src/lib/advisor/labels.ts:147`: el contador aparece con 10 preguntas o menos; `:101`: el texto del límite diario.
- `web/src/pages/asesor/index.astro`: el CSP de Turnstile se agrega solo en esa página.
- `supabase/config.toml`: `otp_expiry = 3600`, sin plantillas ni Google; `enable_manual_linking = false`, que se queda así.
- `migrations/env.py:26`: Alembic compara solo el esquema `public`.
- `infra/ses.tf`: el usuario SMTP existente solo puede enviar como `datos@`.
- El API público de Supabase está cerrado (RLS sin políticas y sin permisos, `test_supabase_api_closed.py`). **Se queda cerrado:** el navegador habla con Supabase solo para ingresar, y todo lo demás pasa por FastAPI.

## Diseño

### La ventana de ingreso

**El aspecto viene del kit Estatery** (*Login* y *Sign Up*). **De Airbnb viene solo el comportamiento:** una sola ventana para ingresar y registrarse, sin contraseña, sobre la página donde está la persona; al terminar la deja ahí con lo que quería hacer. La sección "Diseño visual" dice qué se toma del kit y qué cambia.

> **Ingresar o crear cuenta**
>
> *(línea del motivo, si lo hay)*
>
> Correo electrónico `________________`
> [ Continuar ]
> [ G Continuar con Google ]
>
> Usaremos tu correo solo para enviarte el código de ingreso. [Política de datos]

> **Revisa tu correo**
>
> Escribe el código de 6 dígitos que enviamos a **ana@hotmail.com**. Vence en 10 minutos.
>
> `______`
> [ Continuar ]
>
> ¿No te llegó? Revisa spam o promociones. **Reenviar código** (en 0:59) · **Cambiar correo**

Solo si la cuenta es nueva:

> **Termina de crear tu cuenta**
>
> ¿Cómo te llamamos? `________________` *(con Google, viene escrito el primer nombre)*
>
> *(aviso `legal/notices/account/v1.es.md`, con sus dos casillas sin marcar)*
>
> [ Crear mi cuenta ]
>
> Al crearla aceptas los [Términos de uso].

| Caso | Texto |
| --- | --- |
| Código errado o vencido (el mismo) | El código no es válido o ya venció. Pide uno nuevo. |
| Demasiados intentos | Pediste varios códigos. Espera {n} segundos y vuelve a intentar. |
| Sin conexión o Supabase caído | No pudimos continuar. Revisa tu conexión y vuelve a intentar. |
| Turnstile no pasa | No pudimos comprobar que eres una persona. Vuelve a intentar. |
| Google cerrado o cancelado | *(sin mensaje; la ventana sigue abierta)* |

Reglas:

- **No revela si un correo tiene cuenta:** la pantalla 2 es la misma siempre.
- El código es un solo campo `type="text"`, `inputmode="numeric"`, `autocomplete="one-time-code"`, que acepta pegar y envía solo al sexto dígito.
- **La autorización va aparte de los términos**, sin casillas marcadas, como en el 15b.
- Quien cierra en la pantalla 3 no tiene cuenta: la API lo trata como anónimo y su registro se borra esa noche.
- **Navegadores dentro de apps** (Instagram, Facebook, TikTok): Google bloquea ahí su ingreso, así que el botón no se muestra y queda el código por correo.
- Accesibilidad: el foco entra a la ventana y vuelve a quien la abrió, Escape cierra, errores con `role="alert"`, pruebas de axe.

### Diseño visual

Rige `web/DESIGN.md`: **donde el kit decide, manda el kit**, y solo se cambia lo necesario. Pantallas de referencia, en `Image Screens/Web` y `/Mobile` del kit de Andrés (fuera del repo, por la licencia de UI8):

| Pieza | Pantalla del kit | Se toma | Se cambia y por qué |
| --- | --- | --- | --- |
| Pantallas 1 a 3 | *Login*, *Sign Up* | Título y subtítulo, etiqueta sobre el campo, campo lavanda de 48 px, botón principal a todo el ancho y Google blanco con borde justo debajo, sin separador | Ventana y no página completa, para no perder el contexto. Sin contraseña, "Forgot password" ni "I am a property manager". Una sola puerta en vez de *Login* y *Sign Up*. Sin la tarjeta de inmueble de la derecha, que sería contenido inventado |
| Contenedor | El kit no trae ventanas modales | — | La ventana centrada que el sitio ya usa para el plano: radio 16 y `shadow-float`, pero con el fondo de `ui/sheet.tsx` (`bg-night` al 40 %), para que la página siga a la vista. 448 px de ancho con 48 de margen, así la columna mide 352, como la del kit |
| En el celular | *Login [iPhone X]* | Pantalla completa, título centrado, 24 px a los lados | Botón de cerrar donde el kit pone el menú |
| Cabecera sin sesión | *Landing Page*, *Search Result (Map v2)* | "Login", botón `outline` de 48 px a la izquierda del principal | El principal sigue siendo "Ver proyectos", no "Sign up": la invitación es discreta |
| Cabecera con sesión | *Settings*, *Dashboard Renter* | Caja blanca con borde, círculo morado con la inicial, nombre y flecha; en el celular, solo círculo y flecha | Sin campana: no hay notificaciones dentro del sitio |
| `/cuenta/` | *Settings - Profile*, *Settings - My Account* | Fondo lavanda; tarjeta blanca con secciones separadas por líneas; pestañas a la izquierda con barra morada, y en el celular pestañas subrayadas (`tabs`, variante `line`) | Dos pestañas: "Mi cuenta" y "Permisos y datos" |
| "Mi cuenta" | *Settings - My Account* | Correo, *Linked Accounts* → "Cómo ingresas", y *Delete Account* con botón rojo de borde | Correo y método solo de lectura. Sin contraseña ni verificación en dos pasos. El nombre con "Guardar cambios"; sin avatar para subir, teléfono ni reseñas: no pedimos esos datos |
| "Permisos y datos" | No existe en el kit | Las mismas secciones de la tarjeta | Cada permiso con su fecha y versión, "Descargar mis datos" y "Retirar" |
| Invitación del asesor | *Message* | La caja blanca de los errores del asesor | Botón principal y uno `soft` |

Tres límites que ya puso el sitio y que aquí también rigen:

- **La ventana es un `<dialog>` nativo**, como `ui/sheet.tsx` y el plano. Radix Dialog inyecta un `<style>` que el CSP bloquea. El foco, Escape y el fondo inerte vienen incluidos.
- **El botón de Google lleva el icono original de cuatro colores** _(Andrés, 22 dic)_. Lo dibuja Google en un iframe (`renderButton`), así que el icono es siempre el oficial: nunca se redibuja, se recolorea ni se guarda en el repo. Por lo mismo el botón no se puede igualar del todo al del kit: se usa `type: standard`, `theme: outline`, `size: large`, `shape: rectangular`, `logo_alignment: center`, texto "Continuar con Google", en español y del ancho máximo que permita. Con un solo proveedor, el botón con texto se entiende mejor que el cuadrado con solo el icono de Airbnb. Queda como excepción conocida en `web/DESIGN.md`.
- Los iconos nuevos (usuario, salir, papelera, según los que use el diseño) salen de `web/kit` con su dibujo propio de respaldo.

**Aprobación antes de programar:** la maqueta está en https://claude.ai/artifact/7CaoyhtunKjvB9etwZuMdk (fila "Con el kit"; la otra fila es solo para comparar). Andrés la aprueba, o pide cambios, antes del paso 8. El aviso legal se ve en una caja con desplazamiento de al menos 270 px de alto en el celular, con foco por teclado.

**Enmiendas del paso 8** _(23 dic)_:

- Con sesión, el control de usuario reemplaza también a "Ver proyectos", como en la maqueta de `/cuenta/`. En celulares de menos de 360 px queda solo el círculo: con la flecha, la cabecera se salía de la pantalla.
- Un clic fuera de la ventana no la cierra (sí Escape y el botón): se perdería lo escrito.
- Mientras llega el iframe de Google, su dibujo provisional queda invisible: el CSP le bloquea los estilos y el logo crece hasta llenar el botón.
- Con cuenta, si la sesión se cerró y no se puede renovar, el asesor lo dice y ofrece "Ingresar"; la pregunta queda en el cuadro. No la envía como anónima.
- "Descargar" y "Borrar" con un ingreso de más de 15 minutos abren la misma ventana, que pide un código nuevo al correo de la cuenta, sin Google.
- La conversación del asesor recibe el foco del teclado: con la invitación debajo, un hilo de solo texto no se podía desplazar sin ratón.
- La CI construye el sitio con cuentas encendidas y valores de nadie; apagadas, las cubre `accounts-csp.test.ts`.

**Enmiendas del cierre** _(tras las pruebas en producción, 23 dic)_:

- Mientras llega el botón de Google se ve un bloque lavanda quieto de su tamaño (`ui/skeleton.tsx`): el hueco vacío parecía un error. El código de Google se sigue pidiendo solo al abrir la ventana.
- "Cómo ingresas" nombra siempre el código: a una cuenta creada con Google, Supabase no le anota esa forma, pero también sirve.
- En Safari, Google pone sobre el iframe una capa que recibe el toque, y la regla que esconde el dibujo provisional la escondía también: en iPhone el botón no hacía nada. Ahora solo se esconde lo que no va después de un iframe.
- Quien borra su cuenta y crea otra sin recargar `/cuenta/` ve la nueva, no "Borramos tu cuenta".

### Dónde se invita

| Motivo (`reason`) | Dónde | Línea de la ventana |
| --- | --- | --- |
| `header` | "Ingresar" en la cabecera y en el menú del celular | — |
| `advisor_quota` | Bajo la última respuesta, al quedar en cero | Con tu cuenta gratis tienes 30 preguntas al día. |
| `advisor_budget` | Cuando se acaba la parte del presupuesto sin cuenta | Con tu cuenta todavía puedes preguntarle hoy. |

Con sesión, "Ingresar" pasa a ser el control de usuario del kit (círculo con la inicial, nombre y flecha), que abre un menú con "Mi cuenta" y "Cerrar sesión". La cabecera es HTML estático: un script pequeño mira si hay sesión guardada, y **la biblioteca de Supabase, la de Google y Turnstile se cargan solo al abrir la ventana**.

### El cupo del asesor

| | Sin cuenta | Con cuenta |
| --- | --- | --- |
| Quién se cuenta | HMAC de la IP (como hoy) | HMAC del id de la cuenta |
| Por minuto | 5 | 5 |
| Por día (Bogotá) | **10** | **30** |
| Presupuesto del día | hasta 0,12 USD gastados en total | hasta 0,20 USD |

- **La reserva:** a unos 0,0007 USD por mensaje (`docs/advisor.md`), 0,20 USD son unas 280 preguntas. Sin reserva, un día de mucho tráfico anónimo dejaría sin asesor a quien se registró para tenerlo. Con el gasto total en 0,12 USD el asesor deja de responder a quien no tiene cuenta, y el resto queda para las cuentas.
- **Solo cuenta la pregunta respondida.** Si el turno termina en 404, 409, 503 o `error`, el cupo del día se devuelve (el del minuto no, para que no sirva de atajo). Con 10 al día, cobrar un fallo nuestro no es aceptable.
- **El contador** aparece con 3 o menos: "Te quedan 3 preguntas hoy".
- **Al usar la décima**, la respuesta sale completa y debajo aparece, antes de que la persona escriba otra:

> **Llegaste a las 10 preguntas gratis de hoy desde esta conexión.**
> Crea tu cuenta gratis y sigue ahora: 30 preguntas al día.
> [ Crear cuenta o ingresar ]  [ Seguir con la búsqueda ]

- "Desde esta conexión" es literal: en una casa o en un operador móvil varias personas comparten IP, y el texto no debe culpar a quien no preguntó.
- Si aun así envía otra (otra pestaña, recarga), el 429 deja la pregunta en el cuadro, como hoy, con la misma invitación. Al volver con sesión, la pregunta sigue ahí y **la persona la envía**; no se envía sola.
- Con cuenta y el cupo agotado: "Llegaste a tus 30 preguntas de hoy. Podrás seguir {hora}." Sin invitación.

### Sesión

- `@supabase/auth-js` en el navegador (no el SDK completo), con `persistSession`, `detectSessionInUrl: false` y clave `sobreplano.sesion.v1`. Sin cookies ni redirecciones.
- **Correo:** `signInWithOtp({ email, options: { shouldCreateUser: true, captchaToken } })` y `verifyOtp({ type: "email" })`.
- **Google:** botón de Google Identity Services e `signInWithIdToken`, con nonce (el hash a Google, el valor a Supabase). Sin `captchaToken`: Supabase no lo mira en este ingreso _(enmienda del paso 1)_.
- **API:** el navegador manda `Authorization: Bearer` solo a `/me*` y a `/advisor/chat/stream`. FastAPI verifica la firma con el JWKS de Supabase: solo `ES256`, `iss`, `aud = authenticated`, `exp` y `sub` UUID. El JWKS se guarda 10 minutos en memoria; un `kid` desconocido lo vuelve a pedir, máximo una vez por minuto.
- Token inválido o vencido: **401**, y el navegador lo renueva y reintenta una vez. No se trata como anónimo en silencio: gastaría el cupo de la IP sin avisar.
- Si el JWKS no responde, `/me` da 503; el asesor sin cuenta no se entera.

### Datos

Migración `0016_accounts`:

- `accounts`: `user_id` (PK, FK a `auth.users` con `ON DELETE CASCADE`), `display_name` (1 a 40 caracteres), `created_at`, `updated_at`. **El correo no se copia:** se lee de `auth.users`.
- `consent_events.subject_kind` acepta `user`. La fila `account` v1 de `consent_purposes`, con los hashes de sus dos idiomas, llega en la `0017` junto con los textos: antes no hay hash que guardar _(enmienda del paso 1)_.
- `site_events_daily` (`day`, `kind`, `detail`, `count`): totales, como `project_events_daily`.
- RLS sin políticas y sin permisos para `anon` ni `authenticated`, como las demás.

La FK a `auth.users` se escribe a mano: Alembic no compara el esquema `auth`, y `include_object` la excluye de `alembic check`.

### API

| Ruta | Qué hace |
| --- | --- |
| `GET /me` | Nombre, correo, método de ingreso, permisos y fecha. 404 si el token es válido pero falta la pantalla 3 |
| `POST /me` | Crea la cuenta: nombre, evento de autorización y `reason`. Borra la contraseña que hubiera y cierra las demás sesiones, porque la toma previa funciona (`docs/accounts.md`) _(enmienda del paso 1)_. Idempotente |
| `PATCH /me` | Cambia el nombre |
| `GET /me/export` | Todo lo que Sobreplano tiene de la persona, en JSON |
| `DELETE /me` | Borra la cuenta y registra el retiro |

- El id **siempre** sale del token, nunca del cuerpo ni de la URL.
- `GET /me/export` y `DELETE /me` exigen un ingreso de los últimos 15 minutos (claim `amr`). Si no, 403 y la ventana pide un código nuevo.
- `DELETE /me`, en una transacción: evento `account` con `granted=false` y borrado de `auth.users`, que arrastra identidades, sesiones y `accounts`. **Queda solo la constancia**, con el id de la cuenta y sin correo ni nombre. La pantalla final muestra ese id y dice para qué sirve.
- Grupo de límite `account`: 60 por minuto y 1.000 por día por IP.
- `POST /consents` acepta solo `advisor_profile`, y `latest` filtra por `subject_kind`.
- **Limpieza nocturna** `unfinished_accounts_deleted`: borra de `auth.users` los registros con más de 24 horas sin fila en `accounts` (códigos nunca usados, pantalla 3 abandonada).
- Los logs no llevan correo, nombre, token ni id de cuenta.

### Worker y CSP

- `isAllowed` suma `PATCH` y `DELETE`, solo en `/me`. `authorization` se reenvía solo en `/me*` y `/advisor/chat/stream`: `/projects` se guarda en caché y no debe variar por persona. Sin `Authorization`, `/me*` responde 401 en el borde.
- `/me*` no pide Turnstile (hay sesión). El asesor lo sigue pidiendo, con y sin cuenta.
- La ventana se abre en cualquier página, así que el CSP de todas suma, y nada más:

| Directiva | Origen |
| --- | --- |
| `script-src` | `https://accounts.google.com/gsi/client`, `https://challenges.cloudflare.com` |
| `frame-src` | `https://accounts.google.com/gsi/`, `https://challenges.cloudflare.com` |
| `style-src` | `https://accounts.google.com/gsi/style` |
| `connect-src` | `https://accounts.google.com/gsi/`, el origen del proyecto de Supabase |

### Correo del código

- SES como SMTP de Supabase, desde `cuenta@viviendasobreplano.com`, con un usuario de IAM propio que solo puede enviar con ese remitente.
- Asunto: "{código} es tu código para entrar a Sobreplano". Cuerpo: el código en grande, "Vence en 10 minutos", "Si no fuiste tú, ignora este mensaje", y que ese buzón no se lee. **Sin enlaces ni imágenes.**
- Las plantillas viven en `supabase/templates/`. Las de "Magic link or OTP" y "Confirm sign up" llevan solo `{{ .Token }}`. Las demás (invitación, cambio de correo, recuperación) quedan también sin enlace, porque cualquiera puede llamar esas rutas de Supabase directamente.

### Medición

`POST /events` acepta una segunda forma, `{ "site": "auth_prompt", "detail": reason }`, con las mismas reglas del 16 (una vez por sesión, sin nada de la persona). `POST /me` suma en el servidor `account_created` con su `reason` y `sign_in_method` con `google` o `email`.

El informe de los lunes agrega, por motivo: invitaciones mostradas, cuentas creadas y cuentas por cada 1.000 vistas de fichas. Un motivo que en tres meses no convierta se quita.

### Encendido

`PUBLIC_ACCOUNTS_ENABLED` (variable de GitHub) muestra u oculta "Ingresar" y las invitaciones, y `ACCOUNTS_ENABLED` en la API decide el cupo: **apagado, el asesor sigue en 30 por IP y sin reserva**. Se fusiona apagado y se enciende cuando el correo llegue a buzones reales. Si algo falla, se apaga sin revertir código.

## Textos legales

Los textos están escritos y se entregan aparte de este spec (`0002-…-legal-texts.patch`), para aplicarlos en el paso 9 y no antes: el build publica siempre la versión más alta de `legal/policy/`.

- `legal/notices/account/v1.{es,en}.md`: el aviso y las dos casillas de la pantalla 3.
- `legal/policy/v3.{es,en}.md`: la v2 más los datos de la cuenta, el ingreso con Google, el correo de los códigos, cómo borrar la cuenta y los plazos.

La política v3 solo añade; no cambia la finalidad del perfil de subsidio, así que ese permiso no se vuelve a pedir. **La sección 12 obliga a avisar antes de que rija:** el sitio muestra una línea en el pie durante los 3 días previos a su fecha. La v3 rige desde el 23 de diciembre de 2026, sin esos 3 días: el sitio aún no se ha divulgado y ninguna cuenta existe. La línea queda para las siguientes _(Andrés, 23 dic)_.

**Enmiendas del paso 9** _(Andrés, 23 dic)_: el aviso y la política dicen que el nombre completo y el enlace de la foto que entrega Google quedan guardados con la cuenta y solo sirven para proponer el primer nombre; la política agrega que los registros técnicos del ingreso duran 1 día (el aviso no lo dice). Usar esos datos para ofrecer contactos a constructoras necesita otra autorización: SPEC 20.

## Lo que hace Andrés, con mi guía

Nada de esto se puede probar con usuarios reales sin el primer punto. Conviene pedirlo hoy.

1. **SES fuera del sandbox** (consola de AWS). Uso: códigos de ingreso y, después, avisos que la persona pide; rebotes y quejas con la lista de supresión de la cuenta.
2. **Google Cloud:** proyecto, pantalla de consentimiento en producción (nombre, logo, `/privacidad/`, `/terminos/`) y un cliente OAuth web con el origen `https://viviendasobreplano.com`. Solo `openid`, `email` y `profile`.
3. **Supabase:** claves de firma ES256; Google activado; código de 600 segundos; SMTP; tope de 100 correos por hora; "Confirm email" encendido; registro de auditoría fuera de la base **antes del primer registro**; plantillas; Turnstile; vinculación manual apagada; y **apagar el Data API**, que no se usa.
4. **Cloudflare:** un segundo widget de Turnstile para el ingreso, porque su clave secreta se guarda en Supabase.

## Plan de implementación

Un commit por paso, en inglés.

1. **Verificaciones, sin código de producto.** Con Supabase local y un usuario de prueba. Se anotan en `docs/accounts.md`, y si una contradice este spec, se enmienda antes de seguir:
   - `supabase db start`, lo que usa el CI, ¿crea `auth.users` con sus columnas? ¿El rol de `DATABASE_URL` puede borrar ahí, y en la nube?
   - Un token real: `alg`, `iss`, `aud`, `amr`.
   - ¿Turnstile protege `/otp` y el ingreso con `id_token`?
   - Entrar con Google y luego con código al mismo correo, y al revés: una sola cuenta.
   - **Toma previa de la cuenta:** registrar un correo ajeno con contraseña llamando a Supabase directamente, que su dueño entre después con código, y probar si esa contraseña sirve. Si sirve, `POST /me` borra la contraseña y cierra las demás sesiones.
   - El botón de Google con el CSP real del sitio: ¿alcanza la tabla de arriba?
   - **¿Qué queda después de borrar?** Supabase puede guardar un registro de auditoría con correos e IP (`auth.audit_log_entries`) y registros de la plataforma. Si es así, se apaga la copia en la base y se anota cuánto duran los demás. La política v3 promete que solo queda la constancia: **si esto no se cumple, se corrige el texto antes de ponerle fecha**.
   - Commit `docs:`.
2. **Dominio.** `domain/accounts.py` (`Account`, `display_name` normalizado, puertos), `SubjectKind.USER`, `ACCOUNT`, y el cupo por tipo de persona. Commit `feat:`.
3. **Esquema.** Migración `0016_accounts`, modelos, repositorios y `test_supabase_api_closed.py` con las tablas nuevas. Commit `feat:`.
4. **Token.** `infrastructure/auth/`: verificador ES256 con JWKS (dependencia `pyjwt[crypto]`, en un grupo que la imagen del scraper no lleva). Tests: firma ajena, `HS256` con la clave pública, `none`, vencido, otro `iss`, otro `aud`, `kid` nuevo, JWKS caído. Commit `feat:`.
5. **`/me` y limpieza.** Las cinco rutas, `latest` por `subject_kind`, `/consents` cerrado a `advisor_profile`, y la limpieza nocturna. Contrato exportado. Commit `feat:`.
6. **Cupo.** Grupo `advisor_account`, reserva del presupuesto y devolución del cupo. Los evals y la consola no cambian. Commit `feat:`.
7. **Worker y CSP.** Commit `feat:`.
8. **Sitio.** Con la maqueta aprobada por Andrés: `ui/dialog.tsx` (nativo), la ventana, la cabecera, `/cuenta/` (`noindex`, fuera del sitemap) y la invitación del asesor. Vitest y Playwright con Supabase y Google simulados. En el PR, cada captura al lado de su pantalla del kit, como pide `docs/frontend.md`. Commit `feat:`.
9. **Legal.** Aplicar los textos, poner la fecha, fijar los hashes en la migración `0017_account_notice_v1` y en `test_legal_texts.py` (como el `0013`), y la línea del pie. Commit `feat:`.
10. **Medición.** `site_events_daily`, `/events` y el informe de los lunes. Commit `feat:`.
11. **Infraestructura.** `infra/ses.tf`: usuario SMTP de `cuenta@`; alarma si SES envía más de 100 correos en una hora; `SUPABASE_URL` y `ACCOUNTS_ENABLED` en la Lambda. `terraform apply` con el OK de Andrés. Commit `feat:`.
12. **Documentación.** `docs/accounts.md`, `security.md`, `data-protection.md` (encargados, plazos, derechos con cuenta, finalidades), `deploy.md`, `schema.md`, `backlog.md`, `web/DESIGN.md`. En `CLAUDE.md`, "Never store personal data" pasa a "solo en las tablas de cuenta, con su autorización, y nunca en logs ni trazas". Commit `docs:`.

## Costo

- **Supabase Auth:** 0 USD hasta 50.000 usuarios activos al mes en el plan gratuito.
- **SES:** centavos al mes con este volumen.
- **Asesor:** el mismo tope de 0,20 USD al día.
- **Google, Turnstile y Cloudflare:** 0 USD.

## Criterios de aceptación

Cada criterio se verifica pegando el comando y su salida en el PR (constitución, principio 6), y se marca aquí.

- [x] `docs/accounts.md` responde las siete verificaciones del paso 1. _(Las marcadas (G), repetidas en producción con el cliente real de Google.)_
- [x] Tests unitarios y de integración, ruff, pyright y lint-imports en verde; `alembic check` sin diferencias; las tablas nuevas cerradas al API de Supabase. _(PR #90 y #91; `test_supabase_api_closed.py`, y en la nube, RLS activo y ningún permiso para `anon` ni `authenticated`. La Data API está apagada.)_
- [x] Un token con firma, algoritmo, emisor o audiencia ajenos, o vencido, recibe 401 en cada ruta de `/me`. _(`test_token_verifier.py` y `test_without_a_good_token_every_route_is_401`; en producción, `/api/me` da 401 sin token y con uno falso.)_
- [x] Con el token de la persona A no se lee ni cambia nada de la persona B en ninguna ruta. _(`test_nothing_of_another_person_is_read_or_changed`.)_
- [x] `POST /consents` con `account` da 422, y un evento `anon` con el id de una cuenta no cambia los permisos de esa cuenta. _(`test_bad_events_are_refused` y `test_an_anonymous_event_with_an_accounts_id_says_nothing_about_it`.)_
- [x] Sin cuenta, la pregunta 11 da 429 y la invitación ya estaba visible después de la 10; con cuenta, la 31 da 429. Una pregunta que termina en 503 no baja el contador. _(`test_advisor_quota.py` y `accounts.spec.ts`.)_
- [x] Con 0,12 USD gastados en el día, sin cuenta da 503 y con cuenta responde. _(`test_the_reserve_is_for_the_accounts`.)_
- [ ] En producción, desde un Android real: crear una cuenta con código en Gmail y en Outlook o Hotmail, y otra con Google, en menos de un minuto cada una. El correo pasa DKIM y DMARC y no trae enlaces. _(23 dic: las tres cuentas se crearon en producción; en la base, del registro al permiso pasan 40 s con Google y 22 s con código en Gmail, y Andrés no notó demoras en la de Outlook; SPF, DKIM y DMARC en PASS en Gmail, y sin enlaces. La de Gmail con código se hizo en Chrome de escritorio: falta en un Android. El código de prueba llegó a no deseado en Outlook: `docs/backlog.md`.)_
- [x] La ventana, la cabecera y `/cuenta/` están comparadas con su pantalla del kit en escritorio y celular, y cada diferencia está en la tabla de "Diseño visual". `pnpm rules` y axe en verde. _(Comparadas con la maqueta aprobada en el PR #90; el botón real de Google, visto en producción. Las diferencias nuevas están en "Enmiendas del cierre".)_
- [x] Desde el navegador de Instagram no aparece el botón de Google y el código funciona. _(Probado por Andrés en producción, 23 dic.)_
- [x] Entrar con Google y con código al mismo correo lleva a la misma cuenta. _(En producción y en los dos órdenes: una fila en `auth.users` y una en `accounts`.)_
- [x] "Descargar mis datos" trae todo lo guardado; "Borrar mi cuenta" deja en la base solo los eventos de autorización, también en el esquema `auth` (consulta pegada en el PR). _(`test_deleting_leaves_only_the_record_of_the_permission`; en producción, dos cuentas borradas: de cada una quedan sus dos eventos y nada en `auth`.)_
- [x] Al cargar cualquier página sin abrir la ventana no hay peticiones a Google, a Supabase ni a Turnstile (salvo `/asesor/`, como hoy), y Lighthouse no baja de los umbrales actuales. _(`accounts.spec.ts` y Lighthouse en la CI del PR #90.)_
- [x] Una cuenta abandonada en la pantalla 3 desaparece en la limpieza siguiente. _(`test_only_old_users_without_an_account_are_unfinished`; no se esperó una limpieza real en producción.)_
- [x] `/privacidad/` muestra la v3 desde su fecha, y las v1 y v2 siguen publicadas. _(`/privacidad/` y `/privacidad/v1/`, `v2/` y `v3/` dan 200 en producción.)_
- [x] Todos los workflows en verde. _(`main` en `de42126`: ci, deploy-api, deploy-scraper y deploy-web.)_

## Decisiones tomadas y descartadas

- **Sí:** cupo visible con aviso antes de preguntar. **No:** ocultar una respuesta ya escrita. _(Andrés, 22 dic.)_
- **Sí:** "¿Cómo te llamamos?" y una casilla de mayoría de edad. **No:** nombre legal ni fecha de nacimiento, que Airbnb pide porque renta alojamientos. _(Andrés, 22 dic.)_
- **Sí:** el kit Estatery como referencia visual principal, y Airbnb solo para el flujo. _(Andrés, 22 dic.)_
- **Sí:** correo primero y Google debajo, como en el kit y en Airbnb. Si `sign_in_method` muestra que casi todos usan Google, se invierte.
- **Sí:** Supabase Auth. **No:** Clerk, Auth0, Cognito ni uno propio: los usuarios quedan en la misma base y no cuesta.
- **Sí:** el navegador habla directo con Supabase para ingresar. **No:** pasar el ingreso por el Worker: Supabase vería una sola IP y sus límites afectarían a todos.
- **Sí:** los datos de la cuenta por FastAPI. **No:** abrir el API de Supabase con políticas RLS: serían dos puertas que cuidar.
- **Sí:** borrar en `auth.users` con SQL desde la API. **No:** darle a la API la clave `secret` de Supabase, que abre todo el proyecto.
- **Sí:** conversaciones sin dueño. **No:** un historial en la cuenta: guardaría texto libre con datos personales. El 17b guarda solo la respuesta que la persona elija.
- **Sí:** `cuenta@` en el dominio principal. **No:** un subdominio de envío, hasta que el volumen lo pida.

## Riesgos identificados

| Riesgo | Mitigación |
| --- | --- |
| AWS tarda o niega la salida del sandbox | Todo se fusiona apagado; se puede encender solo con Google mientras tanto si Andrés lo decide |
| Bajar de 30 a 10 aleja a quien preguntaba mucho | Se compara el uso real antes de encender (`rate_limit_report`); el número es una variable |
| Varias personas comparten IP y encuentran el cupo gastado | Texto "desde esta conexión" y registro inmediato |
| Alguien crea cuentas en serie para tener más preguntas | Turnstile y un correo real por cuenta, o una cuenta de Google (ese ingreso no pasa por Turnstile); el tope del día sigue siendo el límite del gasto |
| Alguien bombardea de códigos un correo ajeno | Turnstile, un código por minuto, tope por hora y alarma de envíos |
| El tope de 100 correos por hora deja a gente sin código en un día de prensa | La alarma avisa al llegar; se sube en el panel |
| Un XSS lee la sesión de `localStorage` | CSP con hashes y orígenes fijos; descargar y borrar piden un ingreso reciente |
| Supabase pausa el proyecto gratuito | La corrida diaria lo mantiene activo, como hoy |

## Preguntas para el abogado

1. ¿El texto de la pantalla 1 basta para tratar el correo antes de la autorización de la pantalla 3, o la casilla debe ir antes de enviar el código?
2. ¿La constancia que queda tras borrar la cuenta (id, versión, fecha) es prueba suficiente sin el correo?
3. ¿La casilla de mayoría de edad basta?
