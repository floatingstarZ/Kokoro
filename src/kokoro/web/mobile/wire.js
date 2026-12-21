"use strict";
// USB installs the shell and pairs this tab. No application code is loaded from the relay.
(()=>{
  const bytes=new TextEncoder();
  const cache="kokoro-phone-link";
  let active;
  function connect({endpoint,channel},keys){
    const waiting=new Map(), topic=channel+"/out";
    const client=mqtt.connect(endpoint,{timerVariant:"native",reconnectPeriod:3000,connectTimeout:14000,
      queueQoSZero:false,resubscribe:false,keepalive:30});
    let ready=false;
    client.on("connect",()=>client.subscribe(topic,(err,grants)=>{
      ready=!err&&grants[0]?.qos===0;
    }));
    client.on("close",()=>{ready=false});
    client.on("message",(name,message)=>{
      if(name!==topic||message.length<28)return;
      const key=message.subarray(0,12).toString("hex");
      const resolve=waiting.get(key);
      if(resolve)resolve(message.subarray(12));
    });
    return async body=>{
      for(let i=0;!ready&&i<160;i++)await new Promise(r=>setTimeout(r,100));
      if(!ready)throw Error("尚未连接中继");
      const iv=crypto.getRandomValues(new Uint8Array(12));
      const data=bytes.encode(JSON.stringify({...body,sent:Math.floor(Date.now()/1000)}));
      const cipher=await crypto.subtle.encrypt({name:"AES-GCM",iv},keys[0],data);
      const packet=new Uint8Array(12+cipher.byteLength);
      packet.set(iv);packet.set(new Uint8Array(cipher),12);
      const id=Array.from(iv,b=>b.toString(16).padStart(2,"0")).join("");
      let timer;
      try{
        const response=await new Promise((resolve,reject)=>{
          timer=setTimeout(()=>reject(Error("电脑未响应")),18000);
          waiting.set(id,resolve);
          client.publish(channel+"/in",packet,{qos:0,retain:false},err=>{if(err)reject(err)});
        });
        const plain=await crypto.subtle.decrypt({name:"AES-GCM",iv},keys[1],response);
        const stream=new Blob([plain]).stream().pipeThrough(new DecompressionStream("deflate"));
        const result=await new Response(stream).json();
        if(result.error)throw Error(result.error);
        return result;
      }finally{clearTimeout(timer);waiting.delete(id)}
    };
  }
  async function pair(){
    const ticket=sessionStorage.getItem("mobile-key");
    let config=JSON.parse(sessionStorage.getItem(cache)||"null");
    if(!config||config.ticket!==ticket){
      await navigator.serviceWorker.register("/sw.js");
      await navigator.serviceWorker.ready;
      const r=await fetch("/pair",{method:"POST",body:ticket,redirect:"error"});
      if(!r.ok)throw Error("配对已失效，请用 USB 重新连接");
      config={...await r.json(),ticket};
      sessionStorage.setItem(cache,JSON.stringify(config));
    }
    const keys=await Promise.all(config.keys.map((s,i)=>crypto.subtle.importKey(
      "raw",Uint8Array.from(atob(s),c=>c.charCodeAt(0)),"AES-GCM",false,[i?"decrypt":"encrypt"])));
    return connect(config,keys);
  }
  window.mobileRequest=async body=>{
    const request=await (active??=pair().catch(e=>{active=null;throw e}));
    return request(body);
  };
})();
