"use strict";
// OpenAI Standard, USD per million tokens. Short: input, cache hit, output.
// Long (>272k input including cached): 2x input and cache, 1.5x output.
// https://developers.openai.com/api/docs/pricing.md · 2026-12-23
const chatUsage=(()=>{
  const rates=new Map(Object.entries({
    "gpt-6.3-astra":[8,.4,40], "gpt-6.2-astra":[8,.4,40], "gpt-6.2-sol":[2,.1,10],
    "gpt-6.1-terra":[1,.05,5], "gpt-6.1-sol":[2,.1,10],
    "gpt-6-astra":[10,1,50], "gpt-6-sol":[2,.2,10], "gpt-6-luna":[.1,.01,.5],
    "gpt-5.6-sol":[5,.5,30], "gpt-5.6-terra":[2,.2,12], "gpt-5.6-luna":[.2,.02,1.2],
    "gpt-5.5":[5,.5,30], "gpt-5.4":[2.5,.25,15]
  }));
  const compact=new Intl.NumberFormat("en",{notation:"compact",maximumFractionDigits:2});
  const money=x=>x==null?"暂无报价":x>0&&x<.0001?"<$0.0001":"$"+x.toFixed(x<1?4:2);
  const count=n=>n.toLocaleString("en");
  function estimate(info){
    const groups=info?.usage_groups;
    // Earlier servers have only a session total. Never use it to select the long rate.
    const rows=groups??(info?.usage?[{...info.usage,model:info.model}]:[]);
    if(!rows.length)return null;
    let tokens=0,cost=0,hit=0,input=0,output=0,writes=0,priced=true;
    const models=new Set();
    for(const row of rows){
      const {model,input_tokens:i,cached_input_tokens:c=0,output_tokens:o,cache_write_input_tokens:w=0}=row;
      if(![i,c,o,w].every(n=>Number.isSafeInteger(n)&&n>=0)||c+w>i)return null;
      models.add(model||"未知模型");
      tokens+=i+o;input+=i-c-w;hit+=c;output+=o;writes+=w;
      const rate=rates.get(model);
      if(!rate||(w&&["gpt-5.4","gpt-5.5"].includes(model))){priced=false;continue}
      const [a,b,d]=rate;
      // Reasoning is included in output. Cache writes use the 30-minute price.
      cost+=((i-c-w)*a+c*b+w*a*1.25)*(row.long?2:1)+o*d*(row.long?1.5:1);
    }
    return {tokens,input,hit,output,writes,usd:priced?cost/1e6:null,models:[...models].join(" / "),fallback:!groups?.length};
  }
  function summary(snapshot){
    const rows=snapshot.agents.map(a=>({name:a.name,usage:estimate(snapshot.activity?.[a.name])}));
    let tokens=0,usd=0,partial=false,fallback=false,priced=0;
    for(const {usage:u} of rows){
      if(!u)continue;
      tokens+=u.tokens;
      if(u.usd==null)partial=true;
      else{usd+=u.usd;priced++}
      fallback||=u.fallback;
    }
    return {rows,tokens,usd:priced?usd:null,partial,fallback};
  }
  function line(u){
    return u?compact.format(u.tokens)+" tokens · "+(u.usd==null?"暂无报价":"≈ "+money(u.usd)):"";
  }
  function details({name,usage:u}){
    const title='<b>'+esc(name)+'</b>';
    if(!u)return '<div class="cu-row">'+title+'<small>暂无用量记录</small></div>';
    return '<div class="cu-row"><div>'+title+'<small>'+esc(u.models)+'</small></div>'+
      '<div>'+count(u.tokens)+'<small>tokens</small></div><strong>'+esc(money(u.usd))+'</strong>'+
      '<small>普通输入 '+count(u.input)+'　缓存命中 '+count(u.hit)+(u.writes?'　写入 '+count(u.writes):'')+
      '　输出 '+count(u.output)+'</small></div>';
  }
  function render(snapshot,hidden){
    const btn=$("chCost"),panel=$("chUsage");
    btn.hidden=hidden;
    if(hidden){if(panel.open)panel.close();return}
    const s=summary(snapshot);
    const total=s.tokens?line(s)+(s.partial&&s.usd!=null?"*":""):"暂无用量记录";
    if(btn.lastElementChild.textContent!==total)btn.lastElementChild.textContent=total;
    if(!panel.open)return;
    replace("cuTotal",esc(total));
    replace("cuRows",s.rows.sort((a,b)=>(b.usage?.usd??-1)-(a.usage?.usd??-1)).map(details).join(""));
    replace("cuNote","当前空间各会话累计，含已关闭会话。进行中的消耗可能延迟到本轮结束后更新。"+
      (s.partial?" 无报价的用量未计入美元合计。":"")+
      (s.fallback?" 部分记录仅有累计用量，按最后模型的短上下文估算。":""));
  }
  function open(snapshot){
    const panel=$("chUsage");
    const prices=[...rates].map(([name,r])=>'<tr><td>'+name+'</td>'+r.map(n=>'<td>'+n+'</td>').join("")+'</tr>').join("");
    panel.innerHTML='<header class="ch-line"><strong>Agent 用量</strong><button data-hide aria-label="关闭用量">'+icon("close")+'</button></header>'+
      '<div class="cu-scroll"><strong id="cuTotal"></strong><p id="cuNote"></p><div id="cuRows"></div>'+
      '<details><summary>计价依据 · OpenAI Standard · 2026-12-23</summary>'+
      '<p>美元 / 百万 tokens。单次输入含缓存超过 272,000 时，输入和缓存单价翻倍，输出为 1.5 倍。缓存写入按 30 分钟估算，为输入价的 1.25 倍。推理已含在输出内。</p>'+
      '<table><thead><tr><th>模型</th><th>输入</th><th>命中</th><th>输出</th></tr></thead><tbody>'+prices+'</tbody></table>'+
      '<a href="https://developers.openai.com/api/docs/pricing/" target="_blank" rel="noreferrer">OpenAI API 定价 ↗</a></details>'+
      '<p>按 API 标准价估算，不含工具、订阅及其他附加费。实际扣费以账单为准。</p></div>';
    panel.showModal();
    render(snapshot,false);
  }
  return {estimate,summary,line,render,open};
})();
