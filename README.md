# Centros Educativos de Galicia 3 — versión 0.7.0

Backend y frontend público 0.7. Django 5.2 LTS, PostgreSQL 16/PostGIS y DRF; Vue 3, Vite, Bootstrap 5 y Leaflet. Sin vacantes ni almacenamiento de datos de visitantes en Django. OSRM es un servicio independiente. Licencia prevista AGPL-3.0, siguiendo el proyecto original (véase NOTICE).

## Frontend 0.6

El nuevo frontend está en [frontend/](frontend/README.md). Conserva la consulta, filtros, orden manual, papelera recuperable y exportación de la versión 2, con catálogo y atribuciones docentes de la API v1, mapa y viajes por OSRM. La interfaz se sirve como aplicación estática; no necesita publicar otro dominio ni crear una base de datos. [Instalación en el stack único de Portainer](deploy/README.md#frontend-06), conservando el backend y su volumen.

## Instalación con GitHub Actions y Portainer

Consulta [deploy/README.md](deploy/README.md) para publicar las imágenes en GHCR y desplegar el stack sin compilar en el servidor.

## Instalación en Debian / Docker Compose (desarrollo local)

Desde el directorio raíz del ZIP:

```sh
cp .env.example .env
# Generar dos secretos diferentes:
openssl rand -hex 32
openssl rand -hex 40
nano .env
```

Asignar el primero a POSTGRES_PASSWORD y el segundo a DJANGO_SECRET_KEY. No compartir ni subir .env. Para producción, ajustar DJANGO_ALLOWED_HOSTS al dominio real, DJANGO_CSRF_TRUSTED_ORIGINS a https://dominio, DJANGO_SECURE_COOKIES=1 y TRUST_PROXY=1 si Nginx es el único proxy de confianza y sobrescribe X-Forwarded-Proto.

```sh
docker compose up -d --build
docker compose logs -f backend
# Cuando termine migrate/collectstatic:
docker compose exec backend python manage.py createsuperuser
docker compose exec backend python manage.py seed_directory --year 2026 --current
```

Puerto local 8086 (cambiar BACKEND_PORT si está ocupado). En pruebas desde otro equipo usar un túnel SSH o el proxy inverso. Para Portainer se recomienda el stack único de producción de deploy/compose.yml, que utiliza imágenes publicadas en GHCR. La base de datos no publica puertos. No eliminar el volumen pgdata si se quieren conservar los datos.

Ejemplo Nginx dentro de un vhost HTTPS ya configurado:

```nginx
location / {
    proxy_pass http://127.0.0.1:8086;
    proxy_set_header Host $host;
    proxy_set_header X-Forwarded-Proto $scheme;
    proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
}
```

Para 0.6 separar /gestion/, /admin/, /api/ y /static/ hacia Django y / hacia el frontend Vue (véase deploy/nginx.frontend.conf.example). Gestión: /gestion/. Administración técnica: /admin/. API: /api/v1/catalog/. No se habilita CORS: usar mismo origen mediante Nginx o configurar CORS explícitamente al integrar el frontend.

## Importación de los centros originales

```sh
# Simulación; descarga el archivo público original desde GitHub.
docker compose exec backend python manage.py import_legacy --download
# Confirmar:
docker compose exec backend python manage.py import_legacy --download --apply
```

También se admite archivo local: copiarlo con `docker compose cp db.min.js backend:/tmp/db.min.js` y ejecutar `docker compose exec backend python manage.py import_legacy --file /tmp/db.min.js --apply`. El importador analiza JSON5, sin ejecutar JavaScript. Por defecto no modifica centros existentes. `--update-existing` es explícitamente destructivo para los campos básicos importados y la oferta educativa, no para las notas, titularidad ni características manuales. Se conserva el dato histórico original internamente, incluidos servicios y jornada. No se asignan servicios históricos al curso actual, ni se presume titularidad ni se inventan códigos INE. Los datos no quedan marcados como verificados. Las coordenadas dudosas se dejan vacías. Importación atómica; la simulación revierte las escrituras. No se descargan imágenes de correo.

## Características

Crear Feature en Admin (tipo boolean, text, number, choice; para choice una lista JSON de cadenas). Las características temporales requieren curso; las permanentes no. Un valor ausente significa desconocido. `false` es un valor explícito, no ausencia. El catálogo incluye únicamente características públicas. No cambiar tipo o temporalidad de una característica con datos: crear otra o migrar conscientemente. Desde la lista de centros, «Asignación masiva de características» permite pegar códigos, validar, previsualizar y confirmar. Valor JSON `true`, `false`, `12`, `"texto"`; vacío elimina el valor para ese curso. Requiere permisos de cambio de centros y alta/cambio/borrado de valores. Django Admin registra operaciones administrativas. Los guardados y borrados normales de centros, enseñanzas y características también generan historial de valores anteriores y nuevos.

## API pública (solo lectura)

**Contrato v1 (backend 0.5 / frontend 0.6):** [especificación](docs/api-v1/README.md), [OpenAPI 3.1](docs/api-v1/openapi.json) y [catálogo de ejemplo](docs/api-v1/examples/catalog-2026.json). El contrato es la referencia estable del frontend.

- GET /api/v1/catalog/?year=2026 — centros públicos activos del ámbito docente, metadatos completos, atribuciones, versión SHA-256 y ETag. Sin year utiliza curso marcado actual; si no existe devuelve únicamente valores permanentes.
- GET /api/v1/centers/?province=27&type=IES&education=eso&q=Lugo — filtros combinables; `education` conserva el filtro histórico de v0.2.
- GET /api/v1/centers/?year=2026&offered_education=fp&fp_family=IFC — oferta anual. Otros filtros: `education_option`, `fp_program`, `fp_grade`. `fp_family` también reconoce familias conocidas sin ciclos identificados; si se combina con grado o programa, exige un programa concreto que cumpla todos los criterios. Los filtros anuales usan el curso seleccionado o el marcado actual.
- Los parámetros lat, lon y radius se rechazan con 400. La API no recibe domicilios ni calcula distancias.
- GET /api/v1/centers/27000010/ — ficha por código, 404 si inactivo o inexistente.
- GET /api/v1/metadata/ — catálogos auxiliares.
- GET /api/v1/attributions/?year=2026 — atribuciones documentadas, ordinarias y condicionadas.
- GET /api/v1/openapi.json — contrato OpenAPI 3.1 versionado.
- GET /api/v1/health/ — estado del proceso HTTP (no comprueba base de datos).

El catálogo devuelve un objeto features por centro; la falta de una clave equivale a desconocido. Las notas internas, snapshot histórico y características privadas no se serializan. Los datos de educación y contacto importados pueden estar desactualizados. Django no llama a OSRM. El frontend futuro podrá descargar el catálogo y operar localmente.

## Comprobaciones antes de producción

```sh
docker compose exec backend python manage.py check
docker compose exec backend python manage.py makemigrations --check --dry-run
docker compose exec backend python manage.py test directory
```

Las pruebas necesitan una base de datos temporal PostGIS y un usuario con permisos de creación de base de datos y extensión. Usar un entorno de pruebas separado. GitHub Actions ejecuta estas comprobaciones antes de publicar la imagen. Dependencias acotadas por versión mayor/menor, sin lockfile. No usar todavía como directorio oficial actualizado.

## Oferta educativa por curso (0.3.0)

En `/gestion/centros/`, abra una ficha y la pestaña **Ensinanzas**. Seleccione el curso académico, marque las etapas y, en Bacharelato o idiomas, las opciones correspondientes. En FP el selector agrupado permite buscar código, nombre, familia o grado y mostrar solo las selecciones. Si solo se conoce la familia, márquela sin ciclos; al seleccionar un ciclo de esa familia se deriva la familia automáticamente. Se puede marcar la oferta parcial o completa; la opción completa exige ciclos identificados si se imparte FP y modalidades/idiomas en los niveles correspondientes. El estado expresa la completitud declarada por quien edita, **no una verificación automática**.

La ficha histórica de `CenterEducation` (incluido su JSON) se conserva y se muestra de solo lectura. El botón «Marcar niveis históricos» permite copiar sus niveles al formulario para revisarlos, pero no guarda nada por sí solo ni copia los detalles históricos. No se asigna un curso a los datos antiguos. Si no está creado el curso, el superusuario puede crearlo en la administración técnica de cursos académicos. El listado de centros permite filtrar por curso, familia FP y estado de oferta. Guardar un curso no modifica los otros. Las nuevas tablas de oferta generan historial de cambios igual que el resto de la ficha.

El catálogo `/gestion/ensinanzas/` permite buscar y editar familias, ciclos y opciones; añadir otros instrumentos, idiomas, modalidades, etc. Los códigos de catálogo existentes y las relaciones de familia/grado de los ciclos quedan fijos para evitar reclasificar el histórico; sus nombres pueden corregirse. Las migraciones 0004 y 0005 instalan las tablas y un catálogo inicial de 27 familias y 188 enseñanzas FP extraído de las ofertas publicadas por la Xunta para 2026/27 (véase `backend/directory/data/README.md`), sin añadir ofertadas a ningún centro. La familia IAD corresponde a la agrupación «Intelixencia artificial e data» publicada por la Xunta. El catálogo inicial no es una lista exhaustiva de todas las titulaciones estatales ni de todas las ofertas modulares/variantes de dual; puede ampliarse desde el catálogo.

Los permisos de las nuevas tablas se crean con las migraciones. Los superusuarios pueden acceder sin ajustes. Para otros usuarios staff, conceder lectura de `annualeducationoffer`, `annualeducationlevel`, `annualeducationoption`, `annualfpprogram`, `annualfpfamily`, `fpfamily`, `fpprogram`, `educationoption` y `centereducation`, junto con alta/cambio/borrado de las cinco tablas anuales y cambio de centro para editar la oferta. Para editar catálogos, añadir permisos de alta/cambio de los correspondientes modelos.

### API anual

La clave histórica `education` conserva la estructura anterior; por privacidad el campo `details` se devuelve vacío y solo se conserva el original en gestión. La nueva clave `education_offer` es `null` si el centro no tiene oferta registrada para el curso solicitado; en caso contrario devuelve `academic_year`, `status`, `source`, `updated_at`, `levels` con opciones, `fp_families` (con `cycles_unknown`) y `fp_programs` con familia y grado. En `/api/v1/metadata/` se incluyen `education_options`, `fp_families`, `fp_programs` y `fp_grades`. La versión 0.4 añade relaciones de atribución entre especialidades y catálogos comunes de enseñanzas, no plazas ni puestos de trabajo de cada centro.

## Novidades 0.4.0

- **Oferta por curso**: `/gestion/oferta/` descarga os tres PDF oficiais de FP 2026/27 (oferta ordinaria, cursos de especialización e programas formativos básicos). Para outras etapas, permite cargar un CSV do directorio da Xunta exportado co filtro de ensinanza correspondente e confirmar o curso e o filtro público. O CSV non acredita por si mesmo a oferta dun curso pasado. Non se crean centros nin se borran ofertas; só se engaden datos positivos seleccionados, con procedencia por fila, estado parcial e revisión de conflitos. As ausencias son informativas. Sincronizar primeiro o directorio e revisar os centros inactivos. Os PDF doutros cursos precisan configurar e verificar as novas fontes.
- **Especialidades docentes**: `/gestion/especialidades/` inclúe códigos de participación do concurso de traslados e atribucións a niveis, opcións e módulos comúns de FP. As relacións teñen fonte e vixencia. O catálogo inicial é parcial: non deduce atribucións pola familia ou polo tipo de centro. Os resultados de centros son destinos *potenciais* segundo a oferta rexistrada, non prazas, horarios docentes, habilitacións individuais nin destinos garantidos. As atribucións pódense manter desde a ficha da especialidade; os corpos, especialidades e módulos, desde a administración técnica.
- **Calidade**: `/gestion/calidade/` sinala fichas activas con datos incompletos, oferta parcial/descoñecida, ciclos sen atribución documentada e incidencias do directorio. Non cambia automaticamente ningún dato.
- **Características**: novas definicións iniciais de xornada, horario, quendas, plurilingüismo, especial dificultade e accesibilidade; sen asignar valores a ningún centro.
- **API**: `/api/v1/centers/?year=2026&specialty=590006` filtra centros con oferta compatible documentada; tamén `body`, `offer_status` e filtros de características públicas (p. ex. `feature=plurilingue:true`, codificar os valores JSON na URL). A ausencia de resultados non implica inexistencia de destino. `/api/v1/attributions/` permite consultar relacións e fontes; `/api/v1/openapi.json` publica o esquema. A API permanece só de lectura.
- **Actualización**: migracións 0006 e 0007 conservan os centros e as ofertas existentes, engaden as táboas novas e instalan catálogos de referencia. Non é necesario repetir a importación legacy. Antes de actualizar, copia da base de datos. Para o panel novo, utilizar o superusuario ou conceder os permisos explícitos de lectura e modificación dos modelos implicados.

Véxanse as fontes, cobertura e límites en [backend/directory/data/README.md](backend/directory/data/README.md).

## Novidades 0.5.0 — preparación do frontend

1. **Actualización:** copia de seguridade PostgreSQL, esperar a que Actions publique a imaxe e actualizar o stack de Portainer mantendo o volume. O arranque aplica 0008–0010; non hai que repetir a importación legacy.
2. **Directorio:** en `/gestion/sincronizacion/`, preparar unha nova comparación, revisar e aplicar a titularidade/tipo dos centros públicos. En `/gestion/calidade/`, revisar centros activos non publicables. A API exclúe os centros inactivos, non públicos, de titularidade descoñecida ou fóra do ámbito docente documentado. Non se borran centros nin se publican altas pendentes automaticamente.
3. **Oferta xeral:** en `/gestion/oferta/`, seleccionar o curso actual e todos os filtros de ensinanza necesarios (infantil, primaria, ESO, Bacharelato, adultos, idiomas, artísticas, etc.) e confirmar que o buscador oficial corresponde á oferta efectiva dese curso. O directorio non identifica o ano nin acredita por si mesmo a oferta efectiva: revisar cada proposta. Se unha consulta falla ou non é verificable, non se engaden datos desa consulta. Non se infire a ausencia de ensinanza a partir de ausencias ou erros.
4. **Oferta FP:** a descarga conserva quendas/modalidades só se aparecen explicitamente na fonte. Revisar e seleccionar cambios por sección. As ofertas sincronizadas son parciais; non se eliminan valores por ausencia na fonte. Pode protexerse a oferta anual de edicións automáticas. As propostas de oferta preparadas coa versión anterior deben volver xerarse.
5. **Características:** sete categorías de referencia, novas definicións sen valores inventados e conservación dos códigos e valores previos. As novas categorías poden engadirse desde o editor.
6. **Atribucións:** 600 relacións adicionais de FP básica e especialización, ampliación de materias galegas e ensinanzas artísticas, e distinción de atribución ordinaria/condicionada. Cobertura parcial; non se deducen postos.
7. **Frontend:** o catálogo público v1 incorpora unha instantánea coherente, metadatos, fontes, características, oferta e atribucións. Non se almacenan datos dos visitantes nin se realizan consultas por raio. OSRM é independente. Vacantes quedan fóra de 1.0.

Alternativa para preparar unha comparación de todas as ensinanzas xerais configuradas desde o shell, sen aplicar cambios:

```sh
python manage.py sync_education --year 2026 --all --confirm-current-offer
# Ou --target inf --target prim --target eso --target bac no canto de --all.
```

As fontes externas poden cambiar ou estar temporalmente indispoñibles. A carga CSV supervisada segue dispoñible cando non se poida verificar a automatización. Non usar esta descarga para cursos históricos. Para novos cursos, revisar as fontes e vixencia das atribucións. Quedan pendentes a revisión da cobertura real das fichas, a ampliación curricular restante e a integración frontend. Véxase [o contrato da API](docs/api-v1/README.md).


## Gestión de centros

Entrar en `/gestion/` con un usuario staff que tenga permiso de ver centros (el superusuario existente puede usar todas las funciones). Permite filtrar, crear centros, editar datos básicos, proteger campos de la sincronización, modificar coordenadas mediante el mapa OpenStreetMap/GeoDjango o coordenadas numéricas, editar la oferta educativa por curso académico conservando los datos históricos, y asignar características con controles según su tipo. Los valores desconocidos no se confunden con `false`. Las pestañas guardan de forma independiente. La gestión requiere los permisos de cada modelo; el admin técnico sigue en `/admin/`. Las definiciones de características se gestionan en el panel `/gestion/caracteristicas/` (alta, edición, borrado si no hay valores; opciones de selección una por línea). Los cursos se gestionan desde el admin. El campo titularidad no aparece en la ficha ni en los filtros del panel, porque el portal se dedica a centros públicos. Se conserva internamente y en la API por compatibilidad. Las altas manuales se marcan como públicas; los centros existentes no se borran ni reclasifican automáticamente.

El historial registra las altas, cambios y borrados realizados por los guardados normales del ORM, desde el panel, admin y comandos (incluye usuario o proceso, valor anterior y nuevo). No es un registro de absolutamente todas las modificaciones SQL: `QuerySet.update()`, `bulk_create()`, cambios externos y operaciones anteriores a esta versión no están cubiertos. Los datos internos nunca se incluyen en la API pública. La edición simultánea desde el panel se comprueba mediante la última revisión del historial.

## Directorio oficial de Xunta

Fuente: [Centros educativos de Galicia — Portal Abertos](https://abertos.xunta.gal/gl/catalogo/ensino-formacion/-/dataset/0257/centros-educativos-galicia), Xunta de Galicia, licencia CC BY-SA 4.0. El panel `/gestion/sincronizacion/` descarga las cuatro exportaciones CSV provinciales y limita la propuesta a centros de titularidad pública. Si la exportación general no identifica la titularidad, contrasta sus códigos con la exportación del buscador oficial filtrada por titularidad pública, comprobando la opción seleccionada, el enlace, el número de resultados y la coherencia de los códigos. Nunca infiere titularidad por la abreviatura del centro. Si no puede verificar el filtro, se detiene sin aplicar cambios. La confirmación es atómica, no repite una propuesta aplicada y se rechaza si los datos de la propuesta han cambiado durante la revisión.

La propuesta se limita además a destinos de los cuerpos docentes de Educación. Los tipos ordinarios se admiten por tipo; los centros artísticos y otros públicos de tipo mixto por código documentado (DOG 211 de 4/11/2026, anexos V–VII; centros especiales con antecedentes CADP o convenio). La lista de códigos debe revisarse cuando cambie la oferta. Los tipos desconocidos, escuelas municipales de música/danza, centros de Mar y otros ajenos o pendientes de verificar figuran en una sección separada, sin altas ni modificaciones. Los registros existentes no se borran ni desactivan; revisión manual. Las propuestas anteriores al filtro no se pueden aplicar.


* Se actualizan únicamente los campos básicos presentes y válidos en el fichero. Los valores vacíos o inválidos no borran valores existentes. Los campos protegidos se respetan.
* Se detecta la ausencia de centros activos, sin borrarlos ni desactivarlos automáticamente. Los centros públicos nuevos seleccionados se crean **inactivos** para revisar su ficha y publicación. Los centros privados y concertados no se importan. Las propuestas pendientes de 0.2.0 no se pueden aplicar: hay que preparar una nueva comparación con el filtro público.
* En el panel se puede seleccionar cada modificación de campo y cada alta de centro; ambas secciones tienen botones de marcar/desmarcar todos. La aplicación es atómica y registra las selecciones realizadas; los cambios no seleccionados quedan sin aplicar y pueden aparecer en una nueva comparación. Los campos protegidos y los centros ausentes siguen siendo informativos.
* Se validan códigos, provincias, columnas, duplicados y coordenadas plausibles. Si la exportación parece incompleta o el esquema es desconocido, se detiene sin aplicar cambios. Las columnas están basadas en la exportación histórica del proyecto v2: verificar la primera descarga real y revisar todas las diferencias antes de confirmar. No adivina sistemas de coordenadas proyectados.
* Esta primera sincronización no modifica enseñanzas, servicios, jornadas ni características propias, porque aún no se ha verificado el contenido o fuente actual de esos datos. La fecha de comprobación global del centro solo se marca desde su ficha; no se presume una verificación integral al importar contacto.

```sh
python manage.py sync_xunta --download                 # simulación, sin modificar la BD
python manage.py sync_xunta --download --apply         # nueva comparación + aplicación
python manage.py sync_xunta --download --ownership-only # revisar titularidades pendientes verificadas
python manage.py sync_xunta --download --ownership-only --apply # confirmar solo titularidad desconocida, sin otras modificaciones
python manage.py sync_xunta --file /tmp/lugo.csv        # CSV con titularidad explícita
python manage.py sync_xunta --file /tmp/lugo-publicos.csv --public-export  # solo si se exportó con el filtro público oficial
python manage.py sync_xunta --batch 1 --apply           # aplicar TODOS los cambios de una propuesta (selección parcial solo desde el panel)
```

La importación genérica de características acepta CSV UTF-8 largo con columnas `code,feature,value[,year,source]`. `value` es JSON (false, true, número o cadena JSON entre comillas correctamente escapadas en CSV); una celda vacía significa borrar el valor. Los códigos de centro, característica, curso y, si se indica, nombre de fuente deben existir. La operación es atómica y simula por defecto.

```csv
code,feature,value
27012012,edixgal,false
27012012,comedor,true
```

```sh
python manage.py import_features caracteristicas.csv --year 2026
python manage.py import_features caracteristicas.csv --year 2026 --apply
```

Para actualizar en Portainer, esperar al resultado de GitHub Actions y descargar la nueva imagen con el volumen PostgreSQL existente. El arranque ejecuta las migraciones y `collectstatic`; no es necesaria una nueva instalación, dominio ni variables de entorno. Hacer copia de seguridad antes de actualizar.


### Sincronización completa y revisión por pestañas

En `/gestion/oferta/`, «Descargar e comparar todas as ensinanzas» reúne todas las fuentes de FP configuradas para el curso y todos los filtros generales disponibles en una sola comparación. Las descargas oficiales (completas o parciales) se ejecutan en el servicio `education-worker` incluido en el Compose, sin mantener abierta la petición HTTP. Sigue disponible la importación CSV manual.

La comparación es positiva: los errores de descarga se muestran como avisos, no como ausencia de oferta. La revisión de directorio y enseñanzas se organiza en pestañas, con selección por sección y aplicación conjunta; no se eliminan enseñanzas automáticamente. La versión 0.7 amplía la comparación con las autorizaciones detalladas y las separa de la oferta efectiva.


### Enseñanzas detalladas y catálogo de puestos (0.7)

- El catálogo de opciones añade tipo y grado/ciclo: instrumentos de música, especialidades de danza, idiomas, títulos de artes y diseño, modalidades de deporte y otras enseñanzas especiales. Las denominaciones oficiales desconocidas se proponen como nuevas opciones para revisión; no se les atribuyen especialidades sin base documental.
- La descarga completa, o «Descargar autorizacións detalladas» en las descargas parciales, consulta las fichas de los centros públicos de enseñanzas especiales. La sección oficial **Listaxe de ensinos autorizados no centro** no garantiza oferta efectiva; se conserva independientemente por curso, opción, denominación, plan y fuente. La comparación solo propone altas. Una ausencia o fallo de descarga no elimina registros.
- Se incorporan atribuciones normativas más específicas para el curso 2026/27 (música, danza, arte dramática, títulos artísticos y atletismo). Las restantes enseñanzas deportivas y títulos sin correspondencia revisada quedan sin atribución específica. Las relaciones condicionadas incluyen su condición explícita y fuente; no se presumen plazas.
- La API v1 mantiene el formato previo e incorpora `authorized_education` y `staffing_catalog` (nulo si no hay documento), y `kind`/`stage` en los metadatos de opciones. En `/api/v1/centers/`, `include_authorized=true` amplía los filtros de enseñanzas y atribuciones; `documented_posts=true` filtra puestos positivos documentados, usando cuerpo y especialidad cuando se indican, independientemente de las atribuciones normativas. El frontend muestra estas evidencias por separado.
- En la ficha privada, pestaña **Postos docentes**, se puede consultar el catálogo agregado por curso. No se almacenan nombres, ocupantes ni vacantes, y no se presume ausencia de puestos cuando no hay catálogo o es parcial.

La Orden de 27 de julio de 2026 (DOG 160, 25 de agosto, anexos I–III) documenta centros modificados, no toda la plantilla de Galicia. Se importan únicamente puestos docentes, no unidades ni categorías inventadas. Las categorías sin correspondencia inequívoca conservan su código original, sin asociar una especialidad. Simulación primero, desde la consola del contenedor backend:

```sh
python manage.py import_staff_catalog --year 2026 --dog-2026
python manage.py import_staff_catalog --year 2026 --dog-2026 --apply
````

Si hay centros excluidos, revise sus códigos y solo entonces repita con `--skip-missing`. Se rechazan diferencias respecto a un catálogo existente salvo que se indique explícitamente `--replace`. Para otras fuentes, CSV UTF-8 separado por punto y coma con cabecera exacta `center_code;category_code;category_name;specialty_code;count` y código de especialidad vacío si no está documentado:

```sh
python manage.py import_staff_catalog --year 2026 --csv /tmp/postos.csv --source-name 'Fonte oficial' --source-url 'https://exemplo.gal/documento'
````

Se exige `--apply` para escribir; `--complete` únicamente para fichas completas acreditadas por el CSV. Las fuentes y sus limitaciones deben revisarse antes de confirmar. Los analizadores se prueban con casos reproducibles; el primer uso real de cada fuente debe comprobar el formato devuelto en el servidor.
