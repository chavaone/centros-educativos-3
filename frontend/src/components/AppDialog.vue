<script setup>
import { onMounted, onBeforeUnmount, ref } from 'vue'
import { X } from '@lucide/vue'
import { useI18n } from '../i18n.js'
defineProps({title:String,wide:Boolean})
const emit=defineEmits(['close'])
const dialog=ref(null)
const {t}=useI18n()
let previous
onMounted(()=>{previous=document.activeElement;dialog.value.showModal();document.body.classList.add('has-dialog')})
onBeforeUnmount(()=>{dialog.value?.close();document.body.classList.remove('has-dialog');previous?.focus()})
</script>
<template>
  <dialog ref="dialog" class="portal-dialog" :class="{wide}" aria-labelledby="dialog-title" @cancel.prevent="emit('close')" @click.self="emit('close')">
    <div class="dialog-shell">
      <header class="dialog-header"><h2 id="dialog-title">{{title}}</h2><button class="icon-btn" :aria-label="t('close')" @click="emit('close')"><X :size="21"/></button></header>
      <div class="dialog-content"><slot/></div>
      <footer v-if="$slots.footer" class="dialog-footer"><slot name="footer"/></footer>
    </div>
  </dialog>
</template>
