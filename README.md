# Centros Galicia 3 — backend 0.1.0

Primera iteración independiente. Django 5.2 LTS, PostgreSQL 16/PostGIS, GeoDjango y Django REST Framework. Sin frontend, vacantes, OSRM ni almacenamiento de domicilios. Licencia prevista AGPL-3.0, siguiendo el proyecto original (véase NOTICE).

## Instalación con GitHub Actions y Portainer

Consulta [deploy/README.md](deploy/README.md) para publicar la imagen en GHCR y desplegar el stack sin compilar en el servidor.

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

Puerto local 8086 (cambiar BACKEND_PORT si está ocupado). En pruebas desde otro equipo usar un túnel SSH o el proxy inverso. Para Portainer se recomienda el stack independiente de deploy/compose.yml, que utiliza imágenes publicadas en GHCR. La base de datos no publica puertos. No eliminar el volumen pgdata si se quieren conservar los datos.

Ejemplo Nginx dentro de un vhost HTTPS ya configurado:

```nginx
location / {
    proxy_pass http://127.0.0.1:8086;
    proxy_set_header Host $host;
    proxy_set_header X-Forwarded-Proto $scheme;
    proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
}
```

En el futuro separar /admin/, /api/ y /static/ hacia Django y / hacia Vue. Administración: /admin/. API: /api/v1/catalog/. No se habilita CORS: usar mismo origen mediante Nginx o configurar CORS explícitamente al integrar el frontend.

## Importación de los centros originales

```sh
# Simulación; descarga el archivo público original desde GitHub.
docker compose exec backend python manage.py import_legacy --download
# Confirmar:
docker compose exec backend python manage.py import_legacy --download --apply
```

También se admite archivo local: copiarlo con `docker compose cp db.min.js backend:/tmp/db.min.js` y ejecutar `docker compose exec backend python manage.py import_legacy --file /tmp/db.min.js --apply`. El importador analiza JSON5, sin ejecutar JavaScript. Por defecto no modifica centros existentes. `--update-existing` es explícitamente destructivo para los campos básicos importados y la oferta educativa, no para las notas, titularidad ni características manuales. Se conserva el dato histórico original internamente, incluidos servicios y jornada. No se asignan servicios históricos al curso actual, ni se presume titularidad ni se inventan códigos INE. Los datos no quedan marcados como verificados. Las coordenadas dudosas se dejan vacías. Importación atómica; la simulación revierte las escrituras. No se descargan imágenes de correo.

## Características

Crear Feature en Admin (tipo boolean, text, number, choice; para choice una lista JSON de cadenas). Las características temporales requieren curso; las permanentes no. Un valor ausente significa desconocido. `false` es un valor explícito, no ausencia. El catálogo incluye únicamente características públicas. No cambiar tipo o temporalidad de una característica con datos: crear otra o migrar conscientemente. Desde la lista de centros, «Asignación masiva de características» permite pegar códigos, validar, previsualizar y confirmar. Valor JSON `true`, `false`, `12`, `"texto"`; vacío elimina el valor para ese curso. Requiere permisos de cambio de centros y alta/cambio/borrado de valores. Django Admin registra operaciones administrativas, incluidas las masivas; no es todavía auditoría completa de valores anteriores.

## API pública (solo lectura)

- GET /api/v1/catalog/?year=2026 — centros activos, metadatos de características, versión SHA-256 y ETag. Sin year utiliza curso marcado actual; si no existe devuelve únicamente valores permanentes.
- GET /api/v1/centers/?province=27&type=IES&education=eso&q=Lugo — filtros combinables; respuesta JSON no paginada.
- GET /api/v1/centers/?lat=43.01&lon=-7.55&radius=30 — radio geográfico opcional en kilómetros, no distancia viaria. No se persisten coordenadas de consulta; configurar logs del proxy si se desea evitar registrar query strings.
- GET /api/v1/centers/27000010/ — ficha por código, 404 si inactivo o inexistente.
- GET /api/v1/metadata/ — catálogos auxiliares.
- GET /api/v1/health/ — estado del proceso HTTP (no comprueba base de datos).

El catálogo devuelve un objeto features por centro; la falta de una clave equivale a desconocido. Las notas internas, snapshot histórico y características privadas no se serializan. Los datos de educación y contacto importados pueden estar desactualizados. Django no llama a OSRM. El frontend futuro podrá descargar el catálogo y operar localmente.

## Comprobaciones antes de producción

```sh
docker compose exec backend python manage.py check
docker compose exec backend python manage.py makemigrations --check --dry-run
docker compose exec backend python manage.py test directory
```

Las pruebas necesitan una base de datos temporal PostGIS y un usuario con permisos de creación de base de datos y extensión. Usar un entorno de pruebas separado. Esta entrega no se ejecutó con Django/PostGIS: solo se comprobó sintaxis Python y el parser con una muestra local. La migración inicial se generó a partir de las declaraciones de modelos, no con Django instalado; verificar los comandos anteriores. Dependencias acotadas por versión mayor/menor, sin lockfile. No usar todavía como directorio oficial actualizado.

## Pendiente

Importación genérica CSV/XLSX/ODS, importador actual de Xunta, auditoría de valores previos, roles preconfigurados, integración frontend y documentación OpenAPI. Vacantes quedan fuera de 1.0. El primer backend está pensado para instalación de pruebas y revisión.
