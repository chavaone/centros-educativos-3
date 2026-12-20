# Despliegue con GitHub Actions y Portainer (0.6)

El **único Compose de producción** es `deploy/compose.yml`. Incluye los servicios `db` (PostgreSQL/PostGIS), `backend` (Django), `education-worker` (descargas de enseñanzas en segundo plano, misma imagen Django y misma base de datos) y `frontend` (Vue estático servido por Nginx). OSRM sigue siendo un servicio independiente accesible por HTTPS desde el navegador. El archivo `docker-compose.yml` de la raíz se conserva para desarrollo local del backend.

## 1. GitHub Actions y GHCR

El workflow **PortalCentros - test and publish** prueba y construye backend y frontend en jobs independientes, usando el mismo Compose de producción para verificar los servicios. Solo publica las imágenes si pasan ambas suites. Las imágenes son:

- `ghcr.io/chavaone/centros-educativos-3-backend:latest`
- `ghcr.io/chavaone/centros-educativos-3-frontend:latest`

Cada publicación incluye también `sha-<SHA completo>`. Un tag Git `v0.6.0` publica el tag de versión `0.6.0` para ambas imágenes sin cambiar latest. Los PR prueban sin publicar.

Si los paquetes son privados, autorizar GHCR en Portainer (usuario de GitHub con acceso y PAT classic de solo lectura `read:packages`) o hacerlos públicos en Package settings. No usar el GITHUB_TOKEN de la acción como credencial del servidor.

## 2. Stack único en Portainer

### Actualizar una instalación existente

**Conservar el stack actual y su nombre.** No borrarlo ni crear otro stack para el frontend. El nombre del proyecto Compose y el volumen `pgdata` existente se mantienen; no se modifican las credenciales de PostgreSQL ni el modelo de datos.

1. Hacer una copia de seguridad de PostgreSQL.
2. Esperar que el workflow termine correctamente (ambas imágenes publicadas).
3. En el stack existente, mantener **Compose path: `deploy/compose.yml`** y la rama `refs/heads/main`. Mantener todas las variables actuales y añadir, si se quiere, las variables opcionales del frontend de `deploy/portainer.env.example`. Los valores por defecto publican 8087 en localhost y usan el OSRM histórico.
4. Si se había desplegado un stack separado **solo para el frontend**, detenerlo o eliminarlo antes de actualizar para liberar el puerto 8087. No eliminar el stack que contiene PostgreSQL ni el volumen de datos.
5. Pull and redeploy / Re-pull image. Comprobar que aparecen los cuatro servicios, el backend y la base de datos están saludables y el worker está en ejecución.

### Primera instalación

Stacks > Add stack > Repository:

- Name: el nombre elegido para la instalación (mantenerlo en las actualizaciones).
- Repository URL: `https://github.com/chavaone/centros-educativos-3.git`.
- Repository reference: `refs/heads/main`.
- Compose path: `deploy/compose.yml`.
- Variables: copiar `deploy/portainer.env.example`, generar POSTGRES_PASSWORD y DJANGO_SECRET_KEY distintos y ajustar el dominio real. No subir secretos al repositorio.

La BD no publica puertos. Django escucha en `127.0.0.1:8086` y el frontend en `127.0.0.1:8087`; son configurables. Django aplica las migraciones al arrancar. No poner TRUST_PROXY=1 salvo que Nginx sea el único proxy de confianza y sobrescriba X-Forwarded-Proto.

## 3. Nginx y comprobaciones

En el host con HTTPS de `beta.centroseducativos.gal`, usar [nginx.frontend.conf.example](nginx.frontend.conf.example) en el vhost existente: las rutas /api/, /gestion/, /admin/ y /static/ corresponden a Django, y / al frontend. Conservar certificados y directivas HTTPS. Adaptar los puertos a los reales. Si Nginx está en Docker, adaptar a una red compartida.

```bash
curl -f http://127.0.0.1:8087/healthz
curl -f http://127.0.0.1:8086/api/v1/health/
nginx -t && systemctl reload nginx
```

Comprobar la portada, `/api/v1/catalog/`, `/gestion/` y `/admin/`. No se necesita un segundo dominio. El frontend utiliza la URL relativa de API; si se cambia el dominio, ajustar el vhost y las variables Django. OSRM necesita CORS para el dominio público. Consultar [el README del frontend](../frontend/README.md) para el proveedor de teselas y el buscador externo opcional.

## 4. Inicializar por primera vez

Solo en una base de datos nueva, en Portainer > Containers > backend > Console:

```bash
python manage.py createsuperuser
python manage.py seed_directory --year 2026 --current
python manage.py import_legacy --download
python manage.py import_legacy --download --apply
```

Revisar el resultado de simulación antes de aplicar. El importador contiene datos históricos. No repetir esta inicialización en cada actualización.

## 5. Actualizaciones y GitOps

Tras una publicación correcta, usar Pull and redeploy con Re-pull image en el mismo stack, o GitOps polling. El webhook opcional `PORTAINER_WEBHOOK` se invoca **después de que se publiquen ambas imágenes** en main. No exponer Portainer a Internet solo por esta opción. Si se utiliza polling, puede coincidir con una compilación/publicación en curso: verificar que el workflow terminó y que se descargaron las dos imágenes.

Para fijar versiones, utilizar BACKEND_IMAGE y FRONTEND_IMAGE con tags `:sha-<SHA>` comprobados. No eliminar el stack ni cambiar las credenciales de una base de datos ya inicializada.

## 6. Backup y rollback

Antes de actualizar, respaldar PostgreSQL desde el host (identificar el contenedor db):

```bash
docker exec <contenedor-db> sh -c 'pg_dump -U "$POSTGRES_USER" -d "$POSTGRES_DB" -Fc' > centros-backup.dump
```

Guardar una copia fuera del servidor. Volver a una imagen anterior no revierte automáticamente las migraciones. Nunca ejecutar `down -v` en producción (el workflow lo usa exclusivamente en su entorno de pruebas desechable).

<a id="frontend-06"></a>
## Configuración del frontend

La configuración se lee al iniciar Nginx. Variables opcionales: FRONTEND_PORT (8087 por defecto), FRONTEND_IMAGE, OSRM_URL, OSRM_BATCH_SIZE (75 destinos), GEOCODER_URL, MAP_TILE_URL y MAP_TILE_ATTRIBUTION. No son secretos. Los datos personales no pasan por Django: las coordenadas del origen se envían directamente a OSRM cuando el usuario pide calcular rutas. Los filtros y favoritos se guardan en el navegador; el frontend no contiene una copia de la BD. Verificar el funcionamiento con datos reales antes de producción.


### Descarga completa de enseñanzas

El servicio `education-worker` consume las comparaciones de enseñanza pendientes, sin Redis ni puertos adicionales. Al actualizar el stack, se añadirá automáticamente; el servicio espera a que el backend esté saludable después de migrar. La descarga desde `/gestion/oferta/` ya no depende de la duración de la petición HTTP. Puede cerrarse la pestaña y recuperar el resultado desde «Descargas recentes». Un reinicio del worker vuelve a poner en cola las descargas interrumpidas; ninguna modificación de los centros se efectúa sin la revisión y aplicación explícita. Si una descarga permanece en cola, compruebe los logs del servicio `education-worker`.
