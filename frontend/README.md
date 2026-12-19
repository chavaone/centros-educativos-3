# PortalCentros 0.6 — frontend público

Actualización da aplicación Centros Educativos de Galicia 2 (https://github.com/chavaone/centros-galicia-2), conservando consulta por fichas, filtros, ordenación manual, descartes recuperables, localización e exportación de códigos. Agora utiliza o contrato API v1 da versión 0.5, sen base de datos estática nin contas de visitantes. Galego por defecto, castelán nas preferencias. Código AGPL, véxase a licenza do repositorio.

## Desenvolvemento

Node 24, Vue 3, Vite 8, Bootstrap 5, Leaflet, SortableJS, Lucide e jsPDF. Dependencias exactas e lockfile. Non utiliza jQuery, Vue 2, Webpack 3 nin Google Analytics.

```sh
cd frontend
npm ci
npm test
npm run build
npx playwright install chromium
npm run test:e2e
# backend xa iniciado en localhost:8086
npm run dev
# ou BACKEND_URL=http://outro-host:8086 npm run dev
```

As probas E2E interceptan API v1 cos datos **ficticios** de `docs/api-v1/examples/catalog-2026.json` e simulan OSRM. Non se inclúen datos ficticios na aplicación de produción. A ruta `/api/v1/catalog/` é relativa e o navegador usa revalidación HTTP. Os datos persoais non se incorporan a esa URL. Se a carga falla, a interface permite volver tentar e nunca substitúe os datos reais por exemplos.

## Como funciona

- Curso académico, buscador, provincias, concello, tipo, corpo e especialidade, nivel/opción, familia, grao e ciclo de FP, carácter parcial/completo/descoñecido da oferta, características dinámicas. Non inferir un ciclo dunha familia nin tratar a ausencia dun valor booleano como falso.
- Atribucións normativas locais: os filtros de FP deben coincidir no mesmo ciclo; atribucións ordinarias e condicionadas distínguense. Pódese incluír información insuficiente separadamente pola etiqueta. A oferta histórica non se utiliza como oferta anual confirmada. Non se mostran postos ou vacantes.
- Lista de fichas e mapa; centros sen coordenadas seguen na lista. Ordenación por nome, tempo, distancia viaria, distancia en liña recta ou manual. Arrastre da asa e botóns de subir/baixar (tamén entre páxinas). Exportar todos os resultados filtrados na orde actual como códigos ao portapapeis/TXT, CSV ou PDF. Favoritos e descartes son locais e recuperables.
- Localización: mapa, coordenadas explícitas ou xeolocalización só por solicitude. Por defecto non se garda a orixe en localStorage; a persoa pode activar esa opción. A busca de lugares públicos é opcional (endpoint compatible con Nominatim administrado/configurado). Non hai analytics, contas públicas nin datos dos visitantes na BD Django.
- O botón calcular envía directamente a orixe e as coordenadas públicas dos centros a OSRM. Matrices por lotes de 75 destinos (configurable ata 99), dous lotes concorrentes, tempos e distancias viarias; se OSRM non admite distancias devolve tempos e permite consulta individual. Erros e rutas inexistentes quedan diferenciados. A distancia en liña recta calcúlase no navegador, nunca se presenta como distancia viaria. Ruta individual con mapa e tramos orientativos por referencia/velocidade; non son categorías oficiais nin información de peaxes. Non hai tráfico en tempo real.

## Despregamento

Ver [deploy/README.md](../deploy/README.md#frontend-06) para a imaxe e o stack único de produción xunto co backend e PostgreSQL. O backend 0.5 debe estar despregado. Cambiar de dominio non require recompilar o frontend. O navegador debe poder acceder ao servidor OSRM por HTTPS, con CORS habilitado. O dominio histórico de OSRM é o valor inicial, configurable por `OSRM_URL`. Para produción, elixir un provedor de teselas con capacidade e condicións axeitadas; se se usa o servidor público de OpenStreetMap, respectar a súa [política de uso](https://operations.osmfoundation.org/policies/tiles/). A busca externa está desactivada por defecto para non enviar enderezos privados a servizos públicos. Configurar `GEOCODER_URL` só cun provedor autorizado e respectar a súa política. Non enviar domicilios privados a Nominatim público.

O mapa precisa rede; a lista non depende de que se carguen as teselas ou de que OSRM funcione. Os filtros e favoritos gárdanse no navegador; pódense eliminar en Preferencias. A proba de produción debe verificar o catálogo real, a matriz OSRM completa, a configuración Nginx e os permisos do novo paquete GHCR.
