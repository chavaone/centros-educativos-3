import { test } from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { catalogValid,emptyFilters,filterCenters,sortCenters,reorderCodes,safeLink,formatDistance,formatDuration } from '../src/catalog.js'
import { codesText,csvText } from '../src/export.js'
const data=JSON.parse(readFileSync(new URL('../../docs/api-v1/examples/catalog-2026.json',import.meta.url)))
const filters=(f={})=>({...emptyFilters(),...f})
const ids=rows=>rows.map(x=>x.center.code)
test('contract fixture, accent insensitive search, no geographical data sent',()=>{
  assert.equal(catalogValid(data),true)
  assert.equal(catalogValid({...data,schema_version:'2.0'}),false)
  assert.deepEqual(ids(filterCenters(data,filters({q:'exemplo — idiomas'}))),['27999993'])
  assert.deepEqual(ids(filterCenters(data,filters({q:'27999992'}))),['27999992'])
})
test('offer absence is not a negative value; feature false and missing are distinct',()=>{
  assert.deepEqual(ids(filterCenters(data,filters({features:{edixgal:{kind:'value',value:false}}}))),['27999991'])
  assert.deepEqual(ids(filterCenters(data,filters({features:{edixgal:{kind:'unknown'}}}))),['27999992','27999993'])
  assert.deepEqual(ids(filterCenters(data,filters({offerStatus:'missing'}))),['27999992'])
})
test('family without program matches a family filter, never specialty module',()=>{
  assert.deepEqual(ids(filterCenters(data,filters({level:'fp',family:'IFC'}))),['27999991','27999994'])
  assert.deepEqual(ids(filterCenters(data,filters({level:'fp',family:'IFC',specialty:'590227'}))),['27999991'])
  assert.deepEqual(ids(filterCenters(data,filters({specialty:'592011',level:'eso'}))),[])
})
test('ordinary and conditioned compatibility; optional insufficient data',()=>{
  const results=filterCenters(data,filters({specialty:'597036'}))
  assert.equal(results.length,1);assert.equal(results[0].match.kind,'conditional')
  assert.equal(filterCenters(data,filters({specialty:'597036',includeUnconfirmed:true})).find(x=>x.center.code==='27999992').match.kind,'unknown')
  assert.deepEqual(ids(filterCenters(data,filters({specialty:'590006',level:'eso'}))),['27999991'])
})
test('FP conditions must all belong to the same program',()=>{
  const cloned=structuredClone(data)
  cloned.centers[0].education_offer.fp_programs.push({code:'OTHER',family:{code:'OTHER'},grade:'basic'})
  assert.deepEqual(ids(filterCenters(cloned,filters({level:'fp',grade:'basic',specialty:'590227'}))),[])
})
test('sort numeric missing last, exclusion and favorite, move across full result set',()=>{
  const rows=filterCenters(data,filters())
  assert.equal(sortCenters(rows,'time',{'27999991':{duration:900},'27999993':{duration:0}})[0].center.code,'27999993')
  assert.deepEqual(ids(filterCenters(data,filters({favoritesOnly:true}),{favorites:['27999991','27999992'],excluded:['27999991']})),['27999992'])
  assert.deepEqual(reorderCodes(['a','hidden','b','c'],['a','b','c'],0,2),['b','hidden','c','a'])
  assert.equal(formatDuration(0),'0 min');assert.equal(formatDistance(null),'—')
})
test('safe links and CSV formula guard; ordered exports include all rows',()=>{
  assert.equal(safeLink('javascript:alert(1)'),'')
  const rows=filterCenters(data,filters())
  assert.equal(codesText(rows),'27999991 27999992 27999993 27999994')
  const text=csvText([{center:{...rows[0].center,name:'=HYPERLINK("x")'}}],{},x=>x,'gl')
  assert.match(text,/"'=HYPERLINK\(""x""\)"/)
})

test('authorization and catalogued posts remain separate from actual offer',()=>{
  const cloned=structuredClone(data)
  const c=cloned.centers.find(x=>x.code==='27999992')
  c.authorized_education=[{level:'mus',option:{code:'piano',name:'Piano'}}]
  cloned.attributions.attributions.push({specialty:{code:'594423',body:'594'},option:'piano',level:null,match_kind:'ordinary'})
  c.staffing_catalog={complete:false,positions:[{specialty:{code:'597036',body:'597'},count:2}]}
  assert.deepEqual(ids(filterCenters(cloned,filters({specialty:'594423',includeAuthorized:false}))),[])
  assert.equal(filterCenters(cloned,filters({specialty:'594423'}))[0].match.kind,'authorized')
  assert.deepEqual(ids(filterCenters(cloned,filters({specialty:'594423',option:'guitarra'}))),[])
  assert.deepEqual(ids(filterCenters(cloned,filters({specialty:'597036',documentedPosts:true}))),['27999992'])
  assert.deepEqual(ids(filterCenters(cloned,filters({specialty:'597031',documentedPosts:true,includeUnconfirmed:true}))),[])
})
