'use strict';
const assert = require('node:assert/strict');
const { test } = require('node:test');
const C = require('../flow-observe-core.js');
const refresh = require('../flow-observe-loader.js');
const make = (n=360) => ({codes:['A'],size:Array(n).fill(100),flow:Array(n).fill(0),
  price:Array(n).fill(100),stock:Array(n).fill(100)});
const series = g => C.series(g,g.size.map(()=>4000));
const file = day => ({schema:2,dates:[day],benchmark:[4000],groups:{A:make(1)},
  coverage:1,total:1,latestCoverage:1,latest:day,date:day});

test('rolling windows need starting size and contiguous observations, real zero allowed',()=>{
  const g=make(); g.flow[20]=3;g.flow[21]=null;g.size[15]=200;
  const a=series(g);
  assert.equal(a.metric(20,5).ratio,1.5);
  assert.equal(a.metric(25,5),null);
  assert.equal(a.metric(26,5).ratio,0);
  assert.equal(a.metric(19,20),null);
  assert.equal(a.cumulative[21],null);
  assert.equal(a.cumulative[22],0);
  assert.equal(a.position[248],null);
  assert.equal(a.position[249],100);
});
test('minimum 100 valid comparisons, no current-window contamination, ties ignored',()=>{
  const g=make();g.flow[101]=2;g.flow[125]=8;
  const a=series(g).analyze(3);
  assert.equal(a.values[101].strength,null);
  assert.equal(a.values[125].count,120);
  assert.equal(a.values[125].strength,1);
  assert.equal(a.values[125].extreme,true);
  g.flow.fill(1);
  assert.equal(series(g).analyze(3).events.length,0);
});
test('single-day tails use 95%, other windows 90%, signs and overlapping events preserved',()=>{
  const g=make();g.flow[150]=5;g.flow[153]=-10;g.flow[170]=-15;
  const a=series(g).analyze(3);
  assert.deepEqual(a.events.map(r=>[r.index,r.last]),[[150,152],[153,155],[170,172]]);
  assert.equal(C.phase({pre:-1,ret:1}),'跌→涨');
  assert.equal(C.phase({pre:null,ret:1}),'资料不足');
  g.flow.fill(0);
  for (let i=40;i<49;i++) g.flow[i]=10;
  g.flow[129]=1;
  assert.equal(series(g).analyze(1).values[129].extreme,false);
});
test('later corrections outside the event window cannot change the original signal',()=>{
  const g=make();g.flow[170]=1;
  const before=series(g).analyze(5).values[170];
  g.flow.fill(-100,171);
  assert.deepEqual(series(g).analyze(5).values[170],before);
});
test('T+2 returns, incomplete and broken price paths never counted as flat',()=>{
  const g=make();g.price[9]=103;g.price[14]=null;g.price[27]=90;
  const a=series(g);
  assert.equal(a.outcome(2,5).ret.toFixed(2),'3.00');
  assert.equal(a.outcome(352,5).status,'完成');
  assert.equal(a.outcome(353,5).status,'未满');
  assert.equal(a.outcome(8,5).status,'缺数');
  const s=a.stats([2,8,20,353].map(index=>({index})),5);
  assert.equal(s.count,2);assert.equal(s.up,50);assert.equal(s.beat,50);
  assert.equal(s.median.toFixed(2),'-3.50');assert.equal(s.avg.toFixed(2),'-3.50');
  assert.equal(a.stats([],5).avg,null);
});
test('validation rejects bad dates, missing rows, false coverage and unsafe numbers',()=>{
  const d=file('2026-12-21');
  C.validate(d);
  for(const changes of [{total:0},{coverage:0},{latestCoverage:'4'},{benchmark:[-1]},
    {dates:['2026-12-20']},{date:'2026-02-30',dates:['2026-02-30']},{latest:'<script>'},
    {groups:{A:{...make(1),flow:[NaN]}}}]) assert.throws(()=>C.validate({...d,...changes}));
});
test('local imports discard other groups and malformed results',()=>{
  const r=C.privateRows({schema:1,groups:{A:{ok:{ret:5,dd:-2},bad:{ret:null}},B:{x:{ret:1,dd:0}}}},['A']);
  assert.deepEqual(Object.keys(r),['A']);
  assert.deepEqual(Object.keys(r.A),['ok']);
  assert.throws(()=>C.privateRows({schema:2},[]));
});
test('cold start failure, retry after one minute, concurrent and cached requests, older response, recovery',async()=>{
  let now=0, fixture=null, calls=0, last;
  const load=async path=>{
    if(path==='etf300.json')return {series:[['2026-12-22',1,2,3,4000]]};
    calls++;
    if (!fixture) throw Error('offline');
    return fixture;
  };
  const check=refresh({now:()=>now,load,validate:C.validate,render:(...args)=>{last=args;}});
  await Promise.all([check(),check()]);
  assert.equal(calls,1);assert.equal(last[0],null);assert.equal(last[2],true);
  fixture=file('2026-12-21');
  now=59999;await check();assert.equal(calls,1);
  now=60000;await check();assert.equal(last[0].date,'2026-12-21');assert.equal(last[1],'2026-12-22');
  now+=290000;await check();assert.equal(calls,2);
  for(const bad of [null,{},file('2026-12-18')]){
    now+=300000;fixture=bad;await check();
    assert.equal(last[0].date,'2026-12-21');assert.equal(last[2],true);
  }
  fixture=file('2026-12-22');await check(true);
  assert.equal(last[0].date,'2026-12-22');assert.equal(last[2],false);
  const kept=last[0];fixture=file('2026-12-22');await check(true);
  assert.equal(kept,last[0]);
  fixture.groups.A.flow[0]=2;await check(true);assert.equal(last[0].groups.A.flow[0],2);
});
if(process.argv[2]) test('validate actual generated payload and every group',()=>{
  const data=C.validate(JSON.parse(require('node:fs').readFileSync(process.argv[2],'utf8')));
  for (const d of [data,data.history].filter(Boolean)) {
    for (const g of Object.values(d.groups)) {
      const a=C.series(g,d.benchmark);
      for (const w of [1,3,5,10,20]) {
        const {events}=a.analyze(w);
        for (const h of C.horizons) {
          const s=a.stats(events,h);
          assert.ok(s.count<=events.length && (s.count===0||Number.isFinite(s.median)));
        }
      }
    }
  }
});
