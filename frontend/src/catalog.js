/** Public catalog v1; all filtering and selection live in the browser. */
export const emptyFilters = () => ({
  q:'', provinces:[], municipality:'', type:'', level:'', option:'', family:'', grade:'', program:'',
  body:'', specialty:'', offerStatus:'', features:{}, maxTime:'', maxDistance:'',
  includeUnconfirmed:false, includeAuthorized:true, documentedPosts:false, favoritesOnly:false,
})
export const normalize = value => String(value ?? '').normalize('NFD').replace(/\p{Diacritic}/gu,'').toLowerCase().trim()
export const own = (obj,key) => Object.prototype.hasOwnProperty.call(obj ?? {},key)
export const validPoint = p => !!p && Number.isFinite(p.lat) && Number.isFinite(p.lon) && Math.abs(p.lat)<=90 && Math.abs(p.lon)<=180
export const safeLink = value => {
  try { const url=new URL(value); return ['https:','http:'].includes(url.protocol)&&!url.username&&!url.password ? url.href : '' }
  catch { return '' }
}
export function catalogValid(data) {
  return data?.schema_version==='1.0' && Array.isArray(data.centers) && !!data.metadata &&
    Array.isArray(data.attributions?.attributions) && Array.isArray(data.metadata.features) &&
    Array.isArray(data.metadata.academic_years) && typeof data.version==='string'
}
export async function fetchCatalog(year=null,{signal}={}) {
  const params=new URLSearchParams()
  if(year!==null && year!=='') params.set('year',String(year))
  const response=await fetch('/api/v1/catalog/'+(params.size?'?'+params:''),{credentials:'omit',cache:'no-cache',signal,headers:{Accept:'application/json'}})
  if(!response.ok) throw new Error('HTTP '+response.status)
  const data=await response.json()
  if(!catalogValid(data)) throw new Error('API incompatible')
  return data
}
export function selectedAttributes(catalog,f) {
  const index={level:new Map(),option:new Map(),program:new Map()}
  for(const a of catalog?.attributions?.attributions ?? []) {
    if(f.body && a.specialty.body!==f.body || f.specialty && a.specialty.code!==f.specialty) continue
    const [type,key]=a.module?['program',a.module.program]:a.option?['option',a.option]:['level',a.level]
    if(!key) continue
    if(!index[type].has(key)) index[type].set(key,[])
    index[type].get(key).push(a)
  }
  return index
}
function programPass(p,f) { return (!f.family||p.family?.code===f.family)&&(!f.grade||p.grade===f.grade)&&(!f.program||p.code===f.program) }
export function teachingMatch(center,f,index) {
  if(f.documentedPosts) {
    const posts=(center.staffing_catalog?.positions??[]).filter(p=>p.count>0&&(!f.body||p.specialty?.body===f.body)&&(!f.specialty||p.specialty?.code===f.specialty))
    const educational=teachingMatch(center,{...f,documentedPosts:false,body:'',specialty:'',includeUnconfirmed:false},index)
    return {pass:posts.length>0&&educational.pass,kind:posts.length?'staffing':'noMatch',relations:[]}
  }
  const offer=center.education_offer
  const attrFilter=!!(f.body||f.specialty)
  const hasFPFilter=!!(f.family||f.grade||f.program)
  const levels=offer?.levels??[]
  const programs=(offer?.fp_programs??[]).filter(p=>programPass(p,f))
  const levelMatches=levels.filter(l=>(!f.level||l.code===f.level)&&(!f.option||l.options?.some(o=>o.code===f.option)))
  const stagesMatch=(!f.level&&!f.option)||levelMatches.length>0
  const fpMatches=!hasFPFilter||programs.length>0||(!f.grade&&!f.program&&offer?.fp_families?.some(x=>x.code===f.family))
  const teachingFilter=attrFilter||!!f.level||!!f.option||hasFPFilter
  if(!teachingFilter) return {pass:true,kind:null,relations:[]}
  const attrs=new Set()
  if(stagesMatch&&fpMatches) {
    if(!attrFilter) return {pass:true,kind:null,relations:[]}
    if(!hasFPFilter&&f.level!=='fp') {
      for(const l of levelMatches) {
        for(const a of index.level.get(l.code)??[]) attrs.add(a)
        for(const o of l.options??[]) if(!f.option||o.code===f.option) for(const a of index.option.get(o.code)??[]) attrs.add(a)
      }
    }
    if(!f.option&&(!f.level||f.level==='fp')) for(const p of programs) for(const a of index.program.get(p.code)??[]) attrs.add(a)
  }
  if(attrs.size) {
    const relations=[...attrs]
    return {pass:true,kind:relations.some(a=>a.match_kind==='ordinary')?'ordinary':'conditional',relations}
  }
  if(f.includeAuthorized&&!hasFPFilter&&f.level!=='fp') {
    const authorized=(center.authorized_education??[]).filter(a=>(!f.level||a.level===f.level)&&(!f.option||a.option.code===f.option))
    const relations=[...new Set(authorized.flatMap(a=>[...(index.level.get(a.level)??[]),...(index.option.get(a.option.code)??[])]))]
    if(authorized.length&&(!attrFilter||relations.length)) return {pass:true,kind:'authorized',relations:attrFilter?relations:[]}
  }
  const insufficient=!offer||offer.status==='partial'||(attrFilter&&stagesMatch&&fpMatches)
  return {pass:f.includeUnconfirmed&&insufficient,kind:insufficient?'unknown':'noMatch',relations:[]}
}
export function filterCenters(catalog,f,{metrics={},favorites=[],excluded=[]}={}) {
  if(!catalog) return []
  const index=selectedAttributes(catalog,f), fav=new Set(favorites), hidden=new Set(excluded), query=normalize(f.q)
  const results=[]
  for(const c of catalog.centers) {
    if(hidden.has(c.code)||f.favoritesOnly&&!fav.has(c.code)) continue
    if(query&&!normalize([c.name,c.short_name,c.code,c.municipality?.name,c.locality].join(' ')).includes(query)) continue
    if(f.provinces.length&&!f.provinces.includes(c.province?.code)) continue
    if(f.municipality&&c.municipality?.code!==f.municipality||f.type&&c.center_type?.code!==f.type) continue
    if(f.offerStatus&&(c.education_offer?.status??'missing')!==f.offerStatus) continue
    if(Object.entries(f.features).some(([code,criterion])=>{
      if(!criterion||criterion.kind==='any') return false
      if(criterion.kind==='unknown') return own(c.features,code)
      if(criterion.kind==='known') return !own(c.features,code)
      return !own(c.features,code)||c.features[code]!==criterion.value
    })) continue
    const m=metrics[c.code]??{}
    if(f.maxTime!==''&&(!Number.isFinite(m.duration)||m.duration>Number(f.maxTime)*60)) continue
    if(f.maxDistance!==''&&(!Number.isFinite(m.distance)||m.distance>Number(f.maxDistance)*1000)) continue
    const match=teachingMatch(c,f,index)
    if(match.pass) results.push({center:c,match})
  }
  return results
}
export function sortCenters(rows,sort,metrics={},order=[],locale='gl') {
  const collator=new Intl.Collator(locale,{sensitivity:'base',numeric:true})
  const key={time:'duration',distance:'distance',linear:'linear'}[sort]
  const ranks=new Map(order.map((code,i)=>[code,i]))
  return [...rows].sort((a,b)=>{
    const ac=a.center,bc=b.center
    if(sort==='manual') {
      const x=ranks.get(ac.code)??Infinity,y=ranks.get(bc.code)??Infinity
      if(x!==y) return x-y
    }
    if(key) {
      const x=metrics[ac.code]?.[key], y=metrics[bc.code]?.[key]
      const aa=Number.isFinite(x)?x:Infinity,bb=Number.isFinite(y)?y:Infinity
      if(aa!==bb) return aa-bb
    }
    return collator.compare(ac.name,bc.name)||collator.compare(ac.code,bc.code)
  })
}
/** Replace order of currently visible rows without losing previously hidden rows. */
export function reorderCodes(allCodes, visibleCodes, from, to) {
  const newOrder=[...visibleCodes]
  if(from<0||to<0||from>=newOrder.length||to>=newOrder.length||from===to)return [...allCodes]
  newOrder.splice(to,0,newOrder.splice(from,1)[0])
  const selected=new Set(visibleCodes)
  const queue=[...newOrder]
  const complete=allCodes.map(x=>selected.has(x)?queue.shift():x).filter(Boolean)
  complete.push(...queue)
  return [...new Set(complete)]
}
export function formatDistance(m,locale='gl') { return Number.isFinite(m)?m<1000?Math.round(m)+' m':new Intl.NumberFormat(locale,{maximumFractionDigits:1}).format(m/1000)+' km':'—' }
export function formatDuration(seconds) {
  if(!Number.isFinite(seconds)) return '—'
  const min=Math.round(seconds/60),h=Math.floor(min/60)
  return h?h+' h '+(min%60)+' min':min+' min'
}
export function readLocal(key,fallback) {
  try { return JSON.parse(localStorage.getItem('portalcentros:'+key))??fallback } catch { return fallback }
}
export function writeLocal(key,value) {
  try { localStorage.setItem('portalcentros:'+key,JSON.stringify(value)) } catch { /* private browsing */ }
}
