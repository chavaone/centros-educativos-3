# Despliegue con GitHub Actions y Portainer (backend 0.1.0)

Estos archivos no modifican el modelo de datos ni las funciones del backend. Se conserva `docker-compose.yml` para desarrollo local con compilación. `deploy/compose.yml` es el stack de producción para Docker Standalone: usa imágenes precompiladas, sin build ni env_file local.

## 1. GitHub

Crear un repositorio público vacío `chavaone/centros-galicia-3` (rama main). Antes del primer push, copiar la licencia AGPL original si todavía no está incluida:

```bash
curl -fL https://raw.githubusercontent.com/chavaone/centros-galicia-2/master/LICENSE -o LICENSE
```

Desde la carpeta del proyecto (donde está este directorio `deploy`):

```bash
git init -b main
git add .
git commit -m 'Backend 0.1.0 y despliegue CI con GHCR'
git remote add origin https://github.com/chavaone/centros-galicia-3.git
git push -u origin main
```

La acción `Backend - test and publish` construye la imagen amd64 en un runner Ubuntu, ejecuta las comprobaciones Django y las pruebas con PostGIS desechable y verifica el arranque, la API y los estáticos. Solo publica la imagen que pasó las pruebas. No utiliza los secretos de producción. Publica `sha-<SHA completo>` y `latest` en main. Un tag Git `v0.1.0` publica además `0.1.0` sin cambiar `latest`. Los PR solo prueban. Si usas otro propietario o nombre de repo, ajusta BACKEND_IMAGE en Portainer (la acción construye el nombre automáticamente).

Cuando la primera ejecución sea verde, entra en Packages, abre el paquete backend y cambia su visibilidad a Public en Package settings para descargar sin credenciales. Si lo mantienes privado, configura GHCR en Portainer (usuario de GitHub con acceso y PAT classic de solo lectura `read:packages`; no usar el GITHUB_TOKEN de la acción). No se necesita un PAT para publicar desde el workflow.

## 2. Stack Portainer

Stacks > Add stack > Repository:

- Name: `centros-galicia-3` (conservar este nombre).
- Repository URL: `https://github.com/chavaone/centros-galicia-3.git`.
- Repository reference: `refs/heads/main`.
- Compose path: `deploy/compose.yml`.
- Authentication: desactivada para repositorio público.
- GitOps updates: desactivado inicialmente.
- Environment variables: copiar `deploy/portainer.env.example` rellenando POSTGRES_PASSWORD y DJANGO_SECRET_KEY con dos secretos distintos (`openssl rand -hex 32` y `openssl rand -hex 40`). Ajustar el dominio y conservar localhost,127.0.0.1 para el healthcheck. No subir el archivo rellenado al repositorio.

Deploy the stack. La base de datos queda en un volumen gestionado por Docker, sin puerto publicado. Django migra y recopila estáticos en cada arranque. El puerto del backend queda vinculado al host local; configurar el vhost HTTPS de Nginx (ejemplo en este directorio). Si Nginx está dentro de Docker, adaptar a una red compartida. No poner TRUST_PROXY=1 salvo que el proxy de confianza sobrescriba X-Forwarded-Proto y sea el único acceso público. El healthcheck HTTP comprueba el proceso, no la base de datos.

## 3. Inicializar por primera vez

En Portainer > Containers > contenedor backend > Console > /bin/sh:

```bash
python manage.py createsuperuser
python manage.py seed_directory --year 2026 --current
python manage.py import_legacy --download
python manage.py import_legacy --download --apply
```

Revisar el resultado de simulación antes de aplicar. El importador contiene datos históricos, no actualizados. Comprobar `/admin/`, `/api/v1/health/` y `/api/v1/catalog/`. No ejecutar la inicialización de nuevo en cada despliegue.

## 4. Actualizar

Subir cambios a main; después de que termine correctamente el workflow, en Portainer > Stacks > centros-galicia-3 > Pull and redeploy, activar Re-pull image. No borrar el stack, el volumen ni cambiar credenciales PostgreSQL de una base de datos ya inicializada. Para fijar una versión concreta cambiar BACKEND_IMAGE a `ghcr.io/chavaone/centros-galicia-3-backend:0.1.0` (solo tras publicar el tag correspondiente), o `:sha-<SHA>`.

Opcional: si tu versión/edición ofrece GitOps webhook y puedes alcanzarlo de forma segura desde el runner, habilitar GitOps > Webhook, Re-pull image y Force redeployment, y guardar la URL como secret `PORTAINER_WEBHOOK` en Settings > Secrets and variables > Actions. El workflow lo invocará únicamente tras publicar latest en main. No exponer Portainer a Internet solo por esta opción, no desactivar TLS y no confundir aceptación del webhook con éxito del despliegue. Para un servidor privado o CE sin esa opción, usar la actualización manual; GitOps polling con re-pull/force también es posible si está disponible, pero puede coincidir con una compilación en curso.

## 5. Backup y rollback

Antes de aplicar migraciones nuevas, respaldar PostgreSQL desde el host (identifica el contenedor db del stack):

```bash
docker exec <contenedor-db> sh -c 'pg_dump -U "$POSTGRES_USER" -d "$POSTGRES_DB" -Fc' > centros-backup.dump
```

Comprobar el fichero y guardar copia fuera del servidor. Volver a una imagen anterior no revierte automáticamente las migraciones; comprobar compatibilidad o restaurar una copia de la base de datos según corresponda. Nunca ejecutar `down -v` en producción. La acción CI sí lo usa sobre su volumen desechable.

## Limitaciones

El YAML y los scripts fueron revisados estáticamente; no se ejecutó Docker, Django ni GitHub Actions en el entorno de creación. El primer workflow permitirá verificar el backend real y no publicará nada si una prueba falla. No se ha creado ni publicado el repositorio ni se ha accedido al servidor. El despliegue presupone Docker Standalone amd64 y un Nginx instalado en el host. La licencia completa debe obtenerse antes de publicar si no figura en el ZIP.


<a id="frontend-06"></a>
## Frontend 0.6 — stack estático independiente

**No reinstalar ni sustituir el stack del backend.** El frontend se publica con el workflow `Frontend - test and publish`, con pruebas unitarias, de navegador y de la imagen antes de publicar `ghcr.io/chavaone/centros-educativos-3-frontend:latest`. Si el paquete es privado, configurar permisos de acceso GHCR en Portainer (o hacerlo público en Package settings). El backend 0.5 sigue en su stack, con el mismo volumen PostgreSQL y el puerto existente (8086 por defecto).

1. Esperar que el workflow del frontend termine correctamente. En Portainer crear **otro stack** (por ejemplo `centros-frontend`), método Repository, URL `https://github.com/chavaone/centros-educativos-3.git`, rama `refs/heads/main`, Compose path **`deploy/frontend.compose.yml`**.
2. Importar o copiar las variables de `deploy/frontend.env.example`. El frontend utiliza `FRONTEND_PORT=8087` por defecto. `OSRM_URL` apunta inicialmente al servicio de la versión 2; cambiar por la URL HTTPS pública de tu propio OSRM si procede. `OSRM_BATCH_SIZE` debe ser inferior al máximo de coordenadas configurado en OSRM (por defecto 75 destinos y una fuente). Las variables generan un archivo de configuración al iniciar Nginx: no son secretos ni requieren recompilación. Ver el README del frontend para teselas y buscador opcional.
3. Desplegar. Comprobar `curl -f http://127.0.0.1:8087/healthz` en el servidor. No cambiar `DJANGO_ALLOWED_HOSTS`, `CSRF_TRUSTED_ORIGINS` ni otras variables si se conserva el dominio existente.
4. En el vhost Nginx **existente** de `beta.centroseducativos.gal`, sustituir el antiguo `location /` por los bloques de [nginx.frontend.conf.example](nginx.frontend.conf.example). Conservar configuración HTTPS, certificados y otras directivas necesarias. Adaptar los puertos a los reales. Ejecutar `nginx -t` y, si es correcto, `systemctl reload nginx`.
5. Abrir la portada y comprobar `/api/v1/catalog/`, `/gestion/`, `/admin/`, el cambio de curso, filtros, mapa, exportación y consulta OSRM. El frontend utiliza URL relativas para la API; si cambia el dominio, ajustar el vhost y las variables de Django como antes. OSRM sigue fuera de Django y necesita CORS para el dominio público del frontend.

Para actualizar el frontend usar Pull and redeploy / Re-pull image en su stack cuando la acción esté verde, o GitOps con re-pull. Cambiar el tag del frontend no altera la base de datos. Si hay un problema, volver al bloque anterior `location /` del backend (o fijar una imagen frontend comprobada por SHA). No borrar el stack del backend. El frontend estático no contiene datos de centros ni una copia de la base de datos.

**Privacidad y validación:** no se configura seguimiento de usuarios. Las coordenadas de origen que el usuario elige son enviadas directamente al servicio OSRM al calcular; no pasan por Django. Los registros del servidor de rutas son responsabilidad de ese servicio. La búsqueda de lugares externos se mantiene desactivada por defecto y el mapa requiere teselas externas. Verificar el funcionamiento con datos reales antes de producción.
