function setupFileSearch() {
  const root = document.getElementById("fsBoard");
  const source = document.getElementById("fsTemplate");
  if (source) root.replaceChildren(source.content.cloneNode(true));
  root.hidden = false;
  const panels = Array.from(root.querySelectorAll("[data-fs-sample]"));
  const tabs = Array.from(root.querySelectorAll("[data-fs-tab]"));
  function show(split) {
    if (!panels.some(el => el.dataset.fsSample === split)) split = panels[0].dataset.fsSample;
    panels.forEach(el => el.hidden = el.dataset.fsSample !== split);
    tabs.forEach(el => {
      if (el.dataset.fsTab === split) el.setAttribute("aria-current","page");
      else el.removeAttribute("aria-current");
    });
    root.querySelectorAll("[data-fs-anchor]").forEach(el => {
      el.setAttribute("href","#"+el.dataset.fsAnchor+"-"+split);
    });
    const report = root.querySelector("[data-fs-sample]:not([hidden])");
    const select = report.querySelector("[data-fs-compare-picker]");
    if (select) {
      const pair = new URL(location.href).searchParams.get("pair");
      if ([...select.options].some(o => o.value === pair)) select.value = pair;
      report.querySelectorAll("[data-fs-compare]").forEach(el => el.hidden = el.dataset.fsCompare !== select.value);
    }
  }
  const sync = () => show(new URL(location.href).searchParams.get("sample"));
  function update(split,pair) {
    const u = new URL(location.href);
    u.searchParams.set("sample",split);
    if (pair) u.searchParams.set("pair",pair);
    else u.searchParams.delete("pair");
    u.hash = "";
    try { history.pushState({}, "", u); } catch (err) { /* file preview */ }
    show(split);
  }
  tabs.forEach(el => el.addEventListener("click",event => {
    if(event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
    event.preventDefault();
    update(el.dataset.fsTab);
  }));
  root.querySelectorAll("[data-fs-compare-picker]").forEach(el => el.addEventListener("change",() => {
    update(el.closest("[data-fs-sample]").dataset.fsSample,el.value);
  }));
  window.addEventListener("popstate",sync);
  function reveal(hash) {
    const section=document.getElementById(hash.slice(1));
    if (!section || !root.contains(section)) return;
    let box=section.closest("details");
    while (box && root.contains(box)) {
      box.open=true;
      box=box.parentElement.closest("details");
    }
    return section;
  }
  root.querySelectorAll("a[href^='#fs']").forEach(el=>el.addEventListener("click",()=>reveal(el.hash)));
  const versions = document.getElementById("versions");
  const btn = root.querySelector("#fsVersion");
  if(versions) btn.addEventListener("click",()=>versions.click());
  else btn.hidden = true;
  root.querySelector("#fsPrint").onclick=()=>window.print();
  function openAnchor() {
    if (!location.hash.startsWith("#fs")) return;
    const target = reveal(location.hash);
    if (target) requestAnimationFrame(() => target.scrollIntoView({block:"start"}));
  }
  sync();
  // The chart, detail panel and downloads share the same aggregate ledger.
  function initCostPlots() {
    const plots = [...root.querySelectorAll("[data-fs-plot]")];
    if (!plots.length) return;
    const fmt = (v, d=0) => v.toLocaleString("en-US", {minimumFractionDigits:d, maximumFractionDigits:d});
    const controls = ["score-axis","cost-axis","dot-picker"];
    const metric = (p,attr) => p.querySelector("[data-fs-"+attr+"]");
    const series = new Map(plots.map(p=>[p,JSON.parse(p.dataset.fsPlot)]));
    function choose(what, value) {
      plots.forEach(p => {
        const selector=metric(p,what);
        selector.value=[...selector.options].some(opt=>opt.value===value) ? value : "Lite8";
        draw(p);
      });
    }
    function draw(p) {
      const svg=metric(p,"scatter"), width=svg.clientWidth;
      if (!width) return;
      const data=series.get(p);
      const [ySel,xSel,pick]=controls.map(c=>metric(p,c));
      const yKey=ySel.value, xKey=xSel.value, id=pick.value;
      const points=Object.entries(data).map(([key,entry])=>({key,kind:entry.kind,...entry.values[yKey]}));
      const hit=points.find(v=>v.key===id);
      const baseline=points.find(v=>v.key==="F8");
      const height=svg.clientHeight;
      const left=41, right=width-28, top=20, bottom=height-47;
      const axes=(values,count,max=Infinity) => {
        const lo=Math.min(...values), hi=Math.max(...values);
        const step=Math.max((hi-lo)/count,.01);
        const base=10**Math.floor(Math.log10(step));
        const interval=[1,1.5,2,2.5,3,4,5,6,8,10].find(x=>x*base>=step)*base;
        const bottom=Math.max(0,lo-.20*interval), top=Math.min(max,hi+.20*interval);
        const ticks=[];
        for(let n=Math.ceil(bottom/interval);n<=Math.floor(top/interval);n++)ticks.push(n*interval);
        return {lo:bottom,hi:top,ticks};
      };
      const xs=axes(points.map(d=>d[xKey]),width<500?3:6);
      const ys=axes(points.map(d=>d.score),5,100);
      ys.hi=Math.min(100,ys.hi);
      const X=d=>left+(right-left)*(d-xs.lo)/(xs.hi-xs.lo);
      const Y=d=>bottom-(bottom-top)*(d-ys.lo)/(ys.hi-ys.lo);
      const color={fixed:"#16645f",agent:"#5144ce",spec:"#b05c0c"};
      svg.setAttribute("viewBox",[0,0,width,height].join(" "));
      svg.replaceChildren();
      function add(tag,attrs,text,parent=svg) {
        const x=document.createElementNS("http://www.w3.org/2000/svg",tag);
        for(const [key,val] of Object.entries(attrs))x.setAttribute(key,val);
        if(text!==undefined)x.textContent=text;
        parent.appendChild(x);
        return x;
      }
      const tick=(x,y,v,align="middle")=>add("text",{x,y,"text-anchor":align,fill:"#566483"},v);
      const line=(x1,y1,x2,y2)=>add("line",{x1,y1,x2,y2,stroke:"#e7eaf4"});
      for(const v of ys.ticks){
        const y=Y(v);
        line(left,y,right,y);tick(left-7,y+4,fmt(v,1),"end");
      }
      for(const v of xs.ticks) {
        const x=X(v);
        line(x,top,x,bottom);tick(x,bottom+17,fmt(v,xKey==="p95"?1:0));
      }
      tick((left+right)/2,height-5,xSel.selectedOptions[0].textContent);
      for(const v of points){v.px=X(v[xKey]);v.py=Y(v.score);}
      for(const v of [...points.filter(d=>d!==hit),hit]) {
        const active=v===hit;
        const title=v.key+" · "+fmt(v.score,2)+" 分 · "+xSel.selectedOptions[0].textContent+" "+fmt(v[xKey],xKey==="p95"?3:0);
        const g=add("g",{transform:"translate("+v.px+" "+v.py+")",role:"button",
          "data-fs-point":v.key,"aria-label":title,"aria-pressed":active,tabindex:0});
        add("title",{},title,g);
        add("circle",{r:10,fill:active?color[v.kind]:"transparent","fill-opacity":.14,
          stroke:active?color[v.kind]:"none","stroke-width":1.5},undefined,g);
        const props={fill:color[v.kind],stroke:"#fff","stroke-width":1.4};
        if(v.kind==="agent")add("circle",{r:6,...props},undefined,g);
        else if(v.kind==="spec")add("path",{d:"M0 -8 L7 6 L-7 6 Z",...props},undefined,g);
        else add("rect",{x:-5.5,y:-5.5,width:11,height:11,rx:1,...props},undefined,g);
        g.addEventListener("click",()=>choose("dot-picker",v.key));
        g.addEventListener("keydown",e=>{
          if(e.key==="Enter"||e.key===" "){
            e.preventDefault();choose("dot-picker",v.key);
            svg.querySelector('[data-fs-point="'+v.key+'"]').focus({preventScroll:true});
          }
        });
      }
      const occupied=points.map(d=>[d.px-7,d.py-7,d.px+7,d.py+7]);
      const order=[...new Set([id,"F8","Lite8","AM8","W2","Spec","FlexF","Flex","Q8","RM8","Scout8"])];
      for(const key of order.slice(0,width<500?6:11)) {
        const v=points.find(d=>d.key===key);
        if(!v)continue;
        const len=key.length*7.6+4;
        const positions=[[10,4],[-len-9,4],[-len/2,-12],[-len/2,20],[10,-9],[-len-8,-9],[8,18],[-len-8,18]];
        for(const [dx,dy] of positions) {
          const x=v.px+dx,y=v.py+dy;
          if(x<left||y<13||x+len>width-2||y>bottom+1)continue;
          if(occupied.some(([a,b,c,d])=>a<x+len&&b<y+4&&c>x&&d>y-11))continue;
          occupied.push([x,y-11,x+len,y+4]);
          add("text",{x,y,fill:color[v.kind],"font-weight":key===id?750:570,
              stroke:"#fff","paint-order":"stroke","stroke-width":3,"pointer-events":"none"},key);
          break;
        }
      }
      const detail=metric(p,"dot-detail");
      detail.replaceChildren();
      const text=(tag,s,parent=detail)=>{const el=document.createElement(tag);el.textContent=s;parent.appendChild(el);return el;};
      const result=text("div","");
      text("b",fmt(hit.score,2),result);
      const delta=hit.score-baseline.score;
      text("span",id==="F8"?"程序检索基线":"相对 F8 "+(delta>0?"+":"")+fmt(delta,2)+" 分",result);
      const info=text("dl","");
      const pairs=[["含判分 token / 问",fmt(hit.total)],["推理 token / 问",fmt(hit.inference)],
        ["推理 P95",fmt(hit.p95,3)+" 秒"],["最终记忆 / 问",fmt(hit.window)+" token"],
        ["搜索 / 作答 / 判分",hit.calls.map(v=>fmt(v)).join(" / ")]];
      for (const [label,value] of pairs){text("dt",label,info);text("dd",value,info);}
      const msg=yKey==="core"?"纵轴为五套等权分，成本与调用取七套全部 "+fmt(hit.n)+" 问。":
        "成本与调用只取本套 "+fmt(hit.n)+" 问，得分遵循该套的计分规则。";
      metric(p,"plot-scope").textContent=msg;
    }
    const observer=new ResizeObserver(entries=>entries.forEach(entry=>draw(entry.target)));
    plots.forEach(p=>{
      controls.forEach(c=>metric(p,c).addEventListener("change",e=>choose(c,e.target.value)));
      observer.observe(p);
      draw(p);
    });
  }
  initCostPlots();
  window.addEventListener("hashchange", openAnchor);
  openAnchor();
}
