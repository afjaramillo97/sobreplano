# SPEC 14 — Imágenes, recorridos y videos de las constructoras, sin copiarlos

> **Estado:** implementado
> **Depende de:** SPEC 06, SPEC 07, SPEC 11a a 11d, SPEC 12, SPEC 13 (se implementa después: toca los mismos archivos)
> **Fecha:** 2026-12-06
> **Objetivo:** Mostrar en el sitio las fotos, renders, recorridos 3D y videos que cada constructora publica en su ficha, cargados desde su origen sin descargar ni guardar ninguna imagen, con crédito, leyenda de referencia y retiro a pedido.

## Por qué existe este spec

Hoy todas las fichas muestran nuestro dibujo (`web/src/components/ProjectImage.tsx:1-24`) con el texto "Aún no tenemos fotos de este proyecto" (`web/src/pages/proyectos/[slug].astro:83-90`). Las fotos son lo primero que mira quien busca vivienda sobre plano, y las constructoras ya las publican.

El doc del proyecto *Estrategia de imágenes de las constructoras* (6 dic.) define el marco legal y lo resume así:

- **Copiar una foto o un render** (descargarlo, guardarlo en S3 o Cloudflare, optimizarlo con `astro:assets`, dibujarlo en el og:image) es reproducción sin autorización. La Ley 1915 de 2018 incluye la copia temporal, y el Decreto 370 de 2026 fija entre 10 y 50 SMMLV **por obra** sin probar el daño. Este spec no copia nada.
- **Cargar la imagen desde el servidor de la constructora** (`<img src>` a su URL), con crédito y enlace, no está prohibido de forma expresa en Colombia. La DNDA ha dicho que enlazar contenido ya publicado no es una nueva comunicación pública. En la UE solo se exige permiso si se eluden medidas técnicas contra el enmarcado. Por eso aquí nunca se elude un bloqueo.
- **Los renders son publicidad:** la Circular 004 de 2024 de la SIC aplica a quien publicite vivienda. Sobreplano repite la leyenda de "imágenes de referencia" y mantiene precio, área y ubicación en la misma vista.
- **Las constructoras deben ver a Sobreplano como vitrina**, no como amenaza: crédito visible, enlace a su sitio, una página para ellas y retiro en 48 horas si lo piden. La licencia "Vitrina" (copias optimizadas, recorridos embebidos) es otro spec.

Estado del código (`main` en `20065ee`):

- `src/sobreplano/domain/scraping.py:69-80`: `ParsedProjectPage` trae URL canónica, municipio, slug, ubicación y texto limpio; nada de medios.
- `src/sobreplano/infrastructure/scraping/constructora_capital.py:104-144` y `londono_gomez.py:85-124`: cada `parse_project` lee la ubicación antes de `clean_text`, que borra los enlaces del árbol. Los medios se leen en el mismo punto.
- `src/sobreplano/application/scrape_developer.py:201-237`: `_scrape_page` guarda el HTML crudo, extrae y registra precios. No pide ninguna URL más allá de la ficha.
- `src/sobreplano/infrastructure/scraping/http_fetcher.py:86-108`: el robots.txt de cada origen ya se lee y se guarda en caché por origen.
- `web/astro.config.mjs:33-48`: CSP con `img-src 'self' data: blob:`. `Astro.csp.insertDirective` fusiona los valores de una directiva existente (`node_modules/astro/dist/core/csp/runtime.js:9-17`), y `/asesor/` ya la usa para Turnstile (`web/src/pages/asesor/index.astro:15-19`).
- `web/DESIGN.md:112` dice que la imagen del proyecto "nunca" será una foto realista. Este spec cambia esa regla.

HTML crudo revisado (Capital, 4 nov., 27 fichas):

- `og:image` en todas, con ruta relativa `web_datas/…webp`.
- Galería en `#p_imagenes`, enlaces `a[rel^="shadowbox[galeria"]` a las imágenes grandes.
- Plantas en `#p_plantas`.
- Recorridos: enlaces a `my.matterport.com/show/?m=…` y a su propio `/360/{nombre}.html`.
- YouTube en `#p_avances`.

Londoño Gómez (WordPress desde el 26 nov., revisado en vivo el 6 dic.):

- `og:image` de Yoast e imágenes en `/wp-content/uploads/AAAA/MM/`.
- 360 en `visualid-arq.com` y `onelinkapps.com`.
- Miniaturas de YouTube (`img.youtube.com/vi/{id}/…`).
- Los selectores de su galería se fijan en el paso 1.

## Alcance

**Entra:**

- El scraper lee de cada ficha, sin pedir ninguna URL adicional, hasta 15 imágenes (portada primero; eran 8 hasta el paso 13), hasta 3 recorridos y hasta 2 videos de YouTube. Guarda **solo las URLs**, validadas en el dominio. De cada imagen guarda también su **variante pequeña**, si la constructora la publica en la misma ficha: `mini_` en Capital; en Londoño Gómez, el recorte de Elementor en la galería y los tamaños del `srcset` de WordPress en las plantas (paso 1).
- **Plantas y recorridos por tipología:** de cada bloque de tipología de la ficha (`#p_plantas` en Capital; el equivalente de Londoño Gómez, que se fija en el paso 1) el scraper toma la imagen de la planta (con su variante pequeña) y, si lo tiene, el recorrido propio. Los relaciona con la tipología guardada **por área**, sin el modelo de IA: si el área del bloque coincide con una sola tipología se asigna; si coincide con varias o con ninguna, no se asigna y queda en el log.
- Las tarjetas, el mapa, el asesor y el comparador usan la variante pequeña. La galería le pasa al navegador las dos con `srcset` para que elija según la pantalla. Sin variante, se usa la original.
- Tabla `project_media` y columna `developers.media_allowed` (migración `0010`).
- La API: `cover_image_url` y `media` (imágenes, recorridos y videos del proyecto) en el listado y en el detalle, y `floor_plan` y `tour_url` en cada tipología. Van también en el listado porque el build arma las fichas desde `GET /projects` (`web/src/lib/catalog.ts:14-29`), nunca desde el detalle, que lleva el histórico. Un proyecto `not_published` (SPEC 13) o de una constructora con `media_allowed = false` no devuelve medios.
- El sitio carga las imágenes desde el origen de la constructora en:
  - la galería de la ficha, en collage (una imagen grande y cuatro pequeñas) con un botón "Mostrar más" que abre todas en un diálogo;
  - la tabla de tipologías: columna "Planta y recorrido";
  - las tarjetas del listado, del inicio y del popup del mapa;
  - el panel y las tarjetas del asesor;
  - la cabecera de cada columna del comparador.
- Si una imagen no carga, se ve nuestro dibujo, sin reintentos.
- Recorridos 3D como botones que abren el sitio original en otra pestaña. Videos de YouTube con el reproductor de `youtube-nocookie.com`, que solo se carga al hacer clic.
- Crédito, enlace con UTM y leyenda de referencia junto a la galería.
- CSP: `img-src` con los orígenes de medios del catálogo y `frame-src https://www.youtube-nocookie.com` solo en la ficha.
- Página `/constructoras/`, enlace en el pie, cláusula nueva en los términos y correo `contacto@viviendasobreplano.com` con Cloudflare Email Routing (gratis), reenviado al correo de Andrés.
- La constitución pasa a 1.2.0: el principio 3 prohíbe descargar, guardar o transformar imágenes de las constructoras.
- Catálogo ficticio con medios propios servidos en local para Playwright y Lighthouse.
- **Ajustes tras la revisión en producción (9 dic., pasos 12 a 17):** la galería de la ficha pide en el celular solo la primera imagen hasta que se desliza; la portada es la imagen principal que la constructora eligió para la ficha; las tarjetas del listado muestran las demás fotos con flechas al pasar el mouse y deslizando en el celular; el botón del video dice "Ver video"; la planta se abre en un diálogo dentro de la página.

**Fuera (para otros specs):**

- La licencia "Vitrina": copias optimizadas (AVIF, tamaños por dispositivo), og:image con foto, recorridos de Matterport o 360 embebidos, reporte mensual de clics por constructora.
- La lectura de las plantas con visión (`docs/backlog.md:10-22`). Este spec ya deja cada planta relacionada con su tipología; las plantas no entran a la galería.
- Zoom, pantalla completa o carrusel dentro del diálogo de fotos: el diálogo muestra todas en una columna.
- Un chequeo automático de hotlink: se verifica a mano una vez por constructora (paso 1) y el `onerror` del navegador cubre el resto.
- Logos de las constructoras: se nombran como texto.
- Medios en las tools del asesor: el modelo no recibe URLs de imágenes.
- Formulario de contacto en el sitio.

## Modelo de datos

Migración `migrations/versions/0010_project_media.py`:

```sql
CREATE TABLE project_media (
  id uuid PRIMARY KEY,
  project_id uuid NOT NULL REFERENCES projects (id) ON DELETE CASCADE,
  -- varchar con CHECK, como los demás enums del esquema (decisión de Andrés, 8 dic., paso 5)
  kind varchar(16) NOT NULL CHECK (kind IN ('image', 'tour', 'video', 'floor_plan')),
  -- planta o recorrido de una tipología; null para los medios del proyecto
  unit_type_id uuid REFERENCES unit_types (id) ON DELETE CASCADE,
  -- http solo para el servidor local del catálogo ficticio (decisión de Andrés, 8 dic., paso 5)
  url text NOT NULL CHECK (length(url) <= 500 AND (url LIKE 'https://%' OR url LIKE 'http://127.0.0.1:4410/%')),
  position smallint NOT NULL CHECK (position >= 0),
  -- variante pequeña que la misma constructora publica; solo imágenes
  thumb_url text CHECK (thumb_url IS NULL OR (length(thumb_url) <= 500 AND (thumb_url LIKE 'https://%' OR thumb_url LIKE 'http://127.0.0.1:4410/%'))),
  width smallint CHECK (width IS NULL OR width > 0),             -- ancho en px de url, si la página lo dice
  thumb_width smallint CHECK (thumb_width IS NULL OR thumb_width > 0),
  CHECK (kind IN ('image', 'floor_plan') OR (thumb_url IS NULL AND width IS NULL AND thumb_width IS NULL)),
  CHECK (kind <> 'floor_plan' OR unit_type_id IS NOT NULL),  -- una planta sin tipología no se guarda
  CHECK (kind IN ('floor_plan', 'tour') OR unit_type_id IS NULL),
  created_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE (project_id, kind, url),
  UNIQUE (project_id, kind, position)
);
CREATE INDEX ix_project_media_project_id ON project_media (project_id);
CREATE UNIQUE INDEX ux_project_media_unit_type ON project_media (unit_type_id, kind) WHERE unit_type_id IS NOT NULL;  -- una planta y un recorrido por tipología
ALTER TABLE project_media ENABLE ROW LEVEL SECURITY;   -- mismo patrón que 0009_security.py:43-44
REVOKE ALL ON project_media FROM anon, authenticated;

ALTER TABLE developers ADD COLUMN media_allowed boolean NOT NULL DEFAULT true;
```

`project_media` no es append-only: refleja lo que la ficha muestra hoy y se reemplaza en cada lectura de la ficha. El histórico sigue siendo solo de precios.

Dominio (`src/sobreplano/domain/media.py`, puro):

```python
class MediaKind(StrEnum):
    IMAGE = "image"
    TOUR = "tour"
    VIDEO = "video"
    FLOOR_PLAN = "floor_plan"

MAX_IMAGES, MAX_TOURS, MAX_VIDEOS = 8, 3, 2
MAX_MEDIA_URL_LENGTH = 500
IMAGE_EXTENSIONS = (".jpg", ".jpeg", ".png", ".webp", ".avif")
THUMB_MIN_WIDTH = 640  # la tarjeta mide 352 px: 640 cubre pantallas 2x sin bajar el original

@dataclass(frozen=True)
class ImageVariant:
    url: str
    width: int | None  # del descriptor `w` del srcset, del sufijo `-{W}x{H}` o de la MediaPolicy (solo galería)

@dataclass(frozen=True)
class MediaCandidate:
    kind: MediaKind
    url: str                                 # la imagen grande, el recorrido o el video
    width: int | None = None
    variants: tuple[ImageVariant, ...] = ()  # versiones más pequeñas publicadas en la ficha
    unit_areas: tuple[Decimal | None, Decimal | None] | None = None  # (total, privada) del bloque de tipología; solo planta o recorrido de tipología

@dataclass(frozen=True)
class ProjectMedia:
    kind: MediaKind
    url: str        # ya normalizada y validada
    position: int   # orden dentro de su kind; la imagen 0 es la portada
    unit_areas: tuple[Decimal | None, Decimal | None] | None = None  # se resuelve a unit_type_id en la aplicación
    thumb_url: str | None = None
    width: int | None = None
    thumb_width: int | None = None

@dataclass(frozen=True)
class MediaPolicy:
    image_hosts: frozenset[str]   # por sitio, p. ej. {"www.constructoracapital.com"}
    tour_hosts: frozenset[str]    # p. ej. {"my.matterport.com", "visualid-arq.com"}
    # anchos fijos que la página no dice, medidos en el paso 1; solo para las imágenes de la galería, nunca para las plantas
    image_width: int | None = None  # la imagen grande (Capital: 1000; Londoño Gómez: no es fijo)
    thumb_width: int | None = None  # la variante pequeña (Capital: 350 los mini_; Londoño Gómez: 420 los recortes de Elementor)

def media_from_candidates(candidates: Iterable[MediaCandidate], policy: MediaPolicy) -> tuple[ProjectMedia, ...]
def unit_type_for_areas(areas: tuple[Decimal | None, Decimal | None], stored: Iterable[UnitType]) -> UnitType | None
    # la tipología cuya área construida o privada coincide a dos decimales (misma regla que
    # unit_types_with_same_area, domain/scraping.py:351-363); None si son cero o varias
```

`ParsedProjectPage` gana `media: tuple[ProjectMedia, ...] = ()`. `Developer` gana `media_allowed: bool = True`.

**Reglas de las URLs** (en el dominio, con tests; una URL que no cumple se descarta y se registra en el log):

- `https`, sin usuario ni contraseña, sin puerto, sin espacios ni `"'<>`, hasta 500 caracteres, sin fragmento.
- Imagen: host en `image_hosts`; la ruta termina en una de `IMAGE_EXTENSIONS` (sin distinguir mayúsculas). `capital…jpg.webp` cuenta como `.webp`.
- Recorrido:
  - host en `tour_hosts`;
  - Matterport se normaliza a `https://my.matterport.com/show/?m={id}` con `id` de 11 caracteres `[A-Za-z0-9]`;
  - los demás se guardan sin query string.
- Video: id de YouTube `[A-Za-z0-9_-]{11}` sacado de `youtube.com/embed/{id}`, `youtube.com/watch?v={id}`, `youtu.be/{id}` o `img.youtube.com/vi/{id}/…`. Se guarda como `https://www.youtube.com/watch?v={id}`.
- Sin repetidos, en el orden de la página.
- **Planta de tipología:** mismas reglas que una imagen (host, extensión, variante pequeña). Una por tipología; la del bloque, nunca una de la galería. Tope de 12 plantas por ficha.
- **Recorrido de tipología:** el enlace de recorrido que está dentro del bloque de la tipología (en Capital, `.planta_r360 a[href]` dentro del bloque; Londoño Gómez no tiene; selectores en `docs/scrapers/`). Uno por tipología; no cuenta para `MAX_TOURS`, que es solo de los recorridos del proyecto. Un mismo recorrido nunca queda a la vez en el proyecto y en una tipología.
- **Variante pequeña:** cumple las mismas reglas que la imagen (host, extensión, largo) y debe ser distinta de la grande. Se elige la variante más pequeña con ancho ≥ `THUMB_MIN_WIDTH`. Si ninguna llega, la más ancha de las menores; si no se conoce ningún ancho, la única publicada (el `mini_` de Capital). Sin variante válida, `thumb_url` queda nulo.
  - Capital: el `background-image` del enlace de la galería (`…/1780672495_mini_0032-cw2.jpg.webp` junto a `href="…/1780672495_0032-cw2.jpg.webp"` en el HTML crudo del 4 nov.).
  - WordPress: los candidatos del `srcset` de la `<img>` con su descriptor `w` (las plantas de Londoño Gómez). Si no hay `srcset`, los archivos con sufijo `-{W}x{H}` del mismo nombre que aparezcan en la ficha.
  - Elementor: en la galería de Londoño Gómez, el `img[src]` de la diapositiva bajo `/wp-content/uploads/elementor/thumbs/` (recorte de 420 × 280). Su galería no tiene `srcset` y solo 35 de 672 imágenes tienen un `-{W}x{H}` (paso 1, decisión de Andrés, 8 dic.).
- **Portada:**
  - el `og:image`, si es válido y coincide con una imagen de la galería que tenga variante pequeña;
  - si no, la primera imagen de la galería con variante pequeña;
  - si ninguna tiene, el `og:image` válido o la primera de la galería, en tamaño original.
- Si la página tiene `<meta name="robots">` con `noimageindex` o `none`, no se guardan imágenes; los recorridos y videos sí.
- Una imagen cuyo robots.txt no permita a `SobreplanoBot` no se guarda. `PageFetcher` gana `allows(url) -> bool`, que reutiliza el robots en caché y nunca descarga la URL.

API (`src/sobreplano/interface/api/schemas.py`):

```python
class MediaOut(BaseModel):
    kind: MediaKind
    url: str
    thumb_url: str | None  # solo imágenes y plantas
    width: int | None
    thumb_width: int | None


class UnitTypeOut(BaseModel):  # :63, gana dos campos; UnitTypeDetailOut los hereda
    floor_plan: MediaOut | None  # null sin planta, si está retirado o con media_allowed = false
    tour_url: str | None


class ProjectBase(BaseModel):  # :116, gana dos campos; ProjectOut y ProjectDetailOut los heredan
    # la variante pequeña de la portada, o la original si no tiene.
    # null sin imágenes, si está retirado (SPEC 13) o con media_allowed = false
    cover_image_url: str | None
    # solo los del proyecto: imágenes, luego recorridos, luego videos, cada uno por position
    media: list[MediaOut]
```

Sitio (`web/src/lib/media.ts`):

```ts
export type ImageView = { url: string; thumbUrl: string | null; width: number | null; thumbWidth: number | null };
export type ProjectMediaView = { images: ImageView[]; tours: string[]; videoIds: string[] };
// UnitTypeView gana floorPlan: ImageView | null y tourUrl: string | null
export function imageSrcSet(image: ImageView): string | undefined; // "thumb 640w, url 2560w" solo si se conocen los dos anchos
export function safeMediaUrl(url: string, allowedHosts: ReadonlySet<string>): string | null; // https (o loopback en pruebas), host permitido
export function youtubeId(url: string): string | null;
export function mediaHostsFrom(projects: readonly { coverImageUrl: string | null; media?: ProjectMediaView }[]): string[];
```

- `ProjectView` (`web/src/lib/projects.ts:38-53`) gana `coverImageUrl: string | null`.
- La vista de la ficha gana `media: ProjectMediaView`.
- `SearchItem` (`web/src/lib/search.ts:23-36`) gana `coverImageUrl: string | null`. Es lo que usan el listado, el mapa, el asesor y el comparador.

## Plan de implementación

Un commit por paso, en inglés.

1. **Revisión de los dos sitios (sin código).**
   - Con el HTML crudo más reciente de S3 de cada constructora (sin visitar el sitio), fijar los selectores de imágenes, recorridos y videos, y los de los bloques de tipología (planta, área total y privada, recorrido). Capital, en el HTML del 4 nov.: cada bloque de `#p_plantas` trae `a[rel^="shadowbox[planta"]` con la planta grande, su `mini_`, "ÁREA TOTAL: 55.77 m2", "ÁREA PRIVADA: 49.85 m2" y a veces un enlace a Matterport con el nombre del bloque. En Londoño Gómez se confirma si el área está en el bloque o solo en el nombre del archivo (`…_apto143.7-1024x576.jpg`); si es solo en el archivo, ese número es el área del bloque. Escribirlos en `docs/scrapers/constructora-capital.md` y `docs/scrapers/londono-gomez.md`, en la tabla *Selectors*.
   - Verificar el hotlink a mano, una vez por constructora, con una imagen de una ficha: `curl -sI -A 'Mozilla/5.0' -H 'Referer: https://viviendasobreplano.com/proyectos/x/' <url>`. Anotar el código. Si es `403`, esa constructora sale de este spec y queda anotada.
   - Medir, una sola vez y a mano, peso (`Content-Length`) y ancho de 5 imágenes grandes y de sus 5 variantes pequeñas por constructora. Si los `mini_` de Capital tienen un ancho fijo, va en su `MediaPolicy.thumb_width`. Con esas cifras se fija `THUMB_BUDGET_KB`, el tope del criterio de peso de las portadas.
   - Confirmar en el HTML crudo de Londoño Gómez si su galería trae `srcset`.
   - Commit `docs:`.
2. **Constitución 1.2.0.** En `docs/constitution.md`, el principio 3 agrega: "Las imágenes de las constructoras nunca se descargan, guardan ni transforman: solo se guarda su URL y el navegador las pide a su origen." Verificación en el paso 4: el test de que el scraper nunca pide una URL de medios. Entrada en el changelog. Commit `docs:`.
3. **Dominio.**
   - `domain/media.py` con lo del modelo de datos.
   - `ParsedProjectPage.media` y `Developer.media_allowed`.
   - `PageFetcher.allows` en `domain/ports.py:63-66`.
   - Tests unitarios de todas las reglas de URL: `javascript:`, `http:`, host ajeno, puerto, credenciales, extensión, Matterport con id corto, los cuatro formatos de YouTube, repetidos, topes, portada sin `og:image`, `noimageindex`. Para las tipologías: `unit_type_for_areas` con una coincidencia, con dos (ninguna asignación), con ninguna, por área privada cuando falta la total, y un recorrido que no se duplica en el proyecto. Para las variantes: `srcset` con y sin descriptores, ninguna ≥ 640, variante de otro host, variante igual a la grande, `mini_` sin ancho y elección de portada.
   - Commit `feat:`.
4. **Scraper.**
   - `infrastructure/scraping/media_links.py` (como `geo_links.py`): `media_candidates(soup, base_url, selectors)`. No modifica el árbol.
   - Cada sitio declara su `MediaPolicy` y sus selectores, y llena `media` en `parse_project` antes de `clean_text`. El texto limpio no cambia, así que el hash se mantiene y no hay extracciones nuevas.
   - `HttpFetcher.allows(url)` usa `_robots_for`, que solo pide el robots.txt de un origen que aún no tiene.
   - `ScrapeDeveloper._scrape_page`, después de `_record_prices` (cuando las tipologías de la página ya están guardadas), resuelve `unit_areas` con `unit_type_for_areas` sobre `catalog.list_unit_types(project.id)`. Lo que no se asigna se descarta y se registra (`media_unassigned` en `ScrapeReport`). Luego llama a `CatalogRepository.replace_project_media(project_id, media)`, que borra e inserta en la misma transacción. Si la ficha queda sin medios cuando antes tenía, se registra un warning. `ScrapeReport` gana `media_saved`.
   - Fixtures **escritos a mano** (nunca HTML raspado), uno por sitio, con galería, `og:image`, Matterport, 360, YouTube y bloques de tipología, uno de ellos con un área repetida.
   - Tests del sitio, del caso de uso y uno con un fetcher falso que falla si se le pide una URL de medios.
   - Commit `feat:`.
5. **Base de datos.**
   - Migración `0010` (revisada a mano, `alembic check` limpio).
   - `ProjectMediaRow` y `DeveloperRow.media_allowed` en `infrastructure/db/models.py:88-95`.
   - `SqlCatalogRepository.replace_project_media`.
   - `SqlProjectListingQuery`:
     - en `list_projects` (`project_listing_query.py:50`) y en `get_project` (`:102`): `cover_image_url` (imagen de `position = 0`), `media` del proyecto y `floor_plan` y `tour_url` de cada tipología, en una sola consulta extra por página de resultados (`WHERE project_id = ANY(:ids)`), nunca una por proyecto;
     - en ambos, nada si `media_allowed` es falso o el proyecto está `not_published`.
   - Tests de integración, incluido `test_supabase_api_closed.py` con la tabla nueva.
   - Seed: `interface/cli/seed_schema.py` acepta `media` por proyecto (lista de `{kind, url}`) y `floor_plan` y `tour_url` por tipología. Para el catálogo ficticio permite `http://127.0.0.1:4410/…` y nada más fuera de `https`.
   - Migrar Supabase antes del merge, fuera de 5:45–6:45.
   - Commit `feat:`.
6. **API.**
   - `MediaOut`, y los campos nuevos de `UnitTypeOut` y `ProjectBase`, en `schemas.py:63-145`. Medir el tamaño de `GET /projects?limit=50` antes y después y pegarlo en el PR.
   - `export_openapi`, `pnpm --dir web api:types` y la instantánea de OpenAPI.
   - Commit `feat:`.
7. **Sitio: componentes.**
   - `web/src/lib/media.ts` con tests de Vitest (hosts, loopback solo en pruebas, ids de YouTube).
   - `ProjectImage.tsx` gana `src?` y `alt`. Sin `src`, o si falla, muestra el dibujo con `alt=""`. Nunca reintenta ni cambia de URL.
   - **Carga (sin textos de "Cargando").** Es la de la búsqueda de Airbnb, adaptada: en el video del 20 nov. los bloques grises de la tarjeta laten juntos, en un ciclo de cerca de 1 s, y cada tarjeta pasa a su contenido con un fundido de unos 100–150 ms en cuanto su imagen está lista, cada una por su cuenta. En Sobreplano el texto ya viene en el HTML estático, así que solo late el bloque de la imagen:
     - mientras carga, el contenedor de la imagen (con `aspect-ratio`, sin salto de diseño) late entre `bg-selected` y `border-input`, con `@keyframes media-pulse` de 1,2 s `ease-in-out`, `alternate infinite`, solo con `motion-safe:`; todos los bloques de la página laten en fase;
     - al cargar, la imagen pasa de `opacity: 0` a `1` en 150 ms `ease-out` y el latido se detiene;
     - si falla, el dibujo aparece con el mismo fundido;
     - con `prefers-reduced-motion: reduce` el bloque queda quieto en `bg-selected` y la imagen aparece sin fundido;
     - sin JavaScript, las imágenes se ven normales: solo se ocultan mientras cargan si `<html>` tiene la clase `js`, que pone un script de `BaseLayout`;
     - el mismo script escucha `load` y `error` en fase de captura sobre `img[data-media]` (`web/src/lib/media-reveal.ts`) y marca `data-state="loaded" | "failed"`. Así funciona igual en lo estático (la galería de la ficha) y en las islas de React. Al iniciar revisa `img.complete && img.naturalWidth` para las que ya estaban en caché. Sin estilos en línea (CSP): solo clases y atributos `data-*`;
     - ningún texto ni etiqueta de estado; el contenedor lleva `aria-busy="true"` mientras carga, por accesibilidad.
   - Las fotos llevan `referrerPolicy="strict-origin-when-cross-origin"`, `width`, `height`, `loading`, `decoding` y `object-cover` en las tarjetas. Las tarjetas, el popup, el asesor y el comparador usan `thumbUrl ?? url`.
   - `ProjectGallery.astro` (estático; su comportamiento en `web/src/lib/media-gallery.ts`, sin hidratar). Es un **collage** como el de la ficha de Airbnb (ejemplo de Andrés, 8 dic.):
     - desde 1024 px, una grilla de 4 columnas y 2 filas, de 440 px de alto, con 8 px entre celdas. La primera imagen ocupa 2 × 2 (la mitad izquierda) y las cuatro siguientes, una celda cada una. Radio de 16 px solo en las esquinas de afuera (el contenedor con `rounded-lg` y `overflow-hidden`); cada celda con `object-cover`;
     - con menos imágenes: 1, una sola a todo el ancho; 2, dos mitades; 3 o 4, la grande a la izquierda y las demás apiladas a la derecha;
     - abajo a la derecha, sobre la última celda, un botón blanco `rounded-full` con el ícono de imágenes y el texto "Mostrar más" (decisión de Andrés, 8 dic.). Su nombre accesible empieza por ese texto y suma el total: `aria-label="Mostrar más: las {N} fotos"`, para cumplir WCAG 2.5.3 y que un lector de pantalla diga cuántas hay. Solo aparece si hay más de 5 imágenes o si alguna celda recortó;
     - cada celda es un botón ("Ver imagen {n} de {N}") que abre el diálogo en esa imagen;
     - bajo 1024 px, una sola imagen a todo el ancho, de 16:10, con scroll-snap horizontal entre las N, un contador "1 / N" abajo a la derecha (texto, no un aviso de carga) y el mismo botón;
     - **el diálogo:** `<dialog>` nativo con `showModal()`. Muestra todas las imágenes en una columna de hasta 960 px, cada una completa (`object-contain`, `loading="lazy"`), con su número. Botón "Cerrar" con ícono arriba a la derecha; Esc y el botón cierran; el foco vuelve a la celda que lo abrió. El fondo no se desplaza mientras está abierto. Sin librería;
     - sin descarga ni marca de agua;
     - cada imagen con `src={url}`, más `srcset` y `sizes` de `imageSrcSet` cuando se conocen los dos anchos: el navegador baja la pequeña en el celular y la original solo donde hace falta;
     - `alt` "Imagen {n} de {proyecto}, publicada por {constructora}";
     - debajo, "Imágenes: {constructora} · Ver el proyecto en su sitio ↗" (enlace a `sourceUrl` con `utm_source=sobreplano&utm_medium=referral&utm_campaign={slug}`, `rel="noopener"`);
     - y la leyenda "Imágenes y renders de referencia publicados por la constructora. Pueden no corresponder al inmueble final; confírmalo con ella."
   - `TourLinks.astro`: botones "Recorrido virtual" (con "1 de N" si hay varios), `target="_blank" rel="noopener"`. Solo los del proyecto; si hay recorridos de tipología, una línea: "Los recorridos de cada apartamento están en la tabla de tipologías."
   - `UnitTypesTable.astro`: columna nueva **"Planta y recorrido"**, después de "Tipología". Un solo lugar para las dos cosas: con una columna más cada una la tabla no cabe en 1120 px. En cada fila:
     - la miniatura de la planta (`thumbUrl ?? url`, 120 × 80, `object-contain` sobre `bg-subtle`, `loading="lazy"`, la misma animación de carga) dentro de un enlace "Ver planta ↗" a la planta grande en el sitio de la constructora (`target="_blank" rel="noopener"`, `aria-label` "Ver planta de {tipología} en el sitio de {constructora}");
     - debajo, si tiene, un botón chico "Recorrido ↗";
     - sin planta ni recorrido, "—".
     - Las celdas pasan de 16 a 12 px de margen horizontal para que quepan las 9 columnas.
   - `YouTubeFacade.tsx`: un botón con el estilo del kit, ícono de reproducir y "Ver video de avance de obra". Sin miniatura de YouTube, para que nada vaya a Google antes del clic. Al hacer clic monta el iframe de `https://www.youtube-nocookie.com/embed/{id}?autoplay=1`, con `title` y `referrerPolicy="strict-origin-when-cross-origin"`.
   - Commit `feat:`.
8. **Sitio: páginas y CSP.**
   - Ficha (`[slug].astro:83-90`): la figura sale de la columna izquierda y el collage va **a todo el ancho**, entre el encabezado (y el aviso de retirado, SPEC 13) y las dos columnas, como en Airbnb. En el celular queda antes de la tarjeta de precio. Sin imágenes, queda el dibujo con el texto actual en la columna izquierda, como hoy. Debajo, recorridos y videos. Inserta `img-src` con `mediaHostsFrom` y `frame-src https://www.youtube-nocookie.com`.
   - `ProjectCard.tsx:83`: la portada. Así se cubren el listado, el inicio (`mostRisen`), el popup del mapa (`ResultsMap.tsx:426`) y las tarjetas del asesor.
   - `ProjectPanel.tsx:76`: la portada del proyecto en contexto.
   - `Comparison.tsx`: miniatura de 16:9 en la cabecera de cada columna.
   - Inicio, `/proyectos/`, `/asesor/` y `/comparar/` insertan `img-src` con los hosts del catálogo. El dibujo grande del inicio (`index.astro:123`) se queda: no es de un proyecto.
   - **Conexión anticipada.** `BaseLayout.astro` recibe `mediaHosts` y escribe en el `<head>` un `<link rel="preconnect" href="https://{host}">` por host. Sin `crossorigin`, porque las imágenes se piden sin CORS y una conexión con CORS no se reutilizaría. Como máximo 4 hosts, empezando por los de las primeras portadas de la página. La ficha solo conecta con el host de su constructora. La CSP no lo bloquea: `preconnect` no carga nada.
   - **Prioridades.** Solo la imagen que probablemente sea el elemento más grande de la vista (LCP) va con `loading="eager"` y `fetchpriority="high"`:
     - en la ficha, la imagen grande del collage; las otras cuatro, `eager` con prioridad normal; las del diálogo, `lazy`;
     - en `/proyectos/` y en el inicio, la primera tarjeta. Ya existe el `priority` de `ResultCards.tsx:44` y `ProjectCard`; el inicio conserva el suyo en el dibujo (`index.astro:124`).
     - Las demás tarjetas visibles al abrir (hasta la cuarta) van `eager` con prioridad normal, y el resto `lazy`.
     - En el asesor, el comparador y el popup del mapa, todas `lazy`: aparecen después de una acción.
     - Nunca más de una imagen con `fetchpriority="high"` por página: varias se estorban entre sí.
   - Test e2e: ninguna página dispara `securitypolicyviolation`.
   - Commit `feat:`.
9. **Pruebas con medios propios.**
   - `web/tests/fixtures/media/`: tres imágenes **generadas por nosotros** (gradientes del kit hechos con un script en `web/scripts/`, nunca del kit ni fotos).
   - Se sirven con `python -m http.server 4410` en el `webServer` de `web/playwright.config.ts:23-29` y en `.github/workflows/web.yml` antes de Playwright y de Lighthouse (`:125-132`).
   - `web/tests/fixtures/catalog.json`: medios en varios proyectos, uno con una URL que responde 404 (prueba el dibujo de respaldo) y uno con un video.
   - Playwright:
     - galería, crédito y leyenda visibles;
     - el collage: con 8 imágenes, 5 celdas y el botón con el texto visible "Mostrar más" y el nombre accesible "Mostrar más: las 8 fotos"; el botón abre el diálogo con 8 imágenes; Esc lo cierra y el foco vuelve; con 1, 2 y 4 imágenes, su distribución; a 390 px, una imagen con "1 / 8";
     - la tabla: la planta y "Recorrido" en la fila de su tipología, "—" en la tipología ambigua del catálogo ficticio, y la tabla sin desbordar a 1280 px;
     - el respaldo cuando la imagen falla;
     - YouTube sin ninguna petición a `youtube*` antes del clic;
     - la carga: con la imagen retenida (`page.route` que espera), el bloque tiene la animación `media-pulse` y `aria-busy`, y no aparece la palabra "Cargando"; al soltarla, `data-state="loaded"`; con `reducedMotion: "reduce"`, sin animación; sin JavaScript, la imagen se ve;
     - las capturas se toman con las imágenes ya cargadas (o con movimiento reducido), para que no dependan del momento del latido;
     - recorridos con `target="_blank"`.
   - Las capturas que cambien se revisan una por una.
   - Commit `test:`.
10. **Para las constructoras.**
    - `web/src/pages/constructoras.astro`:
      - qué hace Sobreplano (muestra lo que publican, cita y enlaza) y que pueden pedir ajustes;
      - que las imágenes nunca se copian, siempre van con su crédito y la leyenda de referencia, y dejan de verse si las quitan de su sitio;
      - sin contar cómo se leen los sitios ni qué se hace con los datos (decisión del 8 dic.);
      - cómo pedir el retiro (`contacto@viviendasobreplano.com`, 48 horas);
      - que pronto habrá una forma de mostrarlas mejor con su autorización.
    - Enlace "Para constructoras" en `SiteFooter.astro:18-22`.
    - Cláusula 10, "Imágenes de los proyectos", en `docs/terms-of-use.md` y en `/terminos/` (español e inglés).
    - Cloudflare Email Routing para `contacto@` hacia el correo de Andrés: pasos a mano en `docs/deploy.md`, costo 0.
    - Commit `feat:`.
11. **Documentación.**
    - `docs/schema.md`: `project_media`, `media_allowed` y por qué no es append-only.
    - `docs/security.md`, filas nuevas:
      - URL de medios maliciosa (validación en el dominio, hosts por sitio, CSP);
      - iframe de YouTube (solo tras el clic, `frame-src` acotado).
    - `docs/frontend.md`: medios, CSP, servidor de pruebas.
    - `docs/deploy.md`: cómo retirar los medios de una constructora (`UPDATE developers SET media_allowed = false WHERE slug = …`, luego `deploy-web.yml` a mano) y Email Routing.
    - `web/DESIGN.md:111-112`: la imagen del proyecto es la de la constructora, cargada desde su origen; el dibujo queda de respaldo; nunca se guardan fotos en el repo ni en el build.
    - `web/DESIGN.md:16` (regla 8): se agrega un segundo bucle permitido, el latido de las imágenes mientras cargan, que muestra que algo está llegando y se detiene al llegar; quieto con movimiento reducido. El `Skeleton` de `components/ui/skeleton.tsx` sigue sin pulso.
    - `docs/backlog.md:10-22`: las plantas ya quedan relacionadas con su tipología (`project_media.unit_type_id`); su lectura con visión no guarda imágenes en S3: las procesa en memoria.
    - `CLAUDE.md`: estado.
    - Commit `docs:`.

### Ajustes tras la revisión en producción (9 dic.)

En la revisión del 9 dic. (después del merge del PR #52) aparecieron cinco problemas. Los pasos 12 a 17 los corrigen antes de cerrar el spec, en la rama `fix-web-gallery-lazy`.

12. **Galería diferida en el celular (hecho, `ba2b7dd`).** Con `loading="lazy"` no bastaba: Chrome descarga las imágenes diferidas que están a unos 1250 px, también hacia el lado en la tira. Atlántica bajaba 2,6 MB en el celular, con un LCP de 4,7 s en Lighthouse móvil. Las imágenes 2 en adelante llevan la URL en `data-defer-src`, y `media-gallery.ts` la asigna enseguida desde 1024 px (collage) y en el celular al primer deslizamiento o toque. Medido en local con el catálogo real: Atlántica 2.920 → 1.069 KB, Villa Vento 915 → 571 KB.
13. **Portada: la imagen principal de la ficha.** Hoy la portada de Capital suele ser una amenidad (San Agustín muestra la cancha). Pasa porque su `og:image` (`1657757599_e7.webp`, la misma imagen de `.p_der`) aparece en la galería con otro prefijo de subida (`1657757910_mini_e7.webp`), así que `_cover` no la reconoce y toma la primera foto de la galería.
    - Dominio: con `MediaPolicy.cover_from_og` (solo Capital), `_cover` toma siempre el `og:image` válido como portada. Su variante pequeña es la de la imagen de la galería que sea el mismo archivo: la misma URL o, con `MediaPolicy.upload_prefix` (Capital: `^\d+_`), el mismo nombre sin ese prefijo. Ese duplicado sale de la galería. Sin la opción, o sin `og:image`, la regla de hoy.
    - Capital, medido el 9 dic. con un `HEAD` por imagen (21 pedidos, una sola vez): solo 5 de 21 tienen `mini_` en la galería (San Agustín, Luna del Cerro, Bambú, Nature Bio y Artiko). Las otras 16 van con el original, de 73 a 206 KB (112 KB en promedio). Decisión de Andrés: la imagen principal en todas, aunque pese más. En Artiko la imagen principal es una piscina: la eligió la constructora.
    - Londoño Gómez no cambia (decisión de Andrés, 9 dic.). Comprobado con el HTML del 9 dic.: 10 de 13 proyectos vigentes ya muestran su imagen principal en el recorte liviano de Elementor. En los otros 3 (Mazzi, M Living y River Park) la imagen principal no está en la galería: con la regla nueva la tarjeta llevaría el original de ~500 KB, y en River Park es una piscina.
    - `MAX_IMAGES` pasa de 8 a 15 (decisión de Andrés, 9 dic.). Las galerías publicadas tienen una mediana de 54 fotos en Capital (de 8 a 128) y de 30 en Londoño Gómez (de 7 a 60). Las del diálogo se piden solo al abrirlo, así que no pesan en la ficha.
    - Tests en `tests/unit/domain/test_media.py`: el caso de San Agustín (prefijo distinto, con `mini_`), el de Villa Vento (sin `mini_`: el original), sin la opción (Londoño Gómez) y el mismo nombre en otra carpeta. Con el HTML guardado del 9 dic.: las 21 portadas vigentes de Capital cambian a su imagen principal (5 con `mini_`) y las 13 de Londoño Gómez quedan iguales.
    - Sin pedidos nuevos: el `og:image` ya está en el HTML que se descarga. Rige desde la corrida siguiente al despliegue del scraper.
    - Commit `fix:`.
14. **Tarjetas del listado: las demás fotos.**
    - `SearchItem` gana `images`: hasta 5 URLs para la tarjeta (la portada y las 4 siguientes de la galería), cada una la variante pequeña o, si no tiene, la original.
    - `ProjectCard` (`size="md"`), solo en `/proyectos/`:
      - en una pantalla con mouse (`@media (hover: hover)`), al pasar el mouse o al enfocar aparecen dos flechas (`chevron-left-outline` del kit, girada 180° para la derecha: el kit no trae `chevron-right`) a los lados de la imagen y puntos abajo. Las flechas son botones hermanos del enlace, como "Comparar", nunca dentro de él, con `aria-label` "Foto anterior de {proyecto}" y "Foto siguiente de {proyecto}". Cada clic cambia de foto con un fundido de 200 ms (`--duration-base`), sin fundido con movimiento reducido;
      - en el celular, la imagen es una tira deslizable con scroll-snap y los mismos puntos;
      - las fotos 2 en adelante salen sin `src` (`deferred`, paso 12) y se piden la primera vez que el mouse entra en la tarjeta, que se enfoca una flecha o que se desliza la tira. Mientras cargan, el latido;
      - clic en la imagen: abre la ficha, como hoy.
    - El inicio, el popup del mapa, el asesor y el comparador siguen solo con la portada.
    - Presupuesto: el JavaScript inicial de `/proyectos/` sigue en 120 KB gzip o menos.
    - Tests e2e: ninguna foto 2 antes de pasar el mouse; con el mouse y la flecha se ve la 2; en el celular, la 2 al deslizar; axe sin `nested-interactive`; la flecha responde al teclado.
    - Commit `feat:`.
15. **Video.** El botón dice "Ver video", y "Ver video (1 de 2)" si hay dos. No se sabe si es un render o un avance de obra. Tests actualizados. Commit `fix:`.
16. **Planta en un diálogo.**
    - "Ver planta" sigue siendo un enlace a la imagen en el sitio de la constructora, así que sin JavaScript o con Cmd/Ctrl o clic central abre otra pestaña, como hoy.
    - Con JavaScript, `lib/plan-viewer.ts` (delegación, sin hidratar) intercepta el clic simple y abre un único `<dialog>` de la página:
      - fondo oscuro (`::backdrop` con un token del kit), título "Planta {tipología}" y la planta completa (`object-contain`, hasta el 90 % de la altura de la ventana);
      - mientras carga, el marco late con `media-pulse` y la planta aparece con el fundido. No hay spinner: `DESIGN.md` regla 8 permite solo dos bucles;
      - debajo, "Imagen: {constructora} · Ver en su sitio ↗" (con UTM) y la leyenda de referencia;
      - se cierra con el botón "Cerrar", con Esc y con clic en el fondo, y el foco vuelve al enlace;
      - si la imagen falla, el diálogo muestra solo el enlace al sitio de la constructora, sin reintentar.
    - Tests e2e: el clic abre el diálogo sin pestaña nueva y la imagen viene del servidor de pruebas; Esc cierra y devuelve el foco; con Cmd/Ctrl se abre otra pestaña; sin JavaScript el enlace funciona; axe sin errores con el diálogo abierto.
    - Commit `feat:`.
17. **Documentación y verificación.**
    - Documentación:
      - `docs/scrapers/constructora-capital.md`: la portada es el `og:image`, con los pesos medidos;
      - `docs/frontend.md`: el carrusel de la tarjeta y el diálogo de la planta;
      - `web/DESIGN.md`: el carrusel y el diálogo.
    - Después del despliegue y de la corrida siguiente: los criterios de abajo marcados "(ajustes)" y Lighthouse móvil en producción.
    - Commit `docs:`.

## Criterios de aceptación

Cada criterio se verifica pegando el comando y su salida en el PR (constitución, principio 6).

- [ ] `uv run pytest -m "not integration"`, `uv run pytest -m integration`, `ruff check`, `ruff format --check`, `pyright` y `lint-imports` pasan, incluidos los tests de los pasos 3 a 5.
- [ ] `uv run --env-file .env alembic upgrade head && uv run --env-file .env alembic check` sin diferencias; `test_supabase_api_closed.py` incluye `project_media`.
- [ ] `export_openapi --check` sin diferencias; `pnpm --dir web test`, `check`, `rules` y `tokens` pasan; Playwright y Lighthouse CI en verde con el catálogo ficticio.
- [ ] `grep -rn "astro:assets\|getImage\|<Image" web/src` no encuentra usos con URLs remotas, y ninguna ruta del scraper escribe imágenes (test del paso 4).
- [ ] La primera corrida programada después del despliegue termina `succeeded` en las dos constructoras con `extractions_new` igual a lo que habría sido sin este spec (el texto limpio no cambió), y `media_saved > 0`.
- [ ] En producción, `GET /api/projects?limit=50` trae `cover_image_url` no nulo en al menos el 80 % de los proyectos vigentes de cada constructora con hotlink permitido (paso 1); todas empiezan por `https://` y su host es el de la constructora.
- [ ] Las portadas usan la variante pequeña cuando la constructora la publica: en producción, los `cover_image_url` de Londoño Gómez contienen `/elementor/thumbs/`, y los de Capital contienen `mini_` en los 5 proyectos que la publican para su imagen principal (paso 13). Los demás llevan el original.
- [ ] En el sitio publicado, la primera vista de `/proyectos/` en un celular (Lighthouse móvil) descarga en promedio menos de 120 KB por portada (era 60 KB; se sube por la decisión del paso 13).
- [ ] Lighthouse móvil sobre `/proyectos/` y sobre una ficha de cada constructora:
  - pasan las auditorías `lcp-lazy-loaded` (la imagen del LCP no es diferida) y `prioritize-lcp-image`;
  - `uses-rel-preconnect` no señala ningún host de constructora;
  - el HTML tiene a lo sumo un `fetchpriority="high"` y a lo sumo 4 `preconnect`.
  - Se pega la salida en el PR.
- [ ] Plantas: en producción, al menos el 80 % de las tipologías vigentes de Capital tienen `floor_plan`, y ninguna tipología tiene la planta de otra. Se revisan a mano 5 fichas, comparando el área del bloque con la de la fila. En Londoño Gómez, la cifra que deje el paso 1.
- [ ] En el sitio publicado, en una ficha de cada constructora: el collage carga desde el dominio de la constructora (pestaña Red: `Referer` de `viviendasobreplano.com`), se ven el crédito y la leyenda, el enlace lleva el UTM y la consola no muestra violaciones de CSP.
- [ ] En el sitio publicado, con la red limitada a "Slow 4G" en las herramientas del navegador, las portadas del listado laten en lavanda sin ningún texto y cada una aparece con un fundido al llegar; con movimiento reducido en el sistema, quietas y sin fundido.
- [ ] En una ficha con video, ninguna petición va a `youtube.com`, `youtube-nocookie.com` ni `ytimg.com` antes del clic; después del clic el video reproduce.
- [ ] Con `UPDATE developers SET media_allowed = false` en la base local, el listado y el detalle de sus proyectos traen `media: []`, `cover_image_url: null` y `floor_plan: null` en cada tipología, y el build muestra el dibujo.
- [ ] Un correo de prueba a `contacto@viviendasobreplano.com` llega al buzón de Andrés.
- [ ] `/constructoras/` responde `200` y está enlazada desde el pie; `/terminos/` tiene la cláusula 10.
- [ ] `ci.yml`, `web.yml`, `deploy-api.yml` y `deploy-web.yml` en verde.
- [ ] (ajustes) Lighthouse móvil en producción sobre la ficha de Atlántica: menos de 1,2 MB en total (era 2,6 MB). Medido tras el merge del PR #54 (9 dic.): 733 KB. El LCP no bajó (4,7 a 4,9 s, contra 4,7 s antes): ahora lo limita la primera foto, un original de 497 KB, porque el recorte de 420 px de Londoño Gómez es más angosto que la pantalla de un celular. La mejora de ~2,2 s medida en local no se repitió en producción. Se acepta así (decisión de Andrés, 10 dic.; `docs/backlog.md`). Este criterio ya no exige que baje el LCP.
- [ ] (ajustes) En producción, la portada de cada proyecto vigente de Capital es su `og:image` (o el `mini_` de esa misma imagen), y San Agustín ya no muestra la cancha. El LCP de `/proyectos/` en Lighthouse móvil no empeora más de un 10 % respecto de los 3,07 s del 9 dic.
- [ ] (ajustes) En el listado publicado, con el mouse: ninguna foto 2 antes de pasar el mouse, y las flechas cambian de foto con el fundido. En el celular se desliza. Sin errores de CSP.
- [ ] (ajustes) El botón del video dice "Ver video".
- [ ] (ajustes) En una ficha de cada constructora, "Ver planta" abre el diálogo con el fondo oscuro, el latido mientras carga y el crédito, sin pestaña nueva. Esc lo cierra.

## Decisiones tomadas y descartadas

- **Sí:** guardar solo URLs y que el navegador pida la imagen a su origen. **No:** copiar, cachear u optimizar (S3, Cloudflare Images, `astro:assets`, satori). Es reproducción sin autorización, con indemnización preestablecida por obra.
- **Sí:** usar las variantes pequeñas que la constructora ya publica en su ficha. Siguen siendo sus archivos, servidos desde su origen. **No:** redimensionarlas nosotros, que es una copia transformada; **no:** achicarlas con CSS, porque el navegador igual descarga el archivo completo.
- **Sí:** en Londoño Gómez, el recorte de Elementor como variante de la galería (420 px, unos 28 KB, contra unos 460 KB del original), y anchos fijos por sitio en `MediaPolicy` (`image_width`, `thumb_width`) para que la galería de Capital tenga `srcset` (decisiones de Andrés, 8 dic., paso 1). **No:** exigir el sufijo `-{W}x{H}`: dejaría el 95 % de las portadas de Londoño Gómez con el original.
- **Sí:** respaldo silencioso con nuestro dibujo cuando una imagen falla. **No:** proxy ni `Referer` falsificado ante un `403`. Eludir una medida técnica es justo lo que convierte el enlace en infracción en la jurisprudencia europea, y en Colombia podría tratarse como elusión de una medida tecnológica.
- **Sí:** leer los medios del HTML que ya se descarga, sin pedidos nuevos. **No:** visitar las imágenes ni hacer un chequeo diario automático (regla de una visita por sitio al día).
- **Sí:** recorridos de Matterport y 360 como enlaces. **No:** iframe: los términos de Matterport (ago. 2026) no autorizan expresamente a terceros y prohíben "deep link". Queda para la licencia.
- **Sí:** YouTube embebido detrás de un botón propio, sin miniatura. **No:** el iframe al cargar la página (cookies y peticiones a Google sin clic); **no:** la miniatura de `ytimg.com` (también llama a Google antes del clic).
- **Sí:** `media_allowed` en la API, un solo lugar, efectivo con un `UPDATE` y un build. **No:** borrar en el scraper (un error de configuración borraría datos que mañana se querrían).
- **Sí:** reemplazar los medios del proyecto en cada lectura. **No:** append-only con `first_seen` y `last_seen`: no hay histórico que proteger y lo que la constructora quitó no debe seguir visible.
- **Sí:** sin medios para proyectos `not_published` (SPEC 13). **No:** mostrarlos: la constructora ya no los publica y sus URLs suelen romperse.
- **Sí:** el latido de la imagen mientras carga y el fundido al llegar, como en la búsqueda de Airbnb (pedido de Andrés, 8 dic.), solo en el bloque de la imagen. **No:** textos de "Cargando"; **no:** esqueleto de los textos de la tarjeta, que ya vienen en el HTML; **no:** un barrido brillante (shimmer), que Airbnb no usa en ese video.
- **Sí:** `preconnect` a los hosts de las constructoras y una sola imagen con prioridad alta por página. **No:** `preload` de imágenes (con `srcset`, el navegador puede bajar dos veces si el `imagesrcset` no coincide), ni `preconnect` a todos los hosts del catálogo (cada uno abre una conexión aunque no se use).
- **Sí:** un solo script de delegación para `load` y `error`. **No:** hidratar la galería de la ficha solo para saber cuándo carga cada imagen.
- **Sí:** relacionar planta y recorrido con su tipología por área, a dos decimales, igual que el scraper ya relaciona tipologías renombradas. **No:** el modelo de IA: la regla determinista se puede probar y no cuesta tokens. **No:** asignar una planta ambigua: mejor sin planta que con la de otra tipología.
- **Sí:** "Planta y recorrido" en una sola columna. **No:** dos columnas: la tabla no cabe en 1120 px.
- **Sí:** galería en collage con diálogo de todas las fotos, como Airbnb (pedido de Andrés, 8 dic.). **No:** la fila con scroll-snap en escritorio, que mostraba una imagen y media. En el collage las celdas recortan con `object-cover`, pero el diálogo muestra cada imagen completa: la obra se puede ver entera sin alteración.
- **Sí:** las tools del asesor sin URLs de medios. **No:** dárselas al modelo: no las necesita para responder y son texto no confiable.
- **Sí:** correo con Cloudflare Email Routing. **No:** el correo personal publicado, ni un formulario (endpoint nuevo, Turnstile y almacenamiento de datos personales).
- **Sí:** imágenes de prueba generadas por nosotros y servidas en local. **No:** fotos reales o del kit en el repo (licencia UI8, `DESIGN.md:111`).

- **Sí:** la portada es el `og:image` de la ficha, la imagen que la constructora eligió (decisión de Andrés, 9 dic.). **No:** la foto de la tarjeta de su listado, que en Capital es casi siempre una piscina; **no:** usarla solo cuando tiene `mini_`, porque 16 de 21 seguirían con una amenidad. Se acepta el peso: el límite por portada pasa de 60 a 120 KB.
- **Sí:** flechas y puntos al pasar el mouse en la tarjeta, como Airbnb, y deslizar en el celular (decisión de Andrés, 9 dic.). **No:** que las fotos pasen solas, que sería un tercer bucle y no se puede usar con teclado; **no:** cambiar de foto según la posición del mouse, menos evidente.
- **Sí:** la imagen principal como portada solo en Capital. **No:** en Londoño Gómez, donde ya se ve en 10 de 13 y en los otros 3 costaría ~500 KB por tarjeta (River Park mostraría una piscina).
- **Sí:** hasta 15 fotos por proyecto (decisión de Andrés, 9 dic.), una muestra amplia que deja el resto en el sitio de la constructora. **No:** la galería completa (hasta 128 en Capital): es más difícil de defender sin licencia y le quita a la persona motivos para visitar a la constructora, que es lo que ella recibe a cambio; **no:** quedarse en 8, que en Capital es menos de una sexta parte de la mediana.
- **Sí:** las fotos de la tarjeta se piden solo al primer gesto, y como máximo 5 por tarjeta. **No:** precargarlas, que multiplicaría el peso del listado.
- **Sí:** el plano en un diálogo dentro de la página, con el latido de `media-pulse`. **No:** un spinner, que sería un bucle nuevo fuera del kit; **no:** la pestaña nueva como único camino, que obliga a cerrarla.
- **Sí:** aceptar el LCP de las fichas de Londoño Gómez en el celular, limitado por el original de su primera foto (decisión de Andrés, 10 dic.). **No:** usar el recorte de 420 px como primera imagen en el celular: bajaría el LCP, pero la foto principal se vería borrosa.
- **Sí:** "Ver video", sin decir qué muestra. **No:** "avance de obra", que no siempre es cierto y no se detecta.
- **Sí:** diferir con JavaScript las imágenes de la galería después de la primera (decisión de Andrés, 9 dic.). **No:** mostrar en el celular una sola foto: se perdería el deslizar. Sin JavaScript, esas celdas muestran el dibujo.

## Riesgos identificados

| Riesgo | Mitigación |
| --- | --- |
| Una constructora activa protección anti-hotlink | Respaldo con el dibujo; el paso 1 lo detecta al inicio; se habla con ella (licencia) |
| Una constructora pide retirar sus imágenes | `media_allowed = false` y `deploy-web.yml` a mano: menos de 48 horas |
| Una planta queda en la tipología equivocada (dos tipologías con áreas casi iguales, o un área mal extraída) | Solo coincidencia exacta a dos decimales y única; revisión manual de 5 fichas en el PR; `media_unassigned` en el log |
| Rediseño del sitio: los selectores dejan de encontrar medios | Warning cuando una ficha que tenía medios queda sin ellos; el criterio de 80 % en el PR; se revisa con el scraper |
| Imágenes pesadas del origen bajan el LCP | Variantes pequeñas en tarjetas y `srcset` en la galería; `loading="lazy"` salvo la primera, medidas fijas, Lighthouse CI; si empeora, la licencia permite optimizar |
| Una constructora no publica variantes pequeñas, o las cambia de nombre | Se usa la original, `thumb_url` nulo; el criterio del 80 % lo detecta; se revisa el selector |
| Una URL de medios maliciosa (otro host, `javascript:`, rastreo) | Validación en el dominio, hosts por sitio, CSP `img-src` solo con los hosts del catálogo |
| La CSP bloquea imágenes de un host nuevo (CDN) | `mediaHostsFrom` sale del mismo catálogo del build; test e2e sin violaciones |
| Zona gris legal sin jurisprudencia colombiana | Crédito, enlace, leyenda, sin copias, retiro rápido; concepto de la DNDA o abogado antes de monetizar (doc de estrategia) |

## Fuentes

- Doc del proyecto *Estrategia de imágenes de las constructoras* (6 dic. 2026), con el marco legal y sus fuentes: Ley 1915 de 2018, Decreto 370 de 2026, Circular 004 de 2024 de la SIC, términos de Matterport y de YouTube, TJUE VG Bild-Kunst.
- HTML crudo de Constructora Capital del 4 nov. (`data/raw/`, no versionado) y la ficha de Parc Avignon de Londoño Gómez, revisada en vivo el 6 dic.
- `node_modules/astro/dist/core/csp/runtime.js:9-17` (Astro 7.4.13): cómo se fusionan las directivas insertadas.
