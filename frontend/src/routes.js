import { validPoint } from './catalog.js'
const config = () => globalThis.PORTAL_CONFIG ?? {}
export const routeBase = () => String(config().osrmUrl || 'https://osrm.aquelando.info').replace(/\/+$/,'')
export const coord = p => [p.lon,p.lat].map(n=>Number(n).toFixed(6)).join(',')
export function linearDistance(a,b) {
  if(!validPoint(a)||!validPoint(b)) return null
  const rad=Math.PI/180
  const v=Math.sin((b.lat-a.lat)*rad/2)**2+Math.cos(a.lat*rad)*Math.cos(b.lat*rad)*Math.sin((b.lon-a.lon)*rad/2)**2
  return 6371008.8*2*Math.asin(Math.sqrt(Math.min(1,Math.max(0,v))))
}
async function request(path,params,{signal,fetcher=fetch,base=routeBase()}={}) {
  const url=base+path+'?'+new URLSearchParams(params)
  const timeout=AbortSignal.timeout(35000)
  const combined=signal?AbortSignal.any([signal,timeout]):timeout
  const r=await fetcher(url,{signal:combined,credentials:'omit',referrerPolicy:'no-referrer',headers:{Accept:'application/json'}})
  let data
  try { data=await r.json() } catch { throw new Error('OSRM HTTP '+r.status) }
  if(!r.ok||data.code!=='Ok') {
    const error=new Error(data.code||'OSRM HTTP '+r.status);error.code=data.code;throw error
  }
  return data
}
const finite = n => typeof n==='number'&&Number.isFinite(n)&&n>=0?n:null
async function batch(origin,centers,options) {
  const path='/table/v1/driving/'+[coord(origin),...centers.map(c=>coord(c.location))].join(';')
  const params={sources:'0',destinations:centers.map((_,i)=>i+1).join(';'),annotations:'duration,distance'}
  let data
  try { data=await request(path,params,options) }
  catch(error) {
    if(!['NotImplemented','InvalidOptions','InvalidQuery','InvalidValue'].includes(error.code))throw error
    data=await request(path,{...params,annotations:'duration'},options)
  }
  if(!Array.isArray(data.durations?.[0])||data.durations[0].length!==centers.length)throw new Error('OSRM matrix dimensions')
  if(data.distances && (!Array.isArray(data.distances[0])||data.distances[0].length!==centers.length))throw new Error('OSRM matrix dimensions')
  return Object.fromEntries(centers.map((c,i)=>[c.code,{
    linear:linearDistance(origin,c.location),duration:finite(data.durations[0][i]),distance:finite(data.distances?.[0]?.[i]),
    state:finite(data.durations[0][i])===null?'unreachable':'ready',
  }]))
}
/** One origin, bounded independent batches. Partial failure is not a zero or unreachable result. */
export async function loadMatrix(origin,centers,{signal,onBatch=()=>{},batchSize=Number(config().routeBatchSize)||75,concurrency=2,fetcher,base}={}) {
  if(!validPoint(origin))throw new Error('Invalid origin')
  batchSize=Math.max(1,Math.min(99,Math.trunc(batchSize)))
  const located=centers.filter(c=>validPoint(c.location)), batches=[]
  for(let i=0;i<located.length;i+=batchSize)batches.push(located.slice(i,i+batchSize))
  const metrics=Object.fromEntries(centers.map(c=>[c.code,{linear:linearDistance(origin,c.location),duration:null,distance:null,state:c.location&&validPoint(c.location)?'pending':'noLocation'}]))
  let next=0,done=0,failed=0
  async function worker() {
    while(next<batches.length&&!signal?.aborted) {
      const part=batches[next++]
      let update
      try { update=await batch(origin,part,{signal,fetcher,base}) }
      catch(error) {
        if(signal?.aborted)return
        failed+=part.length
        update=Object.fromEntries(part.map(c=>[c.code,{...metrics[c.code],state:'error'}]))
      }
      if(signal?.aborted)return
      Object.assign(metrics,update)
      done+=part.length;onBatch(update,done,located.length,failed)
    }
  }
  await Promise.all(Array.from({length:Math.min(concurrency,batches.length)},worker))
  return {metrics,failed,aborted:!!signal?.aborted}
}
export async function routeDetail(origin,point,options={}) {
  if(!validPoint(origin)||!validPoint(point))throw new Error('Invalid point')
  const data=await request('/route/v1/driving/'+[coord(origin),coord(point)].join(';'),{steps:'true',overview:'simplified',geometries:'geojson',alternatives:'false'},options)
  const r=data.routes?.[0]
  if(!r||finite(r.duration)===null||finite(r.distance)===null)throw new Error('Route unavailable')
  return r
}
export function roadBreakdown(route) {
  const result={motorway:{distance:0,duration:0},fast:{distance:0,duration:0},other:{distance:0,duration:0}}
  for(const leg of route?.legs??[])for(const s of leg.steps??[]) {
    if(!Number.isFinite(s.distance)||!Number.isFinite(s.duration)||s.distance<0||s.duration<0)continue
    // Heuristics, not an official road classification or verified toll indicator.
    const tag=/(^|[; ,])(?:AP|AG|A)-?\d/i.test(s.ref??'')?'motorway':s.duration>0&&s.distance/s.duration>=20?'fast':'other'
    result[tag].distance+=s.distance;result[tag].duration+=s.duration
  }
  return result
}
