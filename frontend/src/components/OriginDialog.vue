<script setup>
import { computed, ref, onBeforeUnmount } from 'vue'
import { LocateFixed, Search, MapPin } from '@lucide/vue'
import { useI18n } from '../i18n'
import { validPoint } from '../catalog.js'
import AppDialog from './AppDialog.vue'
import MapView from './MapView.vue'
const props=defineProps({origin:Object,remember:Boolean})
const emit=defineEmits(['close','apply','forget'])
const {t}=useI18n()
const lat=ref(props.origin?.lat??''),lon=ref(props.origin?.lon??''),save=ref(props.remember),notice=ref(''),locating=ref(false)
const query=ref(''),places=ref([]),searching=ref(false),lastSearch=ref(0)
const geocoder=globalThis.PORTAL_CONFIG?.geocoderUrl||''
const point=computed(()=>lat.value!==''&&lon.value!==''?{lat:Number(lat.value),lon:Number(lon.value)}:null)
const valid=computed(()=>validPoint(point.value))
let active=true,controller
function select(p) { lat.value=Number(p.lat.toFixed(6));lon.value=Number(p.lon.toFixed(6));notice.value='' }
function locate() {
  notice.value='';locating.value=true
  if(!navigator.geolocation){notice.value=t('locationError');locating.value=false;return}
  navigator.geolocation.getCurrentPosition(p=>{if(active){select({lat:p.coords.latitude,lon:p.coords.longitude});locating.value=false}},()=>{if(active){notice.value=t('locationError');locating.value=false}},{timeout:12000,maximumAge:0,enableHighAccuracy:false})
}
async function searchPlace(){
  if(!geocoder||!query.value.trim()||searching.value||Date.now()-lastSearch.value<1100)return
  searching.value=true;notice.value='';places.value=[];lastSearch.value=Date.now();controller=new AbortController()
  try {
    const u=new URL(geocoder);u.search=new URLSearchParams({q:query.value.trim(),format:'jsonv2',countrycodes:'es',limit:'5'})
    const r=await fetch(u,{credentials:'omit',signal:AbortSignal.any([controller.signal,AbortSignal.timeout(15000)])})
    if(!r.ok)throw Error()
    places.value=(await r.json()).filter(p=>validPoint({lat:Number(p.lat),lon:Number(p.lon)}))
    if(!places.value.length)notice.value=t('noPlaces')
  }catch{if(active)notice.value=t('placeError')}finally{if(active)searching.value=false}
}
onBeforeUnmount(()=>{active=false;controller?.abort()})
</script>
<template>
  <AppDialog :title="t('changeLocation')" wide @close="emit('close')">
    <p class="muted small">{{t('originInstructions')}}</p>
    <div v-if="geocoder" class="mb-3">
      <form class="d-flex gap-2" @submit.prevent="searchPlace"><input v-model="query" class="form-control" :aria-label="t('searchPlace')" :placeholder="t('searchPlace')"/><button class="btn btn-outline-primary" :disabled="searching||!query.trim()"><Search :size="17"/> {{t('search')}}</button></form>
      <small class="muted">{{t('geocoderPrivacy')}}</small>
      <div v-if="places.length" class="list-group mt-2"><button v-for="p in places" :key="p.place_id" class="list-group-item list-group-item-action" @click="select({lat:Number(p.lat),lon:Number(p.lon)});places=[]">{{p.display_name}}</button></div>
    </div>
    <MapView :origin="valid?point:null" selectable @select="select" class="origin-map"/>
    <small class="muted d-block mt-2">{{t('tilesPrivacy')}}</small>
    <div class="coordinate-fields mt-3">
      <label>{{t('latitude')}}<input v-model="lat" type="number" step="any" min="-90" max="90" class="form-control"/></label>
      <label>{{t('longitude')}}<input v-model="lon" type="number" step="any" min="-180" max="180" class="form-control"/></label>
      <button class="btn btn-outline-primary" :disabled="locating" @click="locate"><LocateFixed :size="17"/> {{t('locate')}}</button>
    </div>
    <p v-if="notice" role="alert" class="alert alert-warning mt-3">{{notice}}</p>
    <label class="check-line mt-3"><input type="checkbox" class="form-check-input" v-model="save"/> {{t('rememberOrigin')}}</label>
    <p class="small muted mb-0 mt-2">{{t('routingPrivacy')}}</p>
    <template #footer><button v-if="origin" class="btn btn-outline-secondary me-auto" @click="emit('forget')">{{t('forgetOrigin')}}</button><button class="btn btn-outline-secondary" @click="emit('close')">{{t('cancel')}}</button><button class="btn btn-primary" :disabled="!valid" @click="emit('apply',point,save)"><MapPin :size="17"/> {{t('apply')}}</button></template>
  </AppDialog>
</template>
