<script setup>
import { ref, watch, onMounted, onBeforeUnmount, nextTick } from 'vue'
import L from 'leaflet'
import { validPoint } from '../catalog.js'
import { useI18n } from '../i18n.js'
const props=defineProps({points:{type:Array,default:()=>[]},origin:Object,selectable:Boolean,route:Object})
const emit=defineEmits(['select','center'])
const {t}=useI18n()
const host=ref(null)
let map,layer,observer,first=true
function refresh(fit=false) {
  if(!map)return
  layer.clearLayers()
  const bounds=[]
  for(const item of props.points) {
    const p=item.location;if(!validPoint(p))continue
    const coords=[p.lat,p.lon];bounds.push(coords)
    const marker=L.circleMarker(coords,{radius:6,color:'#fff',weight:2,fillColor:'#147faf',fillOpacity:0.92}).addTo(layer)
    const tooltip=document.createElement('span');tooltip.textContent=item.name
    marker.bindTooltip(tooltip)
    if(!props.selectable)marker.on('click',()=>emit('center',item.code))
  }
  if(validPoint(props.origin)) {
    const pos=[props.origin.lat,props.origin.lon];bounds.push(pos)
    const pin=L.circleMarker(pos,{radius:10,color:'#fff',weight:3,fillColor:'#e28727',fillOpacity:1}).addTo(layer)
    const tooltip=document.createElement('span');tooltip.textContent=t('origin');pin.bindTooltip(tooltip)
  }
  if(props.route?.geometry?.type==='LineString') {
    const line=L.geoJSON(props.route.geometry,{style:{color:'#1772a3',weight:5,opacity:.85}}).addTo(layer)
    bounds.push(...line.getBounds().isValid()?[line.getBounds().getSouthWest(),line.getBounds().getNorthEast()]:[])
  }
  if(props.selectable&&!fit&&!first&&validPoint(props.origin)&&!map.getBounds().contains([props.origin.lat,props.origin.lon]))map.setView([props.origin.lat,props.origin.lon],12,{animate:false})
  if(fit||first) {
    first=false
    if(bounds.length>1)map.fitBounds(bounds,{padding:[28,28],maxZoom:13,animate:false})
    else if(bounds.length===1)map.setView(bounds[0],props.selectable?12:13,{animate:false})
    else map.setView([42.75,-7.95],8,{animate:false})
  }
}
onMounted(async()=>{
  await nextTick()
  if(!host.value)return
  map=L.map(host.value,{preferCanvas:true,scrollWheelZoom:false,keyboard:true,zoomAnimation:false,fadeAnimation:false,markerZoomAnimation:false}).setView([42.75,-7.95],8)
  const cfg=globalThis.PORTAL_CONFIG??{}
  const attribution=document.createElement('span');attribution.textContent=cfg.tileAttribution||'© OpenStreetMap contributors'
  L.tileLayer(cfg.tileUrl||'https://tile.openstreetmap.org/{z}/{x}/{y}.png',{maxZoom:19,attribution:attribution.outerHTML+' · <a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noopener">OSM</a>'}).addTo(map)
  layer=L.featureGroup().addTo(map)
  if(props.selectable)map.on('click',e=>emit('select',{lat:e.latlng.lat,lon:e.latlng.lng}))
  observer=new ResizeObserver(()=>map?.invalidateSize({pan:false,animate:false}));observer.observe(host.value)
  refresh(true)
})
watch(()=>props.points,()=>refresh(!props.selectable),{deep:false})
watch(()=>props.origin,()=>refresh(!props.selectable),{deep:true})
watch(()=>props.route,()=>refresh(true))
onBeforeUnmount(()=>{observer?.disconnect();map?.stop();map?.remove();map=null})
</script>
<template><div ref="host" class="portal-map" role="region" :aria-label="t('map')" /></template>
