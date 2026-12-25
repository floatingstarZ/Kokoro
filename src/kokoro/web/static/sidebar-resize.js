"use strict";
(()=>{
  const aside=document.querySelector("aside"),handle=document.getElementById("sidebarSizer");
  if(!aside||!handle)return;
  const key="kokoro.sidebar-width",base=270,min=220;
  const desktop=matchMedia("(min-width: 741px)");
  let width=base,drag=null;

  function bounds(){return {min,max:Math.max(min,Math.min(520,innerWidth-420))}}
  function clamp(value){const b=bounds();return Math.round(Math.max(b.min,Math.min(b.max,value)))}
  function apply(value,save=true){
    width=clamp(value);
    document.documentElement.style.setProperty("--sidebar-width",width+"px");
    handle.setAttribute("aria-valuemin",bounds().min);
    handle.setAttribute("aria-valuemax",bounds().max);
    handle.setAttribute("aria-valuenow",width);
    handle.setAttribute("aria-valuetext",width+" pixels");
    if(save)try{localStorage.setItem(key,String(width))}catch{}
  }
  try{
    const saved=Number(localStorage.getItem(key));
    if(Number.isFinite(saved)&&saved>0)width=saved;
  }catch{}
  apply(width,false);

  handle.addEventListener("pointerdown",event=>{
    if(!desktop.matches||event.button!==0)return;
    event.preventDefault();
    drag={id:event.pointerId};
    handle.setPointerCapture(event.pointerId);
    document.body.classList.add("resizing-sidebar");
    apply(event.clientX-aside.getBoundingClientRect().left);
  });
  handle.addEventListener("pointermove",event=>{
    if(drag?.id===event.pointerId)apply(event.clientX-aside.getBoundingClientRect().left);
  });
  function stop(event){
    if(!drag||event.pointerId!==drag.id)return;
    drag=null;
    document.body.classList.remove("resizing-sidebar");
    if(handle.hasPointerCapture(event.pointerId))handle.releasePointerCapture(event.pointerId);
  }
  handle.addEventListener("pointerup",stop);
  handle.addEventListener("pointercancel",stop);
  handle.addEventListener("lostpointercapture",()=>{
    drag=null;
    document.body.classList.remove("resizing-sidebar");
  });
  handle.addEventListener("dblclick",event=>{
    if(!desktop.matches)return;
    event.preventDefault();
    apply(base);
  });
  handle.addEventListener("keydown",event=>{
    if(!desktop.matches)return;
    const step=event.shiftKey?40:12;
    if(event.key==="ArrowLeft")apply(width-step);
    else if(event.key==="ArrowRight")apply(width+step);
    else if(event.key==="Home")apply(base);
    else if(event.key==="End")apply(bounds().max);
    else return;
    event.preventDefault();
  });
  addEventListener("resize",()=>{if(desktop.matches)apply(width)});
  addEventListener("storage",event=>{
    if(event.key!==key)return;
    const saved=Number(event.newValue);
    if(Number.isFinite(saved)&&saved>0)apply(saved,false);
  });
  desktop.addEventListener?.("change",()=>{
    document.body.classList.remove("resizing-sidebar");
    if(desktop.matches)apply(width);
  });
})();
