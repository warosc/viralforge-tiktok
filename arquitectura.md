# ViralForge AI — Arquitectura General

> Documento maestro de diseño. Define la arquitectura, los límites entre módulos y las
> convenciones que gobiernan la construcción.
>
> **Estado:** diseño. No hay código todavía (regla de [`01-principal.md`](01-principal.md)).
>
> **Los `NN-*.md` son briefs de ejecución**, no documentos de diseño: cada uno es el prompt de una
> fase. Este archivo es la única fuente de verdad arquitectónica que todos ellos deben respetar.
>
> | Fase | Brief | Construye |
> | --- | --- | --- |
> | 1 | [`01-principal.md`](01-principal.md) | Este documento ✅ |
> | 2 | [`02-backend.md`](02-backend.md) | Backend base: auth, RBAC, DI, errores. Sin IA, sin video |
> | 3 | [`03-db.md`](03-db.md) | Modelo de datos completo (14 tablas) |
> | 4 | [`04-trend-engine.md`](04-trend-engine.md) | Trend Engine (Google Trends, RSS, Reddit, manual) |
> | 5 | [`05-script-service.md`](05-script-service.md) | Script Service (OpenAI, Ollama) |
> | 6 | [`06-voice-service.md`](06-voice-service.md) | Voice Service (Piper, ElevenLabs, Kokoro) |
> | 7 | [`07-video-builder.md`](07-video-builder.md) | Video Builder (FFmpeg, 1080×1920, SRT) |
> | 8 | [`08-publisher.md`](08-publisher.md) | Publisher (review queue, sin publicación automática) |
> | 9 | [`09-frontend.md`](09-frontend.md) | Frontend (Next.js, Shadcn, dark mode) |
> | 10 | [`10-docker.md`](10-docker.md) | Infraestructura Docker completa |

---

## 1. Visión y alcance

ViralForge AI es una plataforma **single-tenant** (una instalación, un dueño, sus propios canales)
que detecta una tendencia y la convierte en un video vertical listo para publicar, sin intervención
manual en el camino feliz.

**Dentro del alcance (v1):**

| Capacidad | Descripción |
| --- | --- |
| Usuarios, roles y permisos | Varios colaboradores sobre la misma instalación. RBAC, no multi-tenant |
| Organizar en proyectos | Un `Project` agrupa canales relacionados; los permisos se asignan por proyecto |
| Detectar tendencias | **Trend Engine**: Google Trends, RSS, Reddit y lista manual. Sin scraping de TikTok |
| Administrar canales | Cada canal define nicho, idioma, voz, estilo visual y plantilla de video |
| Generar guiones | LLM produce título, hook, guion, CTA, hashtags y duración estimada |
| Generar narraciones | TTS por escena, con duración real medida |
| Generar imágenes | Una o más imágenes por escena, según el estilo del canal |
| Construir video vertical | FFmpeg compone 1080×1920: intro, escenas, outro, audio y música |
| Generar subtítulos | SRT alineado al audio real, quemado o como pista externa |
| Revisar y aprobar | **Review queue**: approve / reject / ready-to-publish / programación |
| Preparar publicaciones | Caption, hashtags, miniatura y calendario — **no publica** todavía |
| Mantener historial | Cada video guarda su guion, assets, parámetros y costos |

**Fuera del alcance (v1), pero el diseño no lo estorba:**

- Machine Learning / aprendizaje de rendimiento — hay tablas y puertos preparados, sin implementación.
- Publicación automática a TikTok/YouTube — el puerto `PublisherPort` existe, el adaptador real no.
  El flujo termina en `READY_TO_PUBLISH` y alguien sube el archivo a mano.
- Multi-tenant — decisión explícita, ver [ADR-001](#adr-001--single-tenant-con-rbac).
- **Scraping de TikTok** — prohibido por brief. Las señales de tendencia salen solo de fuentes con
  API o feed público. Es una restricción de diseño, no una limitación técnica.

**Atributos de calidad que mandan sobre el diseño**, en orden:

1. **Reemplazabilidad de proveedores de IA.** El mercado cambia cada trimestre. Cambiar de OpenAI a
   Anthropic, o de ElevenLabs a un TTS local, no debe tocar dominio ni casos de uso.
2. **Resiliencia del pipeline.** Un video son 6–10 pasos caros y lentos; un fallo en el paso 8 no
   puede obligar a repetir los 7 anteriores.
3. **Costo observable.** Cada llamada a IA cuesta dinero real y debe quedar registrada.
4. **Escalabilidad horizontal del render.** FFmpeg es el cuello de botella; debe escalar aparte.

---

## 2. Principios rectores, aplicados

No como lista de buenas intenciones, sino como reglas verificables.

### Clean Architecture

La **regla de dependencia** es unidireccional y se verifica automáticamente (ver
[§12 Convenciones](#12-convenciones)):

```text
interfaces ──▶ application ──▶ domain ◀── infrastructure
                                  ▲                │
                                  └────────────────┘
                            (implementa sus puertos)
```

- `domain/` no importa **nada** externo: ni SQLAlchemy, ni Pydantic, ni FastAPI, ni Celery.
  Solo la biblioteca estándar. Si el dominio necesita un `Decimal` y un `datetime`, los usa; si
  necesita persistir algo, declara un puerto y se olvida.
- `application/` importa `domain` y declara puertos. No sabe si detrás hay Postgres o un dict.
- `infrastructure/` importa ambos e implementa los puertos. Es la única capa con `import sqlalchemy`.
- `interfaces/` (API HTTP y workers Celery) es un traductor delgado: parsea, llama un caso de uso,
  serializa. Sin lógica de negocio.

**Por qué tan estricto:** el dominio de este producto (estados de un video, reglas de un canal,
validez de un guion) es lo único que no va a cambiar cuando cambie el proveedor de IA de moda.
Protegerlo es la inversión con mejor retorno.

### SOLID

| Principio | Dónde se ve |
| --- | --- |
| **S** | Un caso de uso = una operación de negocio. `GenerateScript` no renderiza ni publica. |
| **O** | Agregar un proveedor de TTS = una clase nueva + una entrada en el registry. Cero `if` tocados. |
| **L** | Todo `TTSPort` cumple el mismo contrato: mismo tipo de salida, mismas excepciones de dominio. Un adaptador no puede lanzar `openai.RateLimitError` hacia arriba; lo traduce. |
| **I** | Puertos angostos: `ScriptGeneratorPort` no es un `AIPort` gigante con 14 métodos. |
| **D** | Los casos de uso reciben puertos por constructor. Nunca instancian un adaptador. |

### DRY, con criterio

DRY aplica al **conocimiento**, no a las líneas parecidas. La regla del canal "un video no puede
tener menos de 3 escenas" vive en un solo lugar (el dominio) y la API, el worker y el frontend la
consultan; pero el DTO de la API y la entidad de dominio **son estructuras distintas a propósito**,
aunque hoy tengan los mismos campos. Acoplarlas para ahorrar 20 líneas es el error clásico que
convierte un cambio de API en una migración de base de datos.

### KISS

Tensión real y explícita con Clean Architecture. Dónde cortamos:

- **Sin CQRS.** Un solo modelo de escritura y lectura. Las lecturas complejas del dashboard usan
  *query services* que devuelven DTOs directo desde SQL, saltándose los repositorios — pero eso es
  una excepción documentada, no una segunda arquitectura.
- **Sin event sourcing.** Guardamos estado actual + un log de eventos append-only para auditoría.
- **Sin bus de eventos distribuido.** Celery ya es la cola; no metemos Kafka para 200 videos/día.
- **Sin microservicios.** Un backend monolítico modular. Los límites son de paquete, no de red.
  Si algún día un contexto necesita escalar aparte, los límites ya están trazados.

### Domain-Driven Design, donde tiene sentido

DDD táctico completo **solo en el núcleo**: `Video` y `Channel`. Ahí hay reglas, invariantes y una
máquina de estados que justifica agregados y objetos de valor.

En la periferia (auth, configuración, catálogo de plantillas) hacemos CRUD sin ceremonia. Meter
agregados y eventos de dominio a una tabla de settings es cargo cult.

---

## 3. Vista de contenedores

```mermaid
graph TB
    U[Usuario / Dueño]

    subgraph Edge
        NG[Nginx<br/>reverse proxy · TLS]
    end

    subgraph App
        FE[Frontend<br/>Next.js · SSR + RSC]
        BE[Backend API<br/>FastAPI · uvicorn]
    end

    subgraph Async
        WA[Worker · cola ai<br/>Celery · I/O bound]
        WR[Worker · cola render<br/>Celery + FFmpeg · CPU bound]
        BT[Celery Beat<br/>scheduler · trends]
        FL[Flower<br/>monitoreo de colas]
    end

    subgraph Datos
        PG[(PostgreSQL<br/>estado · historial)]
        RD[(Redis<br/>broker · cache · locks)]
        MO[(MinIO<br/>assets binarios)]
    end

    subgraph Externos
        LLM[LLM<br/>OpenAI · Ollama]
        TTS[TTS<br/>ElevenLabs · Piper · Kokoro]
        IMG[Image API]
        TR[Fuentes de tendencia<br/>Google Trends · RSS · Reddit]
    end

    U --> NG
    NG --> FE
    NG --> BE
    NG -.->|/flower · admin| FL
    NG -.->|/media presigned| MO
    FE -->|REST| BE
    BE --> PG
    BE --> RD
    BE --> MO
    BE -->|encola| RD
    RD --> WA
    RD --> WR
    BT -->|cron| RD
    FL -.->|lee| RD
    WA --> PG
    WA --> MO
    WR --> PG
    WR --> MO
    WA --> LLM
    WA --> TTS
    WA --> IMG
    WA --> TR
```

**Decisiones que se leen en el diagrama:**

- **Dos pools de workers separados.** La cola `ai` es I/O bound (espera respuestas HTTP de LLMs):
  alta concurrencia, poca CPU. La cola `render` es CPU bound (FFmpeg satura núcleos):
  concurrencia = núcleos, o el sistema se ahoga. Mezclarlas significa que un render bloquea 20
  generaciones de guion que solo estaban esperando red. Ver
  [ADR-003](#adr-003--colas-separadas-airender).
- **El frontend nunca habla con MinIO directamente para escribir.** Lee vía URLs presignadas que
  emite el backend; así el control de acceso vive en un solo lugar.
- **Nginx sirve el frontend y hace de proxy** — un solo origen, sin CORS en producción.
- **Flower va detrás de Nginx con autenticación**, nunca expuesto. Flower muestra argumentos de
  tareas, y esos argumentos incluyen `video_id`, prompts y a veces texto de guiones. Publicarlo sin
  auth es filtrar el pipeline entero.
- **Beat solo dispara el polling de tendencias.** Es el único trabajo genuinamente periódico del
  sistema; todo lo demás se encola por acción del usuario.
- **"Externos" es lógico, no físico.** Ollama, Piper y Kokoro corren como contenedores propios en
  la misma red cuando se eligen. Para el backend son idénticos a una API remota — esa es
  precisamente la ventaja del Provider Pattern: la topología no filtra al código.

---

## 4. Modelo de dominio

### 4.1 Lenguaje ubicuo

Estos términos significan **exactamente** esto en código, en la base de datos, en la UI y en las
conversaciones. Sin sinónimos.

| Término | Definición |
| --- | --- |
| **Project** | Agrupador de canales relacionados (ej. *Finanzas ES*). Unidad de organización y **de permisos**: los roles se asignan sobre un Project. No es un tenant — ver [ADR-001](#adr-001--single-tenant-con-rbac). |
| **Channel** | Canal de contenido. Define la identidad editorial: nicho, idioma, voz, estilo visual, plantilla. Es el *contexto* que parametriza toda generación. |
| **Trend** | Una señal de interés detectada por el Trend Engine: término, volumen/score, fuente, fecha. Materia prima de las ideas. |
| **TrendSource** | Un origen de tendencias (Google Trends, un feed RSS, un subreddit, una lista manual). |
| **Video** | La unidad de trabajo y el agregado central. Nace de una idea y atraviesa la máquina de estados hasta quedar listo para publicar. |
| **Script** | El guion de un Video: título, hook, cuerpo, CTA, hashtags, duración estimada. Objeto de valor inmutable: regenerar produce un Script nuevo, no muta el anterior. |
| **Scene** | Un fragmento del Video: un texto, su narración, sus imágenes y su duración. Entidad dentro del agregado Video. |
| **MediaAsset** | Un binario en MinIO con metadatos (tipo, duración, dimensiones, checksum). Agregado propio. |
| **Publication** | El paquete listo para subir: caption, hashtags, miniatura, momento de publicación. |
| **Job** | Una ejecución del pipeline sobre un Video. Registra pasos, intentos, costos y errores. Es lo que el usuario ve en *Trabajos*. |
| **Provider** | Un servicio externo detrás de un puerto (IA o fuente de tendencias). |

Palabras **prohibidas** por ambiguas: *post* (¿Publication o Video?), *clip* (¿Scene o Video?),
*audio* a secas (¿narración o música?), *task* (di **Job** — `task` es solo el detalle de Celery).

**Sobre `Job`:** el brief de datos pide una tabla `Jobs` y el de frontend un menú *Trabajos*. El
lenguaje ubicuo obliga a que dominio, base de datos y UI usen **la misma palabra**, así que `Job` es
el término oficial. Un `Job` agrupa los pasos; cada paso puede tener N intentos de Celery. La
correspondencia **no es 1:1 con una task de Celery** y confundirlas es el error clásico: reintentar
una task no crea un Job nuevo.

### 4.2 Contextos delimitados

```mermaid
graph LR
    IAM[Identity & Access<br/>·soporte·<br/>fase 2]
    WS[Workspace<br/>·soporte·<br/>Projects + Channels]
    TE[Trend Engine<br/>·soporte·<br/>fase 4]
    CG[Content Generation<br/>·CORE·<br/>fases 5-6]
    VP[Video Production<br/>·CORE·<br/>fase 7]
    PB[Publishing<br/>·soporte·<br/>fase 8]
    AN[Analytics<br/>·stub v1·]
    ME[Media<br/>·soporte·]

    IAM --> WS
    WS --> TE
    TE -->|Trend → Idea| CG
    WS --> CG
    CG --> VP
    VP --> PB
    PB -.futuro.-> AN
    AN -.futuro.-> CG
    AN -.futuro.-> TE
    CG --> ME
    VP --> ME
```

| Contexto | Responsabilidad | Núcleo | Brief |
| --- | --- | --- | --- |
| **Identity & Access** | Usuarios, roles, permisos, JWT + refresh tokens. RBAC sobre `Project`. | No | [02](02-backend.md) |
| **Workspace** | Projects y Channels con sus presets editoriales. CRUD sin ceremonia. | No | [02](02-backend.md) · [03](03-db.md) |
| **Trend Engine** | Ingesta de señales de tendencia vía providers. Sin scraping de TikTok. | No | [04](04-trend-engine.md) |
| **Content Generation** | Idea → Script → narraciones → imágenes. Orquesta los providers de IA. | **Sí** | [05](05-script-service.md) · [06](06-voice-service.md) |
| **Video Production** | Escenas + assets → MP4 1080×1920 + SRT. FFmpeg. | **Sí** | [07](07-video-builder.md) |
| **Publishing** | Review queue y paquete publicable. En v1 termina en "listo", no sube. | No | [08](08-publisher.md) |
| **Analytics** | Ingesta futura de métricas. En v1 solo el esquema y el puerto. | No | — |
| **Media** | Almacenamiento y ciclo de vida de binarios. | No | — |

**Por qué el Trend Engine es soporte y no núcleo**, aunque sea vistoso: no toma decisiones de
negocio. Ingiere, normaliza y guarda señales. La ventaja competitiva no está en *leer* Google Trends
—cualquiera lo hace— sino en convertir una señal en un guion que funcione, y eso vive en Content
Generation. Clasificarlo bien evita sobre-invertir ahí.

**La frontera `Trend → Idea` es unidireccional y explícita.** El Trend Engine no sabe que existen los
videos; solo publica tendencias. Content Generation las consume. Si algún día las tendencias se
ingieren de otra forma, el pipeline no se entera.

Las flechas punteadas hacia `Analytics` son el bucle de aprendizaje futuro. Existen en el diseño para
que las métricas ya cuelguen del `Video` y del `Trend` correctos, y no haya que retrofitear la
trazabilidad cuando llegue el ML.

### 4.3 Agregados e invariantes

**Regla:** una transacción modifica **un solo agregado**. Entre agregados se referencia por ID, nunca
por objeto. Esto es lo que mantiene las transacciones cortas y el modelo desacoplado.

```text
User (raíz)         — credenciales; roles asignados por Project
 └── RoleAssignment (VO: role_id + project_id)   ← el RBAC vive aquí

Project (raíz)      — agrupa canales; frontera de permisos, NO de aislamiento
 └── Channel[] ...  referenciados por ID, no contenidos

Channel (raíz)
 ├── ChannelPreset   (VO: voz, estilo visual, plantilla, idioma, intro/outro)
 └── PublishingRules (VO: cadencia, horarios preferidos)

Trend (raíz)        — término, score, fuente, fecha, project_id

Video (raíz)  ◀── el agregado que importa
 ├── Script       (VO inmutable: título, hook, body, cta, hashtags, duración, versión)
 ├── Scene[]      (entidades: orden, texto, asset_ids, duración real)
 ├── VideoStatus  (VO: estado de la máquina)
 └── RenderSpec   (VO: 1080×1920, fps, plantilla, música, intro, outro)

MediaAsset (raíz)   — binario + metadatos; referenciado por ID desde Scene
Publication (raíz)  — referencia video_id; review queue + programación
Job (raíz)          — referencia video_id; log de pasos, intentos, costos, errores
```

**`Project` no contiene a `Channel`.** Son agregados hermanos y `Channel` guarda `project_id`. Si
`Project` fuera la raíz que contiene canales, cargar un proyecto traería sus canales, sus videos y
media Postgres detrás — y cada cambio en un canal bloquearía el proyecto entero. La regla
"una transacción, un agregado" es justamente lo que lo impide.

**`Script` está dentro de `Video`, no aparte.** El brief de datos pide una tabla `Scripts`, y la
tendrá — pero eso es persistencia, no diseño de agregados. Un guion sin su video no significa nada y
sus invariantes (mínimo de escenas, duración dentro del rango del canal) solo se pueden verificar
mirando el `Video`. Ver [ADR-006](#adr-006--el-agregado-no-es-la-tabla).

**Invariantes que el agregado `Video` protege** (y que por eso no pueden vivir en un `if` de un
endpoint):

1. Un `Video` no pasa a `ASSETS_PENDING` sin un `Script` válido.
2. Un `Script` válido tiene ≥ 3 y ≤ 12 escenas, hook no vacío, y duración estimada dentro del rango
   del canal.
3. Las `Scene` tienen orden contiguo empezando en 1. No hay huecos.
4. Un `Video` no pasa a `RENDER_PENDING` si alguna escena carece de narración o imagen.
5. La duración total = suma de duraciones de escenas, **medidas del audio real**, no estimadas.
6. Un `Video` en estado terminal (`PUBLISHED`, `ARCHIVED`) es inmutable.

**Por qué `Script` es objeto de valor inmutable:** regenerar un guion es la operación más común del
producto ("no me gustó, hazlo otra vez"). Con inmutabilidad, `regenerate` crea `Script v2` y deja
`v1` en el historial — comparar versiones y volver atrás sale gratis. Si `Script` fuera mutable,
tendríamos que inventar un mecanismo de versionado aparte.

### 4.4 Máquina de estados del Video

Es el corazón del sistema. **Las transiciones válidas se definen en el dominio** y son la única
forma de cambiar de estado; no existe un `video.status = "x"` en ninguna parte del código.

```mermaid
stateDiagram-v2
    [*] --> DRAFT: crear idea
    DRAFT --> SCRIPT_PENDING: solicitar guion
    SCRIPT_PENDING --> SCRIPT_READY: LLM ok
    SCRIPT_PENDING --> FAILED: agotó reintentos

    SCRIPT_READY --> SCRIPT_PENDING: regenerar
    SCRIPT_READY --> ASSETS_PENDING: aprobar guion

    ASSETS_PENDING --> ASSETS_READY: TTS + imágenes ok
    ASSETS_PENDING --> FAILED: agotó reintentos

    ASSETS_READY --> RENDER_PENDING: solicitar render
    RENDER_PENDING --> RENDERED: FFmpeg ok
    RENDER_PENDING --> FAILED: agotó reintentos

    RENDERED --> IN_REVIEW: entra a review queue
    IN_REVIEW --> APPROVED: approve
    IN_REVIEW --> REJECTED: reject + motivo

    REJECTED --> SCRIPT_PENDING: rehacer guion
    REJECTED --> ASSETS_PENDING: rehacer assets
    REJECTED --> ARCHIVED: descartar

    APPROVED --> READY_TO_PUBLISH: preparar publicación
    READY_TO_PUBLISH --> SCHEDULED: programar fecha
    SCHEDULED --> READY_TO_PUBLISH: desprogramar
    SCHEDULED --> PUBLISHED: marcar publicado
    READY_TO_PUBLISH --> PUBLISHED: marcar publicado
    READY_TO_PUBLISH --> ARCHIVED: descartar

    FAILED --> SCRIPT_PENDING: reintentar
    FAILED --> ASSETS_PENDING: reintentar
    FAILED --> RENDER_PENDING: reintentar
    FAILED --> ARCHIVED: descartar

    PUBLISHED --> [*]
    ARCHIVED --> [*]
```

**`REJECTED` no es terminal, y ahí está su valor.** Rechazar dice *qué* estaba mal, y el reviewer
elige a qué paso volver: si el guion no servía, vuelve a `SCRIPT_PENDING`; si el guion era bueno pero
la voz quedó mal, vuelve a `ASSETS_PENDING` y **no se vuelve a pagar el LLM**. Un `REJECTED` que
obligara a empezar de cero convertiría cada rechazo en el costo completo de un video.

**`SCHEDULED` no publica.** El brief lo prohíbe explícitamente. Programar solo fija
`scheduled_for`; cuando llega la hora, el sistema **notifica**, no sube. La transición a `PUBLISHED`
es siempre un acto humano en v1. Cuando exista `PublisherPort` real, esa misma transición pasa a
dispararse sola — y es el único punto del diseño que hay que tocar.

**Los estados `*_PENDING` son puntos de reanudación.** Un `FAILED` recuerda desde qué paso falló y
vuelve exactamente ahí — nunca al principio. Esto materializa el atributo de calidad #2: si el render
falla, no se regeneran (ni se vuelven a pagar) el guion, las narraciones ni las imágenes.

---

## 5. Estructura de carpetas

```text
viralforge/
├── frontend/                 # Next.js — fase 9
├── backend/                  # FastAPI — fases 2-8
│   ├── src/viralforge/
│   │   ├── domain/           # ← sin dependencias externas
│   │   ├── application/      # ← casos de uso + puertos
│   │   ├── infrastructure/   # ← adaptadores (DB, providers, storage, ffmpeg)
│   │   ├── interfaces/       # ← FastAPI routers + tareas Celery
│   │   └── config/           # ← Configuration Pattern
│   ├── migrations/           # Alembic — ver db.md
│   ├── tests/
│   └── pyproject.toml
├── storage/                  # volúmenes MinIO + init de buckets
├── postgres/                 # init.sql, tuning
├── redis/                    # redis.conf
├── nginx/                    # conf.d, TLS
├── docs/
│   ├── adr/                  # decisiones de arquitectura
│   └── runbooks/
├── docker-compose.yml        # producción
├── docker-compose.override.yml  # desarrollo (hot reload)
└── .env.example
```

El detalle interno de `backend/src/` y `frontend/src/` vive en sus documentos respectivos. Aquí solo
fijamos que **la frontera es la carpeta**: `domain/` no importa de `infrastructure/`, y hay un test
que lo comprueba.

---

## 6. Provider Pattern

El atributo de calidad #1 se materializa aquí. **Puertos en `application/ports/`, adaptadores en
`infrastructure/providers/`.**

### 6.1 Catálogo de puertos

| Puerto | Responsabilidad | Adaptadores | Brief |
| --- | --- | --- | --- |
| `TrendSourcePort` | Consultar un origen → `Trend[]` normalizados | Google Trends, RSS, Reddit, Manual | [04](04-trend-engine.md) |
| `ScriptGeneratorPort` | Idea + preset de canal → Script estructurado | **OpenAI, Ollama** (local) | [05](05-script-service.md) |
| `TTSPort` | Texto + voz → MP3 + duración real | **Piper** (local), **ElevenLabs**, **Kokoro** (local) | [06](06-voice-service.md) |
| `ImageGeneratorPort` | Prompt + estilo → imagen | Replicate/SDXL, OpenAI Images, ComfyUI (local) | — |
| `TranscriptionPort` | Audio → palabras con timestamps → SRT alineado | Whisper API, faster-whisper (local) | [07](07-video-builder.md) |
| `VideoRendererPort` | Escenas + assets + spec → MP4 1080×1920 | FFmpeg (único, pero aislado igual) | [07](07-video-builder.md) |
| `StoragePort` | Guardar/leer/presignar binarios | MinIO (S3), FileSystem (tests) | [06](06-voice-service.md) |
| `PublisherPort` | Subir a plataforma | *Ninguno en v1* — solo el contrato | [08](08-publisher.md) |

Los adaptadores en **negrita** están fijados por los briefs; el resto son la baraja inicial y pueden
cambiar sin tocar el diseño — que es justamente el punto.

**`TrendSourcePort` es el puerto con más variedad detrás**, y por eso el más valioso. Google Trends
devuelve series temporales; RSS, artículos; Reddit, posts con votos; la lista manual, strings que
escribió una persona. El puerto los normaliza a `Trend(término, score, fuente, fecha)` y **la
normalización del score es la decisión difícil**: los upvotes de Reddit y el índice de Google Trends
no son comparables. La regla es que cada adaptador entrega un score **relativo a su propia fuente**
(percentil 0-100 dentro de su ventana), nunca un absoluto — comparar entre fuentes es trabajo del
dominio, con pesos configurables por canal, no del adaptador.

**Por qué `VideoRendererPort` existe si solo habrá FFmpeg:** no es por cambiar de motor, es por
**testabilidad**. Un `FakeRenderer` deja correr todo el pipeline en tests en milisegundos, sin
binarios. Ese es el retorno real del puerto aquí.

**Por qué `PublisherPort` existe sin adaptador:** obliga a que `Publication` se diseñe hoy con los
campos que la API de TikTok va a pedir mañana. El contrato es documentación ejecutable del futuro.

### 6.2 Reglas del contrato

Todo adaptador **debe**:

1. **Traducir errores.** Ningún `openai.APIError` cruza hacia `application`. Se mapea a excepciones
   de dominio: `ProviderUnavailable`, `ProviderRateLimited`, `ProviderRejectedContent`,
   `ProviderInvalidOutput`. Esto es Liskov en la práctica: el caso de uso maneja cuatro errores, no
   el catálogo de tres SDKs distintos.
2. **Reportar costo.** Toda respuesta incluye `ProviderCost` (tokens/caracteres/segundos + moneda).
   El caso de uso lo persiste en el `Job`. Un proveedor que no puede reportar costo, reporta
   **cero explícito** — nunca `None` silencioso. Ollama, Piper y Kokoro corren en local y cuestan
   cero en dinero; ese cero es un dato real, no un dato faltante, y la diferencia importa cuando
   sumes costos por video.
3. **Ser stateless.** Sin estado entre llamadas. Lo hace trivialmente paralelizable en workers.
4. **No conocer el dominio.** El adaptador recibe DTOs de `application`, no entidades. Un adaptador
   que importa `domain.Video` está mal.

### 6.3 Selección: registry + factory

```text
LLM_PROVIDER=openai   ──▶  registry["openai"]  ──▶  OpenAIScriptGenerator(settings.llm.openai)
TTS_PROVIDER=piper    ──▶  registry["piper"]   ──▶  PiperTTS(settings.tts.piper)
TREND_SOURCES=google_trends,rss,reddit  ──▶  [GoogleTrendsSource, RSSSource, RedditSource]
```

Un decorador registra cada adaptador bajo su clave. La factory lee `Settings` y devuelve la
instancia. **Consecuencia buscada:** agregar un proveedor no modifica ningún archivo existente —
Open/Closed literal. Y cambiar de proveedor en producción es una variable de entorno y un restart,
no un deploy.

**Fallback en cadena:** la factory puede componer `Primary → Fallback` (ej. ElevenLabs, y si está
caído, OpenAI TTS). Se configura declarativamente (`TTS_PROVIDER=elevenlabs,openai`) y se implementa
con un adaptador decorador que no conoce a los concretos. El pipeline no se entera.

---

## 7. Flujo de datos: el pipeline

### 7.1 Recorrido completo

```mermaid
sequenceDiagram
    participant FE as Frontend
    participant API as FastAPI
    participant DB as Postgres
    participant Q as Redis
    participant WA as Worker ai
    participant WR as Worker render
    participant P as Providers
    participant S as MinIO

    Note over Q,DB: Beat: poll_trends periódico → Trend[] en Postgres

    FE->>API: POST /videos {channel_id, idea | trend_id}
    API->>DB: Video(DRAFT) + Job
    API->>Q: encola generate_script
    API-->>FE: 202 {video_id, job_id}

    WA->>Q: toma generate_script
    WA->>P: LLM(idea + preset del canal)
    P-->>WA: Script estructurado
    WA->>DB: Script v1 + Scenes, → SCRIPT_READY
    Note over FE,DB: pausa: el dueño aprueba o regenera

    FE->>API: POST /videos/{id}/approve-script
    API->>Q: encola generate_assets (group)

    par por cada escena
        WA->>P: TTS(texto, voz del canal)
        P-->>WA: audio + duración real
        WA->>S: PUT narration/scene-N.mp3
        WA->>P: Image(prompt, estilo del canal)
        P-->>WA: imagen
        WA->>S: PUT image/scene-N.png
        WA->>DB: MediaAsset + Scene.duration
    end

    WA->>DB: → ASSETS_READY
    WA->>Q: encola render (cola render)

    WR->>S: GET todos los assets
    WR->>P: Transcription(audio) → timestamps
    WR->>S: PUT subtitles/final.srt
    WR->>WR: FFmpeg: intro + escenas + outro, 1080×1920 + subtítulos
    WR->>S: PUT output/final.mp4
    WR->>DB: MediaAsset(video) → RENDERED
    WR->>Q: encola prepare_publication

    WA->>P: LLM(caption + hashtags)
    WA->>DB: Publication → IN_REVIEW
    Note over FE,DB: review queue: approve / reject → READY_TO_PUBLISH
```

**El punto de aprobación humana tras `SCRIPT_READY` es deliberado.** El guion es el 5 % del costo y
el 90 % del resultado: aprobarlo antes de gastar en TTS, imágenes y render es la decisión económica
correcta. El pipeline soporta modo `auto_approve` por canal para quien quiera 100 % automático.

### 7.2 Orquestación: Celery chain + fan-out

```python
chain(
    generate_script,
    group(generate_scene_assets.s(scene) for scene in scenes),   # fan-out paralelo
    chord_callback: mark_assets_ready,
    render_video,        # → cola 'render'
    prepare_publication,
)
```

El fan-out por escena es donde se gana el tiempo: 8 escenas × (TTS + imagen) en paralelo son ~15 s en
vez de ~2 min secuenciales.

### 7.3 Idempotencia y reintentos

Regla dura: **toda tarea debe poder re-ejecutarse sin duplicar efectos ni costos.**

| Mecanismo | Cómo |
| --- | --- |
| **Clave de idempotencia** | `(video_id, step, attempt_input_hash)`. Si el paso ya produjo resultado para ese hash, la tarea retorna el existente sin llamar al provider. Esto es lo que evita pagar dos veces por un reintento de red. |
| **Lock distribuido** | Redis lock por `video_id` durante transiciones de estado. Evita que dos workers muevan el mismo video a la vez. |
| **Reintentos** | Backoff exponencial + jitter. Solo para errores *transitorios* (`ProviderUnavailable`, `ProviderRateLimited`). `ProviderRejectedContent` **no se reintenta** — reintentar contenido rechazado por política solo quema cuota. |
| **Límite** | 3 intentos → `FAILED` con `failed_step` y el error persistidos. |
| **Reanudación** | Reintentar un `FAILED` vuelve a `failed_step`, no a `DRAFT`. |
| **Timeouts** | `soft_time_limit` por tarea. El render tiene el suyo, mucho más alto. |

**Consistencia estado/archivo:** el patrón es siempre *subir a MinIO primero, luego commitear en
Postgres*. Un fallo entre ambos deja un objeto huérfano en MinIO (barato, lo barre un job de
limpieza) en vez de una fila apuntando a un archivo inexistente (rompe la UI). Falla hacia el lado
recuperable.

---

## 8. Estrategia de configuración

**Configuration Pattern con `pydantic-settings`.** Reglas:

1. **Un solo objeto `Settings`**, compuesto de settings por dominio (`DatabaseSettings`,
   `LLMSettings`, `StorageSettings`…), inyectado como dependencia. **Cero `os.getenv()` fuera de
   `config/`.** Es una regla verificada por lint.
2. **Fail fast.** Si falta una variable requerida o `LLM_PROVIDER` apunta a un adaptador no
   registrado, el proceso **no arranca**. Un contenedor que muere al arrancar es infinitamente mejor
   que uno que falla en el paso 4 del pipeline, con el guion ya pagado.
3. **Doce factores.** Toda config por entorno. `.env` solo en desarrollo; en producción, variables
   del orquestador o secretos montados.
4. **Secretos nunca en logs.** Los campos sensibles usan `SecretStr`. El endpoint de diagnóstico
   expone la config con los secretos redactados.
5. **`.env.example` es el contrato** y se mantiene sincronizado por un test que compara sus claves
   contra los campos de `Settings`. Un `.env.example` desactualizado es la causa #1 de "en mi máquina
   sí corre".

Jerarquía: `defaults en código` → `.env` → `variables de entorno` → `override en tests`.

---

## 9. Inyección de dependencias

**Sin framework de DI.** Python tiene el suyo en FastAPI y nos alcanza.

| Contexto | Mecanismo |
| --- | --- |
| **API** | `Depends()` de FastAPI. Providers de dependencias en `interfaces/api/deps.py` construyen casos de uso con sus puertos. |
| **Workers** | Un `Container` explícito y minúsculo (un módulo con funciones factory memoizadas). Celery no tiene `Depends`; la tarea pide `container.generate_script_use_case()`. |
| **Tests** | Se sobreescriben los puertos con fakes. Aquí se cobra toda la inversión: un test del pipeline completo corre sin Postgres, sin Redis, sin FFmpeg y sin gastar un centavo en APIs. |

**Los casos de uso reciben todo por constructor.** Nunca importan `infrastructure`, nunca leen
`Settings`, nunca llaman `datetime.now()` — hasta el reloj es un puerto (`ClockPort`), porque un
pipeline con lógica temporal que no se puede testear determinísticamente es un pipeline que no se
testea.

---

## 10. Almacenamiento de binarios

**Layout en MinIO** — organizado por video para que borrar un video sea borrar un prefijo:

```text
viralforge-media/
└── channels/{channel_id}/
    └── videos/{video_id}/
        ├── narration/scene-{n}-v{version}.mp3
        ├── images/scene-{n}-v{version}.png
        ├── subtitles/final.srt
        ├── thumbnail/cover.jpg
        └── output/final-v{version}.mp4

viralforge-static/          # música, fuentes, watermarks, plantillas
viralforge-temp/            # intermedios de FFmpeg — lifecycle: purgar a 24 h
```

**Reglas:**

- Postgres guarda **la clave del objeto, no la URL.** La URL depende del entorno; la clave no.
  Guardar URLs completas hace que mover de MinIO a S3 sea una migración de datos.
- Los binarios son **inmutables y versionados**. Regenerar la escena 3 escribe `-v2`, no pisa `-v1`.
  El historial que pide el brief necesita que los assets viejos sigan ahí.
- El frontend consume **URLs presignadas de corta vida** que emite el backend. MinIO nunca se expone
  directo.
- `viralforge-temp` tiene política de expiración: FFmpeg genera intermedios grandes y sin una regla
  de retención el disco se llena en semanas.

---

## 11. Estrategia Docker

### 11.1 Servicios

| Servicio | Imagen | Notas |
| --- | --- | --- |
| `nginx` | nginx:alpine | Único puerto expuesto. TLS, proxy, cabeceras de seguridad. |
| `frontend` | build propio | Next.js standalone. |
| `backend` | build propio | uvicorn. Réplicas sin estado. |
| `worker-ai` | **misma imagen que backend** | `--queues=ai --concurrency=16` |
| `worker-render` | build propio (backend + FFmpeg) | `--queues=render --concurrency=<núcleos>` |
| `beat` | misma imagen que backend | Scheduler (poll de tendencias). **Siempre 1 réplica.** |
| `flower` | misma imagen que backend | Monitoreo de colas. Detrás de Nginx **con auth**. |
| `postgres` | postgres:16-alpine | Volumen nombrado. |
| `redis` | redis:7-alpine | AOF activado — perder la cola es perder trabajo pagado. |
| `minio` | minio/minio | + `createbuckets` de un solo uso. |
| `ollama` | ollama/ollama | **Perfil opcional.** Solo si `LLM_PROVIDER=ollama`. |
| `piper` / `kokoro` | build propio | **Perfil opcional.** Solo si el TTS local está activo. |

**`beat` siempre con una sola réplica.** Dos beats es cada trabajo periódico encolado dos veces —
y aquí eso significa consultar Google Trends el doble y duplicar tendencias en Postgres. No hay
elección de líder; se resuelve no escalándolo.

**Los proveedores locales van en `profiles` de Compose.** Quien use OpenAI y ElevenLabs no debe
descargar varios GB de modelos que no va a usar. `docker compose --profile local up` los levanta;
`docker compose up` los ignora. El brief pide que `docker compose up` levante el sistema completo,
y lo hace — con los proveedores cloud, que es el camino por defecto.

**`worker-ai` comparte imagen con `backend`** (DRY en el build: un `pip install`, una superficie de
vulnerabilidades). `worker-render` es la excepción justificada: FFmpeg y sus códecs pesan cientos de
megas que la API no necesita cargar.

### 11.2 Builds

- **Multi-stage siempre.** Etapa builder con toolchain, etapa runtime con solo el resultado.
- **Usuario no-root** en todas las imágenes.
- **Orden de capas por volatilidad:** dependencias primero (cambian poco), código al final (cambia
  siempre). Un cambio de una línea no debe reinstalar el mundo.
- **Healthchecks reales**, no `sleep 10`: `depends_on: condition: service_healthy`.
- **Sin `latest`.** Versiones fijadas. `latest` convierte un `docker compose pull` en una ruleta.

### 11.3 Dev vs producción

Un `docker-compose.yml` base + `docker-compose.override.yml` que Compose aplica solo en desarrollo:
bind mounts, hot reload, puertos de debug, Postgres y MinIO expuestos a localhost.

**Producción no expone nada salvo Nginx.** El resto vive en una red interna sin publicar puertos.
En dev, la override los publica para poder conectar con un cliente SQL.

---

## 12. Convenciones

### Verificadas automáticamente en CI

Una convención que no se verifica es una sugerencia. Estas fallan el build:

| Regla | Herramienta |
| --- | --- |
| `domain/` no importa `infrastructure/`, `interfaces/` ni librerías externas | `import-linter` (contrato de capas) |
| `os.getenv` solo existe en `config/` | `ruff` (regla custom) |
| Formato y lint | `ruff format` + `ruff check` |
| Tipos estrictos en `domain/` y `application/` | `mypy --strict` |
| `.env.example` cubre todos los campos de `Settings` | test de contrato |
| Cobertura de `domain/` ≥ 90 % | `pytest-cov` |

La primera es la más importante: **es lo único que impide que Clean Architecture se degrade a
carpetas con nombres bonitos** en el mes 3, cuando alguien tenga prisa.

### De nombres

| Elemento | Convención | Ejemplo |
| --- | --- | --- |
| Casos de uso | Verbo + sustantivo, imperativo | `GenerateScript`, `RenderVideo` |
| Puertos | Sustantivo + `Port` | `TTSPort` |
| Adaptadores | Proveedor + puerto | `ElevenLabsTTS` |
| Repositorios | Agregado + `Repository` | `VideoRepository` |
| Tareas Celery | `snake_case`, verbo | `generate_scene_assets` |
| Tablas | plural, `snake_case` | `videos`, `media_assets` |
| Endpoints | plural, kebab en acciones | `POST /videos/{id}/approve-script` |
| Eventos | pasado | `ScriptGenerated`, `VideoRendered` |

### De API

- REST, versionada bajo `/api/v1`.
- Operaciones largas → **`202 Accepted` + polling.** Nunca un request HTTP esperando 3 minutos a
  FFmpeg.
- Errores con formato único (RFC 7807 `application/problem+json`). Un solo *shape* de error para que
  el frontend tenga un solo manejador.
- Paginación por cursor en listados. El historial crece sin techo; `OFFSET 10000` no es una opción.

### De Git

- Conventional Commits. Ramas `feat/`, `fix/`, `chore/`.
- Una migración de Alembic por PR, máximo. Dos migraciones en un PR es un merge conflict garantizado.

---

## 13. Errores, observabilidad y seguridad

**Errores en tres niveles:**

1. `domain` lanza excepciones de dominio (`InvalidStateTransitionError`, `ScriptTooShort`).
2. `application` las deja pasar o las traduce a resultados de negocio.
3. `interfaces` las mapea a HTTP (un solo `exception_handler` central) o a política de reintento
   (Celery). **Un `try/except` por endpoint es la señal de que este mapeo se hizo mal.**

**Observabilidad:**

- **Logs estructurados JSON** con `correlation_id` que viaja del request HTTP a través de toda la
  cadena Celery. Sin esto, depurar un video que falló en el paso 6 es leer cuatro contenedores en
  paralelo a ojo.
- **Métricas** por paso: duración, tasa de éxito, costo. Con la vista de costo por video como
  ciudadana de primera clase — es el número que decide si el producto es viable.
- **Trazas** OpenTelemetry (opcional en v1, los ganchos quedan).

**Seguridad:**

- Claves de API **solo** en el backend/workers. El frontend jamás las ve.
- MinIO nunca público; todo por presigned URLs de corta vida.
- Rate limiting en Nginx.
- Validación estricta de entrada en el borde (Pydantic), no en el dominio — el dominio confía en que
  lo que le llega ya está bien tipado, y valida *reglas de negocio*, no formatos.

---

## 14. Decisiones registradas

### ADR-001 · Single-tenant con RBAC

**Decisión:** sin `tenant_id`, sin aislamiento por organización, sin cuotas por plan — **pero con**
usuarios, roles y permisos, y con `Project` como agrupador de canales.

**Razón:** hay que separar dos cosas que se confunden. *Multi-tenant* es **aislamiento**: varios
clientes que no deben verse entre sí, con scoping obligatorio en cada consulta y el riesgo de fuga si
alguien olvida un `WHERE`. *RBAC* es **autorización**: varias personas en la misma instalación con
distintos permisos. Los briefs piden lo segundo y nunca lo primero. Confundirlos habría metido el
costo del multi-tenant sin ningún cliente que lo pague.

**Consecuencia:** migrar a SaaS después implica tocar todo el esquema. Se acepta conscientemente.

**Mitigación:** `Project` ya es la frontera de permisos y agrupa los canales. Un `Organization` futuro
se inserta **encima de `Project`**, no en medio del pipeline: `Video`, `Script` y `Job` nunca
necesitarían enterarse. El daño está acotado a la periferia, que es donde se puede pagar.

### ADR-002 · Sin ML en v1

**Decisión:** ningún modelo entrenado. `Analytics` existe solo como esquema y puerto.
**Razón:** el brief lo excluye explícitamente, y sin datos históricos no hay nada que aprender.
**Consecuencia:** el bucle "aprender del rendimiento" queda diseñado pero no implementado.
**Mitigación:** las tablas de métricas y la trazabilidad `Video → parámetros de generación` se
diseñan **hoy**. Es lo único que no se puede retrofitear: si no guardamos con qué prompt, proveedor y
preset se generó cada video, cuando llegue el ML no habrá dataset. La trazabilidad es la inversión;
el modelo puede esperar.

### ADR-003 · Colas separadas ai/render

**Decisión:** dos pools de workers con imágenes y políticas de concurrencia distintas.
**Razón:** perfiles de recurso opuestos (I/O vs CPU). En una cola única, un render satura los slots
y bloquea tareas que solo esperaban red.
**Consecuencia:** un servicio y una imagen más que mantener.
**Nota de traducción:** [`10-docker.md`](10-docker.md) lista `Celery` y `Worker` como servicios
separados. Se interpretan como `beat` (scheduler) y los workers; en concreto son los cuatro procesos
de la tabla de [§11.1](#111-servicios).

### ADR-004 · Aprobación humana del guion por defecto

**Decisión:** el pipeline pausa en `SCRIPT_READY`; `auto_approve` es opt-in por canal.
**Razón:** el guion es ~5 % del costo y ~90 % del resultado. Validarlo antes de gastar en TTS,
imágenes y render es la decisión económica correcta.
**Consecuencia:** el camino feliz no es 100 % automático por defecto.

### ADR-005 · Monolito modular

**Decisión:** un backend, límites por paquete, no por red.
**Razón:** un equipo, un dominio, volumen moderado. Microservicios aquí serían latencia y ops sin
beneficio.
**Consecuencia:** escalar exige escalar todo el backend. Aceptable — el cuello real es el render, y
ese **ya** escala aparte.

### ADR-006 · El agregado no es la tabla

**Decisión:** [`03-db.md`](03-db.md) pide `Scripts`, `Videos`, `Images` y `Voices` como tablas
hermanas, y las tendrá. El **dominio** sigue tratando `Script` y `Scene` como partes del agregado
`Video`, y `VideoRepository` es el único que lee y escribe esas tablas.

**Razón:** no hay contradicción, hay dos niveles. El esquema relacional normaliza; el agregado define
la frontera de consistencia. Una tabla `scripts` con su `video_id` es normalización correcta y
permite versionado e historial —que el brief pide— sin que eso signifique que exista un
`ScriptRepository` por el que alguien pueda escribir un guion saltándose las invariantes del `Video`.

**Consecuencia:** `VideoRepository` es más gordo que un repositorio por tabla: carga el agregado
completo con joins y lo persiste en una transacción.

**Mitigación:** ese peso es el precio de que las invariantes se cumplan siempre. La alternativa
—un repositorio por tabla— hace que la regla "mínimo 3 escenas" viva en quien recuerde aplicarla.
Para lecturas de UI (listados, dashboard) se usan *query services* que van directo a SQL y devuelven
DTOs, sin cargar agregados; ver [KISS](#kiss).

### ADR-007 · Cero scraping de TikTok

**Decisión:** las señales de tendencia salen solo de Google Trends, RSS, Reddit y listas manuales.
**Razón:** lo prohíbe el brief, y es la decisión correcta igual: scrapear TikTok viola sus términos,
se rompe con cada cambio de su HTML y expone el proyecto a bloqueos.
**Consecuencia:** las tendencias son *proxies* del interés en TikTok, no el dato directo. Un tema
puede explotar en TikTok sin aparecer en Google Trends.
**Mitigación:** es exactamente el hueco que cierra el `Analytics` futuro — el rendimiento real de
*nuestros* videos es la única señal de TikTok que podemos obtener legítimamente, y por eso el bucle
`Analytics → Trend Engine` está dibujado desde hoy.

---

## 15. Fases

Las fases son las de los briefs. Cada una es desplegable y demostrable por sí sola.

| Fase | Brief | Entregable | Criterio de salida |
| --- | --- | --- | --- |
| **1** | [`01-principal.md`](01-principal.md) | Este documento | ✅ Hecho |
| **2** | [`02-backend.md`](02-backend.md) | Backend base: FastAPI, JWT + refresh, RBAC, Swagger, DI, logging, errores, Alembic, tests | `docker compose up` levanta sano; login funciona; el test de capas falla si alguien importa mal |
| **3** | [`03-db.md`](03-db.md) | Modelo de datos completo: 14 tablas, UUID, soft delete, auditoría, índices | Migraciones suben y bajan limpias |
| **4** | [`04-trend-engine.md`](04-trend-engine.md) | Trend Engine + 4 adaptadores + API REST | Tendencias reales de las 4 fuentes en Postgres |
| **5** | [`05-script-service.md`](05-script-service.md) | `GenerateScript` + OpenAI + Ollama + historial | Tendencia → guion aprobable |
| **6** | [`06-voice-service.md`](06-voice-service.md) | TTS (Piper/ElevenLabs/Kokoro) + MP3 + MinIO | Guion → narraciones con duración real |
| **7** | [`07-video-builder.md`](07-video-builder.md) | FFmpeg, intro/outro, SRT automático, worker de render | MP4 1080×1920 descargable |
| **8** | [`08-publisher.md`](08-publisher.md) | Review queue, approve/reject, programación, historial | Paquete listo para subir a mano |
| **9** | [`09-frontend.md`](09-frontend.md) | Next.js, Shadcn, dark mode, responsive, todas las vistas | El flujo completo se opera desde la UI |
| **10** | [`10-docker.md`](10-docker.md) | Infra completa + Flower + healthchecks + volumes + networks | `docker compose up` levanta el sistema entero |

**Dos observaciones sobre este orden**, que conviene tener presentes antes de empezar:

1. **La fase 2 necesita tablas antes de que llegue la fase 3.** El backend base pide usuarios, roles
   y permisos, y esas tablas son un subconjunto de las 14 de `03-db.md`. La fase 2 crea **solo** su
   subconjunto (`users`, `roles`, `permissions`, y las de unión) y la fase 3 completa el resto. Las
   migraciones de Alembic se acumulan; no hay conflicto siempre que la fase 3 no reescriba lo que la
   2 dejó. Alternativa: invertir el orden. Se mantiene el orden de los briefs porque tener auth
   funcionando temprano permite probar todo lo demás con permisos reales desde el primer día.
2. **Las fases 4-8 son backend**, aunque su brief venía dentro del archivo llamado `frontend.md`.
   El frontend real es la fase 9 y consume lo que las anteriores expusieron. Por eso `09-frontend.md`
   dice *"no conectar todavía con IA"*: para entonces la IA ya está detrás de una API REST y el
   frontend solo habla HTTP — no necesita saber que existe.

**La fase 2 es la que decide si esta arquitectura fue buena idea.** Si al terminarla el dominio no se
puede testear completo sin Postgres, sin Redis y sin red, algo se filtró entre capas y hay que
arreglarlo **antes** de la fase 3. Después de la fase 4 ya sale caro.
