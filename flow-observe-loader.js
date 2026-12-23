/* Refresh only while the tab is visible. The server snapshot remains the source of truth. */
(function (scope) {
  'use strict';
  const CHECK_MS=5*60*1000, RETRY_MS=60*1000;
  function refresh({load, validate, render, now=Date.now}) {
    let next=0, pending=null, data=null, lastText='', benchmark='', failed=false;
    async function request() {
      try {
        const [candidate, day]=await Promise.all([
          load('flow_observe.json'),
          load('etf300.json').then(d=>d?.series?.at(-1)?.[0]).catch(()=>null)
        ]);
        if (typeof day==='string' && /^\d{4}-\d\d-\d\d$/.test(day) && day>benchmark) benchmark=day;
        validate(candidate);
        if (data && candidate.date<data.date) throw Error('拒绝旧日期');
        const encoded=JSON.stringify(candidate);
        if (lastText!==encoded) {data=candidate;lastText=encoded;}
        failed=false;
      } catch { failed=true; }
      next=now()+(failed?RETRY_MS:CHECK_MS);
      render(data,benchmark,failed);
    }
    return function check(force=false) {
      if (pending) return pending;
      if (!force && next>now()) {render(data,benchmark,failed);return;}
      pending=request().finally(()=>{pending=null;});
      return pending;
    };
  }
  if (typeof module!=='undefined' && module.exports) {module.exports=refresh;return;}
  const view=scope.FlowObserveView, core=scope.FlowObserveCore;
  if (!view || !core) return;
  const active=()=>!document.hidden && !document.getElementById('viewF')?.hidden &&
    document.getElementById('observeOnly')?.hidden===false;
  async function load(file) {
    const controller=new AbortController();
    const timer=setTimeout(()=>controller.abort(),12500);
    try {
      const response=await fetch('data/'+file+'?fo='+Math.floor(Date.now()/60000),{
        cache:'no-store',signal:controller.signal
      });
      if (!response.ok) throw Error(String(response.status));
      if (response.headers.get('X-From-Cache') && typeof scope.offlineNote==='function') scope.offlineNote();
      return await response.json();
    } finally {clearTimeout(timer);}
  }
  const check=refresh({load,validate:core.validate,render:view.render});
  let started=false;
  scope.loadFlowObserve=function () {
    if (!started) {
      started=true;
      const poll=()=>{ if(active()) check(); };
      setInterval(poll,RETRY_MS);
      document.addEventListener('visibilitychange',poll);
      scope.addEventListener('online',()=>{if(active())check(true);});
      scope.addEventListener('pageshow',poll);
      document.getElementById('foStatus').onclick=e=>{
        if(e.target.closest('[data-act="retry"]'))check(true);
      };
    }
    return check();
  };
})(typeof window==='object'?window:null);
