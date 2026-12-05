# SPEC 12 — Despliegue de la API y del sitio

> **Estado:** aprobado
> **Depende de:** SPEC 05, SPEC 10, SPEC 11a a 11e
> **Fecha:** 2026-11-26 (dominio: 2026-11-30)
> **Objetivo:** Poner Sobreplano en internet con datos reales: la API en AWS Lambda con streaming, el sitio en Cloudflare con la API bajo el mismo dominio en `/api/`, Turnstile en el asesor, reconstrucción diaria del sitio después del scraper, alarmas y limpieza programada, por menos de 2 USD al mes de infraestructura.

## Por qué existe este spec

Todo lo construido desde el SPEC 03 solo corre en el computador de Andrés. La API, el asesor y el sitio están listos y probados con un catálogo ficticio, pero nadie los puede abrir. Este spec es lo que convierte el repo en una demo para el portafolio. Además cierra lo que los specs anteriores dejaron para el despliegue: la capa de borde, Turnstile, la alarma de `429`, las cabeceras de seguridad, la limpieza programada y la reconstrucción diaria.

Fuentes:

- *Propuesta curada del frontend (SPEC 11)*, 17 nov: Cloudflare para el sitio y la reconstrucción diaria.
- Revisión de los SPEC 11, 26 nov, observación 5: cada flujo del asesor ocupa dos hilos. En Lambda, cada instancia atiende una sola petición, así que el riesgo desaparece.
- Verificado el 26 nov en la documentación oficial (enlaces al final):
  - Lambda Web Adapter corre FastAPI con response streaming detrás de una function URL en modo `RESPONSE_STREAM`.
  - El plan gratis de Cloudflare no permite cambiar la cabecera `Host` con Origin Rules, y una function URL solo responde a su propio host. Por eso el puente es un Worker.
  - En Workers Free, las peticiones a archivos estáticos son gratis e ilimitadas, y las peticiones al Worker tienen un tope de 100.000 al día. `run_worker_first` deja pasar por el Worker solo las rutas `/api/*`.
  - `_headers` aplica a los archivos estáticos, no a lo que responde el Worker.
  - Un proxy de Cloudflare corta una respuesta que pasa unos 100 s sin enviar bytes.
  - Turnstile es gratis, con tokens de un solo uso que vencen a los 300 s y validación obligatoria en el servidor.

Estado actual del repo (`main` en `8458bb2`):

- `Dockerfile:1-20`: una sola imagen, la del scraper, sin el grupo `advisor` (`--no-default-groups`).
- `infra/lambda.tf:63-80`: la Lambda del scraper (arm64, 512 MB, concurrencia reservada 2, cuenta con límite de 40 y 10 sin reservar). Lee `DATABASE_URL` y `OPENAI_API_KEY` de SSM al arrancar (`interface/lambda_handler.py:41-104`, `settings_from_ssm`).
- `infra/github_oidc.tf:47-68`: el rol de despliegue solo puede subir al ECR del scraper y actualizar su función.
- `infra/alerts.tf`: tema SNS con correo, alarma de errores del scraper y presupuesto mensual.
- `src/sobreplano/interface/api/rate_limit.py:52-64`: `client_ip` toma la IP del socket o la de `X-Forwarded-For` según `TRUSTED_PROXY_HOPS`. Detrás de un Worker, la IP del socket es la de Cloudflare.
- `src/sobreplano/infrastructure/settings.py:35-43`: `rate_limit_key`, `trusted_proxy_hops`, `api_docs_enabled` y `cors_allowed_origins`, todos con valores de desarrollo.
- `web/astro.config.mjs:13`: la CSP saca el origen de `PUBLIC_API_URL` con `new URL(...)`, que falla con una ruta relativa como `/api`. `:29`: `frame-ancestors` y los reportes esperan las cabeceras de este spec.
- `web/src/lib/api/client.ts:28-44`: el build lee `SOBREPLANO_API_URL` y el navegador `PUBLIC_API_URL`.
- `docs/security.md:91-96`: lista lo que este spec debe poner (`RATE_LIMIT_KEY`, proxies, docs apagadas, limpieza, borde, alarma, CORS, cabeceras, `REFERENCE_RATE=live`).
- `interface/cli/prune_rate_limits.py` y `interface/cli/advisor_cleanup.py`: existen, nadie los programa.

## Alcance

**Dentro:**

- **Imágenes de la API y del mantenimiento**: dos targets del mismo `Dockerfile.api`, Python 3.13 sobre la imagen base de Lambda con el grupo `advisor`. Solo el target `api` lleva Lambda Web Adapter. Las dos van a un repositorio ECR nuevo, con tags `api-<sha>` y `maintenance-<sha>`.
- **Lambda `sobreplano-api`**:
  - function URL en modo `RESPONSE_STREAM`, sin autenticación de AWS pero cerrada por un secreto de origen;
  - concurrencia reservada de 10;
  - secretos desde SSM.
- **Lambda `sobreplano-maintenance`** (target `maintenance` del mismo `Dockerfile.api`, sin LWA): `prune_rate_limits` y `advisor_cleanup` cada día a las 3:00 de Bogotá, con EventBridge Scheduler.
- **Worker de Cloudflare `sobreplano`** (en `web/`):
  - sirve el sitio estático;
  - pasa `/api/*` a la function URL, con el secreto de origen y la IP del cliente;
  - valida Turnstile en `POST /api/advisor/chat/stream`.
- **Cambios de la API:**
  - `ORIGIN_SECRET`, que rechaza con `403` lo que no viene del Worker;
  - `CLIENT_IP_HEADER`, la cabecera de la IP real cuando el secreto es válido.
- **Cambios del sitio:**
  - la API en el mismo origen (`/api`);
  - el widget de Turnstile en `/asesor/`;
  - `_headers` con `frame-ancestors 'none'` en una CSP de cabecera, `Referrer-Policy`, `X-Content-Type-Options` y `Permissions-Policy`;
  - `robots.txt` que excluye `/api/`.
- **Despliegue continuo:** `deploy-api.yml` (imagen de la API) y `deploy-web.yml` (build y `wrangler deploy` al cambiar `web/`, y cada día a las 7:37 de Bogotá con `REFERENCE_RATE=live`).
- **Alarmas:** `429` por encima de lo normal, errores de la API y de mantenimiento.
- **Dominio:** `viviendasobreplano.com`, ya comprado en Cloudflare Registrar (30 nov 2026). El Worker se conecta como *custom domain* del apex; `www` redirige al apex con una regla de redirección de la zona. `SITE_URL=https://viviendasobreplano.com`.
- **Documentación:** `docs/deploy.md`, `docs/security.md`, `docs/frontend.md`, `docs/terms-of-use.md` (la dirección del sitio), `README.md` con el enlace y `CLAUDE.md`.

**Fuera (para specs futuros):**

- Previews por PR. Hablarían con la API de producción y gastarían su límite.
- Langfuse en producción. Hoy guarda 30 días y los términos dicen que las conversaciones se borran a los 7. Se decide con su propio enmascaramiento.
- Analítica con JavaScript (Cloudflare Web Analytics). Cambia la CSP. Por ahora basta la analítica del borde de Cloudflare, sin cookies ni script.
- Calentar la Lambda con pings programados. Se decide con la medición del arranque en frío de este spec.
- Cuentas de usuario (`docs/backlog.md`).
- Terraform para Cloudflare. El Worker vive en `wrangler.jsonc`; la zona y sus reglas se configuran a mano, una vez, y quedan escritas en `docs/deploy.md`.

## Arquitectura

```text
navegador ── https://viviendasobreplano.com/     → Worker "sobreplano" → archivos estáticos (gratis)
          └─ https://viviendasobreplano.com/api/ → Worker (run_worker_first: /api/*)
                                               ├─ POST /api/advisor/chat/stream: valida Turnstile
                                               ├─ quita /api, agrega X-Origin-Secret y X-Client-IP
                                               └─ fetch → function URL (RESPONSE_STREAM)
                                                           → Lambda sobreplano-api
                                                              Lambda Web Adapter → uvicorn → FastAPI
                                                              → Supabase (pooler 6543) y OpenAI

EventBridge Scheduler 03:00 → Lambda sobreplano-maintenance (prune_rate_limits, advisor_cleanup)
GitHub Actions 12:37 UTC (7:37 Bogotá) → build con GET /api/projects → wrangler deploy
```

La API queda en el mismo origen que el sitio. No hace falta CORS en producción y la CSP usa `connect-src 'self'`.

## Modelo de datos

La base de datos no cambia.

### 1. Ajustes nuevos (`Settings`)

| Ajuste | Variable | Valor por defecto | Producción |
| --- | --- | --- | --- |
| `origin_secret` | `ORIGIN_SECRET` | `None` (sin chequeo) | SSM, 32 bytes aleatorios en base64 |
| `client_ip_header` | `CLIENT_IP_HEADER` | `None` | `x-client-ip` |

Reglas:

- Con `origin_secret` definido, toda petición sin la cabecera `X-Origin-Secret` correcta recibe `403` antes de cualquier otra dependencia. La comparación es de tiempo constante (`hmac.compare_digest`). `/health` también lo exige.
- `client_ip_header` solo se lee si el secreto de origen es válido. Si falta o no es una IP, la petición recibe `400`.
- `TRUSTED_PROXY_HOPS` sigue igual para otros despliegues. Con `client_ip_header` definido, se ignora.
- `create_app` falla al arrancar si `origin_secret` está definido sin `rate_limit_key`: producción no puede quedar con la clave de desarrollo del HMAC.

### 2. Secretos

| Dónde | Nombre | Para qué |
| --- | --- | --- |
| SSM (`SecureString`) | `/sobreplano/prod/database_url`, `/sobreplano/prod/openai_api_key` | Ya existen |
| SSM | `/sobreplano/prod/rate_limit_key` | HMAC de las IP |
| SSM | `/sobreplano/prod/origin_secret` | El mismo valor que el secreto del Worker |
| Worker (`wrangler secret`) | `ORIGIN_SECRET`, `TURNSTILE_SECRET_KEY` | El puente y la validación de Turnstile |
| Worker (variable) | `API_ORIGIN` | La function URL, sin barra final |
| GitHub | `CLOUDFLARE_API_TOKEN` (permiso solo de editar Workers), `CLOUDFLARE_ACCOUNT_ID` | `deploy-web.yml` |
| GitHub (variable) | `PUBLIC_TURNSTILE_SITE_KEY`, `SITE_URL` | El build |

`settings_from_ssm` se extiende para leer la lista de parámetros de una variable de entorno (`SSM_PARAMETERS`, pares `VARIABLE=/ruta`). El scraper sigue leyendo sus dos.

### 3. Worker (`web/worker/index.ts` y `web/wrangler.jsonc`)

- `assets.directory: "./dist"`, `run_worker_first: ["/api/*"]`, `not_found_handling: "404-page"`.
- Para `/api/*`:
  1. Quita `/api` del camino. Con un camino vacío responde `404`.
  2. Solo deja pasar `GET` y `HEAD`, más `POST` en `/advisor/chat` y `/advisor/chat/stream`. El resto recibe `405`.
  3. En `POST /advisor/chat/stream`, lee el token de la cabecera `X-Turnstile-Token` y lo valida con `siteverify` (con `remoteip`). Sin token, o con un token inválido, responde `403` con `{"detail": "turnstile failed"}` y no llama a la Lambda. `POST /advisor/chat` responde `403` siempre: la web usa el flujo, y el JSON queda para la terminal en local.
  4. Copia el método, el cuerpo y las cabeceras `content-type` y `accept`. Agrega `X-Origin-Secret` y `X-Client-IP` (de `CF-Connecting-IP`). No reenvía cookies ni otras cabeceras del cliente.
  5. Devuelve la respuesta tal cual, como flujo, sin leer el cuerpo. Le agrega `Cache-Control: no-store`, salvo en un `200` de `GET /projects` y `GET /developers`, que llevan `public, max-age=300`. Nunca cachea `/projects/{slug}`: una respuesta en caché saltaría el límite por IP del histórico.
- Usa menos de 10 ms de CPU por petición. Esperar a la Lambda no cuenta como CPU.

### 4. Turnstile en el sitio

- Widget en modo invisible (`execution: "execute"`) en `/asesor/`. Cada envío pide un token nuevo y lo manda en `X-Turnstile-Token`.
- CSP: `script-src` y `frame-src` suman `https://challenges.cloudflare.com`, solo en `/asesor/`, en el `<meta>` de esa página (`Astro.csp`). Al sumar una fuente a `script-src`, Astro quita su `'self'` por defecto, así que la página lo vuelve a poner.
- Error nuevo en la tabla del 11c: `403` con `turnstile failed` → "No pudimos comprobar que eres una persona. Reintentar." con el botón de reintentar.
- CI y Playwright usan las claves de prueba de Cloudflare, que siempre pasan.

### 5. Cabeceras del sitio (`web/public/_headers`)

- `/*`, una sola regla:
  - `Content-Security-Policy: frame-ancestors 'none'`, solo lo que un `<meta>` no puede llevar;
  - `Referrer-Policy: strict-origin-when-cross-origin`;
  - `X-Content-Type-Options: nosniff`;
  - `Permissions-Policy: camera=(), microphone=(), geolocation=()`.
- El resto de la política queda en el `<meta>` de Astro, que lleva los hashes de sus scripts y estilos en línea. Esos hashes cambian con cada build, así que un archivo estático no los puede repetir. El navegador aplica las dos políticas a la vez y solo permite lo que ambas permiten; por eso una cabecera sin los hashes bloquearía el sitio.
- Un test de Vitest verifica que la CSP de la cabecera solo usa directivas que un `<meta>` ignora (`frame-ancestors`), y que el `<meta>` no usa ninguna de ellas: así las dos políticas nunca se contradicen.
- Los reportes de la CSP: el endpoint de `report-to` queda para un spec propio (necesita dónde guardarlos). Este spec no incluye `report-to`, y el criterio lo verifica.

### 6. Cambios del sitio

- `PUBLIC_API_URL` acepta una ruta (`/api`). Con una ruta, la CSP usa `'self'` y el cliente del navegador la usa tal cual (`openapi-fetch` admite una base relativa).
- `SOBREPLANO_API_URL` sigue siendo absoluta: el build en GitHub lee `https://viviendasobreplano.com/api`.
- `robots.txt` del sitio suma `Disallow: /api/`.
- `docs/terms-of-use.md`: la dirección pública. El pie no la lleva: quien lo ve ya está en el sitio (decisión del 2 dic).

## Plan de implementación

1. **API: secreto de origen e IP del cliente.**
   - `origin_secret` y `client_ip_header` en `Settings`.
   - La dependencia de origen se aplica a todas las rutas.
   - `client_ip` lee la cabecera.
   - Arranque fallido sin `rate_limit_key`.
   - Tests: sin secreto `403`; con secreto incorrecto `403`; con secreto y sin IP `400`; con IP falsa en `X-Forwarded-For`, se usa `X-Client-IP`; sin `origin_secret`, todo como hoy.

   Commit `feat:`.
2. **Imagen y Lambdas.**
   - `Dockerfile.api` con dos targets del mismo Dockerfile sobre una base común: `public.ecr.aws/lambda/python:3.13` y `uv export` con el grupo `advisor`. Se construyen con `docker buildx build --platform linux/arm64 --provenance=false --target api|maintenance`; sin `--provenance=false`, buildx sube un índice OCI con atestaciones que Lambda puede rechazar.
   - Target `api`: Lambda Web Adapter copiado de su imagen oficial, fijada por digest, a `/opt/extensions/`. `AWS_LWA_INVOKE_MODE=response_stream`, `AWS_LWA_READINESS_CHECK_PATH=/health` y `PORT=8000` van en la imagen, no solo en Terraform, para que funcione por sí sola. El `ENTRYPOINT` arranca `run_api.py`, que carga SSM y lanza uvicorn con un solo worker.
   - Target `maintenance`: sin LWA, con `CMD` en `interface/maintenance_handler.handler`, que corre las dos limpiezas.
   - Terraform:
     - ECR `sobreplano-api` para las dos imágenes, con una regla de ciclo de vida por prefijo (`tagPrefixList`). Una regla global de "conservar las últimas N" podría borrar la imagen que usa la otra función;
     - Lambda `sobreplano-api` (arm64, 512 MB, 90 s, concurrencia reservada 10, function URL `RESPONSE_STREAM` con `authorization_type = "NONE"`);
     - Lambda `sobreplano-maintenance` (512 MB, 300 s, concurrencia 1);
     - grupos de logs de 14 días;
     - roles que leen solo sus parámetros SSM;
     - un horario de EventBridge Scheduler;
     - el rol de despliegue ampliado al ECR nuevo y a las dos funciones.
   - `terraform plan` en el PR, `apply` solo con el OK de Andrés.

   Commit `feat:`.
3. **Despliegue de la API.** `deploy-api.yml` (OIDC, arm64, acciones fijadas por SHA) en push a `main` que toque `src/`, `Dockerfile.api` o `uv.lock`: construye, sube y actualiza las dos funciones. `deploy-scraper.yml` no cambia. Commit `ci:`.
4. **Alarmas.**
   - Filtro de métricas sobre los logs de la API para `rate_limited`, con alarma si pasa de 100 en 15 minutos.
   - Alarmas de `Errors` y `Throttles` de las dos funciones nuevas.
   - Todas al tema SNS actual. `infracost-usage.yml` suma las funciones nuevas.

   Commit `feat:`.
5. **Worker.** `web/worker/index.ts`, `web/wrangler.jsonc` y `wrangler` fijado en `devDependencies`. Tests de Vitest de las funciones puras (camino, métodos permitidos, cabeceras que pasan y que no, caché por ruta, Turnstile con `fetch` simulado). Prueba manual con `wrangler dev` contra la API local con `ORIGIN_SECRET`. Commit `feat:`.
6. **Sitio.**
   - `PUBLIC_API_URL` relativa, Turnstile en `/asesor/` (con su CSP en el `<meta>` de la página), `_headers` con su test y `robots.txt`.
   - Playwright con las claves de prueba: el asesor manda el token.
   - Un `403` de Turnstile muestra su mensaje.

   Commit `feat:`.
7. **Despliegue del sitio.** `deploy-web.yml` con tres disparadores: push a `main` que toque `web/`, horario diario `37 12 * * *` (era `30 12`: GitHub atrasó 2 h 44 min y 8 h 36 min las dos primeras ejecuciones en ese minuto redondo) y `workflow_dispatch`.
   - Hace checkout con el kit (`KIT_REPO_TOKEN`) y corre `pnpm install --frozen-lockfile`.
   - Construye con `SOBREPLANO_API_URL=${SITE_URL}/api`, `PUBLIC_API_URL=/api`, `PUBLIC_SITE_URL=${SITE_URL}` y `REFERENCE_RATE=live`.
   - Termina con `wrangler deploy`.
   - Si el build falla (la API caída, por ejemplo), no despliega y el sitio de ayer sigue arriba.

   Commit `ci:`.
8. **Puesta en marcha** (a mano, con Andrés):
   - La zona `viviendasobreplano.com` ya existe (30 nov): DNSSEC, Always Use HTTPS, TLS mínimo 1.2, SPF `v=spf1 -all` y DMARC `p=reject`. Falta: el *custom domain* del Worker en el apex (en `wrangler.jsonc`, `routes: [{ "pattern": "viviendasobreplano.com", "custom_domain": true }]`, que crea el registro DNS solo), un registro `www` con proxy y la regla de redirección `www` → apex (301).
   - HSTS al final, cuando el sitio ya responda por HTTPS: primero `max-age` de un mes (el mínimo que ofrece el dashboard de Cloudflare; no hay un día), una semana después seis meses. Sin `includeSubDomains` ni `preload` por ahora.
   - Widget de Turnstile y regla de rate limiting del plan gratis: 20 peticiones en 10 s por IP en `/api/*`, como red gruesa delante de los límites de la API.
   - Parámetros SSM con `sync-ssm-secrets.sh`, `terraform apply`, primer despliegue.
   - `wrangler secret put` y secretos de GitHub.

   Todo queda en `docs/deploy.md`, con fecha y sin identificadores de cuentas.
9. **Documentación.**
   - `docs/deploy.md`: la arquitectura, la puesta en marcha, cómo rotar el secreto de origen (primero el Worker y SSM, luego un despliegue que reinicie la Lambda) y cómo volver atrás.
   - `docs/security.md`: el secreto de origen, la IP desde el Worker, Turnstile, las cabeceras, la regla de Cloudflare, qué pasa si la function URL se filtra, y lo que sigue sin proteger.
   - `docs/frontend.md`: variables de producción.
   - `README.md`: el enlace al sitio.
   - `CLAUDE.md`: estado y la regla "nunca cachear `/projects/{slug}` en el borde".

   Commit `docs:`.

Pasos con costo: el uso normal de la API (modelo del asesor, con el tope de 0,20 USD al día que ya existe). Ninguna prueba llama al modelo.

## Costo mensual estimado

| Pieza | Costo |
| --- | --- |
| Cloudflare: Worker, archivos estáticos, Turnstile, regla de rate limiting, DNS | 0 USD (plan gratis; 100.000 peticiones al Worker al día) |
| Lambda de la API y de mantenimiento | 0 USD dentro del nivel gratis (1 M de peticiones y 400.000 GB-s al mes). Un mensaje al asesor de 10 s a 512 MB usa 5 GB-s |
| ECR (dos imágenes) | ≈ 0,20 USD |
| CloudWatch (logs de 14 días y 5 alarmas nuevas: `429`, y `Errors` y `Throttles` de las dos funciones) | ≈ 0,40 USD |
| Dominio `viviendasobreplano.com` en Cloudflare Registrar | ≈ 0,93 USD al mes (11,17 USD al año, ya pagado hasta el 30 nov 2027) |
| Modelo del asesor | Hasta 6 USD (tope de 0,20 USD al día, SPEC 10) |
| **Total nuevo de infraestructura** | **≈ 1,50 USD**, más el asesor según el uso |

## Criterios de aceptación

Cada criterio se verifica pegando el comando y su salida en el PR (constitución, principio 6). Los commits van en inglés.

- [x] `uv run pytest -m "not integration"`, `ruff check`, `ruff format --check`, `pyright` y `lint-imports` pasan, incluidos los tests del paso 1.
- [x] `pnpm --dir web test`, `check`, `rules` y `tokens` pasan, incluidos los tests del Worker y el de `_headers`, cuya CSP no contradice la del `<meta>`.
- [x] `terraform plan` muestra solo recursos nuevos y el rol de despliegue ampliado, sin cambios en el scraper. El comentario de Infracost queda en el PR.
- [x] `curl -s https://<function-url>/projects?limit=1` sin el secreto responde `403`.
- [x] `curl -s https://<sitio>/api/health` responde `{"status":"ok","database":"ok"}`.
- [x] `curl -sN -X POST https://<sitio>/api/advisor/chat/stream -H 'content-type: application/json' -d '{"message":"hola"}'` sin token responde `403` con `turnstile failed`, y el log de la Lambda no muestra esa petición.
- [x] En el navegador, una pregunta en `/asesor/` muestra los pasos en vivo y la respuesta. El PR anota el tiempo hasta el primer `step` en frío y en caliente.
- [x] Un flujo de más de 60 s sin respuesta del modelo termina con el evento `error` y no con un corte de Cloudflare (el ping de 15 s mantiene viva la conexión). Se prueba en local con un agente falso lento a través de `wrangler dev`.
- [x] Once peticiones seguidas a `/api/projects/{slug}` desde la misma IP: la undécima recibe `429` con `Retry-After`, aunque la petición traiga un `X-Forwarded-For` inventado.
- [x] `curl -sI https://<sitio>/api/projects/{slug}` trae `cache-control: no-store`, y `cf-cache-status` no es `HIT` en la segunda petición.
- [x] `curl -sI https://<sitio>/` trae `content-security-policy` con `frame-ancestors 'none'`, y además `x-content-type-options`, `referrer-policy` y `permissions-policy`. La consola del navegador no muestra mensajes `Content Security Policy` en ninguna página.
- [x] `grep -rl '"history"' web/dist` no devuelve nada en el build de producción.
- [ ] `deploy-web.yml` corrió por su horario al menos una vez. El sitio muestra la fecha de la última observación de ese día y la tasa de referencia con el corte vigente.
- [ ] Con la API apagada a propósito, `deploy-web.yml` falla en el build y el sitio publicado sigue respondiendo.
- [x] `sobreplano-maintenance` corrió por su horario. El log muestra cuántas ventanas y conversaciones borró.
- [x] La alarma de `429` llega al correo en una prueba forzada (con el umbral bajado y vuelto a subir).
- [x] Lighthouse (móvil) contra el sitio publicado, en `/`, `/proyectos/` y una ficha: rendimiento ≥ 0,90 y accesibilidad = 1,00.
- [x] `docs/deploy.md` no contiene IDs de cuenta, function URLs ni secretos (`git grep -nE 'lambda-url|[0-9]{12}'` sin coincidencias nuevas).
- [x] Los workflows `ci.yml`, `web.yml`, `deploy-api.yml` y `deploy-web.yml` quedan en verde.

## Decisiones tomadas y descartadas

- **Sí:** Lambda con function URL en modo streaming y Lambda Web Adapter. Es la misma cuenta, la misma forma de desplegar que el scraper y cuesta 0 USD en este tráfico; cada instancia atiende una sola petición, lo que resuelve la observación 5 de la revisión. **No:** API Gateway REST (corta a los 29 s); un contenedor en Fargate con balanceador (≈ 16 USD al mes solo el balanceador); Render o Cloud Run (otra cuenta y otra nube, y Render duerme el servicio gratis).
- **Sí:** un Worker de Cloudflare como puente hacia la function URL. **No:** apuntar el DNS de Cloudflare a la function URL. El plan gratis no deja cambiar la cabecera `Host`, y la function URL solo responde a la suya. **No:** CloudFront delante. Con OAC hacia la Lambda, el navegador tendría que firmar el cuerpo de cada `POST`; pero con un *custom origin header* como secreto de origen ese problema no existe (corrección del 1 dic). Los motivos reales son el costo (AWS WAF para la regla gruesa ronda 6 USD al mes, y Route 53 0,50) y que Turnstile, la regla de rate limiting y el puente salen gratis en Cloudflare con menos piezas (sin Lambda@Edge ni CloudFront Functions).
- **Sí:** la API bajo el mismo dominio, en `/api/`. Quita CORS en producción, deja la CSP en `'self'` y un solo Worker sirve todo. **No:** un subdominio `api.` aparte.
- **Sí:** un secreto de origen entre el Worker y la API. La function URL es pública. Sin el secreto, cualquiera podría saltarse Turnstile y fingir su IP en `X-Forwarded-For`. **No:** `AWS_IAM` en la function URL, que obligaría al Worker a firmar con SigV4 cada petición, con claves de AWS guardadas en Cloudflare.
- **Sí:** validar Turnstile en el Worker. Una petición sin token nunca despierta la Lambda ni gasta el límite de la persona. **No:** validarlo en FastAPI. Funcionaría, pero cada bot costaría una invocación.
- **Sí:** cerrar `POST /advisor/chat` en producción. La web solo usa el flujo, y un endpoint sin Turnstile sería la puerta lateral.
- **Sí:** caché de 5 minutos en el borde para el listado y las constructoras. Son públicos y ya están en el sitio estático. **No:** caché del detalle, que saltaría el límite de 40 fichas al día.
- **Sí:** concurrencia reservada de 10 para la API. Es un tope de costo y de conexiones a Supabase, y deja 27 sin reservar en la cuenta (límite de 40, scraper con 2, mantenimiento con 1). **No:** concurrencia aprovisionada contra el arranque en frío (cuesta las 24 horas).
- **Sí:** limpiezas en una Lambda aparte, target `maintenance` del mismo `Dockerfile.api`, sin LWA. **No:** la misma imagen con otro comando, porque LWA se carga como extensión en toda función que use la imagen y no se puede apagar. **No:** el mantenimiento como app web detrás de LWA, porque sería una ruta interna. **No:** una ruta interna en la API, que habría que proteger, ni sumarlas al scraper, cuya imagen no trae LangGraph (`advisor_cleanup` usa el checkpointer).
- **Sí:** reconstrucción diaria desde GitHub Actions a las 7:37 de Bogotá, después de los scrapers de las 6:00 y 6:15 y sus reintentos. **No:** un cron del Worker. Necesitaría el build de Astro en Cloudflare, el kit privado y el token de la API.
- **Sí:** wrangler para el Worker y la configuración manual de la zona, escrita en `docs/deploy.md`. **No:** el proveedor de Cloudflare en Terraform. Es otra credencial más para unos pocos ajustes que no cambian.
- **Sí:** analítica del borde de Cloudflare, sin script ni cookies. **No:** Cloudflare Web Analytics con su script (cambia la CSP) ni otra herramienta que pida aviso de cookies.
- **No:** Langfuse en producción. Guarda 30 días y los términos prometen 7; se decide con su propio enmascaramiento.
- **No:** `report-to` en la CSP. No hay dónde recibir los reportes.
- **Sí:** la cabecera lleva solo `frame-ancestors 'none'`, y el `<meta>` de Astro el resto de la política, con sus hashes y Turnstile en `/asesor/`. **No:** la política completa en un `_headers` estático, porque los hashes de Astro cambian con cada build y el navegador aplica las dos políticas a la vez. **No:** un `_headers` generado en el build con la política de cada página: más piezas para la misma protección en un sitio estático sin contenido de usuarios.
- **Sí:** dominio propio, `viviendasobreplano.com` en Cloudflare Registrar (Andrés, 30 nov). Para el portafolio vale más que `workers.dev`, y la regla de rate limiting de Cloudflare solo existe sobre una zona propia. **No:** quedarse en `workers.dev`.
- **Sí:** el apex como dirección principal y `www` redirigido. **No:** `www` como principal; el apex es más corto para compartir.

## Riesgos identificados

| Riesgo | Mitigación |
| --- | --- |
| El arranque en frío de la imagen con LangGraph tarda varios segundos | El histórico tiene esqueleto y el asesor muestra "Pensando…". El PR mide el tiempo en frío; si pasa de 5 s, un spec decide entre calentar o adelgazar la imagen |
| Cloudflare corta un flujo que pasa 100 s sin bytes | Ping cada 15 s de FastAPI y tope de 60 s por turno (SPEC 11c) |
| Se filtra la function URL | El secreto de origen la deja inútil sin el Worker. Rotarlo está escrito en `docs/deploy.md` |
| Se filtra el secreto de origen | Rotarlo; mientras tanto, alguien podría elegir su IP. Los límites por día y el presupuesto del asesor siguen siendo el techo |
| El Worker pasa de 100.000 peticiones al día | Solo `/api/*` cuenta; con los límites por IP, harían falta miles de personas. Si pasa, el plan pago cuesta 5 USD al mes |
| La reconstrucción diaria falla en silencio | GitHub avisa por correo de un workflow fallido; el sitio muestra la fecha de cada precio |
| Diez flujos del asesor a la vez agotan la concurrencia reservada | Los siguientes reciben `429` de Lambda; la web lo trata como error con "Reintentar". Con el tráfico de un portafolio no debería pasar |
| Supabase Free pausa un proyecto sin actividad | El scraper diario lo mantiene activo |
| El secreto `KIT_REPO_TOKEN` vence el 22 feb 2027 y la reconstrucción falla | La fecha está en `docs/deploy.md`; el build sin kit compila con los iconos de reemplazo, pero las capturas fallan en el PR |

## Lo que **no** entra en este spec

- Previews por PR.
- Langfuse en producción y su enmascaramiento.
- Analítica con JavaScript.
- Reportes de la CSP.
- Calentar la Lambda.
- Cuentas de usuario.
- Cloudflare en Terraform.

Cada uno, si llega, va en su propio spec.

## Fuentes verificadas el 26 nov 2026

- [Lambda Web Adapter: response streaming](https://aws.github.io/aws-lambda-web-adapter/configuration/response-streaming.html) y [ejemplo con FastAPI](https://github.com/awslabs/aws-lambda-web-adapter/blob/main/examples/fastapi-response-streaming-zip)
- [Lambda: function URLs con response streaming](https://docs.aws.amazon.com/lambda/latest/dg/config-rs-invoke-furls.html)
- [Cloudflare Origin Rules: disponibilidad por plan](https://developers.cloudflare.com/rules/origin-rules/)
- [Worker delante de una function URL (ejemplo)](https://gist.github.com/aidansteele/74f3f7d7ff8015391752ad29ba567b39)
- [Workers: límites](https://developers.cloudflare.com/workers/platform/limits) y [precios](https://developers.cloudflare.com/workers/about/pricing)
- [Workers: `run_worker_first`](https://developers.cloudflare.com/workers/static-assets/binding) y [`_headers`](https://developers.cloudflare.com/workers/static-assets/headers/)
- [WAF de Cloudflare por plan](https://developers.cloudflare.com/waf/)
- [Turnstile: validación en el servidor](https://developers.cloudflare.com/turnstile/get-started/server-side-validation/) y [planes](https://developers.cloudflare.com/turnstile/plans)
- Lambda Web Adapter, verificado el 1 dic 2026 (v1.1.0): [README y variables `AWS_LWA_*`](https://github.com/awslabs/aws-lambda-web-adapter), [imágenes de Docker](https://aws.github.io/aws-lambda-web-adapter/getting-started/docker-images.html) (con una imagen base de AWS hay que reemplazar el `ENTRYPOINT`) y [código del adapter](https://github.com/awslabs/aws-lambda-web-adapter/blob/main/src/main.rs) (siempre se registra como extensión, sin variable para apagarlo)
