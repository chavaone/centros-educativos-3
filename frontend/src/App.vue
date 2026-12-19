<script setup>
import { computed,ref,reactive,shallowRef,watch,onMounted,onBeforeUnmount,nextTick } from 'vue'
import Sortable from 'sortablejs'
import { School,MapPin,Settings,Download,CircleHelp,List,Map as MapIcon,Clock,Route,SlidersHorizontal,Search,ChevronLeft,ChevronRight,RefreshCw,Trash2,X,Star,LocateFixed,Info,LoaderCircle,ArrowDownUp } from '@lucide/vue'
import { provideI18n } from './i18n.js'
import { fetchCatalog,emptyFilters,filterCenters,sortCenters,reorderCodes,readLocal,writeLocal,validPoint,formatDistance,formatDuration } from './catalog.js'
import { linearDistance,loadMatrix } from './routes.js'
import FilterPanel from './components/FilterPanel.vue'
import CenterCard from './components/CenterCard.vue'
import AppDialog from './components/AppDialog.vue'
import OriginDialog from './components/OriginDialog.vue'
import ExportDialog from './components/ExportDialog.vue'
import RouteDialog from './components/RouteDialog.vue'
import MapView from './components/MapView.vue'
const {t,language,locale}=provideI18n()
const savedFilters=readLocal('filters',{})
const filters=reactive({...emptyFilters(),...(savedFilters&&typeof savedFilters==='object'?savedFilters:{}),maxTime:'',maxDistance:''})
if(!Array.isArray(filters.provinces))filters.provinces=[]
if(!filters.features||typeof filters.features!=='object'||Array.isArray(filters.features))filters.features={}
const codesLocal=k=>{const x=readLocal(k,[]);return Array.isArray(x)?x.filter(x=>typeof x==='string'):[]}
const favorites=ref(codesLocal('favorites')),excluded=ref(codesLocal('excluded')),manualOrder=ref(codesLocal('order'))
const selectedSort=ref(['name','time','distance','linear','manual'].includes(readLocal('sort','name'))?readLocal('sort','name'):'name')
const selectedPageSize=ref([20,50,75].includes(readLocal('pageSize',20))?readLocal('pageSize',20):20)
const remembered=readLocal('origin',null),origin=ref(validPoint(remembered)?remembered:null),rememberOrigin=ref(!!origin.value)
const catalog=shallowRef(null),loading=ref(true),error=ref(''),yearChoice=ref(''),activeYear=ref('')
const metrics=shallowRef({}),routeState=ref('idle'),progress=ref({done:0,total:0,failed:0})
const page=ref(1),view=ref('list'),mobileFilters=ref(false),expanded=ref(null),dialog=ref(null),routeCenter=ref(null),listHost=ref(null),copyFallback=ref('')
let catalogController,routeController,sortable
const metadata=computed(()=>catalog.value?.metadata??{})
const resultRows=computed(()=>filterCenters(catalog.value,filters,{metrics:metrics.value,favorites:favorites.value,excluded:excluded.value}))
const rows=computed(()=>sortCenters(resultRows.value,selectedSort.value,metrics.value,manualOrder.value,locale.value))
const totalPages=computed(()=>Math.max(1,Math.ceil(rows.value.length/selectedPageSize.value)))
const visible=computed(()=>rows.value.slice((page.value-1)*selectedPageSize.value,page.value*selectedPageSize.value))
const mapped=computed(()=>rows.value.map(r=>r.center))
const withoutLocation=computed(()=>mapped.value.filter(c=>!validPoint(c.location)).length)
const notHidden=computed(()=>catalog.value?.centers.filter(c=>excluded.value.includes(c.code))??[])
const routeAvailable=computed(()=>routeState.value==='running'||['done','partial'].includes(routeState.value))
const hasDistances=computed(()=>Object.values(metrics.value).some(m=>Number.isFinite(m.distance)))
const hasTimes=computed(()=>Object.values(metrics.value).some(m=>Number.isFinite(m.duration)))
const activeTeaching=computed(()=>!!(filters.body||filters.specialty||filters.level||filters.option||filters.family||filters.grade||filters.program))
const rangeStart=computed(()=>rows.value.length?(page.value-1)*selectedPageSize.value+1:0)
const rangeEnd=computed(()=>Math.min(rows.value.length,page.value*selectedPageSize.value))
const pageNumbers=computed(()=>[...new Set([1,page.value-1,page.value,page.value+1,totalPages.value].filter(x=>x>=1&&x<=totalPages.value))].sort((a,b)=>a-b))
const progressPercent=computed(()=>progress.value.total?Math.round(progress.value.done/progress.value.total*100):0)

function resetFilters(){Object.assign(filters,emptyFilters());page.value=1}
function clearLocal(){
  resetFilters();favorites.value=[];excluded.value=[];manualOrder.value=[];selectedSort.value='name';selectedPageSize.value=20;forgetOrigin();language.value='gl';dialog.value=null
}
function resetMetrics(){
  routeController?.abort()
  metrics.value=origin.value&&catalog.value?Object.fromEntries(catalog.value.centers.map(c=>[c.code,{linear:linearDistance(origin.value,c.location),duration:null,distance:null,state:validPoint(c.location)?'pending':'noLocation'}])):{}
  routeState.value='idle';progress.value={done:0,total:0,failed:0};filters.maxDistance='';filters.maxTime=''
}
async function load(year=yearChoice.value) {
  catalogController?.abort();const controller=new AbortController();catalogController=controller
  loading.value=true;error.value='';if(routeState.value==='running'){routeController?.abort();routeState.value='partial'}
  try {
    const data=await fetchCatalog(year===''?null:Number(year),{signal:controller.signal})
    if(controller.signal.aborted)return
    catalog.value=data;activeYear.value=year;page.value=1;expanded.value=null;resetMetrics()
  }catch(e){if(!controller.signal.aborted){error.value=String(e.message??e);yearChoice.value=activeYear.value}}
  finally{if(!controller.signal.aborted)loading.value=false}
}
function setOrigin(p,save) {
  if(!validPoint(p))return
  origin.value=p;rememberOrigin.value=save;writeLocal('origin',save?p:null);resetMetrics();dialog.value=null
}
function forgetOrigin(){origin.value=null;rememberOrigin.value=false;writeLocal('origin',null);resetMetrics();dialog.value=null}
async function calculate() {
  if(!validPoint(origin.value)||!catalog.value||routeState.value==='running')return
  routeController?.abort();const controller=new AbortController();routeController=controller
  routeState.value='running';progress.value={done:0,total:catalog.value.centers.filter(c=>validPoint(c.location)).length,failed:0}
  const current=catalog.value,point={...origin.value}
  try {
    const result=await loadMatrix(point,current.centers,{signal:controller.signal,onBatch:(update,done,total,failed)=>{
      if(!controller.signal.aborted){metrics.value={...metrics.value,...Object.fromEntries(Object.entries(update).filter(([code])=>metrics.value[code]?.state!=='detail'))};progress.value={done,total,failed}}
    }})
    if(controller.signal.aborted)return
    metrics.value={...result.metrics,...Object.fromEntries(Object.entries(metrics.value).filter(([code,m])=>m.state==='detail'))}
    routeState.value=result.failed?'partial':'done'
  }catch{if(!controller.signal.aborted)routeState.value='partial'}
}
function cancelRoutes(){routeController?.abort();routeState.value='partial'}
function toggleFavorite(code){favorites.value=favorites.value.includes(code)?favorites.value.filter(c=>c!==code):[...favorites.value,code]}
function discard(code){excluded.value=[...new Set([...excluded.value,code])];if(expanded.value===code)expanded.value=null}
function restore(code){excluded.value=excluded.value.filter(x=>x!==code)}
function openRoute(c){if(!origin.value){dialog.value='origin';return}routeCenter.value=c;dialog.value='route'}
function routeResult(code,r){metrics.value={...metrics.value,[code]:{...metrics.value[code],duration:r.duration,distance:r.distance,state:'detail'}}}
function move(from,to) {
  if(from<0||to<0||from>=rows.value.length||to>=rows.value.length||from===to)return
  const codes=rows.value.map(r=>r.center.code)
  const base=selectedSort.value==='manual'?[...new Set([...manualOrder.value,...codes])]:[...new Set([...codes,...manualOrder.value])]
  manualOrder.value=reorderCodes(base,codes,from,to);selectedSort.value='manual';page.value=Math.floor(to/selectedPageSize.value)+1
}
function sortChange(){if(selectedSort.value==='manual'&&!manualOrder.value.length)manualOrder.value=rows.value.map(r=>r.center.code);page.value=1}
function attachSortable(){
  sortable?.destroy();sortable=null
  if(!listHost.value)return
  sortable=Sortable.create(listHost.value,{animation:130,handle:'.drag-zone',draggable:'.center-card',ghostClass:'drag-ghost',onEnd(e){
    if(e.oldIndex===e.newIndex||e.oldIndex==null||e.newIndex==null)return
    // Restore the physical DOM first: Vue owns the reactive order.
    e.item.remove();e.from.insertBefore(e.item,e.from.children[e.oldIndex]??null)
    const offset=(page.value-1)*selectedPageSize.value;move(offset+e.oldIndex,offset+e.newIndex)
  }})
}
function gotoPage(p){page.value=Math.max(1,Math.min(totalPages.value,p));expanded.value=null;document.getElementById('results-heading')?.scrollIntoView({block:'start',behavior:'smooth'})}
function expand(code){expanded.value=expanded.value===code?null:code}
async function fromMap(code){const i=rows.value.findIndex(r=>r.center.code===code);if(i<0)return;view.value='list';page.value=Math.floor(i/selectedPageSize.value)+1;expanded.value=code;await nextTick();document.getElementById('center-'+code)?.scrollIntoView({block:'start',behavior:'smooth'})}
function showCopy(code){copyFallback.value=code;dialog.value='copy'}
function closeDialog(){dialog.value=null;routeCenter.value=null}
async function toggleMobileFilters(){mobileFilters.value=!mobileFilters.value;await nextTick();document.getElementById(mobileFilters.value?'mobile-filter-panel':'results-heading')?.scrollIntoView({block:'start',behavior:'smooth'})}
const shortYear=y=>y?.label?.replace(/^(\d{4})\/(\d{2})(\d{2})$/,'$1/$3')||t('noYear')
watch(filters,()=>{page.value=1;const {maxTime,maxDistance,...keep}=filters;writeLocal('filters',keep)},{deep:true})
watch(totalPages,n=>{if(page.value>n)page.value=n})
watch(selectedPageSize,n=>{page.value=1;writeLocal('pageSize',n)})
watch(selectedSort,v=>writeLocal('sort',v))
watch(favorites,v=>writeLocal('favorites',v));watch(excluded,v=>writeLocal('excluded',v));watch(manualOrder,v=>writeLocal('order',v))
watch(listHost,attachSortable,{flush:'post'})
onMounted(()=>load())
onBeforeUnmount(()=>{catalogController?.abort();routeController?.abort();sortable?.destroy()})
</script>
<template>
  <header class="site-header">
    <div class="shell header-layout">
      <a class="brand" href="/" :aria-label="t('title')"><div class="brand-icon"><School :size="27" :stroke-width="1.8"/></div><div><h1>{{t('title')}}</h1><span>{{t('subtitle')}}</span></div></a>
      <nav class="header-actions" :aria-label="t('preferences')">
        <button class="header-btn" :aria-label="t('location')" @click="dialog='origin'"><MapPin :size="19"/> <span>{{t('location')}}</span></button>
        <button class="header-btn" :aria-label="t('export')" :disabled="!rows.length" @click="dialog='export'"><Download :size="19"/> <span>{{t('export')}}</span></button>
        <button class="header-btn small-nav" @click="dialog='preferences'" :aria-label="t('preferences')" :title="t('preferences')"><Settings :size="20"/></button>
        <button class="header-btn small-nav" @click="dialog='about'" :aria-label="t('about')" :title="t('about')"><CircleHelp :size="20"/></button>
      </nav>
    </div>
  </header>
  <main class="shell main-shell">
    <section class="origin-bar">
      <div class="origin-icon"><MapPin :size="23"/></div>
      <div class="origin-copy">
        <div class="origin-title">{{origin?t('origin'):t('selectOrigin')}}</div>
        <div v-if="origin" class="origin-description">{{origin.lat.toFixed(5)}}, {{origin.lon.toFixed(5)}} <button class="text-btn ms-2" @click="dialog='origin'">{{t('changeLocation')}}</button></div>
        <div v-else class="origin-description">{{t('noOrigin')}}</div>
      </div>
      <div v-if="routeState==='running'" class="route-progress" role="status"><span>{{t('calculating')}} {{progress.done}} / {{progress.total}}</span><progress :value="progressPercent" max="100"/><button class="text-btn" @click="cancelRoutes">{{t('cancel')}}</button></div>
      <div v-else-if="routeState==='done'||routeState==='partial'" class="route-summary"><span :class="{'warning-text':routeState==='partial'}">{{routeState==='partial'?t('routeError'):t('calculated')}}</span><small v-if="routeState==='done'&&hasTimes&&!hasDistances">{{t('noRoadDistance')}}</small></div>
      <button v-if="!origin" class="btn btn-primary origin-action" @click="dialog='origin'"><LocateFixed :size="17"/> {{t('selectOrigin')}}</button>
      <button v-else class="btn btn-primary origin-action" @click="calculate" :disabled="loading||routeState==='running'||!catalog?.centers.length"><RefreshCw v-if="routeState==='done'||routeState==='partial'" :size="17"/><Route v-else :size="17"/> {{routeState==='partial'?t('retry'):t('calculate')}}</button>
    </section>
    <div v-if="error" class="alert alert-warning d-flex flex-wrap gap-3 align-items-center" role="alert"><div class="flex-grow-1"><strong>{{t('loadError')}}</strong><div>{{t('loadInfo')}} ({{error}})</div></div><button class="btn btn-outline-primary" @click="load(yearChoice)">{{t('retry')}}</button></div>
    <div v-if="loading&&!catalog" class="empty-state"><LoaderCircle class="spinner" :size="34"/><h2>{{t('loading')}}</h2></div>
    <div v-else-if="catalog" class="workspace-grid">
      <div id="mobile-filter-panel" class="sidebar" :class="{mobileOpen:mobileFilters}"><FilterPanel :filters="filters" :metadata="metadata" :route-available="routeAvailable" :hidden-count="notHidden.length" @reset="resetFilters" @hidden="dialog='hidden'"/><button class="btn btn-primary mobile-apply" @click="toggleMobileFilters">{{t('apply')}} · {{rows.length}} {{t('results').toLowerCase()}}</button></div>
      <section class="results">
        <header class="results-header" id="results-heading">
          <div class="results-title"><div><h2>{{t('results')}}</h2><p><strong>{{rows.length.toLocaleString(locale)}}</strong> {{t('centersFound')}} <span class="muted">· {{catalog.centers.length}} {{t('total')}}</span></p></div><div class="year-select"><label for="year">{{t('year')}}</label><select id="year" v-model="yearChoice" class="form-select" :disabled="loading" @change="load(yearChoice)"><option value="">{{t('current')}} · {{shortYear(metadata.academic_years?.find(y=>y.is_current))}}</option><option v-for="y in metadata.academic_years" :key="y.start_year" :value="y.start_year">{{shortYear(y)}}</option></select></div></div>
          <div class="toolbar">
            <button class="btn btn-outline-primary mobile-filter-btn" @click="toggleMobileFilters" :aria-expanded="mobileFilters"><SlidersHorizontal :size="17"/> {{t('filters')}}</button>
            <div class="sort-control"><ArrowDownUp :size="17"/><label for="sort">{{t('sort')}}</label><select id="sort" class="form-select" v-model="selectedSort" @change="sortChange"><option value="name">{{t('name')}}</option><option value="time">{{t('time')}}</option><option value="distance">{{t('distance')}}</option><option value="linear">{{t('linear')}}</option><option value="manual">{{t('manual')}}</option></select></div>
            <div class="view-switch" role="group" :aria-label="t('results')"><button :class="{active:view==='list'}" :aria-pressed="view==='list'" @click="view='list'"><List :size="18"/> <span>{{t('list')}}</span></button><button :class="{active:view==='map'}" :aria-pressed="view==='map'" @click="view='map'"><MapIcon :size="18"/> <span>{{t('map')}}</span></button></div>
          </div>
        </header>
        <p v-if="activeTeaching" class="notice-line"><Info :size="16"/> {{t('attributionNotice')}}</p>
        <p v-if="loading" role="status" class="notice-line"><LoaderCircle class="spinner" :size="16"/> {{t('loading')}}</p>
        <div v-if="!rows.length" class="empty-state"><Search :size="34"/><h2>{{t(catalog.centers.length?'noResults':'emptyCatalog')}}</h2><p>{{t(catalog.centers.length?'noResultsInfo':'emptyCatalogInfo')}}</p><button v-if="catalog.centers.length" class="btn btn-outline-primary" @click="resetFilters">{{t('reset')}}</button></div>
        <template v-else-if="view==='list'">
          <div ref="listHost" class="center-list">
            <CenterCard v-for="(row,i) in visible" :key="row.center.code" :row="row" :metadata="metadata" :metric="metrics[row.center.code]" :origin="origin" :position="(page-1)*selectedPageSize+i" :first="(page-1)*selectedPageSize+i===0" :last="(page-1)*selectedPageSize+i===rows.length-1" :favorite="favorites.includes(row.center.code)" :selected="expanded===row.center.code" @expand="expand" @toggle-favorite="toggleFavorite" @discard="discard" @route="openRoute" @move="move" @copy="showCopy"/>
          </div>
          <div class="pagination-bar"><small class="muted">{{rangeStart}}–{{rangeEnd}} / {{rows.length}}</small><nav class="pagination-controls" :aria-label="t('page')"><button class="page-btn" :aria-label="t('previous')" :disabled="page===1" @click="gotoPage(page-1)"><ChevronLeft :size="19"/></button><template v-for="(n,i) in pageNumbers" :key="n"><span v-if="i&&n>pageNumbers[i-1]+1" class="muted">…</span><button class="page-btn" :class="{active:n===page}" :aria-current="n===page?'page':undefined" @click="gotoPage(n)">{{n}}</button></template><button class="page-btn" :aria-label="t('next')" :disabled="page===totalPages" @click="gotoPage(page+1)"><ChevronRight :size="19"/></button></nav><label class="page-size">{{t('perPage')}} <select v-model="selectedPageSize" class="form-select"><option v-for="size in [20,50,75]" :key="size" :value="size">{{size}}</option></select></label></div>
        </template>
        <div v-else class="map-card"><MapView :points="mapped" :origin="origin" @center="fromMap" class="results-map"/><div class="map-footer">{{mapped.length-withoutLocation}} {{t('mapList').toLowerCase()}} <span v-if="withoutLocation">· {{withoutLocation}} {{t('mapMissing')}}</span></div></div>
      </section>
    </div>
    <footer class="site-footer"><span>Centros Educativos de Galicia · 0.6</span><span>{{t('travelEstimate')}} <a href="https://github.com/chavaone/centros-educativos-3" target="_blank" rel="noopener noreferrer">{{t('sourceCode')}}</a></span></footer>
  </main>

  <OriginDialog v-if="dialog==='origin'" :origin="origin" :remember="rememberOrigin" @close="closeDialog" @apply="setOrigin" @forget="forgetOrigin"/>
  <ExportDialog v-else-if="dialog==='export'" :rows="rows" :metrics="metrics" :year="catalog?.academic_year" @close="closeDialog"/>
  <RouteDialog v-else-if="dialog==='route'&&routeCenter&&origin" :center="routeCenter" :origin="origin" @close="closeDialog" @result="routeResult"/>
  <AppDialog v-else-if="dialog==='preferences'" :title="t('preferences')" @close="closeDialog">
    <label for="language" class="form-label">{{t('appLanguage')}}</label><select id="language" v-model="language" class="form-select mb-3"><option value="gl">Galego</option><option value="es">Castellano</option></select>
    <label v-if="origin" class="check-line"><input v-model="rememberOrigin" type="checkbox" class="form-check-input" @change="writeLocal('origin',rememberOrigin?origin:null)"/> {{t('rememberOrigin')}}</label>
    <p class="muted mt-3">{{t('localPrivacy')}}</p><button class="btn btn-outline-danger" @click="clearLocal">{{t('clearLocal')}}</button>
    <template #footer><button class="btn btn-primary" @click="closeDialog">{{t('close')}}</button></template>
  </AppDialog>
  <AppDialog v-else-if="dialog==='about'" :title="t('about')" @close="closeDialog"><p>{{t('aboutText')}}</p><p>{{t('attributionNotice')}}</p><p>{{t('routingPrivacy')}}</p><p>{{t('localPrivacy')}}</p><ul><li><a href="https://github.com/chavaone/centros-educativos-3" target="_blank" rel="noopener noreferrer">{{t('sourceCode')}}</a></li><li><a href="https://github.com/chavaone/centros-educativos-3/issues" target="_blank" rel="noopener noreferrer">{{t('reportIssue')}}</a></li></ul></AppDialog>
  <AppDialog v-else-if="dialog==='hidden'" :title="t('hidden')" @close="closeDialog"><p v-if="!notHidden.length" class="muted">{{t('noResults')}}</p><div v-for="c in notHidden" :key="c.code" class="hidden-center"><div><strong>{{c.name}}</strong><div class="small muted">{{c.code}} · {{c.municipality?.name}}</div></div><button class="btn btn-sm btn-outline-primary" @click="restore(c.code)">{{t('restore')}}</button></div><template #footer><button class="btn btn-outline-primary" :disabled="!excluded.length" @click="excluded=[]">{{t('restoreAll')}}</button><button class="btn btn-primary" @click="closeDialog">{{t('close')}}</button></template></AppDialog>
  <AppDialog v-else-if="dialog==='copy'" :title="t('copyCode')" @close="closeDialog"><p>{{t('copyFailed')}}</p><input class="form-control" readonly :value="copyFallback" @focus="$event.target.select()"/></AppDialog>
</template>
