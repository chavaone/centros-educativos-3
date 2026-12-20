<script setup>
import { computed, ref } from 'vue'
import { MapPin, Clock, Route, Navigation, Star, Trash2, Copy, ChevronDown, ChevronUp, GripVertical, ArrowUp, ArrowDown, ExternalLink, Info, Check } from '@lucide/vue'
import { useI18n } from '../i18n.js'
import { formatDistance,formatDuration,own,safeLink,validPoint } from '../catalog.js'
const props=defineProps({row:Object,metric:Object,metadata:Object,selected:Boolean,favorite:Boolean,origin:Object,first:Boolean,last:Boolean,position:Number})
const emit=defineEmits(['toggleFavorite','discard','route','copy','move','expand'])
const {t,label,locale}=useI18n()
const c=computed(()=>props.row.center),match=computed(()=>props.row.match),offer=computed(()=>c.value.education_offer)
const definitions=computed(()=>props.metadata.features??[])
const shown=computed(()=>definitions.value.filter(d=>d.show_on_card&&own(c.value.features,d.code)))
const grouped=computed(()=>[...(props.metadata.feature_groups??[])].sort((a,b)=>a.order-b.order).map(g=>({...g,values:definitions.value.filter(d=>d.group_code===g.code&&own(c.value.features,d.code))})).filter(g=>g.values.length))
function valueText(def){const v=c.value.features[def.code];return typeof v==='boolean'?t(v?'yes':'no'):String(v)}
function levelLabel(l){return label(props.metadata.education_levels?.find(x=>x.code===l.code)??l)}
function optionLabel(o){return label(props.metadata.education_options?.find(x=>x.code===o.code)??o)}
const variantLabels={onsite:'onsite',blended:'blended',distance:'distanceMode',general:'ordinaryDual',intensive:'intensive',morning:'morning',afternoon:'afternoon',evening:'evening',night:'evening',mixed:'mixed',modular:'modular'}
function variants(v){return [v.modality,v.dual,v.shift].filter(Boolean).map(x=>t(variantLabels[x]??x)).join(' · ')}
const website=computed(()=>safeLink(c.value.website))
const addressLink=computed(()=>validPoint(c.value.location)?'https://www.openstreetmap.org/?mlat='+c.value.location.lat+'&mlon='+c.value.location.lon+'#map=17/'+c.value.location.lat+'/'+c.value.location.lon:'')
const copyState=ref(false)
async function copy(){if(await emitCopy())copyState.value=true}
async function emitCopy(){try{await navigator.clipboard.writeText(c.value.code);setTimeout(()=>{copyState.value=false},1200);return true}catch{emit('copy',c.value.code);return false}}
function date(value){return value?new Intl.DateTimeFormat(locale.value,{dateStyle:'medium'}).format(new Date(value)):t('notVerified')}
</script>
<template>
  <article class="center-card" :id="'center-'+c.code" :data-code="c.code">
    <div class="card-top">
      <div class="drag-zone" :title="t('drag')" aria-hidden="true"><GripVertical :size="19"/></div>
      <div class="center-main">
        <div class="center-meta"><span class="type-tag">{{c.center_type?.name||'—'}}</span><span class="center-code">{{c.code}}</span><span v-if="match.kind" class="status-tag" :class="match.kind">{{t(match.kind==='unknown'?'insufficient':match.kind)}}</span></div>
        <h3><button class="center-name" @click="emit('expand',c.code)" :aria-expanded="selected">{{c.name}}</button></h3>
        <div class="center-place"><MapPin :size="15"/> {{[c.municipality?.name,c.province?.name].filter(Boolean).join(', ')}}</div>
        <div class="education-tags">
          <span v-for="l in offer?.levels?.slice(0,6)" :key="l.code" class="education-tag">{{levelLabel(l)}}</span>
          <span v-if="(offer?.levels?.length??0)>6" class="education-tag">+{{offer.levels.length-6}}</span>
          <span v-if="!offer" class="status-tag unknown">{{t('missing')}}</span>
          <span v-else-if="offer.status==='partial'" class="offer-note">{{t('partial')}}</span>
        </div>
        <div v-if="shown.length" class="feature-tags"><span v-for="d in shown.slice(0,5)" :key="d.code" :class="{'feature-negative':c.features[d.code]===false}">{{label(d)}}: {{valueText(d)}}</span><span v-if="shown.length>5">+{{shown.length-5}}</span></div>
        <div class="travel-row" v-if="origin">
          <span v-if="!validPoint(c.location)" class="muted"><MapPin :size="15"/> {{t('noLocation')}}</span>
          <template v-else>
            <span class="travel-item" :title="t('time')"><Clock :size="17"/><strong>{{formatDuration(metric?.duration)}}</strong></span>
            <span class="travel-item" :title="t('distance')"><Route :size="17"/><strong>{{formatDistance(metric?.distance,locale)}}</strong></span>
            <span class="travel-item linear" :title="t('linear')"><Navigation :size="15"/> {{formatDistance(metric?.linear,locale)}} {{t('linear').toLowerCase()}}</span>
            <span v-if="metric?.state==='unreachable'" class="muted small">{{t('noRoute')}}</span>
            <span v-else-if="metric?.state==='error'" class="muted small">{{t('unavailable')}}</span>
          </template>
        </div>
      </div>
      <div class="center-actions">
        <button class="icon-btn favorite-btn" :class="{active:favorite}" :aria-label="favorite?t('unfavorite'):t('favorite')" :title="favorite?t('unfavorite'):t('favorite')" :aria-pressed="favorite" @click="emit('toggleFavorite',c.code)"><Star :size="19" :fill="favorite?'currentColor':'none'"/></button>
        <button class="icon-btn" :title="t('copyCode')" :aria-label="t('copyCode')" @click="copy"><Check v-if="copyState" :size="18"/><Copy v-else :size="18"/></button>
        <button class="icon-btn" :title="t('discard')" :aria-label="t('discard')" @click="emit('discard',c.code)"><Trash2 :size="18"/></button>
        <div class="reorder-buttons"><button class="icon-btn" :title="t('moveUp')" :aria-label="t('moveUp')" :disabled="first" @click="emit('move',position,position-1)"><ArrowUp :size="14"/></button><button class="icon-btn" :title="t('moveDown')" :aria-label="t('moveDown')" :disabled="last" @click="emit('move',position,position+1)"><ArrowDown :size="14"/></button></div>
      </div>
    </div>
    <footer class="card-bottom"><button class="text-btn" @click="emit('expand',c.code)" :aria-expanded="selected"><Info :size="16"/> {{t(selected?'less':'details')}} <ChevronUp v-if="selected" :size="15"/><ChevronDown v-else :size="15"/></button><button v-if="validPoint(c.location)" class="text-btn" @click="emit('route',c)"><Route :size="16"/> {{t('route')}}</button></footer>
    <div v-if="selected" class="center-details">
      <dl class="detail-grid">
        <div><dt>{{t('address')}}</dt><dd>{{[c.address,c.postal_code,c.locality].filter(Boolean).join(', ')||'—'}} <a v-if="addressLink" :href="addressLink" target="_blank" rel="noopener noreferrer" :title="t('openOSM')"><ExternalLink :size="14"/></a></dd></div>
        <div><dt>{{t('telephone')}}</dt><dd>{{c.phone||'—'}}</dd></div><div><dt>{{t('email')}}</dt><dd>{{c.email||'—'}}</dd></div><div><dt>{{t('website')}}</dt><dd><a v-if="website" :href="website" target="_blank" rel="noopener noreferrer">{{c.website}} <ExternalLink :size="13"/></a><span v-else>{{c.website||'—'}}</span></dd></div>
        <div><dt>{{t('verified')}}</dt><dd>{{date(c.verified_at)}}</dd></div><div><dt>{{t('source')}}</dt><dd><a v-if="safeLink(c.source?.url)" :href="safeLink(c.source.url)" target="_blank" rel="noopener noreferrer">{{c.source.name}}</a><span v-else>{{c.source?.name||'—'}}</span></dd></div>
      </dl>
      <h4>{{t('offer')}} <small v-if="offer">{{offer.academic_year}}</small></h4>
      <p v-if="!offer" class="muted">{{t('missing')}}</p>
      <template v-else>
        <p class="small muted">{{t(offer.status)}} · {{offer.source?.name||t('unknownValue')}}</p>
        <ul class="offer-list"><li v-for="l in offer.levels" :key="l.code"><strong>{{levelLabel(l)}}</strong><span v-if="l.options?.length"> — {{l.options.map(optionLabel).join(', ')}}</span></li></ul>
        <div v-for="p in offer.fp_programs" :key="p.code" class="program-row"><span class="center-code">{{p.code}}</span> <strong>{{p.name}}</strong><div class="small muted">{{p.family?.name}} · {{p.grade_label}}<span v-if="p.variants?.length"> · {{p.variants.map(variants).filter(Boolean).join(' / ')}}</span><span v-else> · {{t('variantsUnknown')}}</span></div></div>
        <div v-for="family in offer.fp_families.filter(f=>f.cycles_unknown)" :key="family.code" class="program-row">{{family.name}} — {{t('cyclesUnknown')}}</div>
      </template>
      <h4>{{t('authorizedEducation')}}</h4>
      <p class="small muted">{{t('authorizationNotice')}}</p>
      <div v-for="a in c.authorized_education??[]" :key="a.option.code" class="program-row"><strong>{{a.option.name}}</strong><div class="small muted">{{a.official_label}}<span v-if="a.plan"> · {{a.plan}}</span> · <a v-if="safeLink(a.source?.url)" :href="safeLink(a.source.url)" target="_blank" rel="noopener noreferrer">{{a.source.name}}</a><span v-else>{{a.source?.name}}</span></div></div>
      <p v-if="!c.authorized_education?.length" class="muted">{{t('unknownValue')}}</p>
      <h4>{{t('staffingCatalog')}} <small v-if="c.staffing_catalog">{{c.staffing_catalog.academic_year}}</small></h4>
      <p v-if="!c.staffing_catalog" class="muted">{{t('staffingUnknown')}}</p>
      <template v-else>
        <p class="small muted">{{t(c.staffing_catalog.complete?'staffingComplete':'staffingPartial')}} · <a v-if="safeLink(c.staffing_catalog.source?.url)" :href="safeLink(c.staffing_catalog.source.url)" target="_blank" rel="noopener noreferrer">{{c.staffing_catalog.source.name}}</a><span v-else>{{c.staffing_catalog.source?.name}}</span></p>
        <p class="small muted">{{t('staffingNotice')}}</p>
        <div v-for="p in c.staffing_catalog.positions" :key="p.category_code" class="program-row"><strong>{{p.category_name}}</strong> · {{p.count}} <span v-if="p.specialty" class="small muted">({{p.specialty.code}})</span></div>
      </template>
      <template v-if="match.relations.length"><h4>{{t('attributionTitle')}}</h4><div v-for="(a,i) in match.relations" :key="i" class="program-row"><strong>{{a.specialty.name}}</strong> · {{a.subject||a.module?.name||a.option||a.level}}<div class="small muted">{{t(a.match_kind)}}<span v-if="a.conditions"> — {{a.conditions}}</span> · <a v-if="safeLink(a.source?.url)" :href="safeLink(a.source.url)" target="_blank" rel="noopener noreferrer">{{a.source.name}}</a><span v-else>{{a.source?.name}}</span></div></div></template>
      <h4>{{t('characteristics')}}</h4><p v-if="!grouped.length" class="muted">{{t('featureEmpty')}}</p>
      <section v-for="group in grouped" :key="group.code" class="feature-detail"><h5>{{label(group)}}</h5><dl class="detail-grid"><div v-for="d in group.values" :key="d.code"><dt>{{label(d)}}</dt><dd>{{valueText(d)}}<small class="d-block muted" v-if="c.feature_evidence?.[d.code]">{{c.feature_evidence[d.code].source?.name}} · {{date(c.feature_evidence[d.code].updated_at)}}</small></dd></div></dl></section>
      <template v-if="c.public_notes"><h4>{{t('notes')}}</h4><p class="public-notes">{{c.public_notes}}</p></template>
    </div>
  </article>
</template>
