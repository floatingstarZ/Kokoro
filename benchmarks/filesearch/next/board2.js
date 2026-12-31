/* Local, aggregate-only snapshot. The same URL reopens the sample and paired comparison. */
function setupSecondStudy(root) {
  const source = document.getElementById("fsV2Template");
  root.replaceChildren(source.content.cloneNode(true));
  root.hidden = false;
  document.title = "文件记忆 · 通用搜索实验 · KoKoRo Memory";
  const panels = [...root.querySelectorAll("[data-r2-panel]")];
  const tabs = [...root.querySelectorAll("[data-r2-tab]")];
  const find = (s) => root.querySelector(s);
  const activate = () => {
    const params = new URL(location.href).searchParams;
    const panel = panels.find((v) => v.dataset.r2Panel === params.get("panel")) || panels[0];
    const id = panel.dataset.r2Panel;
    panels.forEach((e) => e.hidden = e !== panel);
    tabs.forEach((tab) => {
      if (tab.dataset.r2Tab === id) tab.setAttribute("aria-current","page");
      else tab.removeAttribute("aria-current");
    });
    for (const link of root.querySelectorAll("[data-r2-jump]")) {
      const targetId = "r2-" + link.dataset.r2Jump + "-" + id;
      link.hidden = !document.getElementById(targetId);
      if (link.hidden) link.removeAttribute("href");
      else link.href = "#" + targetId;
    }
    const choose = panel.querySelector("[data-r2-picker]");
    const values = [...choose.options].map((v) => v.value);
    choose.value = values.includes(params.get("duel")) ? params.get("duel") : values[0];
    for (const pair of panel.querySelectorAll("[data-r2-pair]")) {
      pair.hidden = pair.dataset.r2Pair !== choose.value;
    }
    for (const v of panel.querySelectorAll("[data-r2-cost-scope]")) {
      v.hidden = v.dataset.r2CostScope !== panel.querySelector("[data-r2-scope]").value;
    }
  };
  function update(panel,duel) {
    const url = new URL(location.href);
    url.searchParams.set("panel",panel);
    if (duel) url.searchParams.set("duel",duel);
    else url.searchParams.delete("duel");
    url.hash = "";
    history.pushState({}, "", url.href);
    activate();
  }
  for (const tab of tabs) tab.addEventListener("click",(e)=>{
    if (e.button || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return;
    e.preventDefault();
    update(tab.dataset.r2Tab,null);
  });
  for (const p of panels) {
    p.querySelector("[data-r2-picker]").addEventListener("change",e=>update(p.dataset.r2Panel,e.target.value));
    p.querySelector("[data-r2-scope]").addEventListener("change",activate);
  }
  const versions = document.getElementById("versions");
  if (versions) find("#r2-version").onclick=()=>versions.click();
  else find("#r2-version").hidden=true;
  find("#r2-print").onclick=()=>window.print();
  const target = () => {
    if (!/^#r2-[a-zA-Z0-9-]+$/.test(location.hash)) return;
    const e = document.getElementById(location.hash.slice(1));
    if (e && root.contains(e)) {
      if (e.matches("details")) e.open=true;
      const details=e.closest("details");
      if (details) details.open=true;
      requestAnimationFrame(()=>e.scrollIntoView({block:"start"}));
    }
  };
  window.addEventListener("popstate",()=>{activate();target()});
  window.addEventListener("hashchange",target);
  activate();
  target();
}
