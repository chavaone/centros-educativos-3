# PortalCentros — contrato da API pública v1

**Estado:** contrato v1 ampliado de maneira compatible na versión 0.7.0. A publicación e as comprobacións coa base real deben verificarse no despregamento.

**Versión do contrato:** 1.0.0. Prefixo estable: `/api/v1/`. A versión do backend e a do contrato son independentes.

- [OpenAPI 3.1 (contrato normativo)](openapi.json): rutas, parámetros, respostas e tipos. Úsese para xerar tipos ou cliente.
- [Catálogo de exemplo para o curso 2026/27](examples/catalog-2026.json): fixture autónoma con datos **ficticios**, pensada para implementar o frontend sen depender do despregamento.
- [Exemplo de erro](examples/error.json).

## 1. Límites e responsabilidades

O backend é o rexistro de centros públicos nos que o persoal docente da Xunta pode ter destino, a súa oferta educativa, as características e as atribucións docentes documentadas. A API é anónima, de só lectura e sen credenciais, contas de usuario, cookies de sesión obrigatorias nin modificacións desde o frontend público.

O frontend mantén as preferencias, domicilios, favoritos, filtros e ordenación no navegador; non envía enderezos nin coordenadas de persoas a Django. OSRM é o servizo independente de cálculo de rutas, matrices de distancias e tempos. Non é parte desta API. Non hai endpoints de usuarios, autenticación pública, xeocodificación, cálculo de distancias, vacantes, prazas, horarios individuais ou clasificación personalizada. PostgreSQL/PostGIS almacena as coordenadas dos centros, pero a API nova non realiza consultas por radio xeográfico. A administración e a sincronización seguen autenticadas en `/gestion/` e `/admin/` e non se expoñen como operacións públicas.

Só se publican centros activos, de titularidade pública documentada e dentro do ámbito de destinos docentes da Xunta; novos centros pendentes de revisión, privados, concertados e os de titularidade/ámbito non comprobado non se publican. Os antigos rexistros non confirmados **non deben borrarse**, senón revisarse e quedar no panel de xestión. En 0.5 a regra xa se aplica na API; revisar e regularizar as fichas legadas mediante as fontes oficiais antes do lanzamento público. A ausencia dun centro na API non significa que pechase.

Non se inclúen datos persoais, notas privadas, usuarios, auditoría de edición, campos protexidos nin datos brutos históricos. Teléfono, correo, web e enderezo son exclusivamente institucionais; as observacións públicas son texto plano, non HTML executable.

## 2. Endpoints e uso

Instalación actual de desenvolvemento: `https://beta.centroseducativos.gal`. Usar URL relativas ou base configurable, nunca fixar o dominio no código. En produción, Nginx pode servir o frontend e reenviar `/api/`, `/gestion/`, `/admin/` e os recursos estáticos do backend ao servizo correspondente. En desenvolvemento, configurar o proxy do servidor frontend. Non se require CORS nin cookies cando todo se serve baixo a mesma orixe.

| GET | Resposta | Finalidade |
|---|---|---|
| `/api/v1/catalog/?year=2026` | `Catalog` | Descarga preferente: centros, metadatos e atribucións nunha soa resposta coherente. |
| `/api/v1/centers/?year=2026` | `Center[]` | Listado completo ou filtrado. Sen paxinación no v1. |
| `/api/v1/centers/27000010/?year=2026` | `Center` | Ficha por código oficial (código ilustrativo). |
| `/api/v1/metadata/` | `Metadata` | Catálogos de referencia e cursos dispoñibles. |
| `/api/v1/attributions/?year=2026` | `AttributionSet` | Atribucións documentadas no curso; opcionalmente filtradas. |
| `/api/v1/openapi.json` | OpenAPI | Esquema versionado servido pola 0.5. |
| `/api/v1/health/` | `{"status":"ok"}` | Proba de vida do proceso HTTP, non garantía de conexión á BD. |

Todos os endpoints de datos devolven JSON UTF-8. Non hai operacións POST/PUT/PATCH/DELETE públicas. As rutas rematan en barra, agás `openapi.json`. Os códigos son cadeas, nunca números. As consultas usan `year` como **ano inicial** (inteiro 2026 para 2026/2027); non confundir co texto da etiqueta `academic_year`.

## 3. Catálogo: unha consulta inicial para todo o frontend

Forma da resposta, cos detalles de cada campo no [OpenAPI](openapi.json):

```text
Catalog
 ├─ schema_version = "1.0"
 ├─ year: 2026
 ├─ academic_year: "2026/2027"
 ├─ version: hash SHA-256 de 64 caracteres
 ├─ metadata
 │   ├─ provincias / concellos / tipos / titularidade
 │   ├─ niveis e opcións educativas / cursos
 │   ├─ familias, ciclos e graos de FP
 │   ├─ corpos e especialidades docentes
 │   └─ categorías e definicións de características
 ├─ attributions              (AttributionSet do mesmo curso)
 ├─ centers[]                 (todas as fichas publicadas)
 └─ features[]                (alias compatible de metadata.features)
```

As coleccións independentes teñen exactamente a mesma estrutura que os campos da instantánea. O frontend debe utilizar os datos da mesma descarga para que os filtros locais e as fichas non mesturen revisións ou cursos diferentes. `metadata` contén os catálogos dispoñibles e a lista de cursos, non só os códigos usados no curso. As atribucións inclúen todas as relacións dispoñibles e vixentes no curso solicitado. O catálogo contén as fichas completas públicas para non obrigar a consultas N+1 ao abrir as fichas.

O servidor asigna un hash consistente a todo o catálogo (centros, oferta, atributos, fontes, metadatos e atribucións, excluído o propio campo `version`), evitando cambios de versión por unha data de xeración variable. Orde determinista das coleccións, centros por nome e código. `ETag` é o hash entre comiñas; trátase como token opaco. `Cache-Control: public, max-age=60`; se chega `If-None-Match` coincidente, responde HTTP 304 sen corpo e conserva as cabeceiras de caché. A nova versión indícase se cambia calquera dato público. Compresión HTTP mediante o proxy, con `Vary: Accept-Encoding` cando corresponda. Se o servidor transforma a representación, debe conservar unha semántica HTTP de ETag válida (por exemplo ETag débil do proxy); o cliente non precisa calculalo nin interpretar o seu formato.

O catálogo xérase a partir dunha lectura coherente dos datos do curso, sen mesturar cambios intermedios dunha sincronización. Engadir unha proba de concorrencia ou garantir a lectura coa transacción/snapshot axeitada no backend. Non incluír datos dos usuarios que consulten a API na chave de caché nin na resposta.

Se non hai `year`, usar o curso explicitamente marcado como actual. Se non existe actual, `year` e `academic_year` son `null`, `education_offer=null`, atribucións baleiras e características só permanentes. Non saltar silenciosamente a outro curso: curso explícito inexistente devolve 404. Os cursos anteriores amosan a oferta e as características dese curso, pero os datos básicos do centro son a ficha **actual**, non unha fotografía histórica de enderezos ou contactos.

## 4. Ficha pública dun centro

| Campo | Tipo ou significado |
|---|---|
| `code`, `name`, `short_name` | Código oficial único de 8 díxitos e nomes. |
| `province`, `municipality`, `center_type`, `ownership` | Obxectos `{code,name}`; concello pode ter código INE nulo; tipo pode ser nulo; titularidade sempre pública. |
| `locality`, `address`, `postal_code`, `phone`, `email`, `website` | Cadeas, baleiras se non hai dato. Datos públicos do centro. |
| `location` | `{"lat":43.0,"lon":-7.5}` ou `null`. WGS84 (EPSG:4326); para GeoJSON e OSRM o cliente cambia a orde a lon,lat. Sen localización non se amosa marcador, pero o centro segue no listado. |
| `education_offer` | Oferta anual estruturada ou `null`. |
| `features` | Mapa dinámico de código a valor (booleano, número ou texto). |
| `feature_evidence` | Mapa polos mesmos códigos: fonte pública, ano inicial ou nulo se permanente, última actualización. |
| `source`, `verified_at`, `updated_at` | Fonte do directorio, última verificación global (pode ser nula), actualización da ficha. Datas ISO 8601 con zona horaria. |
| `public_notes` | Texto plano. Pode estar baleiro. |
| `education` | Campo legado, sen curso; CONSIDERAR DEPRECATED. Mantido por compatibilidade, nunca fonte de verdade de oferta do novo frontend. |

Cada fonte contén `name` e `url` (cadea baleira se non hai ligazón); a ausencia de fonte é `null`. Non inventar datas nin fontes, nin usar a última sincronización global como proba de verificación de toda a ficha. As datas de actualización non equivalen a unha revisión oficial.

### Oferta educativa: ausencia non equivale a non ofertar

- `education_offer=null`: aínda non existe rexistro anual; non implica ausencia de ensinanza.
- `status: "partial"`: datos positivos rexistrados, resto descoñecido.
- `status: "complete"`: rexistro declarado completo para o curso e o ámbito revisado; non implica que estea verificada a existencia de todos os postos nin que os datos non poidan cambiar.
- `levels[]`: etapas realmente ofertadas, coas opcións coñecidas (`options[]`, por exemplo modalidades de Bacharelato, idiomas ou instrumentos). Unha opción pertence ao nivel definido no catálogo.
- `fp_families[]`: `cycles_unknown:true` indica familia coñecida sen ciclos identificados; `false` indica que hai polo menos un ciclo identificado, non necesariamente todos.
- `fp_programs[]`: ciclos, grao, familia e fonte, coas variantes positivas coñecidas (`variants[]`) por modalidade, réxime dual e quenda. Nunha variante, cada dimensión pode ser nula. Sen datos de variantes, lista baleira; **non presumir presencial, mañá, dual xeral nin ningunha outra opción**. A modalidade e a dual poden cambiar por curso e por ciclo, non só por centro.
- As ensinanzas só autorizadas, pero non confirmadas como ofertadas, non entran como positivos en `education_offer`. Conservar esa información na xestión interna e identificar a súa evidencia. Os datos legados sen curso non se converten automaticamente en oferta anual: importar fonte datada ou revisión explícita.

Os códigos de etapas, opcións, familias e ciclos proceden dos catálogos de metadatos. Pódense ampliar sen modificar a API nin o frontend. Os códigos existentes conservan significado.

### Características dinámicas

As categorías de referencia teñen código estable, nome galego, nome castelán (ou cadea baleira), e orde. A 0.5 conserva os códigos de características existentes e facilita estes grupos por defecto:

| Código de categoría | Nome | Exemplos de definicións |
|---|---|---|
| `organizacion` | Organización | xornada, horario, quendas-docencia |
| `destinos` | Destinos docentes | especial_dificultade, itinerancia |
| `programas` | Programas | edixgal, plurilingue, seccións bilingües |
| `fp` | Formación profesional | información a nivel do centro; variantes de programa na oferta anual |
| `servizos` | Servizos | comedor, transporte escolar, residencia |
| `infraestrutura` | Infraestrutura | accesibilidade, aparcamento, instalacións |

A lista de exemplos non garante a dispoñibilidade dunha fonte ou que exista un valor na BD. Non inventar valores por defecto. Unha categoría adicional pode crearse polo editor sen modificar o cliente. Cada definición ten
`code`, `name`, `name_es`, `description`, `group` (etiqueta compatible), `group_code`, `kind`, `choices`, `per_year`, `filterable`, `show_on_card`, `order`. Usar a tradución se existe e, no seu defecto, o nome en galego.

Tipos: `boolean` (true/false), `number` (número finito), `text` (cadea), `choice` (unha cadea exacta de `choices`). As opcións existentes usadas como valores non se renombran sen migración. O código, tipo e temporalidade non cambian de significado. Só se expoñen características públicas. O cliente xera filtros e fichas dinamicamente a partir de `filterable`, `show_on_card` e a orde. `features.edixgal === false` é un **valor negativo explícito** (rexistrado como non); falta a clave = descoñecido, nunca false. O número 0 e a cadea baleira gardada son valores explícitos. `null` non é un valor de característica.

## 5. Atribucións docentes e interpretación

A API non publica postos. Publica a relación normativa/documentada dunha especialidade cunha ensinanza, opción ou módulo de FP, independente do centro concreto:

- Especialidade: código de seis díxitos e corpo de participación de tres, sempre cadeas. A antiga variante de sete díxitos `5980xxx` admítese como alias de consulta; devolver código canónico de seis. Os nomes non son identificadores.
- Cada atribución ten exactamente **un** destino: `level`, `option` ou `module`. `module` contén código, nome e código de ciclo; a identidade do módulo é o par ciclo+código. `subject` é a materia/ámbito descritivo (pode estar baleiro).
- `source` é obrigatoria, `first_year` e `last_year` delimitan a vixencia inclusiva; último nulo = sen fin indicado. Só se devolven as vixentes no curso.
- `match_kind: ordinary | conditional`; `conditions`: texto explicativo da condición (cadea baleira se non procede). Unha relación condicionada permite mostrar un centro como posible, cun aviso, non como destino ordinario garantido (por exemplo, apoio ou itinerancia).
- `scope: "potential_only"`; `complete: false` mentres a cobertura da fonte e catálogo non sexa exhaustiva no ámbito consultado. Non inferir cobertura completa nin ausencia de destino de que unha especialidade non teña atribucións.

### Algoritmo de filtrado no frontend (sen chamar a un servizo de cálculo)

1. Seleccionar atribucións da especialidade ou do corpo; se se elixen os dous criterios, a especialidade debe pertencer a ese corpo.
2. Comparar código de nivel con `education_offer.levels`, opción con `levels[].options` ou ciclo do módulo con `fp_programs[].code`. Unha familia sen ciclo **non** basta para deducir atribución FP.
3. Se están activos filtros de etapa/opción ou FP, esixir que a mesma relación positiva corresponda á etapa/opción/ciclo seleccionado. En FP todas as restricións de familia, grao, ciclo e especialidade deben cumprirse no **mesmo ciclo**; un centro non pode combinar ciclos distintos para crear unha coincidencia falsa.
4. Se hai relación ordinaria coincidente, devolver «Compatibilidade documentada da ensinanza»; se só hai condicionadas, «Posible destino condicionado» xunto ás condicións. Mesmo a primeira non confirma que exista un posto nin que o docente concreto poida ocupalo.
5. Se non hai coincidencia, «Sen coincidencia documentada» ou «Datos insuficientes» cando falte oferta, detalle ou cobertura. Non presentar o resultado como imposibilidade de traballar alí. Permitir mostrar centros descoñecidos por separado se o usuario quere.

Non almacenar este resultado na BD nin calcular rankings. O listado filtrado do servidor, se se usa, é unha consulta de relacións positivas e debe concordar co algoritmo local; devolve os mesmos obxectos `Center`, sen valores persoais nin puntuacións.

## 6. Filtros opcionais do listado

O frontend pode facer a maioría localmente; o servidor admite os criterios xa descritos no OpenAPI para integracións ou vistas independentes. Todos se combinan con AND. Un parámetro escalar só pode repetirse se se define como lista (o único repetible é `feature`). Se o código dun filtro de referencia é válido sintacticamente pero non existe, devolver lista baleira; valor malformado, enum non recoñecido, parámetro non admitido ou criterios de pertenza contraditorios devolven 400. O ano explícito inexistente devolve 404.

| Parámetro | Exemplo / comportamento |
|---|---|
| `q` | Lugo; busca sen distinguir maiúsculas e acentos en nome, código, nome curto, concello e localidade. |
| `province`, `municipality`, `type` | 27, 27028, IES. |
| `offered_education`, `education_option` | bac, bac-ciencias. Oferta do curso, non a histórica. |
| `fp_family`, `fp_program`, `fp_grade` | IFC, D3IFC000200, higher. Deben cumprir o mesmo ciclo se se combinan. Familia illada admite familia coñecida sen ciclos. |
| `body`, `specialty` | 590, 590006. Só coincidencias positivas documentadas, ordinarias ou condicionadas; non unha lista exhaustiva de posibles destinos. |
| `offer_status` | missing, partial, complete. |
| `feature` | `edixgal:false`, `xornada:"Continua"`. Pode repetirse para AND. O cliente codifica a URL. Só características públicas filtrables. Tipo e valor válidos; ausencia nin true nin false. |
| `ownership`, `education` | DEPRECATED; só compatibilidade antiga. O novo frontend non debe usalos. A titularidade só admite public. |

O filtro xeográfico de 0.4 (`lat`, `lon`, `radius`) está **fóra do contrato 1.0** e retirouse da API pública en 0.5, devolvendo 400 se se envía. A vista de mapa filtra as coordenadas **dos centros xa descargados**; o frontend fala con OSRM por separado.

Exemplo:

```js
const params = new URLSearchParams({
  year: "2026", province: "27", specialty: "590227",
  fp_family: "IFC", fp_grade: "higher"
});
params.append("feature", "edixgal:false");
const response = await fetch("/api/v1/centers/?" + params, { credentials: "omit" });
if (!response.ok) throw new Error("Non se puido consultar o directorio");
const centers = await response.json();
```

## 7. HTTP, estabilidade e desenvolvemento do frontend

- 200 con JSON. Listado sen coincidencias: 200 con [] (ou envelope de atribucións con array baleiro).
- 304 só para revalidación do catálogo; sen corpo, conservar instantánea xa gardada.
- 400 filtro/parámetro malformado, repetición escalar, coordenadas de usuario, valor inválido.
- 404 ano descoñecido, código de centro inexistente ou ficha non publicada. A resposta é indistinguible para centros privados ou inexistentes.
- 405 método non permitido. 503 indispoñibilidade temporal. Non expoñer trazas, erros SQL nin información interna; erros de infraestrutura do proxy poden non ter JSON (cliente defensivo).
- Erros controlados: `{"error":{"code":"invalid_filter","message":"Filtro non válido.","fields":{"fp_grade":["Grao de FP non válido."]}}}`. Para ano ou recurso inexistente, `not_found`; para método, `method_not_allowed`; para indispoñibilidade, `unavailable`. `fields` pode ser {}. As mensaxes humanas poden cambiar; usar código HTTP e `error.code`.
- API v1 estable: cambios aditivos compatibles, novos códigos e categorías son normais. Non renomear/eliminar campos requiridos ou cambiar tipo/semántica sen nova versión maior. O cliente ignora campos non recoñecidos. Para códigos de catálogo novos, usar a etiqueta dos metadatos; non usar enums pechados en listas controladas polo editor.
- Non concatenar HTML a partir dos textos da ficha. Validar enlaces e renderizar texto plano. O frontend non necesita manter un listado codificado de concellos, ensinanzas, especialidades ou características.

Cliente de arranque (JavaScript sen dependencia de framework):

```js
async function loadCatalog(year) {
  const params = new URLSearchParams();
  if (year != null) params.set("year", String(year));
  const url = "/api/v1/catalog/?" + params;
  const r = await fetch(url, { credentials: "omit", cache: "no-cache" });
  if (!r.ok) throw new Error("Non se puido cargar o catálogo");
  const data = await r.json();
  if (data.schema_version !== "1.0") throw new Error("Versión de catálogo non compatible");
  return data;
}
```

Este exemplo usa a caché HTTP do navegador automaticamente. Se o cliente mantén unha caché propia (por exemplo IndexedDB para consulta sen rede), gardar a instantánea e ETag xuntos por ano/orixe, enviar `If-None-Match` e manexar 304 antes de chamar a `json()`. Non gardar no servidor domicilios, favoritos nin outros datos do usuario.

## 8. Diferenzas coa versión 0.4 e criterios de aceptación da 0.5

A 0.4 xa ten a maioría dos endpoints, os códigos, as fichas, a oferta anual, as características dinámicas, a consulta de atribucións e ETag para catálogo. **A 0.5 implementa os seguintes cambios; a cobertura das fontes e a validación no despregamento seguen requirindo revisión:**

| Cambio de backend | Resultado verificable |
|---|---|
| Oferta non FP | Sincronización de fontes oficiais verificadas por etapa, previsualización, selección, protección de correccións e historial. Diferenciar oferta e autorización; sen atribuír un curso a datos sen evidencia. |
| Ámbito público | Auditoría de datos legados e selección de centros públicos do ámbito docente; inactivos e non confirmados non se expoñen. |
| Catálogo completo | `schema_version`, ano numérico, metadatos e atribucións dentro da instantánea, ETag inclúe todos os campos e a consulta é coherente. |
| Definicións e fontes | Categorías con código estable, novas características por defecto sen valores inventados; procedencia e datas por ficha e característica. |
| Oferta FP | Datos de variantes por ciclo/curso cando haxa fonte; ausencia explícita, sen inferir modalidade ou réxime. |
| Atribucións | Ampliación de graos, ensinanzas e especialidades, incluída normativa galega; relacións condicionadas e garantías de filtrado no mesmo ciclo/nivel. |
| Contrato HTTP | Tipos, erros JSON, filtros, retirada do cálculo de radio; servir o OpenAPI versionado e manter compatibilidade de campos legados sinalados. |

Probas de aceptación, antes de declarar a 0.5 preparada para o frontend:
1. O catálogo, ficha, listado, metadatos e atribucións reais validan co OpenAPI; as referencias por código resolven dentro do catálogo; os datos coinciden para o mesmo curso.
2. Un CEIP e un IES con oferta non FP sincronizada aparecen coas ensinanzas anuais correctas; a sincronización FP mantense, e un curso anterior non cambia.
3. Centro sen oferta anual e centro con oferta parcial mantéñense distinguibles; false, 0 e clave ausente distínguense; centro sen coordenadas segue consultable.
4. Centro non público/inactivo/pendente non aparece en ningunha ruta; non aparecen notas internas nin información identificativa de editores.
5. Completar e editar categorías e catálogos non require modificacións do frontend. Variantes FP sen datos non se etiquetan como presencial/dual/quenda.
6. Os filtros de especialidade, nivel, opción e ciclo non producen coincidencias cruzadas erróneas, nin as condicionadas aparecen como destinos confirmados; manter advertencia de cobertura incompleta.
7. Actualizar calquera dato de metadatos, atribucións ou centro cambia a versión do catálogo. Repetir a descarga sen cambios devolve 304; unha sincronización concorrente non dá un catálogo contraditorio.
8. As consultas non aceptan enderezos, coordenadas de usuarios nin parámetros de raio. Non se implementan rutas de cálculo de distancias, usuarios ou vacantes.
9. Verificar respostas 400/404/405, formato JSON, apertura sen autenticación e descarga comprimida a través do proxy. Verificar os tempos e tamaños reais con todos os centros antes de produción.

**Validación no despregamento:** o frontend pode desenvolver os tipos, carga inicial, filtros e fichas usando a fixture e o OpenAPI versionado. Comprobar que a imaxe 0.5 está realmente despregada no dominio beta antes de usar os endpoints reais. O buscador de ensinanzas da Xunta non acredita o curso nin a oferta efectiva: é necesaria confirmación e revisión. As atribucións e os datos anuais non representan unha cobertura exhaustiva. O campo legado `education.details` devólvese baleiro; o histórico orixinal consérvase na xestión interna.


## Extensión compatible 0.7: autorizacións e postos

Cada centro pode incluír `authorized_education` (lista de `level`, `option`, `source`, `official_label`, `plan`), e `staffing_catalog` (obxecto por curso con `complete`, `source`, `positions` ou nulo se non consta). As opcións dos metadatos inclúen `kind` e `stage`. Son campos aditivos: clientes v1 anteriores poden ignoralos.

`GET /api/v1/centers/?year=2026&specialty=594423&include_authorized=true` inclúe centros con atribución normativa a unha opción oficialmente autorizada, ademais da oferta efectiva. A autorización non confirma que se imparta. O parámetro acepta `true`/`false` (por defecto false).

`GET /api/v1/centers/?year=2026&specialty=597036&documented_posts=true` busca postos documentados cun reconto positivo, non coincidencias potenciais. `body` e `specialty` aplícanse neste caso á especialidade do posto. Unha categoría sen especialidade documentada conserva a denominación orixinal e `specialty: null`. A ausencia de datos non implica ausencia de postos, especialmente se `complete=false`. Non hai datos persoais nin vacantes.
