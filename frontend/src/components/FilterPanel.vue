<script setup>
import { computed } from 'vue'
import { Search, SlidersHorizontal, RotateCcw, ChevronDown } from '@lucide/vue'
import { useI18n } from '../i18n.js'
const props=defineProps({filters:Object,metadata:Object,routeAvailable:Boolean,hiddenCount:Number})
const emit=defineEmits(['reset','hidden'])
const {t,label}=useI18n()
const f=props.filters
const meta=computed(()=>props.metadata??{})
const municipalities=computed(()=>meta.value.municipalities?.filter(m=>!f.provinces.length||f.provinces.includes(m.province))??[])
const options=computed(()=>meta.value.education_options?.filter(o=>!f.level||o.level===f.level)??[])
const specialties=computed(()=>meta.value.teaching_specialties?.filter(o=>!f.body||o.body===f.body)??[])
const programs=computed(()=>meta.value.fp_programs?.filter(p=>(!f.family||p.family?.code===f.family)&&(!f.grade||p.grade===f.grade))??[])
const groups=computed(()=>[...(meta.value.feature_groups??[])].sort((a,b)=>a.order-b.order).map(g=>({...g,features:(meta.value.features??[]).filter(x=>x.filterable&&x.group_code===g.code).sort((a,b)=>a.order-b.order)})).filter(g=>g.features.length))
function province(code) {
  f.provinces=f.provinces.includes(code)?f.provinces.filter(v=>v!==code):[...f.provinces,code]
  if(f.municipality&&!municipalities.value.some(m=>m.code===f.municipality))f.municipality=''
}
function setLevel() { f.option='';if(f.level&&f.level!=='fp'){f.family='';f.grade='';f.program=''} }
function setFP() { if(f.family||f.grade||f.program){f.level='fp';f.option=''} if(f.program&&!programs.value.some(p=>p.code===f.program))f.program='' }
function featureStatus(def) {
  const x=f.features[def.code];if(!x)return ''
  if(x.kind==='value')return def.kind==='boolean'?String(x.value):def.kind==='choice'?JSON.stringify(x.value):'value'
  return x.kind
}
function changeFeature(def,choice) {
  if(!choice)delete f.features[def.code]
  else if(['known','unknown'].includes(choice))f.features[def.code]={kind:choice}
  else if(def.kind==='boolean')f.features[def.code]={kind:'value',value:choice==='true'}
  else if(def.kind==='choice')f.features[def.code]={kind:'value',value:JSON.parse(choice)}
  else f.features[def.code]={kind:'value',value:def.kind==='number'?0:''}
}
function setFeatureValue(def,value) { if(def.kind==='number'&&(value.trim()===''||!Number.isFinite(Number(value))))return;f.features[def.code]={kind:'value',value:def.kind==='number'?Number(value):value} }
</script>
<template>
  <aside class="filter-panel">
    <div class="filter-heading"><h2><SlidersHorizontal :size="18"/> {{t('filters')}}</h2><button class="text-btn" @click="emit('reset')"><RotateCcw :size="14"/> {{t('reset')}}</button></div>
    <div class="filter-section search-section">
      <label for="filter-search">{{t('search')}}</label>
      <div class="input-wrap"><Search :size="17"/><input id="filter-search" v-model="f.q" type="search" :placeholder="t('searchPlaceholder')" class="form-control"/></div>
    </div>
    <details open class="filter-section">
      <summary>{{t('geographical')}}<ChevronDown :size="15"/></summary>
      <div class="filter-fields">
        <label>{{t('provinces')}}</label>
        <div class="province-options">
          <button v-for="p in meta.provinces" :key="p.code" type="button" class="filter-chip" :class="{selected:f.provinces.includes(p.code)}" :aria-pressed="f.provinces.includes(p.code)" @click="province(p.code)">{{p.name}}</button>
        </div>
        <label for="municipality">{{t('municipality')}}</label><select id="municipality" v-model="f.municipality" class="form-select"><option value="">{{t('all')}}</option><option v-for="m in municipalities" :key="m.code" :value="m.code||''" :disabled="!m.code">{{label(m)}}</option></select>
        <label for="center-type">{{t('type')}}</label><select id="center-type" v-model="f.type" class="form-select"><option value="">{{t('all')}}</option><option v-for="m in meta.center_types" :key="m.code" :value="m.code">{{label(m)}}</option></select>
      </div>
    </details>
    <details open class="filter-section">
      <summary>{{t('teaching')}}<ChevronDown :size="15"/></summary>
      <div class="filter-fields">
        <label for="body">{{t('body')}}</label><select id="body" v-model="f.body" @change="f.specialty=''" class="form-select"><option value="">{{t('all')}}</option><option v-for="b in meta.teaching_bodies" :key="b.code" :value="b.code">{{b.code}} · {{label(b)}}</option></select>
        <label for="specialty">{{t('specialty')}}</label><select id="specialty" v-model="f.specialty" class="form-select"><option value="">{{t('allFem')}}</option><option v-for="s in specialties" :key="s.code" :value="s.code">{{s.code}} · {{label(s)}}</option></select>
        <label for="level">{{t('level')}}</label><select id="level" v-model="f.level" @change="setLevel" class="form-select"><option value="">{{t('allFem')}}</option><option v-for="l in meta.education_levels" :key="l.code" :value="l.code">{{label(l)}}</option></select>
        <template v-if="f.level&&options.length">
          <label for="option">{{t('option')}}</label><select id="option" v-model="f.option" class="form-select"><option value="">{{t('allFem')}}</option><option v-for="o in options" :key="o.code" :value="o.code">{{label(o)}}</option></select>
        </template>
        <template v-if="f.level==='fp'||f.family||f.grade||f.program">
          <label for="family">{{t('family')}}</label><select id="family" v-model="f.family" @change="setFP" class="form-select"><option value="">{{t('allFem')}}</option><option v-for="p in meta.fp_families" :key="p.code" :value="p.code">{{label(p)}}</option></select>
          <label for="grade">{{t('grade')}}</label><select id="grade" v-model="f.grade" @change="setFP" class="form-select"><option value="">{{t('all')}}</option><option v-for="p in meta.fp_grades" :key="p.code" :value="p.code">{{label(p)}}</option></select>
          <label for="program">{{t('program')}}</label><select id="program" v-model="f.program" @change="setFP" class="form-select"><option value="">{{t('all')}}</option><option v-for="p in programs" :key="p.code" :value="p.code">{{label(p)}}</option></select>
        </template>
        <label for="offer-status">{{t('offerStatus')}}</label><select id="offer-status" v-model="f.offerStatus" class="form-select"><option value="">{{t('all')}}</option><option v-for="s in ['complete','partial','missing']" :key="s" :value="s">{{t(s)}}</option></select>
        <label class="check-line"><input v-model="f.includeAuthorized" type="checkbox" class="form-check-input"/><span>{{t('includeAuthorized')}}</span></label>
        <label class="check-line"><input v-model="f.documentedPosts" type="checkbox" class="form-check-input"/><span>{{t('documentedPosts')}}</span></label>
        <label class="check-line"><input v-model="f.includeUnconfirmed" :disabled="f.documentedPosts" type="checkbox" class="form-check-input"/><span>{{t('includeUnconfirmed')}}</span></label>
      </div>
    </details>
    <details class="filter-section">
      <summary>{{t('commute')}}<ChevronDown :size="15"/></summary>
      <div class="filter-fields">
        <label for="max-time">{{t('maxTime')}}</label><input id="max-time" v-model="f.maxTime" min="0" max="1440" step="1" type="number" class="form-control" :disabled="!routeAvailable"/>
        <label for="max-distance">{{t('maxDistance')}}</label><input id="max-distance" v-model="f.maxDistance" min="0" max="2000" step="1" type="number" class="form-control" :disabled="!routeAvailable"/>
        <small v-if="!routeAvailable" class="muted">{{t('noOrigin')}}</small>
      </div>
    </details>
    <details class="filter-section" v-if="groups.length">
      <summary>{{t('characteristics')}}<ChevronDown :size="15"/></summary>
      <div class="filter-fields">
        <details v-for="group in groups" :key="group.code" class="feature-group">
          <summary>{{label(group)}}<ChevronDown :size="13"/></summary>
          <div class="filter-fields" v-for="def in group.features" :key="def.code">
            <label :for="'feature-'+def.code">{{label(def)}}</label>
            <select class="form-select" :id="'feature-'+def.code" :value="featureStatus(def)" @change="changeFeature(def,$event.target.value)">
              <option value="">{{t('all')}}</option><option value="unknown">{{t('unknown')}}</option><option value="known">{{t('known')}}</option>
              <template v-if="def.kind==='boolean'"><option value="true">{{t('yes')}}</option><option value="false">{{t('no')}}</option></template>
              <template v-else-if="def.kind==='choice'"><option v-for="value in def.choices" :key="value" :value="JSON.stringify(value)">{{value}}</option></template>
              <option v-else value="value">{{t('exact')}}</option>
            </select>
            <input v-if="['text','number'].includes(def.kind)&&featureStatus(def)==='value'" :aria-label="label(def)" class="form-control" :type="def.kind==='number'?'number':'text'" :value="f.features[def.code].value" @change="setFeatureValue(def,$event.target.value)"/>
          </div>
        </details>
      </div>
    </details>
    <div class="filter-section selection-section"><label class="check-line"><input type="checkbox" v-model="f.favoritesOnly" class="form-check-input"/> {{t('favoritesOnly')}}</label><button class="text-btn" @click="emit('hidden')">{{t('hidden')}} ({{hiddenCount}})</button></div>
  </aside>
</template>
