#!/bin/sh
set -eu
# Values are supplied by the administrator, encoded as JSON rather than
# interpolated into executable JavaScript. No visitor information is used.
default_tile="https://tile.openstreetmap.org/{z}/{x}/{y}.png"
config="$(jq -cn \
  --arg osrm "${OSRM_URL:-https://osrm.aquelando.info}" \
  --arg geocoder "${GEOCODER_URL:-}" \
  --arg tile "${MAP_TILE_URL:-$default_tile}" \
  --arg attr "${MAP_TILE_ATTRIBUTION:-© OpenStreetMap contributors}" \
  --arg size "${OSRM_BATCH_SIZE:-75}" \
  '{osrmUrl:$osrm,geocoderUrl:$geocoder,tileUrl:$tile,tileAttribution:$attr,routeBatchSize:($size|tonumber)}')"
printf 'window.PORTAL_CONFIG = %s;\n' "$config" > /usr/share/nginx/html/runtime-config.js
