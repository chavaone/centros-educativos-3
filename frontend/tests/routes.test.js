import { test } from 'node:test'
import assert from 'node:assert/strict'
import { loadMatrix,linearDistance,coord,roadBreakdown,routeDetail } from '../src/routes.js'
const origin={lat:43,lon:-8}
const centers=Array.from({length:151},(_,i)=>({code:String(i),location:{lat:42+i/200,lon:-7.5}}))
const response=body=>new Response(JSON.stringify(body),{status:body.code==='Ok'?200:400})
test('matrix batches cover every item exactly once; source and destination indices',async()=>{
  const calls=[]
  const result=await loadMatrix(origin,[...centers,{code:'missing',location:null}],{batchSize:75,base:'https://example.test',fetcher:async url=>{
    const u=new URL(url),dest=u.searchParams.get('destinations').split(';');calls.push(u)
    assert.equal(u.searchParams.get('sources'),'0')
    assert.equal(u.pathname.split(';').length,dest.length+1)
    return response({code:'Ok',durations:[dest.map(Number)],distances:[dest.map(x=>Number(x)*100)]})
  }})
  assert.equal(calls.length,3);assert.equal(result.failed,0)
  assert.equal(Object.keys(result.metrics).length,152);assert.equal(result.metrics['150'].duration,1)
  assert.equal(result.metrics.missing.state,'noLocation');assert.equal(result.metrics.missing.distance,null)
})
test('duration-only fallback, null unreachable, failed batches stay unknown',async()=>{
  let calls=0
  const result=await loadMatrix(origin,centers.slice(0,4),{batchSize:2,concurrency:1,base:'https://example.test',fetcher:async url=>{
    calls++;if(calls===1)return response({code:'NotImplemented'})
    if(calls===2)return response({code:'Ok',durations:[[null,55]]})
    throw Error('network')
  }})
  assert.equal(result.metrics['0'].state,'unreachable')
  assert.equal(result.metrics['1'].duration,55);assert.equal(result.metrics['1'].distance,null)
  assert.equal(result.metrics['2'].state,'error');assert.equal(result.metrics['2'].duration,null);assert.equal(result.failed,2)
})
test('cancellation stops later batches',async()=>{
  const controller=new AbortController();let calls=0
  const result=await loadMatrix(origin,centers,{signal:controller.signal,batchSize:1,concurrency:1,base:'https://example.test',fetcher:async()=>{calls++;controller.abort();return response({code:'Ok',durations:[[1]],distances:[[2]]})}})
  assert.equal(result.aborted,true);assert.equal(calls,1)
})
test('route detail explicitly requests geojson and road categories are heuristic',async()=>{
  assert.equal(coord(origin),'-8.000000,43.000000')
  assert.equal(linearDistance(origin,origin),0)
  const route=await routeDetail(origin,centers[0].location,{base:'https://example.test',fetcher:async url=>{
    assert.equal(new URL(url).searchParams.get('geometries'),'geojson')
    return response({code:'Ok',routes:[{distance:1200,duration:50,legs:[{steps:[{distance:1000,duration:30,ref:'AP-9'},{distance:200,duration:20,ref:''}]}]}]})
  }})
  assert.equal(roadBreakdown(route).motorway.distance,1000);assert.equal(roadBreakdown(route).other.distance,200)
})
