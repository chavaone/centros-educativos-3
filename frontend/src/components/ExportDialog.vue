<script setup>
import { computed,ref } from 'vue'
import { Copy, Download, FileText } from '@lucide/vue'
import { useI18n } from '../i18n.js'
import { codesText,csvText,downloadText,downloadPdf } from '../export.js'
import AppDialog from './AppDialog.vue'
const props=defineProps({rows:Array,metrics:Object,year:String})
const emit=defineEmits(['close']);const {t,locale}=useI18n()
const content=computed(()=>codesText(props.rows)),status=ref(''),busy=ref(false)
async function copy(){try{await navigator.clipboard.writeText(content.value);status.value=t('copied')}catch{status.value=t('copyFailed')}}
async function download(kind){
  busy.value=true;status.value=''
  try{
    if(kind==='txt')downloadText(content.value,'centros.txt','text/plain;charset=utf-8')
    else if(kind==='csv')downloadText(csvText(props.rows,props.metrics,t,locale.value),'centros.csv','text/csv;charset=utf-8')
    else await downloadPdf(props.rows,props.year,props.metrics,t,locale.value)
    status.value=t('exported')
  }catch{status.value=t('exportError')}finally{busy.value=false}
}
</script>
<template>
  <AppDialog :title="t('exportTitle')" @close="emit('close')">
    <p>{{t('exportInfo')}} <strong>({{rows.length}})</strong></p>
    <textarea class="form-control export-codes" readonly :value="content" :aria-label="t('copyAll')" @focus="$event.target.select()"/>
    <div class="export-actions"><button class="btn btn-primary" @click="copy"><Copy :size="17"/> {{t('copyAll')}}</button><button class="btn btn-outline-primary" :disabled="busy" @click="download('txt')"><Download :size="17"/> {{t('txt')}}</button><button class="btn btn-outline-primary" :disabled="busy" @click="download('csv')">{{t('csv')}}</button><button class="btn btn-outline-primary" :disabled="busy" @click="download('pdf')"><FileText :size="17"/> {{t('pdf')}}</button></div>
    <p v-if="status" role="status" class="small mt-3 mb-0">{{status}}</p>
  </AppDialog>
</template>
