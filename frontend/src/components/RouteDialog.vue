<script setup>
import { computed,ref,onMounted,onBeforeUnmount } from 'vue'
import { Clock, Route } from '@lucide/vue'
import { useI18n } from '../i18n.js'
import { routeDetail,roadBreakdown } from '../routes.js'
import { formatDistance,formatDuration } from '../catalog.js'
import AppDialog from './AppDialog.vue'
import MapView from './MapView.vue'
const props=defineProps({center:Object,origin:Object})
const emit=defineEmits(['close','result'])
const {t,locale}=useI18n()
const data=ref(null),loading=ref(true),error=ref(false)
const breakdown=computed(()=>roadBreakdown(data.value))
let controller
async function load(){
  controller?.abort();controller=new AbortController();const signal=controller.signal
  loading.value=true;error.value=false;data.value=null
  try { const r=await routeDetail(props.origin,props.center.location,{signal});if(!signal.aborted){data.value=r;emit('result',props.center.code,r)} }
  catch{if(!signal.aborted)error.value=true}finally{if(!signal.aborted)loading.value=false}
}
onMounted(load);onBeforeUnmount(()=>controller?.abort())
</script>
<template>
  <AppDialog :title="t('routeTitle')" wide @close="emit('close')">
    <h3 class="h5">{{center.name}}</h3>
    <p v-if="loading" role="status">{{t('routeLoading')}}</p>
    <div v-else-if="error" class="alert alert-warning">{{t('routeUnavailable')}} <button class="btn btn-sm btn-outline-primary" @click="load">{{t('retry')}}</button></div>
    <template v-if="data"><div class="route-stats"><span><Clock :size="22"/><strong>{{formatDuration(data.duration)}}</strong></span><span><Route :size="22"/><strong>{{formatDistance(data.distance,locale)}}</strong></span></div><p v-if="data.legs?.[0]?.summary" class="muted">{{data.legs[0].summary}}</p></template>
    <MapView :origin="origin" :points="[center]" :route="data" class="route-map"/>
    <div v-if="data" class="mt-3"><div v-for="(v,k) in breakdown" :key="k" class="road-row"><span><span class="road-dot" :class="k"/>{{t(k)}}</span><strong>{{formatDistance(v.distance,locale)}} · {{formatDuration(v.duration)}}</strong></div><p class="small muted mt-2">{{t('roadDisclaimer')}}</p></div>
    <p class="small muted mb-0 mt-2">{{t('travelEstimate')}}</p>
  </AppDialog>
</template>
