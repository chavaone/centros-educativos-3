import { formatDistance,formatDuration } from './catalog.js'
export const codesText=rows=>rows.map(r=>r.center.code).join(' ')
function cell(value) {
  let s=String(value??'')
  // Prevent a spreadsheet from evaluating a text field as a formula.
  if(/^[\s\u0000-\u001f]*[=+\-@]/.test(s))s="'"+s
  return '"'+s.replaceAll('"','""')+'"'
}
export function csvText(rows,metrics,t,locale) {
  const header=['#',t('copyCode'),t('name'),t('municipality'),t('type'),t('time'),t('distance'),t('linear')]
  return '\uFEFF'+[header,...rows.map(({center:c},i)=>{
    const m=metrics[c.code]??{}
    return [i+1,c.code,c.name,c.municipality?.name,c.center_type?.name,formatDuration(m.duration),formatDistance(m.distance,locale),formatDistance(m.linear,locale)]
  })].map(r=>r.map(cell).join(';')).join('\r\n')
}
export function downloadText(content,name,type) {
  const url=URL.createObjectURL(new Blob([content],{type}))
  const a=document.createElement('a');a.href=url;a.download=name;document.body.appendChild(a);a.click();a.remove()
  setTimeout(()=>URL.revokeObjectURL(url),1000)
}
export async function downloadPdf(rows,year,metrics,t,locale) {
  const { jsPDF }=await import('jspdf')
  const doc=new jsPDF({orientation:'portrait',unit:'mm',format:'a4'})
  const margin=15,width=180,bottom=279
  let y=20
  function pageHeader(){
    doc.setFont('helvetica','bold');doc.setFontSize(15);doc.text(t('title'),margin,y)
    y+=7;doc.setFont('helvetica','normal');doc.setFontSize(10);doc.text(t('schoolYear')+': '+(year||'—')+' · '+rows.length+' '+t('results').toLowerCase(),margin,y)
    y+=9
  }
  pageHeader()
  for(let i=0;i<rows.length;i++){
    const c=rows[i].center,m=metrics[c.code]??{}
    doc.setFontSize(10)
    const lines=doc.splitTextToSize((i+1)+'. '+c.code+' — '+c.name+' ('+(c.municipality?.name||'—')+')',width)
    const has=Number.isFinite(m.duration)||Number.isFinite(m.distance)
    const h=lines.length*5+(has?5:0)+3
    if(y+h>bottom){doc.addPage();y=20;pageHeader()}
    doc.setFont('helvetica','normal');doc.text(lines,margin,y);y+=lines.length*5
    if(has){doc.setTextColor(95);doc.text(t('time')+': '+formatDuration(m.duration)+'   '+t('distance')+': '+formatDistance(m.distance,locale),margin+5,y);doc.setTextColor(0);y+=5}
    y+=3
  }
  const pages=doc.getNumberOfPages()
  for(let i=1;i<=pages;i++){doc.setPage(i);doc.setFontSize(9);doc.text(i+' / '+pages,195,289,{align:'right'})}
  doc.save('centros.pdf')
}
