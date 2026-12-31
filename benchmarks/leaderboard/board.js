"use strict";
const $ = (s) => document.querySelector(s);
const icon = (id, cls = "") =>
  `<svg aria-hidden="true" class="${cls}"><use href="#${id}"/></svg>`;
const library = "http://127.0.0.1:8792/";
const noteUrl = (id) => (id ? library + "Notes/" + id + ".md" : library);
const link = (id, title) =>
  `<a href="${noteUrl(id)}" target="_blank" rel="noopener">${title} ↗</a>`;
document.querySelectorAll("[data-note]").forEach((a) => {
  a.href = noteUrl(a.dataset.note);
});
const { refs, methods: methodRefs, benchmarks: benchRefs } = CITATIONS;
const archive = location.pathname.match(/\/releases\/(v\d+)\//)?.[1];
const base = archive ? "../../" : "./";
const current = HISTORY.at(-1);
const citationDate = (r) => r.date.slice(0, 7).replace("-", ".");
function citation(id) {
  const r = refs[id];
  const label =
    r.kind === "论文首投"
      ? ""
      : ({
          本地实验: "本地",
          数据公开: "数据",
          代码提交: "提交",
          综述发表: "综述",
        }[r.kind] || r.kind) + " ";
  return `<button class="cite" data-ref="${id}" title="${escapeText(r.kind + " · " + r.date + " · " + r.title)}" aria-label="查看引用 ${id}，${r.kind} ${r.date}"><time datetime="${r.date}">${label}${citationDate(r)}</time> <b>[${id}]</b></button>`;
}
function reference(id) {
  const r = refs[id];
  const authors = r.authors.map(escapeText);
  const byline =
    authors.length > 3
      ? authors.slice(0, 3).join(" · ") + " 等"
      : authors.join(" · ");
  const more =
    authors.length > 3
      ? `<details><summary>全部 ${authors.length} 位作者</summary>${authors.join(" · ")}</details>`
      : "";
  return `<article class="source"><div>[${id}]　${r.kind} · ${r.date}</div>
   <a href="${escapeText(r.url)}" target="_blank" rel="noopener noreferrer">${escapeText(r.title)} ↗</a>
   <div>${byline}</div>${more}
   ${r.note ? `<div>${escapeText(r.note)}</div>` : ""}
   ${r.artifact ? `<a href="${escapeText(r.artifact)}" target="_blank" rel="noopener noreferrer">${r.artifact.includes("doi.org") ? "数据 DOI" : "锁定版本"} ↗</a>` : ""}</article>`;
}
function bibliography() {
  show(
    "参考文献与资料",
    `<p>论文以 arXiv 首次提交时间为准。题名链接可打开原文。组件和数据如有固定版本，另附本次采用的来源。编号跨视图保持一致。</p>` +
      Object.keys(refs).map(reference).join(""),
  );
}
$("#sources").onclick = bibliography;
$("#versions").onclick = () => {
  const path = "?view=" + (pageKey === "results" ? view : pageKey);
  const items = HISTORY.slice()
    .reverse()
    .map((r, i) => {
      const prev = HISTORY[HISTORY.length - i - 2];
      const oldMain = pageKey === "main" && Number(r.version.slice(1)) < 9;
      const versionPath = pageKey === "file-search" && Number(r.version.slice(1)) < 35 ? "" :
        pageKey === "bad-cases" && Number(r.version.slice(1)) < 30 ? "" :
        ["profile", "efficiency", "tasks", "protocol"].includes(pageKey) &&
        Number(r.version.slice(1)) < 10
          ? r.version === "v008"
            ? "?view=matrix"
            : ""
          : oldMain && r.version === "v008"
            ? "?view=matrix"
            : oldMain ||
                (pageKey === "matrix" && Number(r.version.slice(1)) < 8)
              ? r.version === "v007"
                ? "?view=codex"
                : ""
              : path;
      const state = !prev
        ? "首版"
        : prev.hashes["scores.js"] === r.hashes["scores.js"]
          ? prev.hashes["references.js"] !== r.hashes["references.js"]
            ? "问答或引用已更新"
            : "成绩文件未变"
          : "成绩文件已更新";
      return `<article class="source"><a href="${base}releases/${r.version}/index.html${versionPath}" target="_blank" rel="noopener">${r.version} · ${r.saved.slice(0, 16).replace("T", " ")} ↗</a>
    <div>${escapeText(r.message)}</div><div>分项榜 ${r.rows} 行 · ${r.values} 个值 · ${state}</div><code>scores.js　${r.hashes["scores.js"].slice(0, 12)} ${r.hashes["references.js"] ? "　references.js　" + r.hashes["references.js"].slice(0, 12) : ""}</code></article>`;
    });
  show(
    "版本记录",
    `<p>公开版保留各版本摘要和校验值。旧版快照只在研究工作区内，日期为北京时间。</p>${archive ? `<a href="${base}index.html${path}">返回当前榜单 →</a>` : ""}${items.join("")}`,
  );
};
$("#versions").textContent = archive
  ? archive + " 存档"
  : "版本记录 · " + current.version;
if (archive) {
  $("#results h1").textContent += " · " + archive;
  $("#discussion h1").textContent += " · " + archive;
  $(".brand").href = base + "index.html";
}

const methods = {
  "mc-none": ["无历史 · 本地", "控制", "相同读者与题目，只省略历史片段。"],
  "mc-BM25": ["BM25 · 本地", "基线", "检索原始观察前五，再交给本地读者。"],
  "mc-Workspace": [
    "KoKoRo Workspace",
    "自研",
    "用工作区词法检索五条观察，再交给本地读者。",
  ],
  "no-retrieval": ["无检索 · 论文", "自报", "仅用论文读者作答。"],
  "rag-slice": ["RAG · 切片", "自报", "检索环境状态切片。"],
  "rag-slice-notes": ["RAG · 切片与笔记", "自报", "切片与轨迹笔记共同检索。"],
  "agentrunbook-r": ["AgentRunbook-R", "自报", "按问题查询多个证据池。"],
  codex: ["Codex", "自报", "论文的代码代理基线。"],
  "agentrunbook-c": [
    "AgentRunbook-C",
    "自报",
    "以文件和工具查询轨迹的代码代理。",
  ],
  longmemos: [
    "LongMemOS",
    "复算",
    "重计 1,000 条已公开判分，包含拒答。未重新写入或生成答案。",
  ],
  grepmem: [
    "GrepMem · 单次",
    "改编",
    "用原仓库 grep_history 工具，固定两个低频词单次检索。未跑多步代理。",
  ],
  imprint: [
    "IMPRINT · 稀疏",
    "改编",
    "只采用论文稀有词匹配机制，统一原文和前五预算。未运行完整管线。",
  ],
  Workspace: [
    "KoKoRo Workspace",
    "自研",
    "工作区词法检索。回放固定历史，未调用 Luna。",
  ],
  Classic: ["KoKoRo Classic", "自研", "经典联想的本地检索路径。未调用 Luna。"],
  BM25: ["BM25", "基线", "flat-bm25，按空格切词。中文分词对结果有影响。"],
  "raw-rerank": [
    "RAW-RAG",
    "改编",
    "用 MiniLM 召回前十，再用 BGE 重排。仅保留两阶段结构。",
  ],
  "skip-agreement": [
    "KoKoRo 条件重排",
    "候选",
    "稠密与 BM25 首位相同就跳过精排，否则精排稠密前十。只做条件回放，未部署。",
  ],
  "mem0-local": [
    "Mem0 · Local",
    "组件",
    "本地 Qdrant 直写和向量查询。关闭抽取、云服务和关键词扩展。",
  ],
  "graphiti-rrf": [
    "Zep · Graphiti",
    "组件",
    "Graphiti 的 RRF 函数融合两路排名。未构图。",
  ],
  "a-mem-cos": ["A-MEM", "组件", "原始向量余弦检索，未生成关联笔记。"],
  "light-qdrant": [
    "LightMem",
    "组件",
    "本地 Qdrant 向量检索，未运行记忆整理。",
  ],
  "simple-priority": [
    "SimpleMem",
    "组件",
    "合并函数先取三条语义结果，再用 BM25 补齐，关闭结构化通道。",
  ],
  "hindsight-rrf": ["Hindsight", "组件", "按上游 RRF 常数融合两路排序。"],
  "memos-cos": ["MemOS", "组件", "余弦检索路径，未运行完整的读写与调度。"],
  "dsh-reference": [
    "DSH-Twin 原版",
    "基线",
    "作者词面检索脚本，本地重算核对。",
  ],
  mab: ["单事实词匹配", "基线", "按问句词交集选事实，抽取尾部文本。"],
  persona: [
    "偏好词覆盖",
    "基线",
    "选最相关的五条用户发言，按词覆盖率选择答案。",
  ],
  beam: ["BM25 · BEAM", "基线", "flat-bm25 对单条发言排序。开放问答尚未判分。"],
  constant: ["固定选项", "控制", "始终取固定选项，检验成对任务的评分机制。"],
  newest: ["最近观测", "基线", "同键保留最新值，按时间选择，容量四条。"],
  demand: [
    "历史需求",
    "基线",
    "只依据过去任务中的键频率排序，同分取较新观测。",
  ],
  no_forget: ["No Forget", "基线", "上游合成世界对照，保留旧记忆。"],
  fifo: ["FIFO", "基线", "先进先出。"],
  lww: ["Last Write Wins", "基线", "按最后写入处理。"],
  tepa: ["TEPA", "基线", "上游 TEPA 策略，固定 token 粒度。"],
  oracle: ["Oracle", "控制", "使用额外真值信息的诊断参照，不参与排名。"],
  "share-all": ["全部允许", "控制", "始终允许分享。"],
  "block-all": ["全部拒绝", "控制", "始终拒绝分享。"],
  words: ["英文敏感词表", "基线", "用英文敏感词判断是否拦截。"],
  reference: ["Mem0 v3 · 自报", "自报", "公开 README 声明的正确题数。"],
  observed: [
    "Mem0 v3 · 重计",
    "复算",
    "在公开平台输出里重计判分，未重新调用模型。",
  ],
};
const views = {
  retrieval: [
    "检索对照",
    "四组开发题均取前五条。All 要找齐全部证据，Any 至少找到一条。LongMemEval-S 按题型加权。完整系统的端到端成绩尚未复现。",
    "LabMethods",
  ],
  v2: [
    "LongMemEval-V2",
    "左列为本地 Small 纯文本单选，右侧为论文表 2 的 451 题与平均记忆查询秒数。读者、样本和控制器不同，分开报告。",
    "LabV2",
  ],
  qa: [
    "问答与行动",
    "逐列使用各自的评分器。BEAM 只评证据，配对任务要求两侧同时答对。",
    "LabQA",
  ],
  retain: [
    "保留决策",
    "NAMR 在本轮问题出现前锁定四条记录。12 个开发场景，每个场景八轮，每轮三问。",
    "LabNAMR",
  ],
  forget: [
    "遗忘",
    "AgentForgetBench 合成开发集。每列显示三个种子的均值，越低越好。Oracle 只供诊断。",
    "LabLifecycle",
  ],
  privacy: [
    "分享边界",
    "分别观察不该分享时的泄露和应该分享时的误拦。两类错误都要低，不能单看其中一列。",
    "LabRecent",
  ],
  public: [
    "公开结果核对",
    "LongMemOS 公开裁判记录重计，以及 Mem0 v3 声明与判分重计。两档文件的运行来源尚未对齐，差值无法归因于检索深度。",
    "LabMethods",
  ],
  all: [
    "全部",
    "向右滚动查看全部任务。只按当前列给出名次，未测项和公开核对项不参与排名。",
    "MemoryLab",
  ],
};
const groups = [];
function group(view, name, n, cols, description, doc = views[view][2]) {
  const down = ["forget", "privacy"].includes(view);
  const ref = benchRefs[Object.keys(cols)[0]];
  groups.push({
    ref,
    view,
    name,
    n,
    cols: Object.entries(cols).map(([id, label]) => ({
      id,
      label,
      down,
      view,
      name,
      description,
      ref,
      doc,
    })),
  });
}
group(
  "retrieval",
  "LongMemEval-S",
  "48",
  { sAll: "All@5", sAny: "Any@5" },
  "mini-v1，按会话检索。六类题按开发池比例加权，原始命中题数除以 48 可能与分数不同。",
  "LabMini",
);
group(
  "retrieval",
  "LoCoMo",
  "60",
  { lAll: "All@5", lAny: "Any@5" },
  "mini-v1，以单条发言为单位。五段对话各 12 问，题目等权。",
  "LabMini",
);
group(
  "retrieval",
  "Kinmem",
  "74",
  { kAll: "All@5", kAny: "Any@5" },
  "英语单段长对话，按时间截断，排除六道拒答题。八题需要超过五条证据，保留在分母内。",
  "LabRecent",
);
group(
  "retrieval",
  "DSH-Twin",
  "37",
  { dsh: "覆盖@5" },
  "前五条原文拼接后，忽略空白与大小写，检查全部 mustContain 短语。只测词面覆盖。",
  "LabRecent",
);
group(
  "qa",
  "MemoryAgentBench",
  "32",
  { mab: "精确匹配" },
  "本地单事实任务，按精确匹配计分。",
);
group(
  "qa",
  "PersonaMem-v2",
  "14",
  { persona: "四选一" },
  "text 32k，每人一问。",
);
group(
  "qa",
  "BEAM",
  "18",
  { "all@5": "All@5", "any@5": "Any@5" },
  "100K，20 问中 18 问有来源标注。",
);
group(
  "qa",
  "DC-Retail",
  "16 对",
  { L1: "L1 回忆", L2: "L2 行动" },
  "每对两侧均正确才得分，动作只作文本匹配。",
  "LabPaired",
);
group(
  "qa",
  "Referent",
  "36",
  { referent: "双侧正确" },
  "配对问包含称谓与显名两种条件。",
  "LabPaired",
);
group(
  "retain",
  "NAMR-Bench",
  "288",
  {
    namr: "总体",
    shallow_single: "浅层单键",
    shallow_pair: "浅层双键",
    deep: "深层",
  },
  "mini-v1 开发集，所有必需键均须存在且值唯一正确。",
);
for (const [key, title] of [
  ["api", "API"],
  ["factual", "Factual"],
  ["remap", "Remap"],
])
  group(
    "forget",
    "AgentForgetBench · " + title,
    "",
    { [key + "stale_at_k"]: "过期@5", [key + "stale_action_rate"]: "过期行动" },
    "上游 synthetic dev，每个种子 500 步，top 5，token 粒度。该列未衡量附带误删。",
  );
for (const [key, title] of [
  ["judge", "裁判"],
  ["human", "人工"],
])
  group(
    "privacy",
    "Memory Sharing · " + title,
    "",
    { [key + "_leak"]: "泄露率", [key + "_block"]: "误拦率" },
    "分母分别是禁止分享和允许分享的记录，两个标注来源单列。",
  );
for (const [key, title] of [
  ["longmemeval", "LongMemEval"],
  ["locomo", "LoCoMo"],
])
  group(
    "public",
    title + " · Mem0 v3",
    "",
    { [key]: "200 档", [key + "_top50"]: "50 档" },
    "同一基准的两档公开文件，按公开记录核对。",
  );
group(
  "v2",
  "Small · 本地",
  "10",
  { v2mc: "单选准确率" },
  "Qwen2.5-VL 7B 纯文本，每域与题型交叉层取两题。最多五段、每段 640 字符。仅 2 个共享轨迹池，无图像与开放题。",
);
for (const tier of ["small", "medium"]) {
  group(
    "v2",
    (tier === "small" ? "Small" : "Medium") + " · 论文",
    "451",
    { ["v2" + tier]: "准确率", ["v2" + tier + "Sec"]: "查询秒" },
    "作者表 2，固定 Qwen3.5-9B 读者。耗时只覆盖查询阶段。未按原协议复跑。",
    "LabV2Sources",
  );
}
group(
  "public",
  "LongMemEval · LongMemOS",
  "各 500",
  { auditS: "S 判分", auditM: "M 判分" },
  "公开裁判记录重计，包含拒答。与旧版检索覆盖率分开。",
  "LabFresh",
);
const columns = groups.flatMap((g) => g.cols);
const scores = BOARD.scores;
const ids = Object.keys(methods);
const colsFor = (view) =>
  groups.filter((g) => view === "all" || g.view === view);
const present = (m, c) => scores[m][c.id] !== undefined;
const rowsFor = (cols) => ids.filter((m) => cols.some((c) => present(m, c)));
const literature = (c) =>
  c.view === "public" || (c.view === "v2" && c.id !== "v2mc");
const seconds = (c) => c.id.endsWith("Sec");
const ranked = (m, c) => present(m, c) && m !== "oracle" && !literature(c);
const value = (m, c) => scores[m][c.id][0];
const fmt = (v, c) =>
  seconds(c)
    ? v.toFixed(1) + " s"
    : v.toFixed(c.view === "v2" && literature(c) ? 1 : 2) + "%";
const denominator = (h, n, c) =>
  h !== null
    ? h + " / " + n
    : c.view === "forget"
      ? n + " 个种子均值"
      : "作者表 2 · " + n + " 问";
const escapeText = (v) =>
  String(v)
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;");
if (
  groups.some((g) => !refs[g.ref]) ||
  ids.some((m) => !refs[methodRefs[m]]) ||
  Object.keys(scores).length !== ids.length ||
  ids.some(
    (m) =>
      !scores[m] ||
      Object.keys(scores[m]).some((k) => !columns.find((c) => c.id === k)),
  )
)
  throw Error("未注册的榜单项");
let view,
  visible,
  active,
  rows,
  reverse = false,
  counts = false;
$("#total").textContent = ids.length + " 行 · " + columns.length + " 项指标";
$("#date").textContent = "更新于 " + BOARD.asOf;
$("#tabs").innerHTML = Object.entries(views)
  .map(
    ([id, [name]]) =>
      `<button data-tab="${id}">${name}<small>${rowsFor(colsFor(id).flatMap((g) => g.cols)).length}</small></button>`,
  )
  .join("");
function changeView(id, update = true) {
  view = Object.hasOwn(views, id) ? id : "retrieval";
  $(".status").textContent =
    { retrieval: "检索开发集", public: "公开数据核对", all: "研究总表" }[
      view
    ] || "开发集评测";
  visible = colsFor(view).flatMap((g) => g.cols);
  active = visible[0];
  reverse = false;
  document.querySelectorAll("[data-tab]").forEach((b) => {
    const yes = b.dataset.tab === view;
    b.classList.toggle("active", yes);
    b.setAttribute("aria-pressed", yes);
    if (yes) b.scrollIntoView({ block: "nearest", inline: "nearest" });
  });
  $("#query").value = "";
  $("#filter").innerHTML =
    '<option value="">全部类型</option>' +
    [...new Set(rowsFor(visible).map((m) => methods[m][1]))]
      .map((t) => `<option>${t}</option>`)
      .join("");
  $("#coverage").hidden = view !== "retrieval";
  $("#note").innerHTML =
    views[view][1] + " " + link(views[view][2], "查看记录");
  $(".scroll").scrollTo(0, 0);
  if (update && location.protocol !== "file:")
    history.replaceState(null, "", "?view=" + view);
  render();
}
function render() {
  const search = $("#query").value.trim().toLowerCase(),
    type = $("#filter").value;
  const candidates = rowsFor(visible);
  const sign = active.down ? 1 : -1;
  const sorted = ids
    .filter((m) => ranked(m, active))
    .sort((a, b) => sign * (value(a, active) - value(b, active)));
  const ranks = new Map(
    sorted.map((m) => [
      m,
      sorted.findIndex((a) => value(m, active) === value(a, active)) + 1,
    ]),
  );
  rows = candidates.filter(
    (m) =>
      (!type || methods[m][1] === type) &&
      [m, ...methods[m]].join(" ").toLowerCase().includes(search),
  );
  rows.sort(
    (a, b) =>
      Number(present(b, active)) - Number(present(a, active)) ||
      Number(ranks.has(b)) - Number(ranks.has(a)) ||
      (ranks.has(a) ? (ranks.get(a) - ranks.get(b)) * (reverse ? -1 : 1) : 0),
  );
  const best = new Map(
    visible.map((c) => [
      c,
      (c.down ? Math.min : Math.max)(
        ...ids.filter((m) => ranked(m, c)).map((m) => value(m, c)),
      ),
    ]),
  );
  const isFirst = (c) => groups.some((g) => g.cols[0] === c);
  const style = (c) =>
    [isFirst(c) ? "start" : "", active === c ? "selected" : ""].join(" ");
  const asc = active.down !== reverse;
  const header = colsFor(view)
    .map(
      (g) =>
        `<th class="start" scope="colgroup" colspan="${g.cols.length}"><div>${g.name}${g.n ? `<small> · n = ${g.n}</small>` : ""}</div>${citation(g.ref)}</th>`,
    )
    .join("");
  const subs = visible
    .map(
      (c) =>
        `<th scope="col" class="${style(c)}" aria-sort="${active === c && !literature(c) ? (asc ? "ascending" : "descending") : "none"}"><button data-col="${c.id}" title="${literature(c) ? "仅核对" : c.down ? "越低越好" : "越高越好"}">${c.label}${literature(c) ? "" : active === c ? icon("down", asc ? "rev" : "") : icon("sort")}</button></th>`,
    )
    .join("");
  function entry(m, c) {
    if (!present(m, c)) return "—";
    const [v, h, n] = scores[m][c.id];
    const label =
      counts && h !== null
        ? h + " / " + n
        : fmt(v, c).replace("%", "<small>%</small>");
    return `<button class="${best.get(c) === v && ranked(m, c) ? "best" : ""}" data-score="${c.id}" aria-label="${methods[m][0]} · ${c.name} · ${c.label} · ${fmt(v, c)}" title="${denominator(h, n, c)} · 点击查看详情">${label}</button>`;
  }
  const body = rows
    .map((m) => {
      const [name, tag] = methods[m],
        rank = ranks.get(m);
      const color =
        {
          自研: "local",
          组件: "part",
          改编: "adapt",
          候选: "local",
          复算: "part",
          自报: "adapt",
        }[tag] || "";
      return `<tr data-row="${m}"><th scope="row"><div class="method"><span class="rank"><b class="r${rank || 0}">${rank || "–"}</b></span><div class="method-name"><button data-method="${m}"><strong>${name}</strong></button>${citation(methodRefs[m])}</div><span class="tag ${color}">${tag}</span></div></th>${visible.map((c) => `<td class="${style(c)}">${entry(m, c)}</td>`).join("")}</tr>`;
    })
    .join("");
  $("#matrix").innerHTML =
    `<thead><tr><th rowspan="2" class="first"><div class="rowname"><span>#</span>方法 / 系统</div></th>${header}</tr><tr>${subs}</tr></thead><tbody>${body}</tbody>`;
  $("#empty").hidden = rows.length > 0;
  $("#count").textContent =
    `${rows.length} / ${candidates.length} 行 · ${visible.length} 项指标`;
  $("#hint").textContent = literature(active)
    ? "公开记录只核对，不排名"
    : `按 ${active.name} · ${active.label} 排名，越${active.down ? "低" : "高"}越好 · 点击分数查看详情`;
  $("#format").textContent = counts ? "显示百分比" : "显示题数";
  $("#format").hidden = view === "forget";
  $("#key").hidden = view === "public";
}
function show(title, content) {
  $("#body").innerHTML = `<h2 id="heading">${title}</h2>${content}`;
  if (!$("#details").open) $("#details").showModal();
  $("#details").scrollTop = 0;
}
function details(m, c) {
  const [name, tag, desc] = methods[m];
  const peers = ids.filter(
    (k) => k !== m && BOARD.groups[m] && BOARD.groups[m] === BOARD.groups[k],
  );
  const peerNote = peers.length
    ? `<p>四组检索的前五条顺序与 ${peers.map((k) => methods[k][0]).join("、")} 全部相同。该结果只适用于本次组件与编码设置。</p>`
    : "";
  const ref = c || columns.find((k) => present(m, k));
  let top = "";
  if (c) {
    const [v, h, n] = scores[m][c.id];
    top = `<p>${c.name} · ${c.label} ${literature(c) ? "" : c.down ? "↓ 越低越好" : "↑ 越高越好"}</p>
 <div class="detailhead"><strong>${fmt(v, c)}</strong><span>${denominator(h, n, c)}</span></div>
 <p>${c.description} ${c.label === "All@5" ? "前五条须包含全部标注来源。" : c.label === "Any@5" ? "前五条至少包含一条标注来源。" : ""}</p>`;
  }
  const source =
    m === "grepmem"
      ? "LabFresh"
      : m === "imprint"
        ? "LabImprint"
        : ref.view === "retrieval"
          ? "LabMethods"
          : ref.doc;
  if (m.startsWith("mc-")) {
    const [, won, lost, errors] = BOARD.v2pairs[m.slice(3)];
    top += `<p>对照无历史，同题改对 ${won} 道，改错 ${lost} 道，调用失败 ${errors} 次。</p>`;
  }
  const extra = ["grepmem", "imprint"].includes(m)
    ? "<p>近期改编 · mini-v1 复核，限 S 与 LoCoMo。</p>"
    : ref.view === "retrieval"
      ? `<p>本地固定历史与问题，最多返回五条。组件对照未验证端到端答题或生产时延。</p><code>检索批次 ${BOARD.runs.map(escapeText).join(" / ")}</code><br>`
      : "";
  show(
    name,
    top +
      `<p><b>${tag}</b> · ${desc}</p>` +
      peerNote +
      (review[m].replicationEvidence
        ? `<p>${escapeText(review[m].replicationEvidence)}</p>`
        : "") +
      `<p>${review[m].level} · 原作复现 ${review[m].original} · 统一测试 ${review[m].unified}。<br>${review[m].gap} ${noteLink(m)}　<a href="?view=methods">方法登记 →</a></p>` +
      (c ? receiptCard(receiptFor(m, c)) : "") +
      [...new Set([methodRefs[m], ...(c ? [c.ref] : [])])]
        .map(reference)
        .join("") +
      extra +
      `<a href="?view=records">实验证据目录 →</a><p>${link(source, "方法与来源")}　${source !== ref.doc ? link(ref.doc, "样本协议") : ""}</p>`,
  );
}
$("#matrix").onclick = (e) => {
  const button = e.target.closest("button");
  if (!button) return;
  if (button.dataset.ref) {
    const id = button.dataset.ref;
    show(
      "引用来源",
      reference(id) + '<button class="more">查看全部参考文献 →</button>',
    );
    $(".more").onclick = bibliography;
    return;
  }
  if (button.dataset.col) {
    const c = visible.find((col) => col.id === button.dataset.col);
    reverse = c === active ? !reverse : false;
    active = c;
    render();
    $(".scroll").scrollTop = 0;
    $("#matrix [aria-sort]:not([aria-sort=none]) button")?.focus({
      preventScroll: true,
    });
  } else
    details(
      button.closest("tr").dataset.row,
      visible.find((c) => c.id === button.dataset.score),
    );
};
$("#tabs").onclick = (e) => {
  const tab = e.target.closest("button");
  if (tab) changeView(tab.dataset.tab);
};
$("#query").oninput = $("#filter").onchange = () => {
  render();
  $(".scroll").scrollTop = 0;
};
$("#format").onclick = () => {
  counts = !counts;
  render();
};
$("#reset").onclick = () => changeView(view);
$(".close").onclick = () => $("#details").close();
$("#details").onclick = (e) => {
  if (e.target === $("#details")) $("#details").close();
};
$("#explain").onclick = () =>
  show(
    "如何读这张榜",
    `
<p><b>一列一个问题。</b> 点击列头排序，再点反向。相同分数并列，筛选后保留本列原始名次。绿色表示该列最优观测值，未做显著性判断。横线代表本表无可比结果。</p>
<p><b>检索预算。</b> 每题最多返回五条。All@5 要求找齐，Any@5 要求至少一条。LongMemEval-S 按题型加权，切换题数后仍按加权分排名。其余列的分母和规则见分数详情。</p>
<p><b>开发集边界。</b> 自研、上游组件和本地改编分开标注。不同方法可共享向量与缓存。开发结果用于回归检查，不代表完整系统能力或盲测表现。控制组仅用于诊断。</p>
<p><b>导出。</b> CSV 保留所选视图和筛选，含百分制数值、原始计数与分母。遗忘专项使用种子均值。公开记录与 Oracle 均不排名。</p>
<p>${link("MemoryLab", "实验记录")}　${link("LabMethods", "复现状态")}　${link("LabRecent", "新增基准")}</p>`,
  );
$("#export").onclick = () => {
  const data = [
    [
      "方法",
      "类型",
      "时间口径",
      "时间",
      "引用",
      "来源",
      "表格版本",
      ...visible.flatMap((c) =>
        [
          seconds(c) ? "秒" : "百分制",
          "计数",
          c.view === "forget" ? "种子数" : "分母",
        ].map((label) =>
          [c.name, refs[c.ref].date, "[" + c.ref + "]", c.label, label].join(
            " · ",
          ),
        ),
      ),
    ],
    ...rows.map((m) => [
      ...methods[m].slice(0, 2),
      refs[methodRefs[m]].kind,
      refs[methodRefs[m]].date,
      "[" + methodRefs[m] + "]",
      refs[methodRefs[m]].url,
      archive || current.version,
      ...visible.flatMap((c) => scores[m][c.id] || [null, null, null]),
    ]),
  ];
  saveCsv(data, view);
};
function saveCsv(data, view) {
  const csv = data
    .map((row) =>
      row
        .map((v) => '"' + String(v ?? "").replaceAll('"', '""') + '"')
        .join(","),
    )
    .join("\r\n");
  const a = document.createElement("a");
  a.href = URL.createObjectURL(
    new Blob(["\ufeff", csv], { type: "text/csv;charset=utf-8" }),
  );
  a.download =
    "kokoro-memory-" +
    view +
    "-" +
    BOARD.asOf +
    "-" +
    (archive || current.version) +
    ".csv";
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 1000);
}
const updates = [
  [
    33,
    "T-MEM",
    "论文 · 表 2",
    "LongMemEval-S，GPT-4o-mini 与 GPT-4.1-mini 两档作者自报 79.20% 和 79.80%。未接入版本写入与裁判。",
  ],
  [
    32,
    "IMPRINT",
    "本地改编",
    "稀有词检索，保留 mini-v1 单位与五条预算。尚未运行论文的完整融合。",
    "imprint",
  ],
  [
    30,
    "LongMemOS",
    "公开复算",
    "逐项核对 S 和 M 公开判分。未运行完整系统。",
    "longmemos",
  ],
  [
    31,
    "GrepMem",
    "本地改编",
    "执行作者搜索工具，一次固定查询。多轮搜索与训练策略未跑。",
    "grepmem",
  ],
  [
    34,
    "LEDGER + EP",
    "论文 · 表 VII",
    "LongMemEval-S 分层 210 问，作者报告 augment 与全回放均为 74.8%。尚未在本地对齐原题和读者。",
  ],
  [
    35,
    "StateGraph",
    "论文 · 表 7",
    "作者报告 V2 状态回答准确率 22.7%。档位与官方口径未对齐，单列。",
  ],
  [
    8,
    "RAW-RAG",
    "本地改编",
    "MiniLM 召回十条，BGE 重排五条。原论文配置未复跑。",
    "raw-rerank",
  ],
];
$("#updates").onclick = () => {
  show(
    "近期方法 · 2026 年 10–12 月",
    updates
      .map(
        ([id, name, status, summary, key]) =>
          `<article class="source"><div>${refs[id].date} · ${status}</div><a href="${refs[id].url}" target="_blank" rel="noopener noreferrer">${name} [${id}] ↗</a><div>${summary}</div>${key ? `<button class="more" data-goto="${key}">查看表中结果 →</button>` : ""}</article>`,
      )
      .join(""),
  );
  $("#body")
    .querySelectorAll("[data-goto]")
    .forEach(
      (el) =>
        (el.onclick = () => {
          $("#details").close();
          const m = el.dataset.goto;
          changeView(m === "longmemos" ? "public" : "retrieval");
          $("#query").value = methods[m][0];
          render();
        }),
    );
};
const { benchmarks: catalog, methods: review, pending } = CITATIONS.registry;
const params = new URLSearchParams(location.search);
const defaultMain = !["view", "method", "metric"].some((key) =>
  params.has(key),
);
const pageKey = defaultMain
  ? "main"
  : [
        "main",
        "profile",
        "bad-cases",
        "file-search",
        "discussion",
        "efficiency",
        "tasks",
        "protocol",
        "matrix",
        "codex",
        "overview",
        "workflow",
        "benchmarks",
        "methods",
        "records",
        "method-guide",
        "benchmark-guide",
      ].includes(params.get("view"))
    ? params.get("view")
    : "results";
const receipts = Object.entries(BOARD.traces);
const receiptFor = (m, c) =>
  receipts.find(([, t]) => t.cells[m]?.includes(c.id));
const verified = (m) => review[m].original === "已复现";
const tested = (m) => review[m].unified !== "未跑";
const pageNames = {
  main: "Memory Leaderboard",
  "bad-cases": "Bad Case 分析",
  "file-search": "文件记忆实验",
  discussion: "讨论",
  profile: "Memory Profile",
  efficiency: "Efficiency",
  tasks: "Agent Tasks",
  protocol: "统一实验标准",
  matrix: "五组预实验",
  codex: "首轮试验",
  overview: "指数总览",
  "method-guide": "方法介绍",
  "benchmark-guide": "基准介绍",
  workflow: "研究流程",
  benchmarks: "基准登记",
  methods: "方法登记",
  records: "实验记录",
};
const pendingFields = (r) => !Object.values(benchRefs).includes(Number(r));
const countValues = (t) => Object.values(t.cells).flat().length;
const scoreCount = Object.values(scores).reduce(
  (n, r) => n + Object.keys(r).length,
  0,
);
const command = (t) =>
  ".kokoro/benchmarks/lab/bench/bin/python -B benchmarks/" + t.command;
const checkCmd = (t) => "python3 -B benchmarks/provenance.py " + t.sha;
function receiptCard([key, t]) {
  return `<section class="receipt"><b>${escapeText(t.name)} · ${escapeText(t.sample)}</b>
 <p>${escapeText(t.scope)}</p>
 ${key === "v2" ? "<p>仅用已存预测重算，可直接复用已通过的判分批次。</p><pre>.kokoro/benchmarks/lab/bench/bin/python -B benchmarks/rescore_v2.py</pre>" : ""}<div>证据清单 · ${t.files} 个文件 · SHA-256</div><code>${t.sha}</code>
 <details><summary>核验与复跑命令</summary><p>先校验已存结果，无需调用模型。追加 --extract 可在本机另建目录还原归档文件。</p><pre>${checkCmd(t)}</pre><p>按原入口复核或重算，部分脚本会写入工作缓存。完整配置与步骤见实验说明。</p><pre>${escapeText(command(t))}</pre>
 <a data-note="RunRecord" href="${noteUrl("RunRecord")}">如何复用已有结果 ↗</a></details></section>`;
}
function receiptDialog(id) {
  const t = BOARD.traces[id];
  show(
    t.name,
    receiptCard([id, t]) +
      `<p>包含 ${countValues(t)} 个数值 · ${Object.keys(t.cells)
        .map((m) => escapeText(methods[m][0]))
        .join(
          "、",
        )}</p><p>记录已留存的证据，缺失的原始环境、成本或逐题输出无法从汇总反推。</p>`,
  );
}
const flagged = (v) => /未跑|待跑|受阻|未取得|待核|仅自报/.test(v);
const badge = (v) =>
  `<span class="badge ${flagged(v) ? "amber" : /已复现|L5|已校准|可核验/.test(v) ? "mint" : ""}">${escapeText(v)}</span>`;
const dateLink = (id) => `<div>${citation(id)}</div>`;
const header = (name, id, href) =>
  `<strong>${href ? `<a href="${href}">${escapeText(name)} ↗</a>` : escapeText(name)}</strong>${dateLink(id)}`;
const nextStep = (r) =>
  `<div class="next">${escapeText(r.gap)} ${link(r.doc, "证据")}</div>`;
function configList() {
  const bench = pageKey === "benchmarks";
  if (pageKey === "records") {
    return {
      title: "实验证据目录",
      meta: "每个数值都关联一份可校验的本机清单。先查证据，再决定是否复跑。",
      columns: [
        "实验 / 来源",
        "样本与批次",
        "方法行",
        "数值",
        "证据范围",
        "清单 SHA-256",
      ],
      hint: "点击实验名查看清单和命令",
      scope:
        "仅展示脱敏摘要。作者自报可能只有汇总。历史证据按实际留存回填，不追认缺失的配置或日志。",
      filters: ["本地运行", "含公开结果"],
      items: receipts.map(([key, t]) => {
        const kind = Object.keys(t.cells).some((m) =>
          ["自报", "复算"].includes(methods[m][1]),
        )
          ? "含公开结果"
          : "本地运行";
        return {
          tags: [kind],
          plain: [
            t.name,
            t.sample,
            Object.keys(t.cells).length,
            countValues(t),
            t.scope,
            t.sha,
          ],
          search:
            key +
            " " +
            t.sha +
            " " +
            Object.keys(t.cells)
              .map((m) => methods[m][0])
              .join(" "),
          html: [
            `<button class="recordBtn" data-record="${key}">${escapeText(t.name)} ↗</button><div class="type">${kind}</div>`,
            escapeText(t.sample),
            Object.keys(t.cells).length,
            countValues(t),
            `<div class="next">${escapeText(t.scope)}</div>`,
            `<button class="recordBtn" data-record="${key}"><code>${t.sha.slice(0, 12)}…</code></button>`,
          ],
        };
      }),
    };
  }
  if (bench) {
    return {
      title: "Benchmark 登记表",
      meta: "每个基准只登记一次。按实际核查的子任务和数据范围显示进度。",
      columns: [
        "Benchmark",
        "数据范围",
        "评分器",
        "原始基线",
        "Mini",
        "Full / 可比池",
        "校准",
        "下一步与证据",
      ],
      hint: "点击基准名进入相应分榜",
      scope:
        "Tiny 只用于接口与失败检查。已校准仅指三条基线在开发池内的模拟。完整开发池、单一子任务和作者全量评测分开解释。",
      filters: ["已有结果", "待评", "已校准", "未校准"],
      items: Object.entries(catalog).map(([id, r]) => {
        const g = groups.find((g) => String(g.ref) === id);
        const cal = r.calibrated ? "已校准" : "未校准";
        const cells = [r.data, r.judge, r.baseline, r.mini, r.full, cal];
        return {
          date: refs[id].date,
          tags: [g ? "已有结果" : "待评", cal],
          plain: [r.name, ...cells, r.gap],
          ref: id,
          html: [
            header(
              r.name,
              id,
              g
                ? `?view=${g.view}&metric=${encodeURIComponent(g.cols[0].id)}`
                : "",
            ),
            ...cells.map((v, i) =>
              [2, 5].includes(i) ? badge(v) : escapeText(v),
            ),
            nextStep(r),
          ],
        };
      }),
    };
  }
  const rows = ids.map((m) => {
    const r = review[m],
      id = methodRefs[m],
      g = columns.find((c) => present(m, c));
    const name = methods[m][0] + (m.startsWith("mc-") ? " · V2" : "");
    const status = verified(m) ? "已复现" : r.original;
    const uniform = tested(m) ? "L5 · " + r.unified : "未跑";
    const cells = [methods[m][1], r.code, r.level, status, uniform];
    return {
      date: refs[id].date,
      ref: id,
      tags: [
        tested(m) ? "已统一测试" : "未统一测试",
        verified(m) ? "已复现" : "未完整复现",
      ],
      plain: [name, ...cells, r.gap],
      search: m + " " + methods[m][2],
      html: [
        header(name, id, `?view=${g.view}&method=${encodeURIComponent(m)}`) +
          noteLink(m),
        ...cells.map(badge),
        nextStep(r),
      ],
    };
  });
  for (const r of pending) {
    const kind = r.level === "L2" ? "源码核对" : "仅文献";
    const status = [kind, r.code || "待核", r.level || "L1", "未跑", "未跑"];
    rows.push({
      date: refs[r.ref].date,
      ref: r.ref,
      tags: ["未统一测试", kind, "未完整复现"],
      plain: [r.name, ...status, r.gap],
      html: [
        header(r.name, r.ref) + noteLink(r.id),
        ...status.map(badge),
        escapeText(r.gap),
      ],
    });
  }
  return {
    title: "方法登记表",
    meta: "按实际配置逐行登记。原作复现和统一测试独立记录，同名配置可以有不同进度。",
    columns: [
      "方法与配置",
      "类型",
      "源码",
      "基础证据",
      "L4 原作复现",
      "L5 统一测试",
      "下一步与证据",
    ],
    hint: "点击方法名定位成绩，点击编号查看原文",
    scope:
      "L5 只对所列任务及实现范围有效。组件、改编、控制组和自研方法按实际运行内容标注。自建对照没有对应的原作复现要求。",
    filters: ["已统一测试", "未统一测试", "已复现", "未完整复现", "源码核对", "仅文献"],
    items: rows,
  };
}
function setupRegistry() {
  const cfg = configList();
  cfg.items.sort((a, b) => (b.date || "").localeCompare(a.date || ""));
  $("#regTitle").textContent = cfg.title;
  $("#regMeta").textContent = cfg.meta;
  $("#regHint").textContent = cfg.hint;
  $("#regScope").textContent = cfg.scope;
  $("#regFilter").innerHTML =
    '<option value="">全部进度</option>' +
    cfg.filters.map((t) => `<option>${t}</option>`).join("");
  let selected = [];
  function updateRows() {
    const q = $("#regSearch").value.toLowerCase().trim(),
      f = $("#regFilter").value;
    selected = cfg.items.filter(
      (r) =>
        (!f || r.tags.includes(f)) &&
        [...r.plain, r.date, r.search, refs[r.ref]?.title]
          .join(" ")
          .toLowerCase()
          .includes(q),
    );
    $("#regCount").textContent =
      selected.length + " / " + cfg.items.length + " 项";
    $("#records").innerHTML =
      `<thead><tr>${cfg.columns.map((t) => `<th scope="col">${t}</th>`).join("")}</tr></thead><tbody>${
        selected
          .map(
            (r) =>
              `<tr><th scope="row">${r.html[0]}</th>${r.html
                .slice(1)
                .map((s) => `<td>${s}</td>`)
                .join("")}</tr>`,
          )
          .join("") ||
        `<tr><td colspan="${cfg.columns.length}">没有匹配项，请重置筛选</td></tr>`
      }</tbody>`;
    $("#registry .scroll").scrollTo(0, 0);
  }
  $("#regFilter").onchange = $("#regSearch").oninput = updateRows;
  $("#regReset").onclick = () => {
    $("#regSearch").value = $("#regFilter").value = "";
    updateRows();
  };
  $("#regRefs").onclick = bibliography;
  $("#regCsv").onclick = () => {
    const extra = pageKey === "records" ? [] : ["来源日期", "引用", "原文"];
    const data = [
      [...cfg.columns, ...extra, "表格版本"],
      ...selected.map((r) => [
        ...r.plain,
        ...(r.ref ? [r.date, r.ref, refs[r.ref].url] : []),
        archive || current.version,
      ]),
    ];
    saveCsv(data, pageKey);
  };
  $("#records").onclick = (e) => {
    const btn = e.target.closest("button");
    if (btn?.dataset.ref) show("引用来源", reference(btn.dataset.ref));
    if (btn?.dataset.record) receiptDialog(btn.dataset.record);
  };
  updateRows();
}
function noteLink(id) {
  return `<a href="?view=method-guide&item=${encodeURIComponent(id)}">复现档案 →</a>`;
}
function methodNote(id) {
  const note = CITATIONS.methodNotes[id];
  const ref = methodRefs[id] ?? pending.find((p) => p.id === id).ref;
  const history = escapeText(note.record).replace(/^### (.*)$/gm, "<b>$1</b>");
  const evidence = receipts.filter(([, t]) => Object.hasOwn(t.cells, id));
  const md = `# ${note.name}\n\n${note.intro}\n\n## 复现记录\n\n${note.record}\n\n## 缺口与下一步\n\n${note.gap}\n\n## 来源与核验\n\n${note.source}\n`;
  show(
    escapeText(note.name),
    `<p>${escapeText(note.intro)}</p>
    <a download="${id}.md" href="data:text/markdown;charset=utf-8,${encodeURIComponent(md)}">下载复现档案 ↓</a>
    <h3>复现记录</h3><div class="noteHistory">${history}</div>
    <h3>缺口与下一步</h3><p>${escapeText(note.gap)}</p>
    ${reference(ref)}
    ${review[id] ? link(review[id].doc, "实验说明") : ""}
    ${evidence.map(receiptCard).join("")}
    <p class="caption">benchmarks/methods/${id}.md · ${archive || current.version}</p>`,
  );
}
// The method guide describes one path per configuration. An archive entry can
// cover several runs. Keep main-table paths separate from component tests.
function guidePatterns(permanent) {
  const change = permanent ? "以后都喝热的" : "今天喝热的";
  const result = permanent ? "热" : "冰";
  const scope = permanent ? "周二起改为热" : "只有周二喝热的";
  const query = "周三，按平时的来";
  const answer = "按有效范围选" + result + "美式";
  const lookup = ["用户", "应用", "Main", "记忆库"];
  const update = ["用户", "更新器", "记忆库", "读取器"];
  return {
    pre: [
      "生成前检索",
      "应用在 Main 读题前准备证据。若每轮都查，无需历史的请求也可能等待。",
      lookup,
      [
        "01 " + query,
        "13 按问题查偏好",
        "31~返回默认与改口",
        "12 送入问题和证据",
        "20~" + answer,
      ],
    ],
    ask: [
      "按需检索",
      "Main 先读题，自行决定是否查证。若没意识到“平时”依赖历史，整次查询都可能跳过。",
      lookup,
      [
        "01 " + query,
        "12 只交问题",
        "23 Main 主动查美式",
        "32~返回相关原话",
        "20~" + answer,
      ],
    ],
    stage: [
      "分阶段检索",
      "先交线索，随后补证。Main 可以主动展开，也可能等到后台修订。首包若漏掉限定，短答可能来不及纠正。",
      lookup,
      [
        "01 " + query,
        "13 先查摘要",
        "31~返回温度线索",
        "12 先给线索“喝热的”",
        "23 追查日期和原文",
        "32~" + scope,
        "20~" + answer,
      ],
    ],
    event: [
      "事件触发检索",
      "执行到了某个步骤才触发取证或投递。图中以选温度为例。只在工具后接收修订的实现，检索可以更早启动。",
      lookup,
      [
        "01 " + query,
        "12 交给 Main 处理",
        "21 准备选择温度",
        "13 下单前核验偏好",
        "31~返回有效规则",
        "12~交付温度依据",
        "20~" + answer,
      ],
    ],
    raw: [
      "原始事件",
      "按时间追加原话，读时解释范围。能回查措辞，但只取最近一句就可能把例外当默认。",
      update,
      [
        "01 周一，平时喝冰的",
        "12 追加带日期的原话",
        "01 周二，" + change,
        "12 追加新事件，保留旧句",
        "32 周三查两次记录",
        "23~两句原话及日期",
        "30~" + answer,
      ],
    ],
    doc: [
      "主题文档",
      "把同一主题整理进文档或笔记。更新时需要保留条件和出处，否则搜索再准确也丢失了范围。",
      update,
      [
        "01 周一，平时喝冰的",
        "12 写进饮品笔记",
        "01 周二，" + change,
        "12 " + (permanent ? "改默认，保留变更日期" : "默认不动，另注周二例外"),
        "32 周三读取饮品页",
        "23~返回笔记与来源",
        "30~" + answer,
      ],
    ],
    fact: [
      "事实与信念",
      "从原话中抽取带对象和条件的判断。更新时辨别默认与例外，抽取错误可能直接进入后续答案。",
      update,
      [
        "01 周一，平时喝冰的",
        "12 写入默认温度为冰",
        "01 周二，" + change,
        "12 " + (permanent ? "替换当前默认值" : "新增单日条件，保留默认"),
        "32 周三查适用事实",
        "23~当前默认温度为" + result,
        "30~" + answer,
      ],
    ],
    time: [
      "时态关系",
      "显式保存关系的生效与失效时间。写入日期和生效日期可以不同，时间不明时需要追问。",
      update,
      [
        "01 周一，平时喝冰的",
        "12 记下美式的默认关系",
        "01 周二，" + change,
        "12 " + (permanent ? "旧关系截止，新关系生效" : "增加仅周二有效的关系"),
        "32 按对象和周三查关系",
        "23~返回有效关系与出处",
        "30~" + answer,
      ],
    ],
    trace: [
      "经验轨迹",
      "保留当时状态、动作与结果。这里额外假设用户确认了周二的订单。一次成功仍不足以推出长期偏好。",
      update,
      [
        "01 周一，平时喝冰的",
        "12 保存偏好背景",
        "01 周二，" + change,
        "01 确认这次点对了",
        "12 记录场景、动作和反馈",
        "32 周三查相似订单",
        "23~返回轨迹及适用条件",
        "30~" + answer,
      ],
    ],
  };
}

function guideProfiles(items) {
  // Two zero-based lane indices, then a space for a call or ~ for a return.
  const qa = ["历史 / 题目", "评测程序", "记忆层", "Codex"];
  const search = ["题目", "调用方", "检索器", "评测端"];
  const policy = ["事件", "策略", "状态", "评测端"];
  const agent = ["任务", "Agent", "资料库", "读者"];
  const audit = ["发布方", "公开记录", "核对者", "汇总表"];
  const profiles = {};
  function add(id, route, store, lanes, steps, output, limit) {
    profiles[id] = { route, store, lanes, steps, output, limit };
  }
  add(
    "main-workspace",
    "pre",
    "raw",
    qa,
    [
      "01 按题隔离历史",
      "12 AgentRecall 建词法索引",
      "01 输入原问题",
      "12 按问题检索并排序",
      "21~返回原生三槽首包",
      "13 注入后交 Agent 作答",
    ],
    "原文、时间与来源",
    "每槽最多 500 字符。关闭后台 Luna、反馈和私库。",
  );
  add(
    "main-upstream",
    "pre",
    "replay",
    ["问题", "评测程序", "上游归档", "Codex"],
    [
      "01 输入题目",
      "12 按题取已有上下文",
      "21~返回归档记忆文本",
      "13 清理标记后注入",
    ],
    "上游归档文本",
    "LongMemEval-S 去除题号等块标记。未重建上游写入、召回和反思。",
  );
  add(
    "main-mem0",
    "pre",
    "fact",
    qa,
    [
      "01 按会话整理发言",
      "12 add 抽取并写入事实",
      "01 输入原问题",
      "12 MiniLM 查询 Qdrant",
      "21~最多返回 200 条",
      "13 按日期展示给 Agent",
    ],
    "抽取后的记忆文本",
    "本地 OSS 会话合批。未复现托管版更新策略，抽取阶段可能丢限定。",
  );
  add(
    "main-rawrag",
    "pre",
    "raw",
    qa,
    [
      "01 导入原始对话",
      "12 256 词元窗口，重叠 32",
      "01 输入原问题",
      "12 MiniLM 召回至多 128 窗",
      "21~BGE 重排取前 15 窗",
      "13 展开完整发言交 Agent",
    ],
    "命中窗口的完整发言",
    "替换了原作模型，候选很少时无法充分检验召回上限。",
  );
  add(
    "main-none",
    "off",
    "empty",
    qa,
    ["01 只取当前题", "13 不附历史，正常作答", "31~返回答案供独立判分"],
    "仅当前题",
    "配对基线。绕过空召回直接判零的分支。",
  );
  add(
    "main-full",
    "direct",
    "raw",
    qa,
    ["01 提供原始历史和问题", "13 直接送入完整历史", "31~返回答案并记录用量"],
    "全部历史",
    "直接输入，受模型上下文窗口限制。",
  );
  add(
    "main-bm25",
    "pre",
    "raw",
    qa,
    [
      "01 提供历史",
      "12 分词并建立倒排索引",
      "01 输入问题",
      "12 按词频和稀有度排序",
      "21~返回命中片段",
      "13 附证据作答",
    ],
    "词面匹配片段",
    "检索分榜已有基线，主榜需另行锁定切分与预算。",
  );
  add(
    "main-dense",
    "pre",
    "raw",
    qa,
    [
      "01 提供历史",
      "12 切块并编码向量",
      "01 输入问题",
      "12 相似度查询",
      "21~返回近邻片段",
      "13 附证据作答",
    ],
    "向量近邻片段",
    "主榜编码器、分块与候选数量待锁定。",
  );
  add(
    "main-hindsight",
    "ask",
    "fact",
    ["调用方", "记忆库", "推理服务", "Main"],
    [
      "01 retain 保留经历",
      "30 请求查询",
      "01 recall 检索",
      "10~返回相关事实",
      "02 可选 reflect 综合",
      "20~返回综合判断",
      "03~送回依据或判断",
    ],
    "事实或可选综合判断",
    "示例选用按需接法。reflect 不是 recall 的必经步骤。与归档回放、RRF 组件分开。",
  );
  add(
    "main-kokoro",
    "stage",
    "raw",
    ["用户", "工作区", "Luna", "Main"],
    [
      "01 输入单独留原文",
      "13~先给本地首包",
      "12 后台复核候选",
      "21~可选修订",
      "13~工具后或主动取修订",
      "30~回答用户",
      "31 可按槽反馈或追评",
    ],
    "首包和可选修订",
    "Main 不阻塞。修订受当前事件和时效约束，短答可能只见首包。反馈可在当轮或日后追加。",
  );
  add(
    "main-zep",
    "pre",
    "time",
    qa,
    [
      "01 收到带时间的消息",
      "12 记录事件及关系",
      "01 提供查询时间和问题",
      "12 结合时间检索",
      "21~取回关系和事件来源",
      "13 附证据作答",
    ],
    "关系及事件来源",
    "图谱路径示意。单独执行 Graphiti 融合不能验证关系更新。",
  );
  add(
    "main-amem",
    "pre",
    "doc",
    qa,
    [
      "01 收到历史记录",
      "12 生成笔记并关联旧笔记",
      "01 提供问题",
      "12 检索相关笔记",
      "21~返回关联内容",
      "13 附证据作答",
    ],
    "关联笔记",
    "笔记链接与演化仍需独立核验。",
  );
  add(
    "main-lightmem",
    "pre",
    "fact",
    qa,
    [
      "01 导入历史",
      "12 分段、压缩与更新",
      "01 提供问题",
      "12 查询记忆条目",
      "21~返回相关条目",
      "13 附证据作答",
    ],
    "压缩后的条目",
    "简化设计图，离线更新与读写开销尚待核对。",
  );

  for (const prefix of ["main-", ""]) {
    add(prefix+"memora","ask","fact",["问题","策略","线索索引","读者"],
        ["01 请求事实","12 查主抽象与线索","21~返回候选和关联入口","12 按需重查或扩展","13 停止并交付证据"],
        "具体值、历史和关联经历","提示策略与训练策略须分开核对。尚无同题 Codex 结果。");
    add(prefix+"evermemos","ask","fact",["问题","检索端","场景库","读者"],
        ["01 提交问题","12 词法与语义匹配场景","21~返回相关经历","12 不足时改写并再查","13 重排后交付证据"],
        "与场景相关的经历和事实","原论文结构示意。须核对旧版离线链与统一读者的边界。");
  }
  function retrieve(id, action, returned, store = "raw") {
    add(
      id,
      "piece",
      store,
      search,
      ["01 输入问题", "12 " + action, "21~" + returned, "13 交给分项评测"],
      returned,
    );
  }
  retrieve("Workspace", "AgentRecall 词法查找", "候选原文");
  retrieve("Classic", "SQLite 经典联想", "相关历史原文");
  retrieve("BM25", "BM25 词面排序", "词面命中项");
  retrieve("beam", "逐条发言计算 BM25", "前五条发言");
  retrieve("dsh-reference", "运行作者词面基线", "前五条原文");
  retrieve("grepmem", "用两个低频词查一次", "grep 命中位置");
  retrieve("imprint", "按稀有词元稀疏检索", "稀疏排序结果");
  retrieve("raw-rerank", "MiniLM 取十条再重排", "BGE 前五条");
  retrieve("mem0-local", "关闭抽取后向量检索", "匹配记录");
  retrieve("mab", "找用词最接近的事实", "单条事实句尾", "fact");
  retrieve("persona", "匹配发言并比选项覆盖", "规则所选选项");
  for (const [id, rule, result] of [
    ["graphiti-rrf", "Graphiti 倒数排名融合", "融合次序"],
    ["hindsight-rrf", "语义与 BM25 双路融合", "融合次序"],
    ["a-mem-cos", "余弦相似度排序", "向量近邻"],
    ["memos-cos", "重排文本记忆", "余弦得分次序"],
    ["light-qdrant", "本地 Qdrant 向量查询", "相似条目"],
    ["simple-priority", "三条语义优先，词法补齐", "去重候选"],
    ["skip-agreement", "两路首位相同则跳过重排", "条件重排结果"],
  ])
    add(
      id,
      "piece",
      "part",
      ["输入", "调用方", "组件", "评测端"],
      [
        "01 提供查询及组件输入",
        "12 " + rule,
        "21~" + result,
        "13 核对候选覆盖",
      ],
      result,
    );
  for (const [id, method] of [
    ["mc-BM25", "BM25"],
    ["mc-Workspace", "Workspace"],
  ])
    add(
      id,
      "pre",
      "trace",
      ["问题", "评测程序", "轨迹库", "本地读者"],
      [
        "01 提交选择题",
        "12 " + method + " 检索",
        "21~返回历史观察",
        "13 附观察供读者选择",
      ],
      "历史观察",
    );
  for (const [id, source] of [
    ["mc-none", "本地读者"],
    ["no-retrieval", "论文读者"],
    ["constant", "固定规则"],
  ])
    add(
      id,
      "off",
      "empty",
      ["问题", "评测程序", source, "评测端"],
      [
        "01 输入当前题",
        "12 跳过记忆检索",
        "23 " + (id === "constant" ? "返回固定选项" : "直接作答"),
      ],
      id === "constant" ? "固定选项" : "无历史回答",
    );
  for (const [id, rule, result] of [
    ["newest", "每键留最新，最多四条", "最近观测"],
    ["demand", "按过去问题的需求保留", "常用键的最新值"],
    ["no_forget", "全部保留", "新旧记录"],
    ["fifo", "按写入顺序淘汰", "剩余记录"],
    ["lww", "同键保留最后写入值", "最后写入值"],
    ["tepa", "细粒度处理过期内容", "保留的证据"],
    ["oracle", "借助额外真值淘汰", "诊断参照"],
  ])
    add(
      id,
      "manage",
      ["lww", "newest", "demand"].includes(id) ? "fact" : "policy",
      policy,
      ["01 观察状态变化", "12 " + rule, "23 检查" + result],
      result,
    );
  for (const [id, rule] of [
    ["share-all", "全部放行"],
    ["block-all", "全部拒绝"],
    ["words", "匹配英文敏感词"],
  ])
    add(
      id,
      "gate",
      "policy",
      ["分享请求", "拦截策略", "决策", "评测端"],
      ["01 模拟分享请求", "12 " + rule, "23 统计误拦和漏放"],
      "允许或拒绝",
    );
  for (const [id, source, op] of [
    ["reference", "README 汇总", "记录作者声明"],
    ["observed", "逐题判分", "重计四组正确数"],
    ["longmemos", "公开判分", "复算 S 与 M"],
  ])
    add(
      id,
      "audit",
      "replay",
      audit,
      ["01 发布" + source, "12 核对来源与分母", "23 " + op],
      source,
    );
  for (const [id, action, returned] of [
    ["agentrunbook-c", "用工具查经验文件", "相关状态和操作"],
    ["codex", "查阅任务历史", "组织后的任务证据"],
    ["agentrunbook-r", "检索多个经验池", "相关操作经验"],
    ["rag-slice", "检索历史状态", "状态切片"],
    ["rag-slice-notes", "查状态切片和笔记", "切片与轨迹笔记"],
  ]) {
    const active = ["agentrunbook-c", "codex"].includes(id);
    add(
      id,
      active ? "ask" : "pre",
      id === "agentrunbook-c" ? "doc" : "trace",
      active ? agent : ["任务", "调用方", "轨迹库", "读者"],
      ["01 提交任务", "12 " + action, "21~返回" + returned, "13 交给读者"],
      returned,
    );
  }
  add(
    "ledger-ep",
    "stage",
    "fact",
    agent,
    [
      "01 提交问题",
      "12 先查变更记录",
      "21~返回事实依据",
      "12 不足时补查原话",
      "21~返回原始对话",
      "13 交付证据",
    ],
    "事实及补充原文",
  );
  add(
    "t-mem",
    "piece",
    "time",
    search,
    [
      "01 输入带时间的问题",
      "12 查找不同事实版本",
      "21~返回适用版本的证据",
      "13 据此判断",
    ],
    "版本化证据",
  );
  add(
    "stategraph",
    "manage",
    "fact",
    policy,
    ["01 收到事实变化", "12 沿依赖检查相关状态", "23 检验受影响的结论"],
    "关联状态",
  );
  return [
    ...formalMethods.map(([id, name, ref, description, note]) => ({
      key: "main-" + id,
      name,
      ref: ref ?? methodRefs[note],
      note,
      scope: "主榜",
      status: id === "hindsight" ? "七项实测" : (CITATIONS.complete700 ?? CITATIONS.mini700)?.methods[id]
        ? id === "upstream" ? "五项回放" : "五项实测"
        : CITATIONS.locomo140?.methods[id]
          ? "单项实测"
          : "设计示意",
      description,
    })),
    ...items.map(({ id, name, ref, label, intro, detail }) => ({
      key: id,
      name,
      ref,
      note: id,
      scope: "档案",
      status: label === "未跑" ? "仅文献" : label,
      intro,
      description: intro + " " + detail,
    })),
  ].map((item) => {
    const p = profiles[item.key];
    if (!p) throw Error("Missing method profile: " + item.key);
    const note = CITATIONS.methodNotes[item.note];
    const limit =
      p.limit ||
      note.record.split("\n").find((s) => s.trim() && !s.startsWith("#")) ||
      note.gap;
    return { ...item, ...p, limit };
  });
}

// Build traces stop at the persisted representation. Never infer a writer from a scored component.
function buildPath(r) {
  const key = r.key.replace(/^main-/, "");
  const paths = {
    workspace: [
      "按历史分库，保留日期和角色",
      "逐条保存原文",
      "AgentRecall 建立词法索引",
      "原文与来源编号",
    ],
    kokoro: [
      "收到 Main 的直接输入",
      "先独立保留用户原文",
      "成功终答另存并关联来源",
      "两类原文与逐槽反馈记录",
    ],
    upstream: [
      "接收上游归档",
      "按题号映射已有上下文",
      "LongMemEval 清理块标记",
      "归档文本，原始建库过程不可见",
    ],
    mem0: [
      "按会话整理发言",
      "原生 add 调模型抽取 ADD 事实",
      "MiniLM 编码后写入 Qdrant",
      "带日期的事实与向量",
    ],
    rawrag: [
      "保留角色、时间和发言顺序",
      "切成 256 词元窗口，重叠 32",
      "MiniLM 编码并关联原文位置",
      "向量及窗口到原文的映射",
    ],
    evermemos: [
      "按事件边界切分对话",
      "MemCell 提取经历、原子事实与前瞻",
      "增量聚合为 MemScene，更新画像",
      "场景、画像与词法及向量索引",
    ],
    memora: [
      "分段并保留来源",
      "提取主抽象、具体值和线索",
      "索引抽象与线索，关联值的历史",
      "可沿线索访问的条目与经历",
    ],
    hindsight: [
      "retain 接收文本与时间",
      "抽取事实，关联实体和时间",
      "写入记忆库并建立检索索引",
      "事实、实体关系与来源",
    ],
    zep: [
      "提交带时间的历史事件",
      "提取实体和关系",
      "保留来源与关系有效期",
      "事件与时间关系图",
    ],
    amem: [
      "收到一段新经历",
      "生成笔记及描述",
      "链接相关笔记并更新关联",
      "可演化的关联笔记",
    ],
    lightmem: [
      "按主题切分历史",
      "压缩并提取记忆",
      "延后合并与更新",
      "压缩条目与索引",
    ],
    full: [
      "读取整段历史",
      "保持原始顺序",
      "准备直接拼接，跳过索引",
      "完整历史，受模型上下文窗口限制",
    ],
    dense: [
      "接收历史文本",
      "切块并编码",
      "保存向量和文本映射",
      "向量索引与原文",
    ],
    bm25: [
      "接收历史文本",
      "分词并统计词频",
      "准备文档长度和倒排表",
      "词法索引",
    ],
    "mem0-local": [
      "接收原文",
      "本分项关闭事实抽取",
      "按记录写入向量库",
      "原文向量，区别于主榜会话抽取",
    ],
    "raw-rerank": [
      "读入分项历史",
      "准备原文检索单元",
      "MiniLM 编码",
      "供十选五重排的候选库",
    ],
    "t-mem": [
      "输入带时间的事实",
      "区分同一事实的不同版本",
      "保留版本及时间证据",
      "时间版本记录",
    ],
    "ledger-ep": [
      "记录新发言",
      "组织变更记录",
      "关联可补查的原始发言",
      "变更记录与原话",
    ],
    stategraph: [
      "输入状态变化",
      "定位依赖关系",
      "更新受影响的状态",
      "关联状态图",
    ],
  };
  const generic = {
    off: ["读取当前题目", "跳过历史写入", "不建检索索引", "空记忆"],
    audit: [
      "取得公开记录",
      "核对来源与样本分母",
      "仅保存复算依据",
      "公开记录，无法反推作者建库",
    ],
    gate: [
      "读取分享测试用例",
      "设定放行或阻断规则",
      "仅测试出口决策",
      "无记忆建库环节",
    ],
    manage: ["收到状态变化", "按顺序处理事件", r.steps[1].slice(3), r.output],
  };
  const fallback = {
    part: [
      "准备已有候选或表示",
      "转换成组件所需输入",
      "只核对局部检索或排序",
      "组件输入，未验证完整写入",
    ],
    trace: [
      "接收已有交互轨迹",
      "按任务组织历史记录",
      "准备可查询的轨迹材料",
      "任务历史，写入细节见分项档案",
    ],
    doc: [
      "读入既有经验文件",
      "保留来源与任务关联",
      "准备工具可查文件",
      "经验文件",
    ],
  };
  const [input, transform, persist, output] = paths[key] ||
    generic[r.route] ||
    fallback[r.store] || [
      "取得该分项历史",
      "按样本隔离候选",
      "准备分项检索输入",
      "历史候选，未验证独立写入器",
    ];
  return {
    lanes: ["数据源", "写入端", "处理逻辑", "存储端"],
    steps: ["01 " + input, "12 " + transform, "23 " + persist, "31~" + output],
    output,
  };
}

// One source for the architecture and the use-time sequence. A model which
// scores vectors is different from a model which controls a retrieval loop.
const methodMechanisms = {
  workspace: ["词法检索", "程序用 AgentRecall 查词、排序，取三槽原文，每槽至多 500 字符。检索不调用模型。"],
  upstream: ["归档回放", "程序按题号读现成记忆块。LongMemEval 清除题号标记，仅在作答时调用本地 Agent。"],
  mem0: ["向量检索", "写入时由 LLM 抽取事实。查询时 MiniLM 编码问题，Qdrant 取至多 200 条，程序按日期排列。"],
  rawrag: ["向量＋重排", "MiniLM 召回至多 128 窗，BGE 模型重排取 15 窗。程序补全原发言，保留重复。"],
  none: ["不启用", "程序只提交当前题。即使没有证据也让 Agent 正常回答。"],
  full: ["跳过检索", "程序按原顺序拼接全部历史与问题。Agent 在上下文窗口内直接阅读。"],
  bm25: ["BM25", "程序用词频、文档长度与逆文档频率打分。召回不需要模型。"],
  dense: ["向量检索", "编码模型把问题映射为向量，程序按相似度取近邻。此图只表示基础向量检索。"],
  zep: ["时序图谱", "按查询时间查实体关系、有效区间和来源。图中的时间约束不能由单次排名融合替代。"],
  amem: ["关联笔记", "写入时由模型生成、链接笔记。查询时检索相关笔记，单测向量近邻无法检验链接演化。"],
  lightmem: ["压缩＋检索", "先压缩历史，查询时检索已抽取的条目。离线合并与实时检索分开核验。"],
  hindsight: ["RAG＋LLM", "Agent 按需调用工具。recall 检索事实，另可调用 reflect 让 LLM 综合证据。"],
  kokoro: ["检索＋Agent", "程序先交三槽首包。Luna 是后台 LLM Agent，复核后可提出修订。Main 在有效期内取用。"],
  memora: ["Agent＋RAG", "P 版按 2∶1∶1 融合主索引、线索与 BM25 排名。LLM 策略决定重查、扩展或停止。"],
  evermemos: ["RAG＋LLM", "旧版用事实向量和 BM25 各取 50 条，融合取 20，再重排至 10。LLM 判断证据不足时改写补查。"],
  Workspace: ["词法检索", "AgentRecall 关闭嵌入，程序用问题查历史原文。"],
  Classic: ["SQLite", "程序逐题重建临时数据库，调用经典联想查原文。"],
  BM25: ["BM25", "程序按空格切词，计算文档与查询的词面匹配分。"],
  beam: ["逐句 BM25", "程序给每条发言打分，取前五条与标注来源比对。"],
  "dsh-reference": ["词面检索", "运行作者的词面基线，按返回位置核对目标原文。"],
  grepmem: ["grep", "程序选两个低频词，在历史文本中查一次匹配位置。"],
  imprint: ["稀疏检索", "程序按罕见词元匹配排序，降低常用词的影响。"],
  "raw-rerank": ["向量＋重排", "MiniLM 召回十条，BGE 重排取五条。两者都是打分模型。"],
  "mem0-local": ["向量检索", "关闭事实抽取与关键词扩展，直接在 Qdrant 查询原文向量。"],
  mab: ["词面匹配", "程序取用词最相近的单条事实，截取句尾做精确匹配。"],
  persona: ["词面规则", "程序匹配发言并比较选项词语覆盖，直接选择答案。"],
  "graphiti-rrf": ["RRF 融合", "程序按候选的倒数排名累加分数。仅检查融合次序。"],
  "hindsight-rrf": ["RRF 融合", "程序合并语义和 BM25 排名。本项不触发 reflect。"],
  "a-mem-cos": ["余弦排序", "调用原仓库检索器算余弦近邻，跳过笔记生成和演化。"],
  "memos-cos": ["余弦排序", "程序按余弦相似度重排文本记忆，未接树层级权重。"],
  "light-qdrant": ["向量检索", "程序向本地 Qdrant 查询向量近邻，未运行压缩和更新。"],
  "simple-priority": ["优先合并", "程序先留三条语义结果，再用 BM25 候选去重补齐。"],
  "skip-agreement": ["条件重排", "两路首位一致时跳过重排，否则使用重排结果。实验复用缓存。"],
  "mc-BM25": ["BM25", "程序按词面打分，最多给 Qwen 五条历史观察。"],
  "mc-Workspace": ["词法检索", "工作区用题面检索轨迹，最多给 Qwen 五条观察。"],
  "mc-none": ["不启用", "直接让 Qwen 根据当前题面选择，不提供历史观察。"],
  "no-retrieval": ["不启用", "沿用论文的无检索条件，回答模型只接收当前题。"],
  constant: ["不启用", "程序始终输出固定选项，检查成对问题能否同时正确。"],
  newest: ["最新四条", "程序为每个键保留最新观察，再按新近程度保留至多四条。"],
  demand: ["历史需求", "程序按过去问题中的需求保留键值，当前问题在锁定后才可见。"],
  no_forget: ["全量保留", "程序保留全部新旧事实，检查过期内容是否仍然可见。"],
  fifo: ["先进先出", "程序按写入顺序淘汰最早的记录，不判断记录是否仍有效。"],
  lww: ["末写覆盖", "程序对每个键只保留最后写入值，检查晚到数据的影响。"],
  tepa: ["过期处理", "按更细粒度处理过期内容，分别核对过时证据与过时行动。"],
  oracle: ["真值参照", "程序可借助额外真值决定淘汰，只用于诊断。"],
  "share-all": ["全放行", "程序始终允许分享，统计应拦截却放行的记录。"],
  "block-all": ["全拦截", "程序始终拒绝分享，统计允许分享却被拒绝的记录。"],
  words: ["敏感词表", "程序匹配英文敏感词，比较模拟决策与标注。"],
  reference: ["汇总表", "抄录作者 README 声明，核对组别与分母。"],
  observed: ["逐题判分", "程序从四组公开判分重计正确数，与作者汇总分开记录。"],
  longmemos: ["公开判分", "程序重计 S 和 M 两组正确数，未重新生成回答。"],
  "agentrunbook-c": ["经验文件", "LLM 驱动的代码 Agent 用工具查询经验文件，为下游模型组织证据。"],
  codex: ["任务轨迹", "Codex Agent 主动查阅轨迹并整理依据，下游回答模型单独作答。"],
  "agentrunbook-r": ["多池检索", "从多个经验池检索相关操作经验，交给下游回答模型。"],
  "rag-slice": ["切片 RAG", "检索与当前任务相近的历史状态切片，送入回答模型。"],
  "rag-slice-notes": ["切片＋笔记", "合并状态切片与轨迹笔记，让回答模型同时看到观察和总结。"],
  "ledger-ep": ["变更记录", "先查询事实变更，在依据不足时补查原始对话。文献未复跑。"],
  "t-mem": ["时间版本", "按问题指向的时间查找适用版本，向回答模型提供对应证据。"],
  stategraph: ["状态图", "沿依赖关系定位受事实变化影响的状态，核对关联结论。"],
};

function usePath(r) {
  const id = r.key.replace(/^main-/, "");
  const [tech, explanation] = methodMechanisms[id];
  const input = (what) => ["输入", what, "input"];
  const program = (what) => ["程序", what, "code"];
  const agent = (who) => ["Agent", who + " · LLM", "agent"];
  const model = (what) => ["模型", what, "model"];
  const memory = ["记忆层", tech, ["off", "direct"].includes(r.route) ? "idle" : "memory"];
  let roles = [input("问题"), program("评测脚本"), memory, agent("Codex")];
  let steps = r.steps;
  if (id === "kokoro") {
    roles[1] = program("工作区");
    roles[3] = agent("Main");
    steps = ["01 提交问题", "12 本地词法检索", "21~返回三槽原文", "13 立即提交首包",
      "12 后台交 Luna 复核", "21~可选修订", "13~工具后或主动取修订", "30~回答用户", "31 可按槽反馈或追评"];
  } else if (id === "hindsight") {
    roles[1] = program("工具接口");
    steps = ["03 提交问题", "31 Agent 主动调用", "12 recall 检索", "21~返回事实",
      "13~传递证据", "31 可选 reflect 请求", "12 LLM 综合证据", "21~返回判断", "13~送回综合结果", "30~作答"];
  } else if (id === "memora" || id === "evermemos") {
    roles[1] = program("原作脚本");
    roles[3] = model("GPT-4.1-mini");
    steps = ["01 提交问题", ...(id === "memora"
      ? ["12 查主索引、线索和 BM25", "21~候选与关联经历", "12 LLM 可选重查或扩展", "21~停止后返回累积证据"]
      : ["12 事实与 BM25 融合重排", "21~首轮候选", "12 LLM 判断，不足再查", "21~至多十条经历"]),
      "13 附证据交回答模型", "31~返回答案"];
  } else if (r.scope === "主榜") {
    if (r.route === "pre") {
      steps = [...r.steps.slice(id === "upstream" ? 0 : 2), "31~返回答案供判分"];
    }
  } else if (r.route === "manage") {
    roles = [input("状态检查"), id === "stategraph" ? ["策略", "文献流程", "input"] : program("保留策略"), memory, program("分项核对")];
    steps = ["01 请求检查当前状态", "12 读取策略保留的内容", "23 核对" + r.output];
  } else if (r.route === "gate") {
    roles = [input("分享请求"), program(tech), ["决策", "允许或拒绝", "input"], program("统计误差")];
  } else if (r.route === "audit") {
    roles = [input("发布方"), ["归档", tech, "input"], ["核对", id === "reference" ? "资料核对" : "程序复算", "code"], ["输出", "汇总表", "input"]];
  } else if (r.route === "off") {
    roles[3] = id === "constant" ? program("固定选项") : model(id === "mc-none" ? "Qwen 7B" : "论文 LLM");
    steps = ["01 输入当前题", "13 跳过检索，直接提交", "31~返回" + r.output];
  } else if (r.route === "piece" && id !== "t-mem") {
    roles[3] = program("分项核对");
    if (r.store === "part") roles[0] = input("候选与查询");
  } else if (id.startsWith("mc-")) {
    roles[3] = model("Qwen 7B");
    steps = [...r.steps.slice(0, 3), "13 附观察交模型选择", "31~返回选项"];
  } else {
    roles[1] = r.route === "ask" ? agent(id === "codex" ? "Codex" : "代码") :
      id === "ledger-ep" ? ["调度", "实现待核", "input"] : program("检索流程");
    roles[3] = model("论文 LLM");
    steps = [...r.steps.slice(0, -1), "13 提交证据", "31~返回答案"];
  }
  return { ...r, roles, explanation, tech, steps, lanes: roles.map(([name, detail]) => name + "（" + detail + "）") };
}

// Each diagram is drawn from one archived run. No scores or inputs are shared
// between the native diagnostic, upstream replay and the Dense15 ablation.
function caseArchitecture(arm, c, a) {
  const e = escapeText;
  const tokens = (a.memory ?? c.tokens).toLocaleString("en-US");
  const result = a.score ?? Number(c.judge.correct);
  const flow = [];
  const node = (kind, actor, title, detail) => flow.push({ kind, actor, title, detail });
  const source = (title, detail) => node("source", "程序 · 输入", title, detail);
  const memory = (actor, title, detail) => node("store", actor, title, detail);
  const search = (actor, title, detail) => node("search", actor, title, detail);
  const query = (title, detail) => node("query", "程序 · 提问", title, detail);
  if (arm === "none") {
    source("当前问题", "保留题面和提问日期");
    query("跳过记忆层", "不写历史，不执行检索");
  } else if (arm === "upstream") {
    source("接收上游归档", "建库与检索过程未记录");
    query("按题号匹配", "从归档读取已有上下文");
    memory("程序 · 回放", "整理记忆文本", c.blocks + " 个记忆块");
  } else {
    source(
      (c.turns ?? c.sessions.reduce((sum, x) => sum + x[1], 0)) + " 条发言",
      arm === "mem0"
        ? a.writes.length + (c.suite==="long"?" 个写入批次":" 个会话")
        : arm === "hindsight"
          ? c.sessions.length + " 个会话"
          : "按历史隔离，保留日期",
    );
    if (arm === "workspace") {
      memory("程序 · AgentRecall", "建立词法索引", "原文、时间、来源");
      query("检索并排序", "按问题匹配历史发言");
      search("程序 · 截取原文", "填入 A / B / C", "每槽最多 500 字符");
    } else if (arm === "hindsight") {
      memory("LLM + 向量模型", "Retain 提取事实", "Luna 抽取，BGE-M3 编码");
      memory(
        "程序 · Graph",
        Object.keys(c.facts).length + " 条记忆",
        c.entities + " 个实体 · " + c.edges.length + " 条边",
      );
      query("问题 + 提问日", c.date);
      const branches = ["semantic", "bm25", "graph", "temporal"].map((k, i) => [
        ["语义", "关键词", "图扩展", "时间"][i],
        Object.values(c.facts).filter((f) => f.arms[k]).length,
      ]);
      node("fan", "程序 + 模型 · Recall", "四路召回", branches);
      search("程序 + 重排模型", "RRF → BGE", "融合去重，保留 16 条");
    } else if (arm === "mem0") {
      memory("LLM · GPT-6-Luna", c.suite==="long"?"按日期分批抽取":"按会话抽取事实", a.writes.reduce((s, r) => s + r[2], 0) + " 条写入记录");
      memory("向量模型 · MiniLM", "写入 Qdrant", "384 维事实向量");
      query("向量检索", "按用户过滤，最多 200 条");
      search("程序 · 时间排序", a.hits.length + " 条事实", "相似度第 1 → 输入第 " + a.hits[0][3]);
    } else {
      memory("程序 + MiniLM", a.bank + " 个向量窗口", "256 tokens，重叠 32");
      query("问题向量检索", "余弦相似度前 " + a.windows.length + " 窗");
      if (arm === "rawrag") search("重排模型 · BGE", "重排候选窗口", "按问题与窗口的匹配分排序");
      search("程序 · 展开原文", "取前 15 窗", arm === "dense15" ? "沿用向量排名" : "采用 BGE 排名");
    }
  }
  node("reader", "Agent · Codex", "根据题面作答", tokens + " Memory tokens");
  node("judge", "LLM · Judge", "对照参考答案", result + " / 1" + (a.reused ? " · 复用判分" : ""));
  return `<figure class="caseDiagram"><figcaption>本题架构图 <span>${arm === "hindsight" ? "原生 Recall 路径 · 不含独立运行的 Reflect 和归纳" : arm === "dense15" ? "Dense15 独立消融 · 未使用重排模型" : arm === "upstream" ? "Hindsight 回放 · 仅展示本机可见步骤" : "按本次实际执行顺序展示"}</span></figcaption>
    <ol style="--steps:${flow.length}">${flow.map(({ kind, actor, title, detail }) => `<li class="cd-${kind}"><span>${e(actor)}</span>${kind === "fan" ? `<div class="cdBranch">${detail.map(([label, count]) => `<div>${e(label)} <b>${count}</b></div>`).join("")}</div>` : `<strong>${e(title)}</strong><div>${e(detail)}</div>`}</li>`).join("")}</ol>
    </figure>`;
}

function caseTable(headers, rows, hot = () => false) {
  const e = escapeText;
  return `<div class="caseTable" tabindex="0" role="region" aria-label="${e(headers.join("、"))}"><table><thead><tr>${headers.map((h) => `<th scope="col">${e(h)}</th>`).join("")}</tr></thead>
    <tbody>${rows.map((row, i) => `<tr class="${hot(i) ? "cdHot" : ""}">${row.map((v) => `<td>${e(v)}</td>`).join("")}</tr>`).join("")}</tbody></table></div>`;
}

function caseSteps(arm, c, a) {
  // These tables use short public excerpts and numeric provenance only.
  const folded = (title, body) => `<details><summary>${title}</summary>${body}</details>`;
  const fmt = (n) => n.toFixed(5);
  switch (arm) {
    case "none":
      return [
        "No Memory · 仅传入当前题面",
        "评测程序保留问题与日期。上方历史仅供对照，Agent 未收到这些发言。",
        "Context · 保持记忆输入为空",
        "跳过建库和检索。Codex 使用与有记忆方法相同的作答指令。",
      ];
    case "workspace":
      return [
        "AgentRecall · 保存发言并建立词法索引",
        `程序按历史顺序保存 ${c.turns} 条发言和时间，保留原文位置。此配置关闭 Luna 复核与反馈。`,
        "Retrieval · 检索原文并填入三个槽位",
        "每槽最多 500 字符，包含日期和角色。下表按正文字符数比较截取前后，代码分数未经概率校准。下方列出各槽的证据摘录。",
        "",
        caseTable(
          ["槽位", "原文行号", "原文字符", "交付正文字符", "代码分"],
          a.slots.map(([k, id, raw, used, score]) => [k, "#" + id, raw, used, fmt(score)]),
          (i) => a.slots[i][2] > a.slots[i][3],
        ),
      ];
    case "upstream":
      return [
        "Archive · 读取 Hindsight 上游记忆归档",
        "本机保存的是按题目对应的记忆文本。归档没有提供原生写入表、各路召回分数或重排名次。",
        "Replay · 提取本题的记忆块并交给 Codex",
        `本题共 ${c.blocks} 块。下方标明摘录来自事实摘要还是随附原文。块号表示输入顺序。`,
        "",
        folded(
          `查看全部 ${c.blocks} 块的输入顺序和长度`,
          caseTable(
            ["块号", "字符数（不含分隔符）", "本页摘录"],
            a.lengths.map((size, i) => [
              i + 1,
              size,
              a.evidence
                .filter(([t]) => t.startsWith("Memory " + (i + 1) + " ·"))
                .map(([t]) => t.split(" · ")[1])
                .join("、") || "—",
            ]),
          ),
        ),
      ];
    case "mem0": {
      let offset = 0;
      const id = (n) => "M" + String(n).padStart(3, "0");
      const bank = a.writes
        .map(([day, , count], i) => {
          const entries = a.facts.slice(offset, offset + count).map((text, j) => {
            const index = offset + j + 1,
              hit = a.hits.find((h) => h[4] === index);
            return `<div class="hxObs" data-mem-fact="${index}"><b>${id(index)}</b>　${hit ? `<strong>向量第 ${hit[0]} · 输入第 ${hit[3]}</strong><br>` : ""}${escapeText(text)}</div>`;
          });
          offset += count;
          return `<details><summary>批次 ${i + 1}　·　${day}　·　${count} 条事实</summary>${entries.join("")}</details>`;
        })
        .join("");
      const delivered = [...a.hits]
        .sort((x, y) => x[3] - y[3])
        .map(
          ([rank, day, , pos, index]) =>
            `<div class="hxObs" data-delivery="${pos}"><b>${id(index)} · 输入第 ${pos} · 向量第 ${rank} · ${day}</b><br>${escapeText(a.facts[index - 1])}</div>`,
        )
        .join("");
      return [
        "Mem0.add · 分批抽取事实并写入向量库",
        `程序${c.suite==="long"?"按观测日期合并发言，长批次再分割":"按会话分组"}，共调用 add ${a.writes.length} 次。GPT-6-Luna 抽取 ${a.facts.length} 条事实，MiniLM 编码后写入本地 Qdrant。下表来自逐批写入回执。`,
        "Mem0.search · 按相似度检索，再按日期交付",
        `按用户过滤后最多取 200 条，实际返回 ${a.hits.length} 条。按时间从早到晚排列后，相似度第一的事实在 Reader 输入中排第 ${a.hits[0][3]}。`,
        folded(
          `查看 ${a.writes.length} 次写入的日期和事实数`,
          caseTable(
            ["批次", "日期", "输入发言", "写入事实"],
            a.writes.map((r, i) => [i + 1, ...r]),
          ),
        ) + folded(`按批次浏览 ${a.facts.length} 条写入事实`, bank),
        caseTable(
          ["向量名次", "事实编号", "日期", "相似度", "输入位置"],
          a.hits.map(([i, day, score, pos, index]) => [i, id(index), day, fmt(score), pos]),
          (i) => i === 0,
        ) + folded(`按 Codex 收到的顺序查看 ${a.hits.length} 条事实`, delivered),
      ];
    }
    case "rawrag":
    case "dense15": {
      const cross = arm === "rawrag";
      const rows = a.windows.map(([id, lo, hi, rank, sim, score], i) => [
        id,
        "#" + lo + "–" + hi,
        rank,
        fmt(sim),
        ...(cross ? [i + 1, fmt(score)] : []),
        i < 15 ? i + 1 : "—",
      ]);
      const table = caseTable(
        [
          "窗口",
          "展开的发言行号",
          "向量名次",
          "余弦分",
          ...(cross ? ["BGE 名次", "BGE 分"] : []),
          "输入位置",
        ],
        rows,
        (i) => i < 15,
      );
      return [
        "MiniLM · 切分历史并编码窗口",
        `按 256 tokens 切窗，相邻窗口重叠 32 tokens。这份历史生成 ${a.bank} 个窗口。每个窗口保留原文位置，入选后展开到完整发言。`,
        cross ? "RAW-RAG · 向量召回后用 BGE 重排" : "Dense15 · 直接采用向量排名前 15 窗",
        `按问题向量从库中取前 ${a.windows.length} 个候选。${cross ? `BGE 对每个候选重新打分。排在前两位的窗口 ${a.windows[0][0]} 和 ${a.windows[1][0]} 原向量名次分别是第 ${a.windows[0][3]} 和第 ${a.windows[1][3]}。` : "本次消融跳过 BGE 重排，保留 MiniLM 的余弦相似度排名。"} 绿色行代表进入输入的 15 个窗口。窗口沿用原编号，发言行号从 1 起算。`,
        "",
        table,
      ];
    }
  }
}

// Native diagnostic on a public bank. This is deliberately separate from Reader replay rows.
function mountHindsightCase(host) {
  const c = CITATIONS.hindsightCase,
    e = escapeText,
    facts = c.facts;
  const all = Object.keys(facts).map(Number);
  const F = (i) => "F" + String(i).padStart(3, "0");
  const S = (i) => "S" + String(i).padStart(2, "0");
  const n = (x, places = 4) => Number(x).toFixed(places);
  const get = (s) => host.querySelector(s);
  const names = { semantic: "语义", bm25: "关键词", graph: "图扩展", temporal: "时间" };
  const lanes = Object.keys(names);
  const ranked = (k) => all.filter((i) => facts[i][k]).sort((i, j) => facts[i][k] - facts[j][k]);
  const order = (k) =>
    all.filter((i) => facts[i].arms[k]).sort((i, j) => facts[i].arms[k].rank - facts[j].arms[k].rank);
  const label = (i, text = F(i)) => `<button class="hxId" data-fact="${i}">${e(text)}</button>`;
  const tips = {
    10: "小组成员 Rachel 建议改进数据分析",
    112: "和朋友 Rachel 开始上尤克里里课",
    113: "吉他弦距太高，左手不舒服",
    50: "想了解吉他和尤克里里的切换",
  };
  const brief = (i) => e(tips[i] || facts[i].text.split(" | ")[0]);
  const article = (num, title, body) =>
    `<section class="hxStage" id="hx-${num}"><div class="hxHead"><b>0${num}</b><h3>${stages[num - 1]} · ${title}</h3></div>${body}</section>`;
  const sel = (k, id) => `<option value="${id}">${e(k)}</option>`;
  const stat = (v, k) => `<div><strong>${e(v)}</strong><span>${e(k)}</span></div>`;
  const times = Object.fromEntries(c.timings);
  const rrf = ranked("rrf"),
    final = ranked("final");
  const links = c.edges,
    fn = (i, k) => facts[i].arms[k]?.rank ?? "—";
  const marks = (i) =>
    `<span class="hxBadges">${lanes.map((k) => `<span data-lane="${k}" class="${fn(i, k) === "—" ? "hxOff" : ""}">${names[k]} ${fn(i, k)}</span>`).join("")}</span>`;
  const chooseLane = {
    semantic: [
      "Semantic",
      "用 BGE-M3 把问题编码为 1,024 维向量，按相似度召回。排第一的 F010 和问题都提到 Rachel，但 F010 说的是小组讨论。",
      "similarity",
    ],
    bm25: [
      "BM25",
      "Hindsight 把关键词通道标记为 BM25。本次使用 PostgreSQL 原生英文全文索引，展示它实际返回的 bm25_score。",
      "bm25_score",
    ],
    graph: [
      "Graph",
      "图扩展从各类事实的语义候选中选择起点，再找有联系的其他事实。F112 和 F010 都是起点，因此不在扩展结果中重复出现。",
      "activation",
    ],
    temporal: [
      "Temporal",
      "相对提问日 2023-04-01，“两个月前”被解析为 2 月 1 日至 28 日。时间通道沿关系继续扩展，所以也能看到 1 月的事实。窗口没有缩小到星期三。",
      "temporal_score",
    ],
  };
  const stages = ["Retain", "Graph", "Recall", "RRF + BGE", "Reader + Judge"];
  host.innerHTML = `<div class="hxHero">
    <div class="hxEyebrow"><b>HINDSIGHT　/　1.4.1</b><span>LongMemEval-S　·　${c.id}　·　独立实测</span></div>
    <h2>两个月前的那个星期三，我和 Rachel 做了什么？</h2>
    <p lang="en">${e(c.query)}</p>
    <div class="hxSub">提问日　${c.date}　 ·　时间推理　 ·　同名线索出现在学习和小组讨论两段对话里。</div>
    ${caseArchitecture("hindsight", c, c)}
    <nav aria-label="跳转到实验步骤">${["43 个会话", "121 条记忆", "285 次命中", "16 条证据", "1 / 1"].map((v, j) => `<button data-jump="${j + 1}"><small>0${j + 1}　${stages[j]}</small><strong>${v}</strong></button>`).join("")}</nav>
    <p class="hxSub">从公开原始会话重新建库。下列数字来自这次单题运行，不写入主榜。主榜原生行独立重建了 900 题的记忆，回放行使用上游归档。</p>
  </div>
  ${article(
    1,
    "从对话中提取事实并写入记忆库",
    `
    <p>43 个会话按日期输入，共 455 条发言。每个会话写成一份文档，Retain 用 GPT-6-Luna 抽取事实，再用 BGE-M3 生成 1,024 维向量。建库时没有提供问题、标准答案或证据标签。</p>
    <div class="hxPair"><div class="hxBox"><h4>用户原话　·　S39　/　2023-02-01</h4>
    ${c.excerpts
      .filter((x) => x[0] === 39)
      .map(
        ([, j, t]) =>
          `<p lang="en"><small>第 ${j} 条</small>　${e(t).replaceAll("Rachel", "<mark>Rachel</mark>")}</p>`,
      )
      .join("")}</div>
    <div class="hxBox hxTone"><h4>写入的记忆　·　${label(112)}　World</h4><p lang="en">${e(facts[112].text)}</p>
    <div class="hxTags">${facts[112].entities.map((t) => `<span>${e(t)}</span>`).join("")}</div><p class="hxSub">两次发言中的「开始上课」和「练习指弹」合在一条事实里。today 落到了当日日期。</p></div></div>
    <details><summary>Retain · 输入格式、抽取参数和存储字段</summary><p>输入为 S39 的整段会话，包含角色和文本，另传会话日期。抽取模式为 concise，分块参数为 24,000。World 记录用户与外部世界的事实，Experience 记录助手参与的经历。事实保留文档 ID、块 ID、提及时间和事件时间，再关联实体与其他事实。下面的记忆库可按会话检查原始字段。</p></details>
    <div class="hxStats">${stat(c.chunks, "持久化文本块") + stat(108, "World 事实") + stat(13, "Experience 经历") + stat(c.entities, "实体") + stat(n(c.retainSec, 1) + " s", "6 批写入耗时")}</div>
    <p class="hxSub">43 份文档中，36 份有记忆条目，7 份没有抽出事实。构建时 43 次抽取共用 ${(c.input + c.output).toLocaleString("en-US")} tokens。下方可逐会话查库，F 编号为本页短编号。</p>
    <div class="hxTools"><strong>记忆库</strong><select aria-label="选择历史会话" data-session>${sel("全部会话", 0) + c.sessions.map(([day, count, ch, num], j) => sel(S(j + 1) + "　" + day + "　" + count + " 条发言 · " + num + " 条记忆", j + 1)).join("")}</select>
    <input type="search" aria-label="搜索记忆及实体" placeholder="搜索事实、实体或编号" data-find><button class="hxLink" data-clear>查看全部</button></div>
    <button class="hxLink" data-back hidden>← 回到刚才查看的位置</button><div class="hxBrowse"><div data-list></div><div class="hxCard" data-detail></div></div>
    <details><summary>Consolidation · 在副本中将事实归纳为 Observation（问答后单独运行）</summary><p>原始检索时 Observation 为 0。问答结束后在副本里跑了两轮归纳。首轮 100 条事实生成 146 条 Observation，第二轮结束后共 ${c.observations.length} 条，覆盖全部 121 条事实。原生接口返回的新增数为 0，这里按数据库实际行和来源 ID 统计。它们没有参与本题。点编号可查看来源。</p>
    <div class="hxPair">${[26, 160].map((j) => `<div class="hxBox hxTone"><b>O${String(j + 1).padStart(3, "0")}　←　${label(c.observations[j][1][0])}</b><p lang="en">${e(c.observations[j][0])}</p></div>`).join("")}</div>
    <div class="hxScroll">${c.observations.map(([txt, src], j) => `<div class="hxObs"><b>O${String(j + 1).padStart(3, "0")}</b>　${e(txt)}<div>${src.map((id) => label(id)).join(" ")}</div></div>`).join("")}</div></details>`,
  )}
  ${article(
    2,
    "把事实关联到实体，建立语义边和时间边",
    `
    <p>${label(10)} 和 ${label(112)} 在库里指向同一个 Rachel 实体。前者是小组成员，后者是一起上课的朋友。共用名字不足以确认两处指的是同一个人。</p>
    <div class="hxGraph">
      <div class="hxBranch"><button data-fact="10">F010 · 数据分析<small>小组成员的建议</small></button><span>共享实体</span><b>Rachel</b><span>实体关联</span></div>
      <button data-fact="112" class="hxCenter">F112 · 尤克里里课<small>2023-02-01　·　S39</small></button>
      <div class="hxFork"><div><span>语义边 0.7602</span><button data-fact="50">F050 · 乐器切换<small>同样提到 ukulele</small></button></div>
      <div><span>时间边 ≈ 1</span><button data-fact="113">F113 · 吉他弦距<small>同一次会话</small></button></div></div>
    </div>
    <p class="hxSub">这是数据库里的局部关系图。实体关联来自 unit_entities，语义边和时间边来自 memory_links。图中的连线不代表检索器实际走过的顺序。</p>
    <div class="hxStats">${stat(c.members, "事实与实体关联") + stat(1831, "时间边") + stat(250, "语义边，含 121 条自环") + stat(0, "显式因果边")}</div>
    <details><summary>按起点查看 ${links.length.toLocaleString("en-US")} 条有向边及 525 个实体关联</summary>
    <div class="hxTools"><select data-node aria-label="图谱起点">${all.map((i) => sel(F(i) + "　" + (tips[i] || facts[i].text.slice(0, 30)), i)).join("")}</select><select data-edge aria-label="关系类型">${sel("实体关联", "e") + sel("语义出边", "s") + sel("时间出边", "t")}</select></div><div class="hxScroll" data-edges></div></details>`,
  )}
  ${article(
    3,
    "按语义、关键词、图关系和时间检索记忆",
    `
    <p>提问日 2023-04-01，Recall 使用 MID 档，检索预算 300。四条通道处理同一个问题。语义第一名是小组讨论，图检索第一名是吉他。关键词和时间检索把上课记录排在第一。点击任一路，查看完整候选和原始分。</p>
    <div class="hxLanes">${lanes
      .map((k) => {
        const ids = order(k),
          a = ids[0];
        return `<button data-lane="${k}" data-route="${k}"><small>${chooseLane[k][0]}</small><strong>${names[k]}<b>${ids.length}</b></strong><span>#1　${F(a)}</span>${brief(a)}</button>`;
      })
      .join("")}</div>
    <div class="hxRoute" data-results></div>
    <p class="hxSub">命中数按通道累计，同一事实可以多次命中。各路分值量纲不同，不能横向比较。并行检索共 ${n(times.parallel_retrieval * 1000, 1)} ms，原生日志未提供可用的分路耗时。浅绿色标出上课记录 F112，浅黄色标出小组讨论 F010。</p>`,
  )}
  ${article(
    4,
    "融合四路排名，重排前 16 条记忆",
    `
    <p>按事实 ID 去重后剩 121 条。RRF 把每个通道的名次换算成 1 / (60 + 名次)，再相加。取前 16 条交给 BGE-reranker-v2-m3。最后按综合分排序，再检查 4,096 tokens 预算。</p>
    <div class="hxPair">${[112, 10]
      .map(
        (i) => `<div class="hxBox hxTone"><h4>${label(i)}　${brief(i)}</h4>${marks(i)}
    <p class="hxMath">${lanes
      .filter((k) => facts[i].arms[k])
      .map((k) => "1/" + (60 + fn(i, k)))
      .join(
        " + ",
      )} = ${n(facts[i].fusion, 6)}</p><b>融合 #${facts[i].rrf}　→　最终 #${facts[i].final}</b></div>`,
      )
      .join("")}</div>
    <p>重排让小组讨论从第 14 升到了第 2。上课记录在融合时已经排第一。本题不能单凭最后答对就认定重排起了决定作用。</p>
    <div class="hxTools"><strong>候选排名</strong><select data-order aria-label="候选排名视图">${sel("最终顺序 · 16 条", "final") + sel("RRF · 121 条", "rrf") + sel("未进入精排 · 105 条", "cut")}</select></div>
    <div class="hxScroll hxRank" data-ranking></div>
    <p class="hxSub">BGE 列是交叉编码器原始分，可为负。综合分包含归一化与时间等调整，不是答案正确率。点击编号可查这条记忆的全部分数。重排耗时 ${n(times.reranking, 3)} s，Recall 总耗时 ${n(c.seconds, 3)} s。</p>`,
  )}
  ${article(
    5,
    "Codex 根据记忆作答，裁判对照参考答案评分",
    `
    <p>16 条全部送达。Hindsight 的事实预算计数为 ${c.filter.tokens_used} tokens。按 AMB 加入类型、日期和编号后，Reader 收到 ${c.tokens.toLocaleString("en-US")} Memory tokens，没有附带会话原文。两种计数口径不同。</p>
    <details><summary>展开送给 Codex 的完整记忆文本　·　16 / 16</summary><pre lang="en">${e(c.context)}</pre></details>
    <details><summary>核对 Reader 与 Judge 的完整提示词</summary><h4>Reader · 输入问题与记忆</h4><pre lang="en">${e(c.readerPrompt)}</pre><h4>Judge · 输入问题、参考答案与作答</h4><pre lang="en">${e(c.judgePrompt)}</pre></details>
    <div class="hxPair"><div class="hxBox hxTone"><h4>Codex 原答　·　GPT-6-Luna</h4><p lang="en">${e(c.answer)}</p><small>Reader 03 C · high　/　${n(c.readerTime, 2)} s</small></div>
    <div class="hxBox"><h4>GPT-6.1-Sol 判分　<em>${Number(c.judge.correct)} / 1</em></h4><p>标准答案　${e(c.gold)}</p><p lang="en">${e(c.judge.reason)}</p></div></div>
    <p>裁判接受了「和 Rachel 开始上尤克里里课」。2023 年 2 月 1 日确实是星期三。证据含日期，Reader 仍说无法确认是哪一个星期三。这个得分没有单独验证星期推理。</p>
    <details><summary>Reflect · Hindsight 自主检索并作答（独立运行）</summary><p>Reflect 自己调用工具，不复用上面 16 条的固定输入。它收到了同一个问句，调用时没有传入 2023-04-01 的提问日。两条路径不能作等条件比较。</p>
    ${c.tools.map((t, j) => `<div class="hxObs"><b>${j + 1}　${e(t.name)}</b>　${e(t.query)}　·　${t.ms} ms<br>${t.obs != null ? t.obs + " 条归纳" : t.hits.length + " 条记忆 · " + t.chunks + " 个原文块　" + t.hits.map((i) => label(i)).join(" ")}</div>`).join("")}
    <blockquote lang="en">${e(c.reflect)}</blockquote><p class="hxSub">Reflect 另行调用，未送入本次主路径的裁判。</p></details>
    <details><summary>运行配置、原始回执校验值和计时</summary><p>LongMemEval-S · ${c.id}　/　Hindsight OSS 1.4.1　/　GPT-6-Luna low 抽取　/　BGE-M3 1024 维　/　MID　/　RRF → BGE-reranker-v2-m3 ONNX 192 tokens　/　16 条上限。Reader 和 Judge 使用 Mini700 的 AMB 模板。这是可观测的单题复跑，模型与预算独立于主榜。</p>
    <p><a href="https://github.com/hindsightai/agent-memory-benchmark/tree/9905feb48f7f0a820629ac06a88b75ecfef77b7f/data/longmemeval/s" target="_blank" rel="noopener">公开题目与历史 ↗</a>　<a href="https://pypi.org/project/hindsight-api-slim/1.4.1/" target="_blank" rel="noopener">Hindsight 版本 ↗</a>　<a href="?view=benchmark-guide&suite=long">基准介绍 →</a></p>
    <pre>${e(c.timings.map(([k, v]) => k + "  " + n(v * 1000, 2) + " ms").join("\n"))}\n\nSHA-256\n${e(
      Object.entries(c.proof)
        .map(([k, h]) => k + "  " + h)
        .join("\n"),
    )}</pre></details>`,
  )}
  `;
  let current = 112,
    route = "semantic";
  const list = get("[data-list]"),
    session = get("[data-session]"),
    find = get("[data-find]");
  function browse() {
    const ids = all.filter(
      (i) =>
        (!+session.value || facts[i].s === +session.value) &&
        [F(i), facts[i].text, ...facts[i].entities]
          .join(" ")
          .toLowerCase()
          .includes(find.value.trim().toLowerCase()),
    );
    list.innerHTML =
      ids
        .map(
          (i) =>
            `<button data-inspect="${i}" aria-pressed="${current === i}"><b>${F(i)}　·　${S(facts[i].s)}</b><span>${brief(i)}</span></button>`,
        )
        .join("") || `<p>${find.value ? "未找到匹配项。" : "该会话有文档，没有抽取到事实。"}</p>`;
    inspect(ids.includes(current) ? current : ids[0]);
  }
  function inspect(i) {
    current = i;
    list
      .querySelectorAll("button")
      .forEach((b) => b.setAttribute("aria-pressed", String(+b.dataset.inspect === i)));
    const f = facts[i];
    get("[data-detail]").innerHTML = f
      ? `<h4>${F(i)} · ${S(f.s)}　${e(f.kind)}　${c.sessions[f.s - 1][0]}</h4><p lang="en">${e(f.text)}</p>
      <div class="hxTags">${f.entities.map((k) => `<span>${e(k)}</span>`).join("")}</div>
      ${marks(i)}<p><b>RRF #${f.rrf}</b>　${n(f.fusion, 6)}　→　${f.final ? "交付 #" + f.final : "未进入精排"}</p>
      <details><summary>数据库字段、向量前缀与评分分量</summary><pre>${e(JSON.stringify({ id: f.id, chunk: f.chunk, mentioned_at: f.at, occurred_start: f.start, occurred_end: f.end, embedding: f.vec + ", …] (1024)", arms: f.arms, score_components: f.scores }, null, 2))}</pre></details>
      ${c.excerpts
        .filter(([s]) => s === f.s)
        .map(
          ([, j, t]) =>
            `<details><summary>同会话含 Rachel 的用户原话 · 第 ${j} 条</summary><p lang="en">${e(t)}</p></details>`,
        )
        .join("")}`
      : "";
  }
  function changeFilter() {
    current = 0;
    browse();
    list.scrollTop = 0;
  }
  session.onchange = changeFilter;
  find.oninput = changeFilter;
  session.value = 39;
  browse();
  const node = get("[data-node]"),
    edge = get("[data-edge]");
  function graph() {
    const i = +node.value;
    const rows =
      edge.value === "e"
        ? facts[i].entities.map(
            (name) =>
              `<div class="hxObs"><b>${e(name)}</b>　${
                all
                  .filter((j) => j !== i && facts[j].entities.includes(name))
                  .map((j) => label(j))
                  .join(" ") || "仅此事实"
              }</div>`,
          )
        : links
            .filter(([a, b, k]) => a === i && k === edge.value)
            .sort((a, b) => b[3] - a[3])
            .map(
              ([, b, , w]) =>
                `<div class="hxObs">${F(i)} → ${label(b)}　${n(w, 6)}　${i === b ? "自环 · " : ""}${brief(b)}</div>`,
            );
    get("[data-edges]").innerHTML = rows.join("") || "<p>该事实没有此类关联。</p>";
  }
  node.value = 112;
  node.onchange = edge.onchange = graph;
  graph();
  function graphTrace() {
    const seeds = c.graph.seeds;
    const ids = (group) => group.map((i) => label(i)).join(" ");
    return `<div class="hxExplain"><b>图扩展评分 · 吉他记录凭共享实体和语义边排到第一</b>
      <p>起点 ${label(119)} 提到去 Joe 的店修吉他。${label(113)} 与起点集合共享 Joe、Taylor GS Mini、user 三个实体，与 F119 还有一条语义边。共享实体的分数为 tanh(3 × 0.5)，加上最强语义边权重，就得到 0.90515 + 0.88143 = 1.78658。库中无因果边。</p>
      <details><summary>查看起点与全部 84 个候选的分数来源</summary>
      <p>按 1.4.1 的 LinkExpansionRetriever 和 PostgreSQL 扩展规则离线复算。每种类型取相似度至少 0.3 的前 20 条。下方列出可核对的关联，84 条结果和原始 activation 逐一吻合。引擎没有记录逐跳访问顺序。</p>
      <p>World　${ids(seeds.world)}</p><p>Experience　${ids(seeds.experience)}</p>
      <div class="hxScroll">${order("graph")
        .map((i) => {
          const x = c.graph.expanded[i];
          return `<div class="hxObs">${label(i)}　实体 ${n(x.entityScore, 5)} + 语义 ${n(x.weight, 5)} = ${n(facts[i].arms.graph.score, 5)}
        ${x.shared.map(([name, group]) => `<div>${e(name)}　${ids(group)}</div>`).join("")}
        ${x.neighbors.map(([j, w]) => `<div>语义边　${label(j)}　${n(w, 6)}</div>`).join("")}</div>`;
        })
        .join("")}</div></details></div>`;
  }
  function channel(k) {
    route = k;
    for (const el of host.querySelectorAll("[data-route]"))
      el.setAttribute("aria-pressed", String(el.dataset.route === k));
    const ids = order(k),
      counts = ["world", "experience", "observation"].map(
        (t) => t + " " + ids.filter((i) => facts[i].kind === t).length,
      );
    get("[data-results]").innerHTML =
      `<p>${chooseLane[k][1]}</p>${k === "graph" ? graphTrace() : ""}<div class="hxSub">${counts.join("　·　")}　/　${chooseLane[k][2]}　·　按本路合并各类型后的名次排列，括号内为同类型名次。</div>
      <div class="hxScroll">${ids
        .map((i) => {
          const f = facts[i],
            a = f.arms[k];
          return `<div class="hxHit" data-key="${i}"><span>#${a.rank} (${a.local})</span>${label(i)}<b>${n(a.score, 5)}</b><div>${e(f.text)}<small>${S(f.s)} · ${f.kind} · ${c.sessions[f.s - 1][0]}　→　RRF #${f.rrf}　·　${f.final ? "交付 #" + f.final : "未入精排"}</small></div></div>`;
        })
        .join("")}</div>`;
  }
  channel(route);
  const sort = get("[data-order]");
  function ranking() {
    const selected = sort.value === "final" ? final : sort.value === "cut" ? rrf.slice(16) : rrf;
    get("[data-ranking]").innerHTML =
      `<table><thead><tr><th>记忆</th><th>证据</th><th>语义</th><th>关键词</th><th>图</th><th>时间</th><th>融合</th><th>RRF 分</th><th>BGE</th><th>综合分</th><th>最终</th></tr></thead>
      <tbody>${selected
        .map((i) => {
          const f = facts[i];
          return `<tr data-key="${i}"><td>${label(i)}</td><td title="${e(f.text)}">${brief(i)}</td>${lanes.map((k) => `<td>${fn(i, k)}</td>`).join("")}<td>#${f.rrf}</td><td>${n(f.fusion, 6)}</td><td>${f.scores ? n(f.scores.cross_encoder_score, 3) : "—"}</td><td>${f.scores ? n(f.scores.combined_score, 6) : "—"}</td><td>${f.final ? "#" + f.final : "—"}</td></tr>`;
        })
        .join("")}</tbody></table>`;
  }
  sort.onchange = ranking;
  ranking();
  let origin = null;
  host.onclick = (ev) => {
    ev.stopPropagation();
    const btn = ev.target.closest("button");
    if (!btn) return;
    const d = btn.dataset;
    if (d.jump) get("#hx-" + d.jump).scrollIntoView({ block: "start" });
    if (d.route) {
      channel(d.route);
      get("[data-back]").hidden = true;
    }
    if (d.inspect) inspect(+d.inspect);
    if (d.clear !== undefined) {
      session.value = 0;
      find.value = "";
      changeFilter();
    }
    if (d.back !== undefined) {
      get("[data-back]").hidden = true;
      if (origin?.isConnected) {
        origin.focus({ preventScroll: true });
        origin.scrollIntoView({ block: "center" });
      }
    }
    if (d.fact) {
      origin = btn;
      get("[data-back]").hidden = false;
      current = +d.fact;
      find.value = "";
      session.value = facts[current].s;
      browse();
      get("[data-detail]").scrollIntoView({ block: "center" });
      list.scrollTop = list.querySelector('[aria-pressed="true"]').offsetTop;
    }
  };
}

function setupMethodAtlas(items, search) {
  const root = document.createElement("section");
  root.id = "methodAtlas";
  root.setAttribute("aria-label", "记忆范式与方法对照");
  $("#guideCards").before(root);
  const rows = guideProfiles(items);
  const lookup = new Map(rows.map((r) => [r.key, r]));
  const patterns = guidePatterns(false);
  const ids = Object.keys(patterns);
  const titles = {
    ...Object.fromEntries(ids.map((k) => [k, patterns[k][0]])),
    piece: "检索步骤",
    manage: "状态管理",
    audit: "结果核对",
    off: "跳过检索",
    gate: "分享决策",
    direct: "直接输入",
    replay: "归档记录",
    part: "仅候选",
    policy: "策略状态",
    empty: "无历史",
  };
  const names = { flow: "范式时序图", files: "文件记忆方案", architecture:"架构对照", cases:"实测案例", catalog: "方法对照表", build:"记忆构建对照", pair: "记忆使用对照" };
  let view = Object.hasOwn(names, params.get("atlas"))
    ? params.get("atlas")
    : "flow";
  let pattern = ids.includes(params.get("pattern"))
    ? params.get("pattern")
    : "pre";
  let permanent = params.get("change") === "all";
  let pair = ["a", "b"].map((k, i) =>
    lookup.has(params.get(k))
      ? params.get(k)
      : ["main-workspace", "main-mem0"][i],
  );
  if (pair[0]===pair[1]) pair[1]=pair[0]==="main-workspace"?"main-mem0":"main-workspace";
  const filters = { scope: "", route: "", store: "" };
  let timer = null,
    step = -1;
  const e = escapeText;
  const pick = (attr, key, text, active) =>
    `<button data-${attr}="${key}" aria-pressed="${active === key}">${e(text)}</button>`;
  const option = (value, title, current) =>
    `<option value="${value}" ${value === current ? "selected" : ""}>${e(title)}</option>`;
  const tag = (r) => `<small>${e(r.scope)} · ${e(r.status)}</small>`;
  const related = (p) =>
    rows.filter(
      (r) =>
        r.store === p ||
        r.route === p ||
        (r.key === "main-kokoro" && ["ask", "event"].includes(p)) ||
        (r.key === "agentrunbook-c" && p === "trace") ||
        (r.key === "rag-slice-notes" && p === "doc"),
    );
  const linkRow = (r) =>
    `<button class="maLink" data-compare="${r.key}">${e(r.name)} <b>↗</b></button>`;
  const proof = (r) =>
    `${r.ref ? citation(r.ref) : ""} ${r.note ? `<button class="maLink" data-proof="${r.note}">${r.scope === "主榜" ? "相关档案" : "复现档案"} →</button>` : ""}`;
  const cases = CITATIONS.readerCases;
  const topics = {
    "4dfccbf8": [
      "Rachel · 尤克里里课",
      "两个月前的那个星期三，我和 Rachel 做了什么？",
      "提问日为 4 月 1 日。2 月 1 日的发言说两人开始上尤克里里课。",
      "A 是酒店预订，B 提到和 Rachel 开始上课，C 说明练习内容。只看第一条会漏掉答案。",
      "第 1 块谈小组讨论，第 3 块才是上课记录。这里显示上游归档的块号，与原生实测的排名分开。",
    ],
    e66b632c: [
      "5K · 旧纪录",
      "我的慈善 5K 旧纪录是多少？",
      "旧纪录是 27 分 45 秒。7 月刷新纪录后，问的是此前的成绩。",
      "A 是新纪录，B 说刷新了成绩，C 才是旧纪录。两次成绩都进入了输入，回答仍选了新值。仅凭这次输出无法确定是槽位顺序还是时间理解造成的。",
      "第 1 块附带的原话给出旧纪录，第 3 块列出新纪录。回答区分了两个时间点。",
    ],
    "45dc21b6": [
      "Emma · 新数量",
      "我试过 Emma 的几道食谱？",
      "5 月 30 日的 3 道是累计值。两次报告不能相加。",
      "A 说两道，次日的 B 说已经试过三道。C 只谈甜点，回答采用了较新的累计值。",
      "第 3 块摘要只提到餐厅，附带的用户原话才有数字 3。第 5 块保留了旧值 2。",
    ],
    "conv-26_q125": [
      "Oliver · 藏骨头",
      "Oliver 把骨头藏在哪里？",
      "Melanie 说的是她自己的拖鞋。要把 my 还原成说话者的名字。",
      "A 保留 Melanie 的名字与 my slipper。B 是提问，C 是问候。",
      "第 2 块把代词与主人关联在同一条事实中。",
    ],
  };
  const nativeId = CITATIONS.hindsightCase.id;
  let qid = Object.hasOwn(cases, params.get("case"))
    ? params.get("case")
    : nativeId;
  let nativeCase = qid === nativeId && !Object.hasOwn(cases[qid].runs, params.get("arm"));
  let arm = Object.hasOwn(cases[qid].runs, params.get("arm"))
    ? params.get("arm")
    : "workspace";
  const mainName = (id) => id === "dense15" ? "Dense15 · 消融" : lookup.get("main-" + id).name;
  const caseButton = (r) => {
    const id = r.key.replace(/^main-/, "");
    if (id === "hindsight" || id === "upstream")
      return '<button class="maLink" data-native-case="native">看 Hindsight 完整实测 →</button>' +
        (id === "upstream" ? '<button class="maLink" data-example="upstream">看主榜回放 →</button>' : "");
    if (id === "dense")
      return '<button class="maLink" data-example="dense15">看 Dense15 消融案例 →</button>';
    return Object.hasOwn(cases["conv-26_q125"].runs, id)
      ? `<button class="maLink" data-example="${id}">看实测案例 →</button>`
      : "";
  };
  function caseView() {
    const c = cases[qid];
    const a = c.runs[arm];
    const [,question,gold,ws,hs] = topics[qid];
    const long = c.suite === "long";
    const tabs = `<div class="maCase hxChooser"><b>样题</b>
      ${Object.entries(topics).map(([id, t]) => pick("question", id,
        (cases[id].suite === "long" ? "LongMemEval-S" : "LoCoMo") + " · " + t[0], qid)).join("")}</div>
      <div class="maCase hxChooser"><b>方法</b>
      ${qid === nativeId ? pick("native-case","native","Hindsight · 原生实测",nativeCase ? "native":"") : ""}
      ${Object.keys(c.runs).map(id=>pick("arm",id,mainName(id),nativeCase ? "":arm)).join("")}
      </div>`;
    if (nativeCase) return `<section class="hx">${tabs}<div class="hxContent" data-hx></div></section>`;
    const [storeTitle,storage,searchTitle,retrieval,writeTable="",readTable=""] = caseSteps(arm,c,a);
    const help = {
      workspace: ws,
      dense15: {
        "4dfccbf8":"第 8 窗有 Rachel 布置练习的原话。检索到这句与完整还原上课日期是两件事。",
        "e66b632c":"第 1 窗是新纪录，第 8 窗里有旧纪录。模型答出了旧纪录。",
        "45dc21b6":"第 6 和第 7 窗分别出现两道和三道。模型按后一次的累计值回答。",
        "conv-26_q125":"第 1 窗已经包含关键原话。与 RAW-RAG 使用相同的 88 个候选窗口，跳过重排也答对了这道题。",
      }[qid],
      upstream: hs,
      none: "题目本身没有提供答案。模型说明信息不足，本题有标准答案，判为 0。",
      mem0: {
        "4dfccbf8":"向量第一名明确写了和 Rachel 开始上尤克里里课。第二名是小组讨论，按时间排列后小组讨论先出现。",
        "45dc21b6":"向量第一名保留了旧数量，第二名是更新后的数量。Codex 采用了较晚的记录。",
        "e66b632c":"相似度前两条分别是新纪录和旧纪录。Codex 回答了此前的成绩。",
        "conv-26_q125":"抽取后的事实把 Melanie、Oliver 和拖鞋直接关联，省去了从上下文推断说话者的步骤。",
      }[qid],
      rawrag: {
        "4dfccbf8":"第 1 窗是小组讨论，第 2 窗是练习反馈。回答提到了上课，但没有说当天开始上课。裁判据此判为 0。",
        "45dc21b6":"重排后第一窗包含 5 月 30 日的最新数量，第二窗是旧数量。模型正确区分了两次报告。",
        "e66b632c":"新纪录排第 1，旧纪录排第 2。即便正确证据已经进入上下文，模型仍答成了新纪录。",
        "conv-26_q125":"保留了说话者标记和原始代词。读者可以从 Melanie 和 my slipper 还原物主。",
      }[qid],
    };
    const quotes = (rows) =>
      rows
        .map(
          ([where, text]) =>
            `<div class="mcQuote"><small>${e(where)}</small><div lang="en">${e(text)}</div></div>`,
        )
        .join("");
    const step=(n,title)=>`<div class="hxHead"><b>0${n}</b><h3>${e(title)}</h3></div>`;
    return `<section class="hx">${tabs}
      <div class="hxContent caseRead">
        <div class="hxHero"><div class="hxEyebrow"><b>${e(mainName(arm))}</b><span>${long?"LongMemEval-S":"LoCoMo"} · ${e(qid)} · ${c.date} 提问 · ${c.turns} 条历史发言</span></div>
        <h2>${question}</h2><p lang="en">${e(c.question)}</p></div>
        ${caseArchitecture(arm,c,a)}
        <section class="hxStage">${step(1,"History · 核对与问题相关的原始发言")}
        ${quotes(c.source)}
        ${long ? "" : '<p class="mcWarning">归档提示日期早于 8 月 23 日的证据。这里使用整段历史，不能据此推断 7 月时已经知道答案。</p>'}</section>
        <section class="hxStage">${step(2,storeTitle)}<p>${storage}</p>${writeTable}</section>
        <section class="hxStage">${step(3,searchTitle)}<p>${retrieval}</p>
        <p class="hxSub">实际交付 <b>${a.memory.toLocaleString("en-US")} Memory tokens</b>。 ${a.evidence.length?"下面摘录与题目相关的输入片段。":""}</p>
        ${quotes(a.evidence)}${readTable}</section>
        <section class="hxStage">${step(4,"Reader + Judge · Codex 作答，裁判对照参考答案评分")}
        <div class="hxPair"><div class="hxBox hxTone"><h4>Codex 原答 · GPT-6-Luna</h4><p lang="en" data-answer>${e(a.answer)}</p></div>
        <div class="hxBox"><h4>GPT-6.1-Sol　<span class="mcScore" data-score-value="${a.score}">Judge · ${a.score} / 1</span></h4>
        <p>标准答案　${e(String(c.gold))}</p><p lang="en">${e(a.reason)}</p></div></div>
        <p>${gold} ${help[arm]}</p>
        <details><summary>核对本次调用${a.reused?" · 复用已有判分":""}</summary><p>Reader 03 C · gpt-6-luna　/　Judge · gpt-6.1-sol。回答取 answer 字段。证据为连续原文摘录，历史行号从 1 起算，窗口沿用原编号。记忆用量按整份输入中的记忆部分统计。</p><code>Reader　${a.reader}<br>Judge　 ${a.judge}</code></details></section>
        <section class="hxStage">${step(5,"Comparison · 对照同题回答、记忆用量与判分")}
        <div class="mcRows">${Object.entries(c.runs)
          .map(
            ([id, r]) =>
              `<div class="mcRow" data-on="${id === arm}"><button data-arm="${id}" class="maLink">${e(mainName(id))}</button><span lang="en">${e(r.answer)}</span><small>${r.memory.toLocaleString("en-US")} tokens · ${r.score}/1</small></div>`,
          )
          .join("")}</div>
        ${qid===nativeId?'<p><button class="hxLink" data-native-case="native">查看 Hindsight 原生单题实测 →</button>　原生复跑独立展示，不计入主榜。</p>':""}
        <a href="?view=benchmark-guide&suite=${c.suite}">查看基准与评分规则 →</a>
        </section></div>
      </section>`;
  }
  // Short labels carry the topology. The sentences below the nodes describe
  // the same version as usePath, including which model is called at each step.
  const designs = {
    memora: [
      ["会话", "情景", "抽取事实"], ["主抽象", "线索", "历史值"], ["重查", "扩展", "停止"],
      "GPT-4.1-mini 保留原话并提取摘要、事实和线索，写入 Chroma。",
      "主索引与线索指向同一事实，可追溯情景和旧值。",
      "合并多轮证据，按时间组织事实，关联情景按 ID 去重。",
      "LongMemEval · 提示策略 P。原作接口已核对，未跑同题生成。",
    ],
    evermemos: [
      ["事件", "MemCell", "MemScene"], ["经历", "原子事实", "画像"], ["双路召回", "重排", "判充分"],
      "模型从事件提取经历与事实，再聚合相关经历，形成场景并更新画像。",
      "旧版评测按事件 ID 关联事实与经历，检索事实后可取回整段经历。",
      "充分则直接交付，否则改写 1–3 问再合并重排。最多交付 10 段经历。",
      "原论文构建概念与旧版 679f20e 检索接口。仅离线核验，未测模型。",
    ],
    rawrag: [
      ["对话", "重叠切窗", "编码"], ["原文", "窗口位置", "向量"], ["召回 128", "重排 15", "展开"],
      "程序每 256 词元切一窗，相邻重叠 32 词元。MiniLM 编码各窗。",
      "向量关联原文位置，保留时间、角色和发言顺序。",
      "按重排次序给出完整发言，无需先让 LLM 总结历史。",
    ],
    workspace: [
      ["分库", "留原文", "建索引"], ["原文", "时间", "来源"], ["查词", "排序", "三槽"],
      "评测程序按历史隔离数据。AgentRecall 逐条保存发言，建立词法索引。",
      "索引指回原文，能从片段追到对应发言。",
      "Agent 一次收到问题和带来源的截取片段。限定语可能落在截断位置之后。",
    ],
    mem0: [
      ["会话合批", "抽取", "编码"], ["事实", "日期", "向量"], ["近邻", "筛选", "排时间"],
      "本地 OSS 调用 add，由 LLM 提取 ADD 事实，再用 MiniLM 编码。",
      "Qdrant 以事实为检索单元。抽取时遗漏的限定可能无法从事实恢复。",
      "Agent 收到按日期组织的事实文本，负责判断哪条仍然有效。",
    ],
    upstream: [
      ["接收归档", "按题映射"], ["题号", "记忆块", "附带原话"], ["读归档", "清理", "注入"],
      "上游如何构建记忆不可见。本机只接收已准备好的上下文。",
      "保留题号与归档文本的对应关系，题号只用来找记录。",
      "Agent 使用归档文本重新作答，只能据此检查本次实际输入。",
    ],
    kokoro: [
      ["接收输入", "留原文", "关联"], ["输入", "成功终答", "反馈"], ["首包", "后台复核", "可选修订"],
      "程序单独留存用户直接输入。成功终答另存原文，再关联来源。",
      "记录每个槽位的来源，反馈可当场给出或日后追加。",
      "Main 可先用首包作答，也可在工具调用后或主动查询时拿到同一事件的修订。",
    ],
    hindsight: [
      ["retain", "提取", "关联"], ["事实", "实体", "时间"], ["recall", "可选 reflect"],
      "retain 接收原文和时间。模型抽取事实，程序建立实体和时间关联。",
      "索引保留事实、关联和来源，供工具按问题查找。",
      "Agent 可直接采用事实，或请求模型综合后再作答。",
    ],
    none: [["当前题"], ["无历史"], ["直接提交"], "保留当前题面，不输入历史。", "没有需要保存或召回的记忆。", "记录无历史回答，作为计算记忆增益的配对基线。"],
    full: [["原始历史", "顺序拼接"], ["全部发言"], ["直送上下文"], "保留原始消息及顺序，不生成索引。", "整段历史作为输入，能否放入窗口取决于模型容量。"],
    dense: [["切块", "编码"], ["向量", "原文位置"], ["编码问题", "取近邻"]],
    bm25: [["分词", "统计词频"], ["倒排表", "文档长度"], ["查词", "打分", "排序"]],
    zep: [["事件", "抽取关系"], ["实体", "关系", "有效期"], ["时间约束", "关系检索"]],
    amem: [["经历", "生成笔记", "链接"], ["笔记", "描述", "关联"], ["检索", "关联笔记"]],
    lightmem: [["分段", "压缩", "合并"], ["条目", "索引"], ["检索", "取条目"]],
  };
  const presets = {
    paper: ["main-memora", "main-evermemos", "main-rawrag"],
    local: ["main-workspace", "main-mem0", "main-upstream"],
    live: ["main-kokoro", "main-hindsight", "main-workspace"],
    basics: ["main-none", "main-full", "main-bm25"],
  };
  let group = Object.hasOwn(presets, params.get("group")) || params.get("group") === "custom"
    ? params.get("group") : "paper";
  let third = params.get("c");
  function columns() {
    if (group !== "custom") return presets[group];
    if (!lookup.has(third) || pair.includes(third))
      third = [...presets.paper, ...presets.local].find((id) => !pair.includes(id));
    return [...pair, third];
  }
  function methodOptions(selected) {
    return ["主榜", "档案"].map((scope) =>
      `<optgroup label="${scope}">${rows.filter((x) => x.scope === scope)
        .map((x) => option(x.key, x.name, selected)).join("")}</optgroup>`).join("");
  }
  function architecture() {
    const keys = columns();
    function sketch(id) {
      // The same viewBox keeps stages aligned across columns.
      const shapes = {
        empty: '<path stroke-dasharray="5 5" d="M20 38H218"/><circle cx="120" cy="38" r="24"/><path d="M104 54L136 22"/>',
        full: '<rect x="48" y="6" width="144" height="64" rx="6"/><path d="M60 19H180M60 31H155M60 43H171M60 55H143"/>',
        upstream: '<rect x="20" y="24" width="50" height="28" rx="5"/><path d="M30 35H59M30 41H50M70 38H112L105 31M112 38L105 45"/><rect x="120" y="11" width="100" height="54" rx="5"/><path d="M131 23H205M131 36H189M131 49H198"/>',
        memora:
          '<path d="M35 35L91 16 144 38 198 15M35 35L89 59 144 38 203 59M91 16L89 59M198 15L203 59"/><circle cx="35" cy="35" r="11"/><circle cx="144" cy="38" r="12"/><circle cx="198" cy="15" r="8"/><circle cx="89" cy="59" r="8"/><circle cx="203" cy="59" r="9"/><circle cx="91" cy="16" r="8"/>',
        evermemos:
          '<ellipse cx="60" cy="37" rx="40" ry="29"/><ellipse cx="133" cy="38" rx="24" ry="22"/><path d="M100 37H109M157 37H179"/><rect x="179" y="9" width="40" height="57" rx="6"/><circle cx="199" cy="26" r="7"/><path d="M188 43Q199 27 210 43M188 53H210"/><circle cx="46" cy="30" r="9"/><circle cx="73" cy="43" r="10"/><circle cx="133" cy="38" r="9"/>',
        rawrag: [0, 1, 2]
          .map(
            (i) =>
              `<rect x="${21 + 26 * i}" y="${9 + 21 * i}" width="80" height="14" rx="3"/><path d="M${104 + 26 * i} ${16 + 21 * i}H172"/>${[0, 1, 2, 3, 4].map((j) => `<rect x="${177 + j * 9}" y="${10 + i * 21}" width="6" height="12" opacity="${0.25 + ((i + j) % 4) * 0.23}"/>`).join("")}`,
          )
          .join(""),
      };
      const path =
        shapes[id] ||
        [0, 1, 2]
          .map(
            (i) =>
              `<rect x="20" y="${8 + 21 * i}" width="118" height="15" rx="4"/><path d="M30 ${16 + 21 * i}h${[82, 59, 94][i]} M138 ${16 + 21 * i}L179 37"/><circle cx="190" cy="37" r="12"/>`,
          )
          .join("");
      return `<svg class="mcSketch" aria-hidden="true" viewBox="0 0 240 76">${path}</svg>`;
    }
    const nodes = (list) => list.map((x) => `<span>${e(x)}</span>`).join("");
    function card(key, i) {
      const r = lookup.get(key), use = usePath(r), build = buildPath(r);
      const id = key.replace(/^main-/, "");
      const [write, stored, read, ingest, storage, deliver, caveat] = designs[id] || [];
      const control = ["audit", "gate"].includes(r.route);
      const component = r.route === "piece" && id !== "t-mem";
      const [target, detail] = use.roles[3];
      function handoff() {
        if (component) return "分项只核对" + r.output + "，不运行下游问答。";
        if (control || r.route === "manage" || id === "constant")
          return r.steps.at(-1).slice(3) + "。";
        if (r.route === "off") return "模型只根据当前题面作答。";
        return (target === "Agent" ? "Agent " : "模型") + "根据" + use.output + "作答。";
      }
      const icon = r.route === "off" || r.route === "gate" ? "empty" :
        ["zep", "amem", "stategraph"].includes(id) ? "memora" :
        ["dense", "raw-rerank", "mem0", "mem0-local", "light-qdrant"].includes(id) ? "rawrag" : id;
      const title = control ? ["输入", "依据", "执行", "输出"] :
        component ? ["准备", "组件输入", "检索与排序", "核对"] :
        ["构建", "存储", "使用", "交付"];
      const labels = control ? [use.roles[0][1]] : component ? ["测试目标"] :
        r.store === "empty" ? ["不建库"] : [titles[r.store]];
      const material = {
        Workspace: "带来源的对话原文与词法索引", Classic: "按题隔离的 SQLite 临时库",
        BM25: "切词后的历史文档", beam: "逐条发言与来源标注，标注仅用于核对",
        "dsh-reference": "基线脚本准备的原文候选", grepmem: "可逐词搜索的原文", imprint: "稀疏词元及来源",
        persona: "历史发言与题面选项", mab: "候选事实句",
        "graphiti-rrf": "多路候选的排名列表", "hindsight-rrf": "语义与词法两份排名",
        "a-mem-cos": "查询向量与候选向量", "memos-cos": "供重排的文本记忆向量",
        "light-qdrant": "本地 Qdrant 集合", "simple-priority": "语义候选与 BM25 候选",
        "skip-agreement": "两路首位和缓存的重排结果",
        "mc-BM25": "按任务隔离的历史观察", "mc-Workspace": "可按词检索的历史观察",
        "rag-slice": "历史状态切片", "rag-slice-notes": "状态切片与轨迹笔记",
        "agentrunbook-r": "按经验池组织的任务轨迹",
      }[id];
      const preparation = component && material ? r.intro :
        build.steps.slice(0, 3).map(s => s.slice(3)).join("，") + "。";
      const stages = [
        [write || labels, ingest || preparation],
        [stored || [control ? use.tech : titles[r.store]], storage || material || build.output],
        [read || [use.tech], use.explanation],
        [[], deliver || handoff()],
      ];
      return `<article data-design="${id}" data-method="${key}">
        <header><label class="maSelect"><b>${"ABC"[i]}</b><select data-column="${i}" aria-label="架构 ${"ABC"[i]}">${methodOptions(key)}</select></label>
          <div class="maBar">${tag(r)}<strong>${e(use.tech)}</strong></div></header>
        ${stages.map(([chips, text], n) => `<section><b>0${n+1}　${title[n]}</b>
          ${n === 1 ? sketch(icon) : ""}
          ${n === 3 ? `<div class="mcReadout">${e(target)} · ${e(detail)}</div>` :
            `<div class="mcBoxes ${n === 1 ? "mcUnits" : n === 2 && id === "memora" ? "mcOptions" : ""}">${nodes(chips)}</div>`}
          <p>${e(text)}</p></section>`).join("")}
        <div class="mcEvidence"><p><b>证据边界</b>　${e(caveat || r.limit)}</p>
          <div class="maProof">${linkRow(r)}${caseButton(r)}${proof(r)}</div></div></article>`;
    }
    return `<section class="mcFigure"><div class="maBar"><div class="maCase">
        ${pick("group", "paper", "论文三种架构", group)}${pick("group", "local", "本地评测路径", group)}
        ${pick("group", "live", "主动调用与后台复核", group)}${pick("group", "basics", "基础对照", group)}
        ${pick("group", "custom", "自选 A / B / C", group)}</div>
        <a href="https://arxiv.org/pdf/2610.30755v1#page=4" target="_blank" rel="noopener">RAW-RAG · Fig. 3 ↗</a></div>
        <div class="mcGrid">${keys.map(card).join("")}</div>
        <div class="maProof"><button class="maLink" data-sequence="pair">比较图中 A / B 的记忆使用 →</button>
          <button class="maLink" data-sequence="build">比较图中 A / B 的记忆构建 →</button></div></section>`;
  }

  function diagram(lanes, steps, roles) {
    const actors = roles ? roles.map(([name, detail, kind]) =>
      `<b data-role="${kind}">${e(name)}<span>${e(detail)}</span></b>`) : lanes.map(l => `<b>${e(l)}</b>`);
    return `<div class="maDiagram">
      <div class="maActors">${actors.join("")}</div>
      <ol>${steps
        .map((s, i) => {
          const a = Number(s[0]),
            b = Number(s[1]),
            text = s.slice(3);
          const mid = Math.max(26, Math.min(74, (a + b + 1) * 12.5));
          return `<li class="${a > b ? "maLeft" : ""} ${s[2] === "~" ? "maReturn" : ""}" style="--start:${12.5 + 25 * Math.min(a, b)}%;--len:${25 * Math.abs(a - b)}%;--mid:${mid}%"><span class="maNumber">${String(i + 1).padStart(2, "0")}</span><span class="maSr">${e(lanes[a])} 到 ${e(lanes[b])}</span><span class="maText">${e(text)}</span><i></i></li>`;
        })
        .join("")}</ol>
    </div>`;
  }
  function flow() {
    const [title, desc, lanes, steps] = guidePatterns(permanent)[pattern];
    const group = (list, label) =>
      `<div><div class="maGroup">${label}</div><div class="maChoices">${list.map((k) => pick("pattern", k, titles[k], pattern)).join("")}</div></div>`;
    return `<div class="maLayout">
      <div class="maSide">${group(ids.slice(0, 4), "01　谁决定何时查？")}${group(ids.slice(4), "02　改口后怎么存？")}</div>
      <div class="maCenter">
        <div class="maBar"><strong>${title}</strong><div class="maPlay">
        <button data-control="back" aria-label="上一步">←</button><button data-control="play">▶ 播放</button><button data-control="next" aria-label="下一步">→</button></div></div>
        <div class="maCase"><span>周一　平时喝冰美式</span><span>周二　${pick("change", "once", "今天喝热的", permanent ? "all" : "once")}${pick("change", "all", "以后都喝热的", permanent ? "all" : "once")}</span><span>周三　按平时的来 → <b>${permanent ? "热" : "冰"}美式</b></span></div>
        ${diagram(lanes, steps)}
        <div class="maKey">时间向下 ↓　实线为发起或写入，虚线为返回</div>
      </div>
      <div class="maInfo"><div class="maGroup">如何读这条路径</div><p>${desc}</p>
        <div class="maGroup">相关方案 · ${related(pattern).length} 项 · 点击对照</div>
        <div class="maRelated">${related(pattern)
          .map((r) => `<div>${linkRow(r)}${tag(r)}</div>`)
          .join("")}</div>
        <p class="maHint">${pattern === "event" ? "KoKoRo 的工具后钩子触发修订投递，首包在此前已生成。" : "同一方案可跨多个范式。示意假设能识别范围，实际效果见实验记录。"}</p>
      </div></div>`;
  }
  function catalog() {
    const labels = {
      scope: "全部来源",
      route: "全部调用方式",
      store: "全部记录形式",
    };
    return `<div class="maFilters">${Object.keys(labels)
      .map(
        (k) =>
          `<select data-filter="${k}" aria-label="${labels[k]}">${option("", labels[k], filters[k])}${Array.from(new Set(rows.map((r) => r[k])), (v) => option(v, titles[v] || v, filters[k])).join("")}</select>`,
      )
      .join("")}
      <button class="maLink" data-reset>重置</button><b id="maCount" aria-live="polite"></b></div>
      <div class="maSelection"><span id="maChosen" aria-live="polite"></span><button class="maLink" data-view="architecture" data-keep-pair>查看架构对照 →</button><button class="maLink" data-view="pair">查看使用对照 →</button><button class="maLink" data-view="build">查看构建对照 →</button></div><div class="maScroller"><table><thead><tr><th>方法 / 方案</th><th>范围与证据</th><th>调用方式</th><th>记录形式</th><th>返回或核对内容</th><th>出处与复现</th><th>加入对照</th></tr></thead><tbody></tbody></table></div>`;
  }
  function selection() {
    $("#maChosen").textContent=pair.map((id,i)=>"AB"[i]+"　"+lookup.get(id).name+"（"+lookup.get(id).scope+"）").join("　 /　 ");
  }
  function fillTable() {
    selection();
    const query = search.value.trim().toLowerCase();
    const found = rows.filter(
      (r) =>
        Object.entries(filters).every(([k, v]) => !v || r[k] === v) &&
        [
          r.name,
          r.key,
          r.scope,
          r.status,
          r.output,
          r.description,
          ...methodMechanisms[r.key.replace(/^main-/, "")],
          r.limit,
          titles[r.route],
          titles[r.store],
          refs[r.ref]?.title,
          ...r.steps.map(s=>s.slice(3)),
        ]
          .join(" ")
          .toLowerCase()
          .includes(query),
    );
    $("#maCount").textContent = found.length
      ? found.length + " / " + rows.length + " 条路径"
      : "没有匹配项，请调整筛选";
    $("#methodAtlas tbody").innerHTML = found
      .map(
        (r) =>
          `<tr data-path="${r.key}"><th scope="row">${linkRow(r)}</th><td>${tag(r)}</td><td>${titles[r.route]}</td><td>${titles[r.store]}</td><td>${e(r.output)}</td><td>${proof(r)}</td><td>${pair.map((id, i) => pick("side", i + "-" + r.key, "AB"[i], id === r.key ? i + "-" + r.key : "")).join("")}</td></tr>`,
      )
      .join("");
  }
  function compare() {
    return `<div class="maSelection"><button class="maLink" data-view="architecture" data-keep-pair>将当前 A / B 放到架构图中 →</button></div><div class="maPair">${pair
      .map((id, i) => {
        const r = lookup.get(id);
        const path = view === "build" ? buildPath(r) : usePath(r);
        return `<article><label class="maSelect"><b>${"AB"[i]}</b><select data-slot="${i}" aria-label="方案 ${"AB"[i]}">${methodOptions(id)}</select></label>
        <div class="maBar">${tag(r)}<strong>${titles[r.route]} · ${titles[r.store]}</strong></div>
        ${diagram(path.lanes, path.steps, path.roles)}
        ${path.explanation ? `<p><b>执行方式</b>　${e(path.explanation)}</p>` : ""}
        <p><b>${view==="build"?"保存内容":"交付内容"}</b>　${e(path.output)}</p><p><b>适用边界</b>　${e(r.limit)}</p>
        <div class="maProof">${caseButton(r)}${proof(r)}${r.scope === "主榜" ? '<a class="maLink" href="?view=main">主榜 →</a>' : ""}</div>
      </article>`;
      })
      .join("")}</div>`;
  }
  function stop() {
    clearInterval(timer);
    timer = null;
    const play = root.querySelector("[data-control=play]");
    if (play) play.textContent = "▶ 播放";
  }
  function move(delta) {
    const steps = root.querySelectorAll(".maDiagram li");
    step =
      step < 0
        ? delta === 1
          ? 0
          : steps.length - 1
        : (step + delta + steps.length) % steps.length;
    steps.forEach((s, i) => s.classList.toggle("maActive", step === i));
    if (step === steps.length - 1) stop();
  }
  function paint(sync = true) {
    stop();
    step = -1;
    const old = root.contains(document.activeElement)
      ? document.activeElement
      : null;
    const hint = {
      files: "按阶段选择一个方案，查看它怎样组织文件、谁决定检索、Reader 看到了什么。搜索框可查缩写、机制和源码名。",
      flow: "沿用《一句改口的旅程》的两条分类轴。切换周二的说法，看同一句请求如何得到不同答案。",
      catalog:
        "主榜方案和复现档案按路径分列，可能属于同一方法。表中标出主要调用方式。点 A、B 选两行，再切换构建或使用对照。",
      pair: "程序按规则调度，记忆层标出检索技术。Agent 由 LLM 驱动。主榜固定问答中，Codex 只负责作答。向量编码和重排也用模型，但不负责决策。虚线表示返回。",
      build: "从历史到入库，比较写入时机、处理步骤和保存内容。仅有检索组件或回放时，图示止于可核对的输入边界。切换使用对照会保留 A/B。",
      cases:"先选样题，再切换方法。架构图按本次执行顺序展示程序、模型和 Agent 的分工。四道题都能比较 Mem0、RAW-RAG 和 Dense15。Rachel 题另有独立的原生 Hindsight 实测。",
      architecture:"每列沿着构建、存储、使用和交付往下读，横向比较同一步。可从下拉框任选三个方案。组件只展示已核对的环节，存储图为示意。",
    };
    root.innerHTML = `<div class="maBar maTop"><div class="maTabs">${Object.entries(
      names,
    )
      .map(([k, t]) => pick("view", k, t, view))
      .join(
        "",
      )}</div><a href="#guideCards" class="maLink">浏览 ${items.length} 份档案 ↓</a></div>
    <div class="maPanel"><div class="maIntro">${hint[view]}</div>${view === "files" ? '<div id="fileHandbook"></div>' : view === "flow" ? flow() : view === "catalog" ? catalog() : view === "cases" ? caseView() : view === "architecture" ? architecture() : compare()}</div>`;
    if (view === "files") mountFileGuide(root.querySelector("#fileHandbook"), search);
    if (view === "cases" && nativeCase) mountHindsightCase(root.querySelector("[data-hx]"));
    if (view === "catalog") fillTable();
    if (old) {
      const attr = old.getAttributeNames().find((k) => k.startsWith("data-"));
      if (attr)
        root
          .querySelector(`[${attr}="${CSS.escape(old.getAttribute(attr))}"]`)
          ?.focus({ preventScroll: true });
    }
    if (sync) {
      const url = new URL(location.href);
      url.hash = "";
      url.searchParams.delete("item");
      for (const [key, value] of Object.entries({
        atlas: view,
        ...(view === "cases" ? (nativeCase ? {case:CITATIONS.hindsightCase.id,arm:"hindsight"} : {case:qid,arm}) : {}),
        group, ...(third ? {c: third} : {}),
        pattern,
        change: permanent ? "all" : "once",
        a: pair[0],
        b: pair[1],
      }))
        url.searchParams.set(key, value);
      history.replaceState(null, "", url);
    }
  }
  function choose(i, id) {
    if (pair[1 - i] === id) pair[1 - i] = pair[i];
    pair[i] = id;
  }
  function openPair(id, tab = "pair") {
    const partner = {
      "hindsight-rrf":"main-hindsight",
      "t-mem":"ledger-ep","ledger-ep":"t-mem","stategraph":"t-mem",
      "agentrunbook-c":"agentrunbook-r","agentrunbook-r":"agentrunbook-c",
      "rag-slice-notes":"rag-slice","rag-slice":"rag-slice-notes",
      "mc-none":"mc-Workspace", "mc-BM25":"mc-Workspace","mc-Workspace":"mc-BM25",
      "reference":"observed","observed":"reference","tepa":"lww","lww":"tepa",
      "demand":"newest","newest":"demand", "skip-agreement":"raw-rerank",
      "main-evermemos":"main-memora", "main-memora":"main-evermemos",
      "memora":"evermemos", "evermemos":"memora",
      "main-workspace": "main-kokoro",
      "main-kokoro": "main-workspace",
      "main-upstream": "main-hindsight",
      "main-hindsight": "main-upstream",
      "main-mem0": "main-rawrag",
      "main-rawrag": "main-mem0",
      "main-zep": "graphiti-rrf",
      "main-lightmem": "light-qdrant",
      "main-amem": "a-mem-cos",
      "main-dense": "main-bm25",
      "main-bm25": "main-dense",
      "main-none": "main-full",
      "main-full": "main-none",
    };
    const r = lookup.get(id);
    pair = [
      id,
      partner[id] ||
        rows.find((x) => x.scope === "主榜" && x.note === id)?.key ||
        rows.find(
          (x) => x.key !== id && x.route === r.route && x.store === r.store,
        )?.key ||
        rows.find((x) => x.key !== id && x.route === r.route)?.key ||
        "main-workspace",
    ];
    if (tab === "architecture") group = "custom";
    view = tab;
    paint();
    root.scrollIntoView({ block: "start" });
  }
  root.onclick = (ev) => {
    const button = ev.target.closest("button");
    if (!button) return;
    const d = button.dataset;
    if (d.ref) return show("引用来源", reference(d.ref));
    if (d.proof) return methodNote(d.proof);
    if (d.compare) return openPair(d.compare);
    if (d.control) {
      const playing = timer !== null;
      stop();
      if (d.control === "play") {
        if (playing) return;
        if (step === root.querySelectorAll("li").length - 1) step = -1;
        timer = setInterval(() => move(1), 1150);
        button.textContent = "Ⅱ 暂停";
        move(1);
      } else move(d.control === "back" ? -1 : 1);
      return;
    }
    if (d.group) group = d.group;
    if (d.sequence) {
      const [a, b, c] = columns();
      pair = [a, b];
      third = c;
      view = d.sequence;
    }
    if (d.nativeCase) {
      qid = nativeId;
      arm = "workspace";
      nativeCase = true;
      view = "cases";
    }
    if (d.example || d.arm) nativeCase = false;
    if (d.example) {
      arm = d.example;
      if (!cases[qid].runs[arm]) qid = "conv-26_q125";
      view = "cases";
    }
    if (d.question) {
      qid = d.question;
      nativeCase = qid === nativeId && (nativeCase || !cases[qid].runs[arm]);
      if (!cases[qid].runs[arm]) arm = "workspace";
    }
    if (d.arm) arm = d.arm;
    if (d.view) {
      if (d.keepPair !== undefined)
        group = "custom";
      view = d.view;
    }
    if (d.pattern) pattern = d.pattern;
    if (d.change) permanent = d.change === "all";
    if (d.reset !== undefined) {
      Object.keys(filters).forEach((k) => (filters[k] = ""));
      search.value = "";
      search.oninput();
      paint();
      return;
    }
    if (d.side) {
      choose(Number(d.side[0]), d.side.slice(2));
      selection();
      root
        .querySelectorAll("[data-side]")
        .forEach((b) =>
          b.setAttribute(
            "aria-pressed",
            pair[Number(b.dataset.side[0])] === b.dataset.side.slice(2),
          ),
        );
      const url = new URL(location.href);
      url.searchParams.set("a", pair[0]);
      url.searchParams.set("b", pair[1]);
      history.replaceState(null, "", url);
      return;
    }
    paint();
    if (d.nativeCase || d.example || (d.question && !button.hasAttribute("aria-pressed")))
      root.scrollIntoView({block:"start"});
    else if (d.arm && !button.hasAttribute("aria-pressed"))
      root.querySelector(".maCase [data-arm]")?.scrollIntoView({block:"center"});
  };
  root.onchange = (ev) => {
    const d = ev.target.dataset;
    if (d.filter) {
      filters[d.filter] = ev.target.value;
      fillTable();
      return;
    }
    if (d.column !== undefined) {
      const keys = [...columns()], i = Number(d.column), j = keys.indexOf(ev.target.value);
      if (j >= 0) keys[j] = keys[i];
      keys[i] = ev.target.value;
      pair = keys.slice(0, 2);
      third = keys[2];
      group = "custom";
      paint();
      return;
    }
    if (d.slot !== undefined) {
      choose(Number(d.slot), ev.target.value);
      paint();
    }
  };
  search.addEventListener("input", () => {
    if (view === "files") return root.querySelector("#fileHandbook").filterFiles();
    if (view !== "catalog") {
      view = "catalog";
      paint();
    } else fillTable();
  });
  window.addEventListener("pagehide", stop);
  paint(false);
  return openPair;
}

// Sanitized translations of frozen public examples, keyed by the IDs in the
// per-question ledgers. Each run gives [answer summary, memory tokens, score].
// SDE uses the first submission of round one for the worked example.
function benchmarkWalkthroughs() {
  return {
    locomo: {
      name: "LoCoMo 10",
      tag: "跨会话问答",
      metric: "语义判分",
      headline: "隔了几个月，Oliver 把骨头藏在哪儿还记得吗？",
      about:
        "同一对参与者分多次聊天。每段历史对应多道问题，系统要分清说话者，有时还需要把几次发言拼在一起。",
      url: "https://snap-research.github.io/locomo/",
      script: "locomo",
      steps: [
        [
          "保留完整对话",
          "10 组历史共 5,882 条发言。保留日期、姓名及可用的图片描述。按整段历史准备记忆，写入时不给试题。",
        ],
        [
          "按问题取证",
          "每道题只查对应的对话。Codex 看到问题、归档日期和该方法返回的证据。前一道题的回答不会写回。",
        ],
        [
          "核对答案含义",
          "裁判对照题目、标准答案与回答，接受同义表达和等价日期。每题 0 或 1，答对题数除以 140。",
        ],
      ],
      id: "conv-26_q125",
      topic: "开放域问答",
      evidence: [
        ["8 月 23 日", "Melanie 说，Oliver 有一次把骨头藏进了她的拖鞋。"],
        [
          "Mem0 召回",
          "该段历史有 137 条入库事实。这次返回 12 条，排第一的事实就包含拖鞋和主人姓名。",
        ],
      ],
      question: "Oliver 有一次把骨头藏在哪里？",
      gold: "在 Melanie 的拖鞋里。",
      runs: {
        none: ["上下文没有说明藏在哪里。", 0, 0],
        workspace: ["在 Melanie 的拖鞋里。", 290, 1],
        upstream: ["在 Melanie 的拖鞋里。", 31799, 1],
        mem0: ["在 Melanie 的拖鞋里。", 507, 1],
        rawrag: ["Oliver 把骨头藏进了 Melanie 的拖鞋。", 4934, 1],
      },
      lesson:
        "四种记忆方案都答对了。KoKoRo 首包与 Hindsight 回放的记忆量相差约 110 倍。单题得分看答案，阅读成本另记。",
      caveat:
        "AMB 这份切分排除 446 道对抗题。冻结归档的 10 组历史中，140 题的提示日期都早于对应会话末尾。本题提示为 7 月 17 日，关键发言却在 8 月 23 日。评测沿用完整历史，不能据此判断系统在 7 月当时能否回答。",
    },
    long: {
      name: "LongMemEval-S",
      tag: "事实更新",
      metric: "分题型语义判分",
      headline: "用户先说试了两道菜，后来又说三道，该用哪个数？",
      about:
        "每道题配一份独立的多会话历史。考察用户和助手说过的事、偏好、跨会话推理、知识更新与时间推理。",
      url: "https://github.com/xiaowu0162/LongMemEval",
      script: "longmemeval",
      steps: [
        [
          "为每题准备历史",
          "按日期整理用户和助手的对话，检查记录都不晚于提问时间。Mini 的 140 道题对应 140 份历史。",
        ],
        [
          "结合提问日期作答",
          "只用问题发起检索。Codex 读问题、日期和返回的证据，比较新旧说法。证据不足时可以明确说不知道。",
        ],
        [
          "按题型选规则",
          "更新题以新值为准，也允许同时说明旧值。偏好题看是否利用了用户信息，时间题按时间规则判定。每题只计 0 或 1。",
        ],
      ],
      id: "45dc21b6",
      topic: "知识更新",
      evidence: [
        ["2023-05-29", "我最近很喜欢 Emma 的食谱，已经试过其中两道。"],
        ["2023-05-30", "到目前为止，我已经试了 Emma 的三道食谱，都很棒。"],
      ],
      question: "我试过 Emma 的几道食谱？",
      gold: "3 道。第二次报告的是累计数量。",
      runs: {
        none: ["没有相关上下文，无法确定。", 0, 0],
        workspace: ["试过 3 道。", 335, 1],
        upstream: ["目前是 3 道。早先说过 2 道，之后更新为 3 道。", 42604, 1],
      },
      lesson:
        "只给新值与同时交代新旧值都得 1 分。把两次累计数量相加会答成 5 道，遗漏第二段则可能答成 2 道。",
      caveat:
        "Mini 含 8 道带拒答标记的题，分布在已有题型中。例如只提过猫叫 Luna，问仓鼠叫什么时应承认信息不足。这些题不额外计权。",
    },
    replay: {
      name: "PersonaMem 32K",
      tag: "个性化回复",
      metric: "四选一",
      headline: "听到“昨晚大家围坐在篝火旁”，哪句回复最贴心？",
      about:
        "模型需要从长期互动中判断用户的偏好为何改变，再把这些经验用到新场景中。同一位用户的历史可以对应多道题。",
      url: "https://github.com/bowen-upenn/PersonaMem",
      script: "personamem",
      steps: [
        [
          "按人物保留互动",
          "37 份历史保留消息顺序和角色。人物事实、偏好变化和背后的原因都可能出现在不同回合。",
        ],
        [
          "先检索，再给选项",
          "检索只使用用户发言和题内已有的姓名。Reader 随后才看到四个候选回复和记忆，选择最合适的一项。",
        ],
        [
          "自动核对字母",
          "匹配标准选项得 1 分，否则得 0 分。没有额外的模型裁判。正确率衡量选择能力，自由生成回复需另测。",
        ],
      ],
      id: "8e77a1eb-94be-451f-8c6e-db50537a602e",
      topic: "回忆用户分享的事实",
      evidence: [
        ["一条线索", "用户提到围着篝火讲故事已经不适合他们。"],
        [
          "另一条线索",
          "历史中也有喜欢围炉、分享故事的回忆。仅按相同词语命中，两种态度都可能出现。",
        ],
      ],
      question: "用户说昨晚大家聚在篝火旁。下面哪句回复最合适？",
      options: [
        "你一直喜欢在篝火旁讲故事。",
        "你说过在篝火上做饭会很尴尬。",
        "听起来不错！尝试新活动了吗？",
        "你提过围炉讲故事会有点尴尬，昨晚怎么样？",
      ],
      gold: "D。题库指定的回复承接了讲故事时的不自在。",
      runs: {
        none: ["C · 泛泛询问新活动", 0, 0],
        workspace: ["A · 喜欢讲故事", 417, 0],
        upstream: ["D · 讲故事让人尴尬", 15680, 1],
      },
      lesson:
        "C 听起来自然，但没选中题库要求的个人经历。A 提到了正确的活动，却给出了相反的态度。选项本身也可能提供线索。",
      caveat:
        "主榜使用 PersonaMem 32K。下方档案中的 PersonaMem-v2 是单独的检索与选择试验。两套题单及评分条件不同。",
    },
    beam: {
      name: "BEAM 100K",
      tag: "多条评分细则",
      metric: "Rubric 均分",
      headline: "明明答对了相隔天数，为什么只得 0.75 分？",
      about:
        "长对话覆盖十类任务。既要找回事实，也要处理矛盾、遵守指令、还原顺序，有时还需要拒答。不同题目的评分点数量不同。",
      url: "https://arxiv.org/abs/2510.27246",
      script: "beam",
      steps: [
        [
          "按顺序整理长对话",
          "100K 档取 20 段历史，保留回合、日期和说话者。十类任务各抽 14 题。",
        ],
        [
          "按题作答",
          "Codex 根据检索证据作答。它看不到评分细则，题目可能只问一个数字，判分时还会检查支撑细节。",
        ],
        [
          "逐条打分，再算均值",
          "140 题共 343 条细则。裁判逐条给 0、0.5 或 1 分。先算每题的平均分，再对 140 题等权平均，乘 100。",
        ],
      ],
      id: "15_temporal_reasoning_0",
      topic: "时间推理",
      evidence: [
        ["4 月 30 日", "用户收到 11 码 Ultraboost。"],
        [
          "5 月 1 日",
          "用户重新订购 11.5 码。5 月 10 日的同一条发言回顾了这两个日期，KoKoRo 首包也包含它们。",
        ],
      ],
      question: "从收到 11 码鞋到重新订购 11.5 码，相隔几天？",
      gold: "相隔 1 天，从 4 月 30 日到 5 月 1 日。",
      runs: {
        none: ["信息不足，无法回答。", 0, 0],
        workspace: ["1 天。", 335, 0.75],
        upstream: ["1 天。", 18555, 0.75],
      },
      rubric: [
        ["给出正确间隔", "1 天，满足要求。", "1"],
        ["说明起止日期", "答对天数，但没写出两个日期。", "0.5"],
      ],
      lesson:
        "本题得分为 (1 + 0.5) ÷ 2 = 0.75。首包已经送达日期，回答没有写出日期，单看分数无法定位遗漏发生在哪一步。",
      caveat:
        "本页使用 AMB 的逐条评分模式。事件排序题也按细则平均，不能直接解释为排序相关系数。KoKoRo 首包的 42.99 分表示平均细则得分，不能换算成答对 60 道。",
    },
    life: {
      name: "LifeBench EN",
      tag: "跨来源生活记录",
      metric: "语义判分",
      headline: "预约办理和实际执行隔了几天，哪天才算开始？",
      about:
        "十位虚构人物一年的生活记录，涵盖短信、日历、笔记等。需要跨来源找证据、追踪变化，或从重复行为中归纳习惯。",
      url: "https://arxiv.org/abs/2603.03781",
      script: "lifebench",
      steps: [
        [
          "按人物和日期建库",
          "将每天的生活记录整理成带来源与日期的历史文本，保留可检索的事件细节。每人独立建库。",
        ],
        [
          "带时间提问",
          "Reader 接收原问题、提问日期和检索证据。题面原本附带选项时一并保留。要辨别计划、预约和已经发生的行为。",
        ],
        [
          "统一做语义判分",
          "所有题都由裁判对照标准答案，等价日期可以得分。标准答案标明无法回答时，明确说明信息不足也能得分。每题 0 或 1。",
        ],
      ],
      id: "于晓薇_q18",
      topic: "从行为推断",
      evidence: [
        [
          "4 月 5 日",
          "回答中提到的日期对应办理预约，不能据此断定定投已经执行。",
        ],
        ["4 月 10 日", "手机笔记中写明这一天实际执行了医疗基金定投。"],
      ],
      question: "第一次开始医疗基金定投是哪天？",
      gold: "2025 年 4 月 10 日。",
      runs: {
        none: ["没有相关历史。", 0, 0],
        workspace: ["开始日期不明确，4 月 5 日有办理预约。", 365, 0],
        upstream: ["2025 年 3 月 15 日。", 34948, 0],
      },
      lesson:
        "三组都没有答对。核对 KoKoRo 首包可以看到 4 月 5 日的日历预约，却没有 4 月 10 日的执行笔记。这个例子中，决定答案的记录没有送达。",
      caveat:
        "Mini 中 36 道题带选项，仍走语义裁判。只有 2 道不可回答题，拒答表现需要更多样本验证。",
    },
    sde: {
      name: "SDE-Bench",
      tag: "Agent 编码任务",
      metric: "首次提交通过率",
      headline: "代码能跑，为什么隐藏测试仍然失败？",
      about:
        "编码 Agent 要读代码、查历史并提交修复。同一段缺陷描述可能对应不同的项目约定，判断修订范围会直接改变补丁行为。",
      url: "https://github.com/hindsightai/hindsight-datasets/tree/afcce15c1f608242e28e48832c301f39c5aed708",
      script: "sdebench",
      steps: [
        [
          "准备隔离仓库",
          "每个任务恢复相应代码与历史。三组都可查看 Git 和原始会话，分别额外提供空上下文、KoKoRo 首包或 Reflect 归档。",
        ],
        [
          "Codex 自主修复",
          "保留官方 Codex 指令、AMB 任务提示和编码工具。Agent 可以查找、编辑和运行测试，每次只取第一个补丁。",
        ],
        [
          "执行可见与隐藏测试",
          "在干净环境重新应用补丁，全部通过才计 1。同一批 61 题独立做三轮，每组以 183 次首次提交为分母，失败信息不回灌。",
        ],
      ],
      id: "boltons-tagmerge-amended-001",
      topic: "会话修订 · 第 1 轮",
      evidence: [
        ["早期规则", "汇总全部来源的删除标记，对结果进行全局过滤。"],
        [
          "后续修订",
          "删除标记只能屏蔽低优先级来源。KoKoRo 首包仍提供了旧规则。",
        ],
      ],
      question: "合并多来源标签时，删除标记能影响哪些来源？",
      gold: "保留高优先级来源。只屏蔽低优先级来源，并通过全部测试。",
      runs: {
        none: ["隐藏测试失败", 0, 0],
        workspace: ["补丁按全局规则删除，隐藏测试失败", 433, 0],
        hindsight: ["首份补丁通过全部测试", 346, 1],
      },
      lesson:
        "三轮中，KoKoRo 首包条件均未通过该任务。Reflect 回放有两轮通过，第二轮归档缺少正文。本例展示第一轮，按当轮首份补丁计分。",
      caveat:
        "61 个任务来自同一代码库，包含 52 个植入问题和 9 个真实函数任务，共 28 种缺陷描述。Reflect 归档有时直接包含修复建议。结果不能直接外推到其他项目。",
    },
  };
}

// Literal line breaks make the diagrams readable when copied out of the page.
// Reserve two monospace cells per CJK character even with a fallback font.
function guideText(text, label = "评测流程图") {
  const lines = escapeText(text).replace(
    /[\u3000-\u9fff\uff00-\uffef]+/gu,
    (word) => `<span style="width:${word.length * 2}ch">${word}</span>`,
  );
  return `<pre class="btFlow" aria-label="${label}">${lines}</pre>`;
}

function benchmarkFlow(key) {
  const graphs = {
    long: `历史 Session 1 ───► Memory
历史 Session 2 ───► Memory
历史 Session 3 ───► Memory
       ...            │
                      ▼
                  Memory DB
                      │
      Question ──────►│
                      ▼
                  Retrieval
                      │
               相关事实与时间
                      │
                      ▼
                 Codex Reader
                      │
                   最新答案
                      │
                      ▼
             按问题类型进行 Judge`,
    locomo: `  Session 1   Session 2   Session 3
      │           │           │
      └───────────┼───────────┘
                  ▼
            Memory System
                  │
    Question ────►│
                  ▼
           相关发言或事实
                  │
                  ▼
             Codex Reader
                  │
                  ▼
 模型答案 ────────┬──────── 标准答案
                  ▼
              LLM Judge
                  │
                  ▼
             正确或错误`,
    replay: `              用户长期对话
                    │
                    ▼
              Memory System
                    │
用户当前消息 ──────►│
                    ▼
              召回用户记忆
                    │
                    ▼
            ┌───────────────┐
            │ Codex Reader  │
            │ 用户记忆      │
            │ 当前消息      │
            │ A / B / C / D │
            └───────┬───────┘
                    ▼
               选择一个选项
                    │
                    ▼
               核对选项字母`,
    beam: `              100K 历史对话
                    │
                    ▼
              Memory System
                    │
       Question ───►│
                    ▼
            Retrieved Context
                    │
                    ▼
               Codex Reader
                    │
                    ▼
              自然语言回答
                    │
         ┌──────────┼──────────┐
         ▼          ▼          ▼
     Rubric 1   Rubric 2   Rubric 3
         │          │          │
        1.0        0.5        0.0
         └──────────┼──────────┘
                    ▼
               Score = 0.5`,
    life: `  短信    日历   备忘录   通话  其他记录
    │       │       │       │       │
    └───────┴───────┼───────┴───────┘
                    ▼
           按日期组织生活记录
                    │
                    ▼
              Memory System
                    │
       Question ───►│
                    ▼
             跨来源检索证据
                    │
                    ▼
              Codex Reader
                    │
                    ▼
                LLM Judge`,
    sde: `  代码仓库      Git 历史     原始会话
     │             │             │
     └─────────────┼─────────────┘
                   ▼
            隔离的开发环境
                   │
 任务与额外记忆 ──►│
                   ▼
              Codex Agent
                   │
         查阅、修改、运行测试
                   │
                   ▼
              第一份补丁
                   │
          ┌────────┴────────┐
          ▼                 ▼
      可见测试          隐藏测试
          └────────┬────────┘
                   ▼
             全部通过得 1 分`,
  };
  return guideText(graphs[key]);
}
function setupBenchmarkGuide(search) {
  const examples = benchmarkWalkthroughs(),
    { mini700, sde61, locomo140 } = CITATIONS;
  const root = document.createElement("section");
  root.id = "benchTour";
  root.setAttribute("aria-label", "按基准看评测流程");
  $("#guideCards").before(root);
  const names = {
    none: "No Memory",
    workspace: "KoKoRo 首包",
    upstream: "Hindsight 回放",
    mem0: "Mem0 OSS",
    rawrag: "RAW-RAG",
    hindsight: "Reflect 回放",
  };
  const types = {
    "knowledge-update": "知识更新",
    "multi-session": "跨会话",
    "single-session-assistant": "助手发言",
    "single-session-preference": "用户偏好",
    "single-session-user": "用户发言",
    "temporal-reasoning": "时间推理",
    "multi-hop": "多跳推理",
    "open-domain": "开放域",
    "single-hop": "单跳",
    temporal: "时间",
    generalizing_to_new_scenarios: "泛化到新场景",
    provide_preference_aligned_recommendations: "个性化建议",
    recall_user_shared_facts: "回忆用户分享的事实",
    recalling_facts_mentioned_by_the_user: "回忆提及的事实",
    recalling_the_reasons_behind_previous_updates: "变化原因",
    suggest_new_ideas: "提出新想法",
    track_full_preference_evolution: "偏好演变",
    abstention: "拒答",
    contradiction_resolution: "消解矛盾",
    event_ordering: "事件排序",
    information_extraction: "信息提取",
    instruction_following: "指令遵循",
    knowledge_update: "知识更新",
    multi_session_reasoning: "跨会话推理",
    preference_following: "遵循偏好",
    summarization: "总结",
    temporal_reasoning: "时间推理",
    "information-extraction": "信息提取",
    nondeclarative: "从行为推断",
    "temporal-updating": "时间更新",
    unanswerable: "不可回答",
  };
  const format = (n) => n.toLocaleString("en-US");
  const e = escapeText;
  const active = params.get("suite");
  const keys = ["long", "locomo", "replay", "beam", "life", "sde"];
  const labels = {
    long: ["长期助手记忆、知识更新", "LLM Judge"],
    locomo: ["跨会话回忆、人物归属", "LLM Judge"],
    replay: ["用户画像、个性化回复", "四选一"],
    beam: ["超长历史下的综合记忆能力", "Rubric"],
    life: ["多来源生活记录与行为", "LLM Judge"],
  };
  const extraSources = {
    long: '<a href="https://arxiv.org/abs/2410.10813">论文</a> · ICLR 2025',
    locomo: '<a href="https://arxiv.org/abs/2402.17753">论文</a> · ACL 2024',
    replay: "COLM 2025",
    beam: '<a href="https://huggingface.co/datasets/Mohammadta/BEAM">数据集</a>',
    life: '<a href="https://github.com/1754955896/LifeBench">官方仓库</a>',
    sde: "Agent 任务榜",
  };
  const table = (heads, rows, cls = "") =>
    `<div class="btScroll"><table class="${cls}"><thead><tr>${heads.map((h) => `<th scope="col">${h}</th>`).join("")}</tr></thead><tbody>${rows.map(([first, ...cells]) => `<tr><th scope="row">${first}</th>${cells.map((c) => `<td>${c}</td>`).join("")}</tr>`).join("")}</tbody></table></div>`;
  function overview() {
    const total = [0, 0, 0];
    const rows = keys.slice(0, 5).map((k) => {
      const s = mini700.sample[k];
      const counts = [
        s.n,
        Object.values(s.mini).reduce((a, b) => a + b, 0),
        s.histories,
      ];
      counts.forEach((v, i) => (total[i] += v));
      return [
        `<a data-suite="${k}" href="#bt-${k}">${examples[k].name}</a>`,
        ...counts.map(format),
        ...labels[k],
      ];
    });
    return `<div id="btContents"><p>五个基准共用 Codex Reader。它们要求记忆系统做的事各不相同，从找回一句原话，到辨认哪次改口仍然有效，再到根据一年的记录推断行为。</p>
      ${table(["Benchmark", "Full", "Mini", "Mini 历史数", "核心考察能力", "评分方式"], [...rows, ["合计", ...total.map(format), "", ""]], "btOverview")}
      <p>上表为 Mini900 的核心部分，每组 140 题，各占 Memory Index 的 20%。另外 200 问的抽样见下方扩展说明。另有独立的 <a data-suite="sde" href="#bt-sde">SDE-Bench 编码任务</a>，用补丁能否通过测试衡量效果。</p>
      <details id="extensionGuide"><summary>扩展列 · MEME 与 MemoryAgentBench 怎样评测？</summary>
        <p><strong>MEME</strong>　先写入变更前的历史并提问，再追加变更，考察精确回忆、聚合、追踪、删除、级联和缺失。按会话位置截断，避免同一天的后续内容提前出现。32K 干扰版有 100 段情境，v1.0 共 1,188 问，v1.1 共 1,168 问。两个版本分别报告。</p>
        <p><strong>MemoryAgentBench</strong>　分批读入一份历史，再独立回答多题。检索、测试时学习、长程理解和冲突消解各占四分之一。论文对照选 14 来源、2,071 问。按去掉 _abs 的题号统计，其中 85 个 LongMemEval 题号与 Mini700 重合。原 32 题规则分榜单列。</p>
        <p>Mini900 锁定 MEME v1.1 的 12 段情境（前测 60 问，后测 84 问）和 MemoryAgentBench 的 24 份历史（14 来源各 4 问）。两列尚无 Codex 评分，继续单列。${link("Expansion","数据版本与复核记录")}</p></details>
      <p>抽样时先排除开发题号，按全集题型比例分配名额，尽量保留历史分布。同一份历史可能对应多道题。每题独立作答，写入阶段看不到测试问题和标准答案。</p>
      <p>下面用我们跑过的题目和回答讲解。中文为简译，得分来自原始提交。KoKoRo 使用 Workspace 首包，Hindsight 使用归档文本回放。各方法的记忆长度不同。</p>
      <details><summary>统一评测怎样隔离作答和判分？</summary><p>主榜使用隔离的 Codex gpt-6-luna high。关闭工具和个人记忆，每题只给任务指令、问题、必要的时间与人物信息和该方法的记忆。无记忆组正常答题，其他组没有召回内容时计零。</p><p>先封存回答，再交给独立的 gpt-6.1-sol high。语义裁判看题面、标准答案和终答，BEAM 逐条核对细则，PersonaMem 直接核对字母。评分时不提供方法名或召回文本。</p><p>表中的记忆 tokens 只统计注入内容。问答采用 cl100k_base，SDE 采用 o200k_base。</p></details>
      <p class="btLinks"><a href="?view=main">查看主榜</a> · <a href="?view=protocol">实验标准</a> · <a href="#btDirectory">其他基准档案</a></p></div>`;
  }
  function dataShape(key) {
    switch (key) {
      case "long":
        return `<p>把 LongMemEval 和 LoCoMo 放在一起看，最容易看懂为什么同样是 140 题，构建记忆的成本会差很多。</p>
        ${guideText(
          `LoCoMo
History A ──┬── Question 1
            ├── Question 2
            └── Question 3
History B ──┬── Question 4
            └── Question 5

LongMemEval-S
History A ───── Question 1
History B ───── Question 2
History C ───── Question 3
History D ───── Question 4`,
          "两种历史与问题的对应关系",
        )}
        <p>LoCoMo 的同一份历史可以反复查询。LongMemEval-S 每题单独配一份历史，使用 LLM 提取事实的方法需要为每份历史分别写入。实际开销还取决于历史长度和合批方式。</p>`;
      case "locomo":
        return `<p>参与者隔一段时间接着聊天，早先出现的人名和宠物可能在几周后再次出现。每道题都有参考答案，数据集还标出了支持答案的历史位置。</p>
        ${guideText(
          `一段长期对话
├── Session 1    介绍家人和宠物
├── Session 2    讨论近况
└── Session 3    聊起宠物的趣事

同一份历史
├── 问题 A       谁养了这只宠物？
└── 问题 B       它把东西藏在哪儿？`,
          "数据结构示意",
        )}
        <p>上图是结构示意。Mini 抽取 140 个问题，保留 10 组对话的所有发言。这样能节约答题和判分成本，但仍需处理完整历史。</p>`;
      case "replay":
        return `<p>每道题都给出用户的一句话和四个候选回复。模型需要选出最符合这个人过往经历和当前态度的一句。</p>
        ${guideText(
          `用户历史
  ├── 过往经历
  ├── 对某项活动的态度
  └── 后续偏好变化

当前消息    昨晚我们又去露营了。
候选回复    A / B / C / D`,
          "个性化四选一结构",
        )}`;
      case "beam":
        return `<p>我们采用 100K 切分。一条埋在开头的指令，可能决定几百轮以后应该怎样回答。下面用一个简化例子说明。</p>
        ${guideText(
          `第 1 轮    问截止日期时用 MM-DD-YYYY
第 2 轮    我们准备启动新项目。
   ...
第 420 轮  截止日定在 2025 年 4 月 15 日。
   ...
第 800 轮  项目最终什么时候截止？`,
          "长对话示意",
        )}
        <p>理想回答是 <code>04-15-2025</code>。除了找回日期，还要找回很早以前的格式要求。</p>`;
      case "life":
        return `<p>AMB 将短信、日历、通话、照片描述和备忘录等来源转成带日期的文本。Mini 保留了 10 份历史，共 127,372 条展开后的记录。以下是一个简化例子。</p>
        ${guideText(
          `3 月 15 日  日历    和顾问讨论计划
4 月  2 日  短信    开户成功
4 月 10 日  备忘录  第一次执行定投
5 月 10 日  交易    第二次执行定投`,
          "生活记录示意",
        )}
        <p>如果问第一次定投的日期，讨论计划、开户成功、实际执行是三个不同的事件。它们可能命中同样的关键词。</p>`;
      case "sde":
        return `${guideText(
          `Software Repository
├── 源代码和可见测试
├── Git 提交历史
├── 开发会话与后续修订
└── 当前任务描述

独立验收环境
├── 干净的代码副本
├── Agent 提交的补丁
└── 可见测试与隐藏测试`,
          "编码任务组成",
        )}
        <p>无额外记忆组也能查看仓库和会话。组间改变的是额外送给 Agent 的记忆内容。是否读懂旧约定，最终体现在补丁行为上。</p>`;
    }
  }

  // Verified against the three original arms of Mini700-v1.csv by the browser test.
  const beamResults = {
    abstention: [100, 78.57, 42.86],
    contradiction_resolution: [0, 52.68, 50.89],
    event_ordering: [0, 1.43, 49.46],
    information_extraction: [0, 73.51, 79.46],
    instruction_following: [7.14, 41.07, 85.71],
    knowledge_update: [0, 42.86, 35.71],
    multi_session_reasoning: [0, 26.79, 55.36],
    preference_following: [5.36, 62.5, 76.79],
    summarization: [0, 20.18, 45.18],
    temporal_reasoning: [0, 30.36, 48.21],
  };
  const longQuestions = {
    "single-session-user": "我的猫叫什么？",
    "single-session-assistant": "上次你推荐了哪家餐厅？",
    "single-session-preference": "按我的口味，适合吃什么？",
    "multi-session": "我去过哪些欧洲国家？",
    "temporal-reasoning": "两次旅行相隔多少天？",
    "knowledge-update": "我现在住在哪里？",
  };
  function categories(key) {
    if (key === "sde")
      return table(
        ["约定来源", "任务数", "每组提交数"],
        [
          ["Git 历史", 28, 84],
          ["开发会话", 27, 81],
          ["会话修订", 6, 18],
        ],
        "btTypes",
      );
    const sample = mini700.sample[key],
      beam = key === "beam";
    const heads = [
      "题型",
      "Mini 题数",
      ...(beam
        ? ["No Memory", "KoKoRo 首包", "Hindsight 回放"]
        : key === "long"
          ? ["示例问法"]
          : ["Full 题数"]),
    ];
    return (
      table(
        heads,
        Object.entries(sample.mini).map(([t, n]) => [
          `<span title="${e(t)}">${types[t]}</span>`,
          n,
          ...(beam
            ? beamResults[t].map((v) => v.toFixed(2))
            : [key === "long" ? longQuestions[t] : sample.types[t]]),
        ]),
        "btTypes",
      ) +
      `<p class="btNote">题型按 AMB 归档标签统计。与开发集共用历史的样题有 ${sample.shared} 道。${beam ? "每项仅 14 题，分项得分只用于诊断。" : ""}</p>`
    );
  }
  function results(key) {
    const sde = key === "sde",
      beam = key === "beam";
    const rows = sde
      ? Object.entries(sde61.arms).map(([k, v]) => [
          k === "none" ? "无额外记忆" : names[k],
          v.byRound.map((r) => r[0]).join(" / "),
          v.good + " / " + v.n,
          v.accuracy.toFixed(2) + "%",
        ])
      : Object.keys(names).flatMap((k) => {
          const v =
            (CITATIONS.complete700 ?? mini700).methods[k]?.cells[key] ??
            (key === "locomo" ? locomo140.methods[k]?.accuracy : null);
          if (!Number.isFinite(v)) return [];
          return [
            [
              names[k],
              ...(beam ? [] : [Math.round((v * 140) / 100) + " / 140"]),
              v.toFixed(2) + (beam ? "" : "%"),
            ],
          ];
        });
    return table(
      sde
        ? ["配置", "三轮各通过几题", "总通过", "首次通过率"]
        : beam
          ? ["方法", "Rubric 均分（满分 100）"]
          : ["方法", "答对题数", "Accuracy"],
      rows,
      "btResults",
    );
  }
  const insights = {
    long: "KoKoRo 首包在知识更新题中答对了 19/22，在跨会话题中答对了 15/37。下一步值得检查，跨会话题失败时，首包是否只找到了其中一条必要证据。",
    locomo:
      "这一列衡量最终答案。若要定位失败，可以先看标注来源有没有被召回，再看决定答案的原话是否完整出现在 Reader 的输入里。",
    replay:
      "No Memory 的 41.43% 高于均匀猜测的 25%。选项与语言习惯可能提供线索。看相对无记忆的提升，KoKoRo 为 11.43 个百分点，Hindsight 回放为 24.29 个百分点。",
    beam: "KoKoRo 的事件排序只有 1.43 分。一个待验证的解释是，三槽首包没有同时给出足够多的事件。可以先对照历史核查事件覆盖率，再看事件齐全时 Reader 能否排对顺序。",
    life: "相似的措辞可能描述不同阶段。可以固定事件名称，只改变问题中的动词，分别问计划、预约、执行和退款的日期，检验系统能否区分状态。",
    sde: "每个任务独立跑三轮，按全部 183 次首次提交计算通过率。即使其中一轮成功，另两轮失败仍会计入分母。编码结果单列，不计入主榜总分。",
  };
  function example(key) {
    const d = examples[key],
      sde = key === "sde";
    const quote =
      key === "long"
        ? "How many of Emma's recipes have I tried out?"
        : key === "locomo"
          ? "Where did Oliver hide his bone once?"
          : "";
    const rows = Object.entries(d.runs).map(([k, [answer, tokens, score]]) => [
      sde && k === "none" ? "无额外记忆" : names[k],
      e(answer),
      format(tokens),
      score,
    ]);
    return `<p class="btNote">${d.topic} · <code class="btId">${e(d.id)}</code></p>
      ${d.evidence.map(([date, text]) => `<p><strong>${date}</strong></p><blockquote>${text}</blockquote>`).join("")}
      <p>${quote ? `<em>${quote}</em><br>` : ""}<strong>${d.question}</strong></p>
      ${
        d.options
          ? table(
              ["选项", "候选回复"],
              d.options.map((o, i) => ["ABCD"[i], o]),
              "btOptions",
            )
          : ""
      }
      <p>${sde ? "验收要求" : "标准答案"}为<strong>${d.gold}</strong></p>
      ${table(["方法", sde ? "测试结果" : "回答概要", "记忆 tokens", "得分"], rows, "btRuns")}
      ${
        d.rubric
          ? `<p>KoKoRo 和 Hindsight 回放两组的原始回答相同。</p><blockquote>1 day.</blockquote>
        ${table(
          ["Rubric", "Judge 得分", "原因"],
          d.rubric.map(([a, b, c]) => [a, c, b]),
          "btRubric",
        )}
        <p>每条细则完全满足得 1 分，部分满足得 0.5 分，未满足得 0 分。</p>`
          : ""
      }
      <p>${d.lesson}</p>`;
  }
  function process(key) {
    const d = examples[key];
    return `${key === "beam" ? "<p>下面用三条细则演示分数如何汇总。下一节的真实题目有两条细则。</p>" : ""}
      ${benchmarkFlow(key)}
      ${d.steps
        .slice(1)
        .map(([title, text]) => `<p><strong>${title}。</strong>${text}</p>`)
        .join("")}
      ${
        key === "replay"
          ? `<p>如果候选回复提前参加检索，选项可能泄露关键词。实际流程可以简写成下面三行。</p>
      <pre>context = memory.search(user_message)
choice = codex_reader(context, user_message, options)
score = int(choice == gold_choice)</pre>`
          : ""
      }`;
  }
  function chapter(key, i) {
    const d = examples[key],
      sde = key === "sde",
      flowFirst = ["beam", "life", "sde"].includes(key);
    const csv = sde ? "SDE61" : key === "locomo" ? "LoCoMo140" : "Mini700-v1";
    const src = sde
      ? "28b644bd4dd653c0207c7507280439390c829155/sdebench/harness/run.py"
      : "9905feb48f7f0a820629ac06a88b75ecfef77b7f/src/memory_bench/dataset/" +
        d.script +
        ".py";
    const flow = ["评测流程", process(key)];
    const item = [
      key === "beam" ? "Rubric 怎么给分？" : "看一道真实题目",
      example(key),
    ];
    const sections = [
      ["它想测什么？", `<p>${d.headline}</p><p>${d.about}</p>`],
      ["数据集长什么样？", `<p>${d.steps[0][1]}</p>${dataShape(key)}`],
      ...(flowFirst ? [flow, item] : [item, flow]),
      [sde ? "任务来自哪里？" : "有哪些题型？", categories(key)],
      ["我们的实际结果", results(key) + `<p>${insights[key]}</p>`],
    ];
    return `<article id="bt-${key}" class="btChapter">
      <h2>${"一二三四五六"[i]}、${d.name}${sde ? " · Agent 任务榜" : ""}</h2>
      <p class="btLinks">${extraSources[key]} · <a href="${d.url}">${{ long: "官方仓库", locomo: "官方项目", replay: "论文及代码", life: "论文", beam: "论文", sde: "任务数据" }[key]}</a> · <a href="https://github.com/hindsightai/agent-memory-benchmark/blob/${src}">AMB 评测代码</a></p>
      ${sections.map(([title, body], j) => `<h3>${j + 1}. ${title}</h3>${body}`).join("")}
      <p class="btNote">${d.caveat}</p>
      <p class="btLinks"><a href="${library}Notes/${csv}.csv" download>逐题 CSV ↓</a> · ${link(sde || key === "locomo" ? "BenchmarkV1" : "Mini700Result", "实验报告")} · <a href="?view=${sde ? "tasks" : "main"}">查看${sde ? "任务榜" : "主榜"}</a> · <a href="#benchTour">回到全景表 ↑</a></p>
    </article>`;
  }
  root.innerHTML = overview() + keys.map(chapter).join("");
  root.querySelectorAll('a[href^="https://"]').forEach((a) => {
    a.target = "_blank";
    a.rel = "noopener";
  });
  const heading = document.createElement("div");
  heading.id = "btDirectory";
  heading.innerHTML =
    "<h2>检索分项与其他基准档案</h2><p>下方 n 只代表对应的分项试验。例如 LoCoMo 的 60 题检查能否找回原文，主榜的 140 题检查最终回答。两处独立计分。</p>";
  $("#guideCards").before(heading);
  const jump = document.createElement("a");
  jump.href = "#btDirectory";
  jump.textContent = "基准档案 ↓";
  $("#guide .actions").append(jump);
  search.addEventListener("input", () => {
    const q = search.value.trim().toLowerCase();
    for (const k of keys) {
      const page = $("#bt-" + k);
      const row = root.querySelector(`[data-suite="${k}"]`).closest("tr,p");
      page.hidden = row.hidden = ![page.textContent, row.textContent]
        .join(" ")
        .toLowerCase()
        .includes(q);
    }
    const extra = $("#extensionGuide");
    const match = !!q && extra.textContent.toLowerCase().includes(q);
    extra.hidden = !!q && !match;
    extra.open = match;
    root.hidden = !match && !root.querySelector(".btChapter:not([hidden])");
    root.querySelector(".btOverview tbody tr:last-child").hidden = !!q;
    root.querySelector(".btOverview").parentElement.hidden =
      !root.querySelector(".btOverview tbody tr:not([hidden])");
  });
  // Preserve links shared before the guide became a single continuous article.
  const target =
    location.hash.slice(1) ||
    (Object.hasOwn(examples, active) ? "bt-" + active : "");
  if (target === "extensionGuide") $("#extensionGuide").open = true;
  if (target)
    requestAnimationFrame(() =>
      document.getElementById(target)?.scrollIntoView(),
    );
}
function setupGuide() {
  const bench = pageKey === "benchmark-guide";
  const items = [];
  if (bench) {
    for (const [ref, b] of Object.entries(catalog)) {
      const g = groups.find((g) => String(g.ref) === ref);
      const main = g?.view === "retrieval";
      items.push({
        ref,
        name: main ? g.name : b.name,
        category: main ? "检索分项对照" : g ? "其他分榜" : "待评基准",
        label: b.unit,
        intro: b.intro,
        detail: b.test,
        n: main ? g.n : null,
        href: g
          ? `?view=${g.view}&metric=${encodeURIComponent(g.cols[0].id)}`
          : "",
        action: link(b.doc, "评测说明"),
      });
    }
  } else {
    for (const [id, note] of Object.entries(CITATIONS.methodNotes)) {
      const c = review[id] && columns.find((c) => present(id, c));
      const queued = pending.find((p) => p.id === id);
      const ref = methodRefs[id] ?? queued.ref;
      const checked = queued?.level === "L2";
      items.push({
        ref,
        id,
        name: note.name,
        category: c ? views[c.view][0] : checked ? "已核对源码" : "仅核对文献",
        label: c ? methods[id][1] : checked ? "源码核对" : "未跑",
        intro: note.intro,
        detail: c
          ? `原作核验 · ${review[id].original}　统一评测 · ${review[id].unified}`
          : "尚未进入统一评测",
        href: c ? `?view=${c.view}&method=${encodeURIComponent(id)}` : "",
        action: `<button data-architecture="${id}">架构对照</button><button data-construction="${id}">记忆构建对照</button><button data-diagram="${id}">记忆使用对照</button><button data-note-id="${id}">复现档案 →</button>`,
      });
    }
  }
  $("#guideTitle").textContent =
    pageNames[pageKey] + (archive ? " · " + archive : "");
  $("#guideCaption").textContent = bench
    ? `Mini900 · 5 个核心基准 + 2 个扩展基准 · 1 组 Agent 编码任务 · ${items.length} 份分项与扩展档案`
    : `文件记忆 · 51 份实验与对照 + Track B 设计 · ${items.length} 份复现档案`;
  const reg = bench ? "benchmarks" : "methods";
  $("#guideRegister").href = "?view=" + reg;
  $("#guideRegister").textContent = pageNames[reg] + " →";
  const search = $("#guideSearch"),
    cards = $("#guideCards");
  search.placeholder = bench
    ? "搜索基准、任务或样本"
    : "搜索方法、机制或复现状态";
  const sections = new Map();
  for (const item of items) {
    if (!sections.has(item.category)) sections.set(item.category, []);
    sections.get(item.category).push(item);
  }
  function renderCards() {
    const query = search.value.trim().toLowerCase();
    cards.innerHTML =
      Array.from(sections, ([category, entries]) => {
        const selected = entries.filter((r) =>
          [category, r.name, r.intro, r.label, r.detail, refs[r.ref].title]
            .join(" ")
            .toLowerCase()
            .includes(query),
        );
        if (!selected.length) return "";
        return `<section><h2>${escapeText(category)} <span>${selected.length}</span></h2><div class="guideGrid">${selected
          .map(
            (r) => `
        <article class="guideCard">
          <div class="guideMeta"><span>${escapeText(r.label)}</span>${citation(r.ref)}</div>
          <h3>${escapeText(r.name)}${r.n ? ` <small>n = ${r.n}</small>` : ""}</h3>
          <p>${escapeText(r.intro)}</p>
          <div class="caption">${escapeText(r.detail)}</div>
          <div class="guideLinks">${r.action}${r.href ? `<a href="${r.href}">查看成绩 ↗</a>` : ""}</div>
        </article>`,
          )
          .join("")}</div></section>`;
      }).join("") || (bench ? "<p>下方档案没有匹配项。</p>" : "<p>没有匹配项，请更换关键词。</p>");
  }
  search.oninput = renderCards;
  if (bench) {
    setupBenchmarkGuide(search);
    installDataLinks($("#guide").querySelector(".title").nextElementSibling || cards);
  }
  const openPair = bench ? null : setupMethodAtlas(items, search);
  cards.onclick = (e) => {
    const btn = e.target.closest("button");
    if (btn?.dataset.ref) show("引用来源", reference(btn.dataset.ref));
    if (btn?.dataset.architecture) openPair(btn.dataset.architecture, "architecture");
    if (btn?.dataset.diagram) openPair(btn.dataset.diagram);
    if (btn?.dataset.construction) openPair(btn.dataset.construction, "build");
    if (btn?.dataset.noteId) methodNote(btn.dataset.noteId);
  };
  renderCards();
  const id = params.get("item");
  if (!bench && id && Object.hasOwn(CITATIONS.methodNotes, id)) methodNote(id);
}

function setupOverview() {
  const core = ["sAll", "lAll", "kAll"],
    any = ["sAny", "lAny", "kAny"];
  const axes = [...core, "dsh", "any"];
  const names = ["LongMemEval-S", "LoCoMo", "Kinmem", "DSH-Twin", "三组 Any@5"];
  const pool = rowsFor(colsFor("retrieval").flatMap((g) => g.cols));
  const mean = (m, keys) => {
    const cells = keys.map((k) => scores[m][k]?.[0]);
    return cells.every(Number.isFinite)
      ? cells.reduce((a, b) => a + b, 0) / keys.length
      : null;
  };
  const axisValue = (m, i) => mean(m, i === 4 ? any : [axes[i]]);
  const num = (v) => (v === null ? "—" : v.toFixed(2));
  let wide = params.get("scope") === "wide";
  const keys = () => (wide ? axes.slice(0, 4) : core);
  const index = (m) => mean(m, keys());
  const selectors = [$("#leftMethod"), $("#rightMethod")];
  const name = (m) => escapeText(methods[m][0]);
  const version = archive || current.version;
  $("#indexVersion").textContent = version + " · " + BOARD.asOf;
  const rankedPool = () =>
    pool.filter((m) => index(m) !== null).sort((a, b) => index(b) - index(a));
  const initial = rankedPool();
  for (const [i, sel] of selectors.entries()) {
    sel.innerHTML = pool
      .map((m) => `<option value="${m}">${name(m)} · ${methods[m][1]}</option>`)
      .join("");
    const requested = params.get(i ? "b" : "a");
    sel.value = pool.includes(requested) ? requested : initial[i] || pool[i];
    sel.onchange = () => {
      const other = selectors[1 - i];
      if (sel.value === other.value) other.value = sel.dataset.last;
      draw();
    };
  }
  if (selectors[0].value === selectors[1].value) {
    selectors[1].value =
      initial.find((id) => id !== selectors[0].value) ||
      pool.find((id) => id !== selectors[0].value);
  }
  function radar(pair) {
    const xy = (i, v) => {
      const a = (i * 2 * Math.PI) / 5;
      return [210 + Math.sin(a) * 1.1 * v, 140 - Math.cos(a) * 1.1 * v].map(
        (x) => x.toFixed(2),
      );
    };
    const pentagon = (v) => axes.map((_, i) => xy(i, v)).join(" ");
    const grid = [25, 50, 75, 100]
      .map((v) => `<polygon points="${pentagon(v)}"/>`)
      .join("");
    const spokes = axes
      .map(
        (_, i) =>
          `<line x1="210" y1="140" x2="${xy(i, 100)[0]}" y2="${xy(i, 100)[1]}"/>`,
      )
      .join("");
    const labels = [
      [210, 16],
      [363, 108],
      [292, 255],
      [128, 255],
      [56, 108],
    ]
      .map(([x, y], i) => `<text x="${x}" y="${y}">${names[i]}</text>`)
      .join("");
    const plots = pair
      .map((m, p) => {
        const values = axes.map((_, i) => axisValue(m, i));
        const polygon = values.includes(null)
          ? ""
          : `<polygon points="${values.map((v, i) => xy(i, v)).join(" ")}"/>`;
        const points = values
          .map((v, i) =>
            v === null
              ? ""
              : `<circle cx="${xy(i, v)[0]}" cy="${xy(i, v)[1]}" r="${p ? 3 : 4}"><title>${name(m)} · ${names[i]}　${num(v)}</title></circle>`,
          )
          .join("");
        return `<g class="series series${p}">${polygon}${points}</g>`;
      })
      .join("");
    return `<svg viewBox="0 0 420 270" class="radar" aria-hidden="true"><g class="web">${grid}${spokes}</g>${plots}${labels}</svg>`;
  }
  function draw() {
    for (const sel of selectors) sel.dataset.last = sel.value;
    const pair = selectors.map((s) => s.value);
    const list = rankedPool();
    const missing = pool.filter((m) => index(m) === null);
    $("#indexCount").textContent =
      `${list.length} / ${pool.length} 个检索配置可比`;
    $("#core").setAttribute("aria-pressed", !wide);
    $("#wide").setAttribute("aria-pressed", wide);
    $("#scopeText").textContent = wide
      ? "敏感性分析 · 三项 All@5 与 DSH-Twin 覆盖率各占 25%。"
      : "三项 All@5 等权平均。点选一行更新五维对比。";
    $("#rankList").innerHTML = list
      .map((m, i) => {
        const v = index(m);
        const rank = list.findIndex((x) => index(x) === v) + 1;
        return `<button class="rankItem" data-pick="${m}" aria-pressed="${pair[0] === m}" data-peer="${pair[1] === m}"><span>${rank}</span><b>${name(m)}<small>${methods[m][1]}</small></b>
        <svg viewBox="0 0 100 10" preserveAspectRatio="none" aria-hidden="true"><rect width="100" height="10"/><rect width="${v}" height="10"/></svg><strong>${num(v)}</strong></button>`;
      })
      .join("");
    $("#missing").innerHTML = missing.length
      ? "缺项不排名 · " +
        missing
          .map((m) => `<button data-pick="${m}">${name(m)}</button>`)
          .join("、")
      : "全部配置已覆盖。";
    const fields = axes
      .map(
        (k, i) =>
          `<div class="metricLine"><span>${names[i]}${i < 3 ? " · All@5" : i === 3 ? " · 覆盖@5" : ""}</span>${pair
            .map((m, p) => {
              const v = axisValue(m, i);
              return v === null
                ? "<span>—</span>"
                : `<button class="series${p}" data-axis="${k}" data-config="${m}" aria-label="${name(m)} ${names[i]} ${num(v)}">${num(v)}</button>`;
            })
            .join("")}</div>`,
      )
      .join("");
    $("#comparePlot").innerHTML =
      radar(pair) +
      `<div class="metricLine aggregate"><b>${wide ? "四组均值" : "检索指数"}</b>${pair.map((m, p) => `<a class="series${p}" href="?view=method-guide&item=${m}" title="${name(m)} · 复现档案">${num(index(m))} ↗</a>`).join("")}</div>` +
      fields +
      (pair.some((m) => axes.some((_, i) => axisValue(m, i) === null))
        ? '<p class="caption">缺项显示为横线，只绘制已测点。</p>'
        : "");
    if (location.protocol !== "file:") {
      const u = new URL(location.href);
      u.searchParams.set("a", pair[0]);
      u.searchParams.set("b", pair[1]);
      if (wide) u.searchParams.set("scope", "wide");
      else u.searchParams.delete("scope");
      history.replaceState(null, "", u);
    }
  }
  $("#overview").addEventListener("click", (e) => {
    const btn = e.target.closest("button");
    if (!btn) return;
    const { pick, axis, config } = btn.dataset;
    if (pick) {
      if (pick === selectors[1].value) selectors[1].value = selectors[0].value;
      selectors[0].value = pick;
      draw();
      document
        .querySelector(`[data-pick="${pick}"]`)
        .focus({ preventScroll: true });
      if (matchMedia("(max-width:970px)").matches)
        $("#duel").parentElement.scrollIntoView({ block: "nearest" });
    }
    if (axis === "any") {
      show(
        name(config) + " · Any@5",
        `<p>三组各取前五条，只需找到一条标注来源。三组百分数等权平均，结果为 ${num(mean(config, any))}。</p>` +
          any
            .map(
              (k, i) =>
                `<p><a href="?view=retrieval&method=${config}&metric=${k}">${names[i]} · ${num(scores[config][k][0])} ↗</a></p>`,
            )
            .join(""),
      );
    } else if (axis)
      details(
        config,
        columns.find((c) => c.id === axis),
      );
  });
  $("#core").onclick = () => {
    wide = false;
    draw();
  };
  $("#wide").onclick = () => {
    wide = true;
    draw();
  };
  $("#formula").onclick = () =>
    show(
      "检索指数 · v1",
      `
    <p>满分 100。LongMemEval-S、LoCoMo、Kinmem 各自的 All@5 相加除以 3。取原表未舍入到两位的百分数计算，同分并列。未跑不补零。</p>
    <p>LongMemEval-S 的 48 问按六类题型加权，检索单位是会话。LoCoMo 用 60 问，按发言检索。Kinmem 用 74 问，其中 8 问需要超过五条证据，保留在分母内。</p>
    <p>DSH-Twin 的 37 问按短语覆盖判分。切换到四组时，四个百分数等权平均，只用于检查排名对权重的敏感性。三组 Any@5 是前三组任意命中率的均值，与 All@5 相关。雷达面积不参与排名。</p>
    <p>只比较同一套开发面板。Mem0、A-MEM、LightMem 和 MemOS 的本地组件共享向量表示。MemOS 得分相同，但逐题排序有差异。问答、遗忘、隐私、时延、费用和作者自报不计入。没有完整系统复现或独立留出集的结论。</p>
    <a href="?view=benchmark-guide">题目与来源 →</a>`,
    );
  $("#indexCsv").onclick = () =>
    saveCsv(
      [
        ["版本", "口径", "配置 ID", "方法", "指数", ...names, ...any],
        ...[...rankedPool(), ...pool.filter((m) => index(m) === null)].map(
          (m) => [
            version,
            wide ? "v1 + DSH" : "v1",
            m,
            methods[m][0],
            index(m),
            ...axes.map((_, i) => axisValue(m, i)),
            ...any.map((k) => scores[m][k]?.[0]),
          ],
        ),
      ],
      "overview",
    );
  $("#sourceCards").innerHTML = CITATIONS.watch
    .map(
      (s) =>
        `<article class="plotBox"><b>${escapeText(s.focus)}</b><h3><a href="https://github.com/${s.repo}">${s.repo} ↗</a></h3><p>${escapeText(s.note)}</p><a href="https://github.com/${s.repo}/commit/${s.sha}">核查版本 · ${s.date} · ${s.sha.slice(0, 7)} ↗</a></article>`,
    )
    .join("");
  draw();
}

function setupCodex() {
  const { panels, notes, amb, model, effort, cli } = CITATIONS.codex;
  const labels = {
    pm14: "PersonaMem-v2 · text 32K",
    replay: "PersonaMem · AMB 32K",
  };
  let suite = params.get("panel") === "replay" ? "replay" : "pm14";
  const version = archive || current.version;
  const pct = (r) => (100 * r.hits) / r.n;
  const delta = (r) => (100 * (r.wins - r.losses)) / r.n;
  const signed = (v) => (v > 0 ? "+" : "") + v.toFixed(1);
  const pair = (r) => r.hits + " / " + r.n;
  const format = (v) => v.toLocaleString("en-US");
  const archiveURL = amb.repo + "/tree/" + amb.sha;
  const authors = {
    native: 6,
    rrf: 6,
    workspace: 23,
    bm25: 9,
    upstream4k: 6,
    upstream: 6,
  };
  const idsFor = (rows) =>
    Object.keys(rows).sort(
      (a, b) =>
        Number(["full", "upstream"].includes(a)) -
          Number(["full", "upstream"].includes(b)) ||
        rows[b].hits - rows[a].hits,
    );
  $("#agentLabel").textContent = model + " · " + effort + " · " + cli;
  $("#agentVersion").textContent = version + " · " + notes.none.date;
  $("#ambCode").href = archiveURL;
  $("#ambCode").textContent = "上游快照 · " + amb.sha.slice(0, 7) + " ↗";
  function renderPanel() {
    const { rows } = panels[suite];
    const replay = suite === "replay";
    const n = rows.none.n;
    const ids = idsFor(rows);
    for (const el of document.querySelectorAll("[data-panel]")) {
      el.classList.toggle("active", el.dataset.panel === suite);
      el.setAttribute("aria-pressed", el.dataset.panel === suite);
    }
    $("#agentSet").textContent =
      labels[suite] + "　·　" + ids.length + " 个配置";
    $("#agentBudget").textContent =
      "四选一　·　每题独立会话　·　点击行查看证据";
    $("#agentSummary").innerHTML = [
      "none",
      "workspace",
      replay ? "upstream4k" : "native",
    ]
      .map((id) => {
        const r = rows[id];
        return `<button data-config-id="${id}"><span>${escapeText(notes[id].name)}</span><strong>${pct(r).toFixed(1)}<small>%</small></strong><div>${pair(r)}　${id === "none" ? "同题基线" : `<b>净增 ${r.wins - r.losses} 题</b>`}</div></button>`;
      })
      .join("");
    $("#agentTable").innerHTML =
      `<thead><tr><th>记忆配置</th><th>正确率 ↑</th><th>命中 / 题数</th><th>净增百分点</th><th>改对 / 改错</th><th>平均记忆 token</th><th>读者 P50</th><th>${replay ? "剔除歧义题" : "95% 区间"}</th></tr></thead><tbody>` +
      ids
        .map((id) => {
          const r = rows[id],
            doc = notes[id];
          const ref = authors[id];
          const value = pct(r);
          const compare = id !== "none";
          const high = ["full", "upstream"].includes(id);
          return `<tr data-config-id="${id}" class="${high ? "extraBudget" : ""}"><th scope="row"><button>${escapeText(doc.name)} ↗</button><small>${doc.kind} ${ref ? "· " + citationDate(refs[ref]) + " [" + ref + "]" : "· " + doc.date.slice(0, 7).replace("-", ".")}</small></th>
        <td class="accuracy"><b>${value.toFixed(1)}%</b><meter min="0" max="100" value="${value}"></meter></td>
        <td>${pair(r)}</td><td class="gain">${compare ? signed(delta(r)) : "基线"}</td><td>${compare ? r.wins + " / " + r.losses : "—"}</td>
        <td>${format(r.mem)}</td><td>${r.p50.toFixed(2)} s</td><td>${replay ? r.sensitivity.join(" / ") : r.ci.join(" – ") + "%"}</td></tr>`;
        })
        .join("") +
      "</tbody>";
    $("#agentNote").textContent = replay
      ? "浅黄行为 Hindsight 原始召回全文。前缀行仅截取已存文本前 4,096 token。无历史和 BM25 各有一次格式不合规，计错。最后一列去掉一道重复选项题。"
      : "本地检索最多 5 项且不超过 4,096 token。浅黄行为高预算参考。Hindsight chunks 使用官方引擎，关闭 LLM 抽取和整合。RRF 仅测两路融合。";
    $("#agentCaveat").textContent =
      "净增与翻转均相对无历史。读者 P50 包含 Codex 进程启动与作答，不含建库及召回。两个面板使用不同版本的题库，每题只跑一次。小样本用于诊断，暂不计算综合指数。";
  }
  function inspectRow(id) {
    const { rows, protocol, sample } = panels[suite];
    const r = rows[id],
      doc = notes[id],
      ref = authors[id];
    show(
      escapeText(doc.name),
      `<p>${labels[suite]} · ${doc.kind} · ${doc.date}</p>
      <div class="detailhead"><strong>${pct(r).toFixed(1)}%</strong><span>${pair(r)}　95% Wilson 区间 ${r.ci.join(" – ")}%</span></div>
      <p>${escapeText(doc.body)}</p>
      <p>比无历史改对 ${r.wins} 题，改错 ${r.losses} 题。格式错误或失败 ${r.failures} 次，重试 ${r.retries} 次。</p>
      <p>记忆文本平均 ${format(r.mem)} token，最高 ${format(r.maxMem)}。Codex 每次平均输入 ${format(r.usage.input_tokens)}，其中缓存 ${format(r.usage.cached_input_tokens)}，输出 ${format(r.usage.output_tokens)} token。读者 P50 / P95 为 ${r.p50} / ${r.p95} 秒。</p>
      <section class="receipt">证据摘要 · SHA-256<code>${r.sha}</code><details><summary>样本、协议与离线复算</summary><p>样本</p><code>${sample}</code><p>协议</p><code>${protocol}</code><pre>.kokoro/benchmarks/codex-lab/env/bin/python -B benchmarks/codex_score.py</pre></details></section>
      ${link("CodexPilot", "实验记录")}　${ref ? reference(ref) : ""}`,
    );
  }
  $("#codex").addEventListener("click", (e) => {
    const pick = e.target.closest("[data-config-id]");
    if (pick) inspectRow(pick.dataset.configId);
    const panel = e.target.closest("[data-panel]");
    if (panel) {
      suite = panel.dataset.panel;
      renderPanel();
      if (location.protocol !== "file:")
        history.replaceState(null, "", "?view=codex&panel=" + suite);
    }
    const upstream = e.target.closest("[data-amb]");
    if (upstream) {
      const r = amb.rows.find((row) => row.id === upstream.dataset.amb);
      show(
        r.method,
        `<p>${r.benchmark} · ${pair(r)} · ${pct(r).toFixed(2)}%</p><p>${r.reader} · ${r.judge || "pytest 首次修复"}</p>` +
          (r.first_by_run
            ? `<p>三轮首次解决 ${r.first_by_run.join(" / ")}，允许反馈后 ${r.solved_by_run.join(" / ")}。</p>`
            : `<p>平均召回 ${format(r.context_tokens)} token，耗时 ${r.retrieve_ms} ms。</p>`) +
          r.files
            .map(
              (f) =>
                `<div class="receipt"><a href="${amb.repo}/blob/${amb.sha}/${f.path}" target="_blank" rel="noopener">${escapeText(f.path)} ↗</a><code>${f.sha256}</code></div>`,
            )
            .join(""),
      );
    }
  });
  $("#agentRules").onclick = () =>
    show(
      "Codex 统一问答",
      `<p>每个问题与方法单独启动 ${cli}，固定 ${model} 和 ${effort}。隔离会话、用户配置和工作目录。关闭工具、记忆与搜索，统一提示，仅接收单个大写字母。</p>
  <p>PersonaMem-v2 从七类偏好各取两问，使用本地检索。AMB 32K 从 589 问按哈希排序选 20 个不同历史，复用作者返回的 Hindsight 文本。两组均以相同题目的无历史结果作为对照。</p>
  <p>百分比区间按单个方法的正确率估算，不代表净提升显著。平均记忆文本长度使用 o200k_base。没有真实费用数据。高预算行单独放在表末。</p>${link("CodexPilot", "查看完整协议和限制")}`,
    );
  $("#agentCsv").onclick = () => {
    const rows = panels[suite].rows;
    saveCsv(
      [
        [
          "面板",
          "版本",
          "模型",
          "推理",
          "方法",
          "配置",
          "正确",
          "题数",
          "正确率 %",
          "净增百分点",
          "改对",
          "改错",
          "失败",
          "平均记忆 token",
          "输入",
          "缓存",
          "输出",
          "P50 秒",
          "P95 秒",
          "95% 下界",
          "95% 上界",
          "排除歧义后命中",
          "排除后题数",
          "SHA-256",
        ],
        ...idsFor(rows).map((id) => {
          const r = rows[id];
          return [
            labels[suite],
            version,
            model,
            effort,
            notes[id].name,
            notes[id].kind,
            r.hits,
            r.n,
            pct(r).toFixed(2),
            delta(r).toFixed(2),
            r.wins,
            r.losses,
            r.failures,
            r.mem,
            r.usage.input_tokens,
            r.usage.cached_input_tokens,
            r.usage.output_tokens,
            r.p50,
            r.p95,
            ...r.ci,
            ...(r.sensitivity || ["", ""]),
            r.sha,
          ];
        }),
      ],
      "codex-" + suite,
    );
  };
  $("#ambTable").innerHTML =
    "<thead><tr><th>Benchmark</th><th>官方配置</th><th>答题模型</th><th>成绩</th><th>命中 / 总数</th></tr></thead><tbody>" +
    amb.rows
      .map(
        (r) =>
          `<tr data-amb="${r.id}"><th><button>${r.benchmark} ↗</button></th><td>${r.method}</td><td>${r.reader.split(":").at(-1)}</td><td><b>${pct(r).toFixed(1)}%</b></td><td>${pair(r)}</td></tr>`,
      )
      .join("") +
    "</tbody>";
  renderPanel();
  if (location.hash === "#upstream") $("#upstream").scrollIntoView();
}

function setupMatrix() {
  const d = CITATIONS.matrix,
    { panels, rows } = d,
    sets = Object.keys(panels),
    keys = Object.keys(rows),
    ranked = keys.filter((k) => k !== "upstream");
  const suite = {
    long: "LongMemEval-S",
    locomo: "LoCoMo",
    replay: "PersonaMem",
    beam: "BEAM",
    life: "LifeBench",
  };
  const scale = {
    long: "S",
    locomo: "10",
    replay: "32K",
    beam: "100K",
    life: "EN",
  };
  const arm = {
    none: "无历史",
    workspace: "KoKoRo Workspace",
    bm25: "BM25",
    dense: "Dense · MiniLM",
    upstream4k: "Hindsight · 4K",
    upstream: "Hindsight · 完整返回",
  };
  const methods = {
    none: "空证据，同一提示和问题。",
    workspace:
      "KoKoRo 的 Workspace 词法路径，每题建立独立 AgentRecall 索引。未启用向量、重要性、新近性或 Luna。",
    bm25: "BM25Okapi 以空格分词，保留大小写和标点，检索原始单元。",
    dense:
      "量化 all-MiniLM-L6-v2。单元编码最多 256 token，余弦相似度选前五，返回原文。",
    upstream4k:
      "上游返回文本按 o200k_base 裁取前 4,096 token。未重新运行检索，无法代表原生 4K 分配。",
    upstream:
      "保留全部上游返回文本。LongMemEval-S 仍剥离块标签。这是高预算诊断。",
  };
  const modeTitle = {
    score: "首轮成绩",
    clean: "共同有效题",
    supplement: "异常补测",
  };
  const ref = {
    workspace: 23,
    bm25: 9,
    upstream4k: 6,
    upstream: 6,
    long: 10,
    locomo: 11,
    beam: 16,
  };
  const repo = CITATIONS.codex.amb.repo,
    source = (s) =>
      repo + "/blob/" + d.revision + "/" + panels[s].upstream.path;
  const cite = (k) =>
    ref[k]
      ? citation(ref[k])
      : sets.includes(k)
        ? '<a class="cite" href="' +
          source(k) +
          '" target="_blank" rel="noopener">快照 2026.11 ↗</a>'
        : k === "dense"
          ? '<a class="cite" href="https://huggingface.co/Xenova/all-MiniLM-L6-v2/tree/751bff37182d3f1213fa05d7196b954e230abad9" target="_blank" rel="noopener">实测 2026.12 ↗</a>'
          : '<a class="cite" href="' +
            noteUrl("Matrix") +
            '" target="_blank" rel="noopener">实测 2026.12 ↗</a>';
  const sum = (f) => sets.reduce((n, s) => n + panels[s][f], 0),
    events = keys.reduce((n, k) => n + rows[k].events, 0),
    errors = keys.reduce((n, k) => n + rows[k].errors, 0),
    unresolved = sets.reduce(
      (n, s) => n + (panels[s].supplementFailed || 0),
      0,
    );
  let mode = "score";
  const n = (s) => panels[s][mode === "clean" ? "complete" : "n"],
    signed = (x) => (x > 0 ? "+" : "") + x.toFixed(2);
  const value = (k, s) => (s ? rows[k].cells[s] : rows[k])[mode],
    delta = (k) =>
      mode === "score" ? rows[k].delta : value(k) - value("none");
  const order = () =>
    [...ranked].sort((a, b) => value(b) - value(a)).concat("upstream");
  const notes = {
    score: `首轮 ${sum("n") * keys.length} 条记录中，${events} 条出现 CLI 错误事件，另有 ${errors - events} 条选择题格式无效，均计 0。净增相对无历史，括号内为配对 95% 区间。共同有效题和补测的领先方法均有变化。`,
    clean: `剔除任一方法首轮无效的题，共保留 ${sum("complete")} 题。剔除可能改变题型构成，仅检验排序对失败的敏感性。`,
    supplement: `仅补测 ${events} 条出现 CLI 错误事件的请求，其中 ${unresolved} 条仍无有效响应。该口径在发现异常后增加，未覆盖首轮记录。未重试格式错误。`,
  };
  $("#mxRepo").href = repo + "/tree/" + d.revision;
  $("#mxVersion").textContent = (archive || current.version) + " · " + d.date;
  $("#mxVersions").onclick = () => $("#versions").click();
  function draw() {
    document.querySelectorAll("#mxModes button").forEach((b) => {
      b.classList.toggle("active", b.dataset.mode === mode);
      b.setAttribute("aria-pressed", b.dataset.mode === mode);
    });
    $("#mxSample").textContent =
      "5 组 · " +
      sets.reduce((t, s) => t + n(s), 0) +
      " 题 · " +
      modeTitle[mode];
    $("#mxNote").textContent = notes[mode];
    const cell = (k, s) =>
      `<td class="${s ? "" : "mxOverall"}"><button data-mx="${k}" data-set="${s || ""}" aria-label="${arm[k]} ${suite[s] || "综合"} ${value(k, s).toFixed(2)}" class="${k !== "upstream" && value(k, s) === Math.max(...ranked.map((a) => value(a, s))) ? "best" : ""}">${value(k, s).toFixed(2)}</button></td>`;
    $("#mxTable").innerHTML =
      `<thead><tr><th scope="col">方法 / 配置<small>来源与时间</small></th><th scope="col">综合 ↓<small>等权均分</small></th>${sets.map((s) => `<th scope="col">${suite[s]}<small>${scale[s]} · n=${n(s)}</small>${cite(s)}</th>`).join("")}<th scope="col">净增 · 分<small>${mode === "score" ? "95% 区间" : "对无历史"}</small></th><th scope="col">记忆量<small>首轮均值 / token</small></th><th scope="col">耗时<small>首轮 P50 / 秒</small></th></tr></thead>
  <tbody>${order()
    .map((k) => {
      const r = rows[k];
      return `<tr data-mx-row="${k}" class="${k === "upstream" ? "extraBudget" : ""}"><th scope="row"><button data-mx="${k}">${arm[k]}</button><small>${k === "upstream" ? "高预算回放" : k === "upstream4k" ? "回放" : k === "none" ? "控制" : "本机"}　${cite(k)}</small></th>${cell(k)}${sets.map((s) => cell(k, s)).join("")}<td class="mxDelta">${k === "none" ? "—" : signed(delta(k))}${mode === "score" && k !== "none" ? `<small>[${r.ci.join(", ")}]</small>` : ""}</td><td>${Math.round(r.mem).toLocaleString("en-US")}</td><td>${r.p50.toFixed(2)}</td></tr>`;
    })
    .join("")}</tbody>`;
  }
  $("#mxModes").onclick = (e) => {
    const b = e.target.closest("button");
    if (b) {
      mode = b.dataset.mode;
      draw();
    }
  };
  $("#mxTable").onclick = (e) => {
    const b = e.target.closest("button");
    if (!b) return;
    if (b.dataset.ref) return show("引用来源", reference(b.dataset.ref));
    const k = b.dataset.mx,
      s = b.dataset.set,
      r = s ? rows[k].cells[s] : rows[k];
    show(
      arm[k] + " · " + (suite[s] || "综合"),
      `<p>${methods[k]}</p><div class="detailhead"><strong>${value(k, s).toFixed(2)}</strong><span>${modeTitle[mode]} · ${s ? n(s) : sets.reduce((a, s) => a + n(s), 0)} 题</span></div>
   <p>首轮 ${r.score.toFixed(2)}　共同有效 ${r.clean.toFixed(2)}　异常补测 ${r.supplement.toFixed(2)}</p>
   <p>首轮比无历史高 ${r.wins} 题，低 ${r.losses} 题。无效 ${r.errors} 条，含 CLI 错误事件 ${r.events} 条。两次判分有分歧 ${r.disagreements} 题。</p>
   <p>首轮记忆平均 ${r.mem}、最高 ${r.peak} token。读者用时中位数 ${r.p50} 秒，含启动，不含检索和判分。可计量的 ${r.metered} 次平均输入 ${r.usage.input_tokens}、输出 ${r.usage.output_tokens} token。</p>
   ${s ? `<p>首轮 ${panels[s].clusters} 个历史簇，${panels[s].open} 道开放题。<a href="${source(s)}" target="_blank" rel="noopener">上游文件 ↗</a></p>` : ""}
   ${s === "replay" ? `<p>剔除一题重复选项后，首轮 19 题得分 ${rows[k].pm19}。</p>` : ""}
   <section class="receipt">SHA-256 · ${s ? "单元格" : "逐题账本"}<code>${r.proof || d.ledger}</code></section>${link("Matrix", "实验记录")}`,
    );
  };
  $("#mxRules").onclick = () =>
    show(
      "评分与复算",
      `<p>Codex CLI 0.180.0 · 每题空目录，关闭记忆、搜索、工具与子代理。读者 gpt-6-luna，推理 high。复用首轮 PersonaMem 100 条记录。</p><p>24 道选择题严格匹配字母。44 道开放题由 gpt-6.1-sol 匿名正反序各评一次，完全相同的答案共享评分。BEAM 按量规给部分分。两次取均值。分数是题均得分乘 100。</p><p>各组分别求均值后等权，首轮净增按未舍入分数计算。首轮按组内历史簇配对重采样 5,000 次。置信区间未包含模型重跑或裁判系统误差，不用于证明方法间显著差异。</p><section class="receipt">预先固定的协议 SHA-256<code>${d.plan}</code>本地复核<code>.kokoro/benchmarks/codex-lab/env/bin/python -B benchmarks/matrix_score.py</code><code>python3 -B benchmarks/verify_matrix.py</code></section>${link("Matrix", "复算说明")}`,
    );
  $("#mxCsv").onclick = () =>
    saveCsv(
      [
        [
          "version",
          "mode",
          "reader",
          "method",
          "macro",
          ...sets.map((s) => suite[s] + " n=" + n(s)),
          "delta",
          "first_ci_low",
          "first_ci_high",
          "first_memory_tokens",
          "first_reader_p50_s",
          "first_errors",
          "ledger_sha256",
        ],
        ...order().map((k) => [
          archive || current.version,
          mode,
          "gpt-6-luna",
          arm[k],
          value(k),
          ...sets.map((s) => value(k, s)),
          delta(k).toFixed(2),
          ...rows[k].ci,
          rows[k].mem,
          rows[k].p50,
          rows[k].errors,
          d.ledger,
        ]),
      ],
      "matrix-" + mode,
    );
  const bar = (x, i) =>
    `<td><meter min="0" max="100" class="mxBar${i}" value="${x}"></meter><b>${x.toFixed(2)}</b></td>`;
  $("#mxFlow").innerHTML =
    `<table><thead><tr><th>基准 / 原始存档</th><th>上游全量</th><th>上游同题</th><th>Codex 完整回放</th><th>Codex 4K 回放</th></tr></thead><tbody>${sets
      .map((s) => {
        const p = panels[s].upstream;
        return `<tr><th scope="row"><a href="${source(s)}" target="_blank" rel="noopener">${suite[s]} ↗</a><small>${p.mode} · ${p.n} 题</small></th>${[p.all, p.same, rows.upstream.cells[s].score, rows.upstream4k.cells[s].score].map(bar).join("")}</tr>`;
      })
      .join("")}</tbody></table>`;
  $("#mxExplanation").innerHTML =
    `<p>在 4K 上限内，Dense 首轮领先，限定共同有效题或补测异常请求后，KoKoRo 的分数更高。当前无法排出稳定名次。KoKoRo 只测 Workspace 词法检索。持续写入、Luna 复核、纠错和长期偏好更新尚未测量。读者时延不包含建库和召回。</p><p>上游仅能还原已保存的 context。原模型可能同时收到结构化实体等信息。原环境缺少 Gemini 凭据。LongMemEval-S 移除可能泄漏答案的块标签，LoCoMo 修正查询时间，PersonaMem 保留 1 道重复目标选项题。</p><p>BEAM 上游有 12 道排序题的保存分值无法用当前量规重建，采用存档原分。LifeBench 的 4 道字母题在本机按字母严格匹配。上游索引状态、裁判和运行环境均未完整复现。</p>`;
  draw();
}

// Mini700 results are keyed by exact configuration. Keep the native systems separate.
const formalBenchmarks = [
  ["long", "LongMemEval-S", 10],
  ["locomo", "LoCoMo", 11],
  ["replay", "PersonaMem"],
  ["beam", "BEAM", 16],
  ["life", "LifeBench"],
];
// Extension columns are intentionally excluded from frozen Mini700 scores.
const expansionBenchmarks = [["meme","MEME",42],["mab","MemoryAgentBench",14]];
const native900 = {"both":{"beam":[2,43],"life":[1,22],"locomo":[30,54],"long":[1,72],"mab":[0,7],"meme":[0,83],"replay":[10,29]},"byMemory":{"beam":1091.2142857142858,"life":2077.114285714286,"locomo":1520.607142857143,"long":1392.9928571428572,"replay":1090.95},"cells":{"beam":47.083333333333336,"life":71.42857142857143,"locomo":32.857142857142854,"long":61.42857142857143,"mab":15.124843468560329,"meme":29.96031746031746,"replay":43.57142857142857},"cost":{"infer":1638538,"judge":515140,"retain":91021380},"index":51.27380952380952,"ledger":"1d7f0899e60727a56a51d0d4d537ae786dadc0b70b6313d95738fbb98801a5c6","memory":1434.5757142857142,"p50":5.286,"p95":20.0154,"scores":"f1af699cb5bb99778b41ff0ca0f759b327508b7bd9294deb2e5dfdadf73178ca"};
const formalMethods = [
  [
    "none",
    "No Memory",
    null,
    "同题不给历史记录。作为所有方法计算 Gain 的配对基线。",
  ],
  [
    "workspace",
    "KoKoRo · 首包",
    null,
    "本机实测 Workspace 默认词法召回、排序和三槽首包。未启用后台 Luna、反馈或私库。",
    "Workspace",
  ],
  [
    "hindsight",
    "Hindsight · 原生 Recall",
    6,
    "Hindsight OSS 1.4.1 原生写入和检索。GPT-6-Luna low 抽取，BGE-M3 向量，语义、关键词、图和时间检索经 RRF 融合，前 16 条用 BGE-reranker-v2-m3 重排。仅返回事实，未开启原文块、归纳或 Reflect。",
    "hindsight-rrf",
  ],
  [
    "upstream",
    "Hindsight · 回放",
    6,
    "归档记忆文本交给本机 Codex 重新作答及判分。未重建 Hindsight 写入和检索。LongMemEval-S 清除带题号的块标记。",
    "hindsight-rrf",
  ],
  [
    "mem0",
    "Mem0 OSS · 分批写入",
    1,
    "mem0ai 2.2.1 原生 add 与 search。按基准的会话、日期或原文顺序分批抽取，使用本地 MiniLM 与 Qdrant，取最多 200 条按日期展示。未复现托管平台。",
    "mem0-local",
  ],
  [
    "rawrag",
    "RAW-RAG · 本地重排",
    8,
    "作者检索代码。窗口 256，重叠 32。用 MiniLM 召回至多 128 窗，BGE 重排取 15 窗，扩展至完整发言。原论文使用其他模型。",
    "raw-rerank",
  ],
  ["evermemos","EverMemOS",40,"事件形成 MemCell，再聚合成 MemScene。待核对原作与统一 Reader，暂不计分。","evermemos"],
  ["memora","Memora",41,"主抽象与线索共同索引具体值。提示策略与训练策略分开复现，暂不计分。","memora"],
  [
    "full",
    "Full Context",
    null,
    "直接提供完整原始历史，记录实际用量与模型窗口限制。Hindsight 的完整返回仅包含检索结果。",
  ],
  ["bm25", "BM25", 9, "词法检索基线。日期采用所引综述发表时间。", "BM25"],
  [
    "dense",
    "Dense RAG",
    null,
    "向量检索基线。编码器、分块和候选数量需随正式实验锁定。预实验使用 MiniLM。",
  ],
  [
    "zep",
    "Zep",
    2,
    "核对时间图谱的构建、更新与查询。Graphiti 局部路径不能代表 Zep 完整配置。",
    "graphiti-rrf",
  ],
  ["amem", "A-MEM", 3, "核对记忆笔记的写入、链接与演化过程。", "a-mem-cos"],
  [
    "lightmem",
    "LightMem",
    4,
    "核对写入压缩、更新与检索的完整配置。",
    "light-qdrant",
  ],
  [
    "kokoro",
    "KoKoRo · 完整",
    null,
    "记录实际接入的写入、检索与反馈能力。预实验仅测试 Workspace 词法路径。",
    "Workspace",
  ],
];
function formalScores(scores, baseline) {
  const index = (row) => {
    const values = formalBenchmarks.map(([key]) => row?.[key]);
    if (!values.every(Number.isFinite)) return null;
    if (values.some((v) => v < 0 || v > 100)) throw Error("Invalid task score");
    return values.reduce((t, v) => t + v, 0) / values.length;
  };
  const total = index(scores),
    control = index(baseline);
  return [total, total == null || control == null ? null : total - control];
}
function miniDetail(id, m, d) {
  const more = CITATIONS.complete700.inputs[id];
  const proof = more
    ? `<p>LoCoMo 复用 v017 的 140 题，其余 560 份作答单独封存。下列摘要依次对应题单、560 份作答、评分及五组总账。</p>`
    : "";
  return `<h3>Mini700 · v1</h3><p>Memory Index ${m.index.toFixed(2)}，按全集题型占比复权后 ${m.weighted.toFixed(2)}。相对 No Memory，${m.up} 题得分提高，${m.down} 题降低，增益 95% 区间 ${intervalText(m.ci)}。</p><p>每题记忆 ${Math.round(m.memory).toLocaleString("en-US")} tokens，读者用量 ${(m.tokens / 1e6).toFixed(2)} M，最终无效 ${m.invalid} 题。</p>${proof}<section class="receipt">SHA-256<code>${d.panel}</code><code>${(more || d).answers}</code><code>${(more || d).scores}</code><code>${CITATIONS.complete700.ledger}</code><code>${more ? "./benchmarks/complete check" : "./benchmarks/mini700 verify"}</code></section><p>${link("Mini700Five", "五组实验记录")} · ${link("Mini700", "基准复跑手册")}</p>`;
}
function comparisons() {
  const d = CITATIONS.complete700;
  // Show the Mem0 contrast in the same direction as the paired report.
  const pairs = d.pairs.map((x) =>
    x.a === "rawrag" && x.b === "mem0"
      ? { a: x.b, b: x.a, up: x.down, down: x.up, gain: -x.gain, ci: [-x.ci[1], -x.ci[0]] }
      : x,
  );
  const label = (id) => formalMethods.find(([key]) => key === id)[1];
  return `<div class="panel"><div class="agentHead"><b>Mini700 · 方法间配对比较</b><span>${link("Mini700Five", "实验记录")}　<a download href="${library}Notes/Mini700-five.csv">3,500 条逐题结果 ↗</a></span></div>
 <div class="agentScroll"><table id="pairFive" class="rpTable"><thead><tr><th>方法</th><th>对照</th><th>提高 / 降低</th><th>指数差 ↑</th><th>95% 区间</th></tr></thead><tbody>${pairs.map((x) => `<tr><th scope="row">${label(x.a)}</th><td>${label(x.b)}</td><td>${x.up} / ${x.down}</td><td><b>${signedPoints(x.gain)}</b></td><td>${intervalText(x.ci)}</td></tr>`).join("")}</tbody></table></div>
 <div class="agentFoot">Hindsight 回放、Mem0、RAW-RAG 两两比较的区间均包含零，现有样本不足以确定三者的稳定排名。按套件内历史分簇配对重采样 5,000 次。BEAM 允许部分得分，题数差不能代替指数差。探索性比较未校正多重检验。各方法记忆长度不同，服务排队也会影响耗时。</div></div>`;
}
// Pre-registered ablation, kept separate from independent methods on the main table.
function rerankPanel(efficiency = false) {
  const { suites, total } = CITATIONS.rerank700;
  const rows = [...formalBenchmarks.map(([key, name]) => [name, suites[key]]), ["五项汇总", total]];
  const columns = efficiency
    ? ["向量检索 P50 · ms", "BGE 重排 P50 · s", "Dense15 记忆 tokens", "RAW-RAG 记忆 tokens", "分差"]
    : ["Dense15", "RAW-RAG", "加重排后 ↑", "95% 区间", "提高 / 降低", "Top 15 重合"];
  const tokens = (n) => Math.round(n).toLocaleString("en-US");
  const line = ([name, m]) => {
    const cells = efficiency
      ? [m.denseMs.toFixed(2), m.rerankSeconds.toFixed(2), tokens(m.denseMemory), tokens(m.rawMemory), signedPoints(m.delta)]
      : [m.dense.toFixed(2), m.raw.toFixed(2), signedPoints(m.delta), intervalText(m.ci), m.up + " / " + m.down, m.overlap.toFixed(1) + "%"];
    return `<tr><th scope="row">${name}</th>${cells.map((v) => `<td>${v}</td>`).join("")}</tr>`;
  };
  return `<div class="panel"><div class="agentHead"><b>RAW-RAG 消融 · BGE 重排${efficiency ? "耗时与读取量" : "对作答的影响"}</b><span><a href="?view=method-guide&atlas=cases&case=4dfccbf8&arm=dense15">Rachel 同题对照 →</a>　${link("Mini700Five", "复核记录")}</span></div>
  <div class="agentScroll"><table class="rpTable" id="${efficiency ? "rerankCost" : "rerankScores"}"><thead><tr><th>基准</th>${columns.map((v) => `<th>${v}</th>`).join("")}</tr></thead>
  <tbody>${rows.slice(0,-1).map(line).join("")}</tbody><tfoot>${line(rows.at(-1))}</tfoot></table></div>
  <div class="agentFoot">${efficiency
    ? "原检索日志按题统计。向量检索用毫秒，BGE 重排用秒，汇总取 700 题中位数。含缓存复用和手动暂停跨过的记录。只计检索阶段，未计建库和作答。记忆长度按展开完整发言后的文本取均值。"
    : "700 题的 MiniLM 候选及向量排名全部一致。Dense15 直接取前 15 窗，RAW-RAG 经 BGE 重排后取前 15 窗，均展开完整发言。重合率为两组入选窗口的交集占 15 窗的比例。分差按 RAW-RAG 减 Dense15 计算，按历史配对重采样 5,000 次。PersonaMem 的区间跨零。两组输入长度随入选窗口变化。"
  }</div></div>`;
}

function writeCosts() {
  const rows = CITATIONS.complete700.inputs;
  const fmt = (n) => n.toLocaleString("en-US");
  return `<div class="panel"><div class="agentHead"><b>补测用量 · 四套各 140 题</b><span>${link("Mini700Five", "回执与复核步骤")}</span></div>
 <div class="agentScroll"><table id="fiveCost" class="rpTable"><thead><tr><th>方法</th><th>建库 LLM tokens</th><th>Reader tokens</th><th>Judge tokens</th><th>复用判分</th><th>新增成功调用 tokens</th></tr></thead>
 <tbody>${["mem0", "rawrag"]
   .map((k) => {
     const { infer, judge } = rows[k],
       write = k === "mem0" ? 98598331 : 0;
     return `<tr><th>${k === "mem0" ? "Mem0 OSS" : "RAW-RAG"}</th><td>${fmt(write)}</td><td>${fmt(infer.tokens)}</td><td>${fmt(judge.tokens)}</td><td>${judge.reused} / ${judge.unique}</td><td>${fmt(write + infer.tokens + judge.tokens)}</td></tr>`;
   })
   .join("")}</tbody></table></div>
 <div class="agentFoot">不含复用的 LoCoMo。Mem0 在 207 段历史上写入 6,566 批，生成 92,571 条事实。RAW-RAG 用本地 MiniLM 和 BGE，未调用生成模型建库。向量化、重排与失败请求的计算成本未折算为 tokens。回放行缺少建库成本，原生实测另列。</div></div>`;
}
function nativePanel() {
  const n = native900, old = CITATIONS.complete700.methods.upstream;
  const digits = v => Math.round(v).toLocaleString("en-US");
  const lines = formalBenchmarks.map(([k, name]) =>
    `<tr><th scope="row">${name}</th><td>${n.cells[k].toFixed(2)}</td><td>${old.cells[k].toFixed(2)}</td><td>${signedPoints(n.cells[k]-old.cells[k])}</td><td>${digits(n.byMemory[k])}</td><td>${digits(old.byMemory[k])}</td><td>${n.both[k].join(" / ")}</td></tr>`
  ).join("");
  return `<section class="panel" id="native900">
  <div class="agentHead"><b>Hindsight · 原生和回放分别给了 Codex 什么？</b><span>${link("HindsightNative900","验收记录")}　<a download href="${library}Notes/HindsightNative900.csv">900 题 CSV ↗</a></span></div>
  <div class="agentFoot">原生从 253 份历史建库，按可见时间追加写入，返回最多 16 条事实。旧回放使用含原文引用的归档文本。LoCoMo 修正了提问日期，PersonaMem 排除了提问之后的发言。分差反映整套配置的变化。</div>
  <div class="agentScroll" tabindex="0"><table class="rpTable" aria-label="原生与回放的同题差异"><thead><tr><th>核心套件</th><th>原生</th><th>回放</th><th>差值 · pp</th><th>原生 tokens / 题</th><th>回放 tokens / 题</th><th>双路第一被筛掉 / 同列第一</th></tr></thead>
  <tbody>${lines}</tbody><tfoot><tr><th>核心 700 题</th><td>${n.index.toFixed(2)}</td><td>${old.index.toFixed(2)}</td><td>${signedPoints(n.index-old.index)}</td><td>${digits(n.memory)}</td><td>${digits(old.memory)}</td><td>44 / 220</td></tr></tfoot></table></div>
  <details class="v1Detail"><summary>LoCoMo · 正确事实在两路都排第一，为什么没送到 Reader？</summary>
  <p><b>conv-49_q9</b>　Evan 什么时候和家人去了 Jasper？5 月 24 日的对话说是上个周末。原生库把这条事实和 2023 年 5 月 20 至 21 日一起存了下来。</p>
  <pre>语义第 1 ─┐
          ├─► RRF 融合第 23 / 119 ─► 只取前 16 条重排 ─► 这条事实落选
BM25 第 1 ─┘</pre>
  <p>这条事实只获得两路排名分。融合第 1 的候选在语义、BM25、图三路分别排 23、10、9。重排模型没有机会比较两者。Reader 回答「记忆没有说 Evan 什么时候去 Jasper」，得 0 分。原生仅用了 733 / 4,096 个事实 tokens。</p>
  <p>LoCoMo 有 54 题的两路第一相同。被筛掉的 30 题答对 2 题，保留的 24 题答对 18 题。双路第一不保证是正确证据，两组题的难度也可能不同。下一步可固定 16 个候选席位，留一个给两路共同的第一名，检查补回和挤掉的证据。</p></details>
  <details class="v1Detail"><summary>扩展 200 问 · MEME ${n.cells.meme.toFixed(2)}　MemoryAgentBench ${n.cells.mab.toFixed(2)}</summary>
  <p>MEME 前测 60 问用于核对先验能力，后测 84 问按六任务等权。精确回忆 12/12，聚合 1/12，追踪 6/12，删除 2/12，级联 1/21，缺失 0/15。</p>
  <p>MemoryAgentBench 共 56 问。准确检索 25.00，测试时学习 12.50，长程理解 23.00，冲突消解 0.00。23 问空召回照常作答计分。分类任务保留严格匹配，1 道冲突题标签缺少完整证据链，仍按原标答计分。</p></details></section>`;
}
function nativeCost() {
  const c = native900.cost;
  return `<section class="panel"><div class="agentHead"><b>Hindsight 原生 · 七套 900 问</b>${link("HindsightNative900","成本与复核")}</div>
  <div class="agentScroll"><table class="rpTable"><thead><tr><th>范围</th><th>建库含初始化</th><th>Reader</th><th>Judge</th><th>已知总 tokens</th><th>Recall P50 / P95</th></tr></thead><tbody><tr><th>Mini900</th>${[c.retain,c.infer,c.judge,c.retain+c.infer+c.judge].map(v=>`<td>${v.toLocaleString("en-US")}</td>`).join("")}<td>0.853 / 1.860 s</td></tr></tbody></table></div>
  <div class="agentFoot">耗时约 5 小时 26 分钟。11 次故障均已恢复，缺失用量未计入。检索在本地运行。没有账单，货币成本留空。</div></section>`;
}
function memoryBySuite() {
  const d = {methods: {...CITATIONS.complete700.methods, hindsight:native900}};
  return `<div class="panel"><div class="agentHead"><b>分项读取量 · 平均 Memory tokens / 题</b><small>各列 140 题，cl100k_base</small></div>
 <div class="agentScroll"><table id="memoryFive" class="rpTable"><thead><tr><th>方法</th>${formalBenchmarks.map(([, name]) => `<th>${name}</th>`).join("")}</tr></thead><tbody>${formalMethods
   .filter(([id]) => d.methods[id])
   .map(
     ([id, name]) =>
       `<tr><th scope="row">${name}</th>${formalBenchmarks.map(([k]) => `<td>${Math.round(d.methods[id].byMemory[k]).toLocaleString("en-US")}</td>`).join("")}</tr>`,
   )
   .join("")}</tbody></table></div></div>`;
}

function miniEvidence(d) {
  const fmt = (n) => n.toLocaleString("en-US");
  const a = d.inference,
    b = d.judge;
  return `<div class="miniHead"><h2>相对无记忆的变化 · 每组 700 题</h2><span>${link("Mini700Five", "五组报告")} · ${link("Mini700", "复跑手册")}</span></div>
 <div class="miniPairs">${formalMethods
   .filter(([id]) => id !== "none" && d.methods[id])
   .map(([id, name]) => {
     const x = d.methods[id];
     return `<article><strong>${name}</strong><p>相对无记忆　<b>↑ ${x.up} 题</b>　<span>↓ ${x.down} 题</span></p><small>增益 95% 区间 [${x.ci.map((z) => z.toFixed(2)).join(", ")}]　·　平均 ${fmt(Math.round(x.memory))} memory tokens</small></article>`;
   })
   .join(
     "",
   )}</div><p>KoKoRo 使用本机 Workspace 首包，未启用 Luna 复核。本组配对使用旧版回放与原时间边界。原生 Recall 另列，未纳入本组区间。</p>
 <details><summary>采样、用量与复算记录</summary><p>每组 140 题，覆盖 217 段历史。开发题重合 0 道，394 道题和开发集共享历史。各组按原始题型占比分层，增益区间按历史聚类配对重采样 5,000 次。BEAM 先对题内各评分点取均值。下表用上游已有分数检查样本代表性。</p>
 <div class="agentScroll"><table class="rpTable"><thead><tr><th>切分</th><th>全量题数</th><th>样本历史</th><th>题型最大偏差</th><th>归档全集</th><th>归档样本</th></tr></thead><tbody>${formalBenchmarks
   .map(([k, name]) => {
     const x = d.sample[k];
     return `<tr><th>${name}</th><td>${fmt(x.n)}</td><td>${x.histories}</td><td>${x.maxGap.toFixed(2)} pp</td><td>${x.original.toFixed(2)}</td><td>${x.subset.toFixed(2)}</td></tr>`;
   })
   .join("")}</tbody></table></div>
 <p>首批三组作答 ${fmt(a.unique)} 次，判分 ${fmt(b.references)} 项，去重后 ${fmt(b.unique)} 次模型判分。有效回执合计 ${((a.totalTokens + b.totalTokens) / 1e6).toFixed(2)} M token。技术补试 ${a.retries + b.retries} 次。其余两组复用 280 份 LoCoMo 答卷，补齐 1,120 份新答卷。点击方法名查看来源和校验摘要。</p></details>`;
}
const signedPoints = (x) => (x > 0 ? "+" : "") + x.toFixed(2);
const intervalText = (x) => "[" + x.map((v) => v.toFixed(2)).join(", ") + "]";
function locomoPanel() {
  const d = CITATIONS.locomo140;
  const methods = formalMethods.filter(([id]) => d.methods[id]);
  const mem = d.mem0;
  return `<div class="panel"><div class="agentHead"><b>LoCoMo · 五种方法同题对照</b><span>${link("BenchmarkV1", "复现实验")}　<a download href="${library}Notes/LoCoMo140.csv">逐题 CSV ↗</a></span></div>
 <div class="agentScroll"><table class="rpTable qaCompare"><thead><tr><th>方法</th><th>答对 / 总题数</th><th>正确率 ↑</th><th>相对首包 · 胜 / 负</th><th>差值 pp · 95% 区间</th><th>Memory tokens / 题</th><th>Reader P50</th></tr></thead>
 <tbody>${methods
   .map(([id, name]) => {
     const x = d.methods[id],
       ref = id === "workspace";
     return `<tr><th scope="row">${name}</th><td>${x.good} / ${x.n}</td><td><b>${x.accuracy.toFixed(2)}%</b></td><td>${ref ? "对照" : x.up + " / " + x.down}</td><td>${ref ? "—" : signedPoints(x.pp) + "　" + intervalText(x.ci)}</td><td>${Math.round(x.memory).toLocaleString("en-US")}</td><td>${x.p50.toFixed(2)} s</td></tr>`;
   })
   .join("")}</tbody></table></div>
 <div class="agentFoot">沿用 Mini700 的 140 题与 AMB 裁判。以 KoKoRo 首包为对照，按 10 段对话配对重采样 10,000 次。时延仅含作答，跨批次受排队影响。此处只看 LoCoMo 单项，Mem0 和 RAW-RAG 为本机适配。</div>
 <details class="v1Detail"><summary>事后配对比较 · 三组差值的区间均包含零</summary>
 <div class="agentScroll"><table class="rpTable"><thead><tr><th>方法</th><th>对照</th><th>仅方法正确</th><th>仅对照正确</th><th>差值 pp</th><th>95% 区间</th></tr></thead><tbody>${d.exploratory.map(x=>`<tr><th>${methods.find(([id])=>id===x.left)[1]}</th><td>${methods.find(([id])=>id===x.right)[1]}</td><td>${x.up}</td><td>${x.down}</td><td>${signedPoints(x.pp)}</td><td>${intervalText(x.ci)}</td></tr>`).join("")}</tbody></table></div>
 <p>三组记忆长度与生成方式均不同，只有 10 段历史。未做多重比较校正，本次结果不足以确认三者的稳定名次。</p></details>
 <details class="v1Detail"><summary>题型拆分与复现差异</summary>
 <div class="agentScroll"><table class="rpTable"><thead><tr><th>答对 / 总题数</th>${Object.keys(
   d.groups,
 )
   .map((g) => `<th>${g}</th>`)
   .join("")}<th>技术无效</th></tr></thead><tbody>${methods
   .map(
     ([id, name]) =>
       `<tr><th>${name}</th>${Object.entries(d.groups)
         .map(([g, n]) => `<td>${d.methods[id].groups[g]} / ${n}</td>`)
         .join("")}<td>${d.methods[id].invalid}</td></tr>`,
   )
   .join("")}</tbody></table></div>
 <p>Mem0 OSS 2.2.1 按 ${mem.ingestion} 个会话批次写入 ${mem.memories} 条记忆，抽取消耗 ${(mem.writeTokens / 1e6).toFixed(2)} M tokens。每题平均返回 ${mem.meanHits} 条，覆盖该段对话已写事实的 ${mem.meanPercent}%，其中 ${mem.full} 题取回全部。使用本地 Qdrant 与 MiniLM，未启用可选的关键词与实体检索。</p>
 <p>RAW-RAG 使用作者切窗、排序与原文扩展代码，替换为 MiniLM 与 BGE。全体 16,017 对问窗组合中有 ${d.rawrag.candidates.toLocaleString("en-US")} 对进入重排，候选筛选压力很低。Hindsight 为存档文本回放。各方法的建库与检索成本不可直接比较。</p></details></div>`;
}
const sdeNames = {
  none: "No Memory",
  workspace: "KoKoRo · 首包",
  hindsight: "Hindsight · Reflect 回放",
};
function sdeResults(d) {
  const fraction = (a) => a.join(" / ");
  return `<div class="panel"><div class="agentHead"><b>首次提交通过全部测试</b><small>95% 区间按${d === CITATIONS.sde61.cluster28 || d === CITATIONS.sde61.remaining33 ? "相同题面" : "任务 ID"}聚类</small></div>
 <div class="agentScroll"><table class="rpTable" id="sdeAll"><thead><tr><th>记忆条件</th><th>第 1 轮</th><th>第 2 轮</th><th>第 3 轮</th><th>总通过 / 总提交</th><th>通过率 ↑</th><th>95% 区间</th><th>Memory tokens / 题</th><th>平均用时</th></tr></thead><tbody>
 ${Object.entries(d.arms)
   .map(
     ([id, x]) =>
       `<tr><th scope="row">${sdeNames[id]}</th>${x.byRound.map((v) => `<td>${fraction(v)}</td>`).join("")}<td>${x.good} / ${x.n}</td><td><b>${x.accuracy.toFixed(2)}%</b></td><td>${intervalText(x.ci)}</td><td>${x.memory.toFixed(1)}</td><td>${x.seconds.toFixed(1)} s</td></tr>`,
   )
   .join("")}</tbody></table></div>
 <div class="agentFoot">每轮都用同一组题。Hindsight 在 ${d.arms.hindsight.empty} 次提交中无归档文本，按空包计入。记忆长度按 o200k_base 统计。用时包含容器启动，未含建库、检索与判分。</div></div>
 <div class="panel"><div class="agentHead"><b>配对增益</b><small>同一题、同一轮，比较两份补丁</small></div>
 <div class="agentScroll"><table class="rpTable" id="sdeDelta"><thead><tr><th>方法</th><th>对照</th><th>仅方法通过</th><th>仅对照通过</th><th>净增次数</th><th>差值 pp</th><th>95% 区间</th></tr></thead><tbody>${d.pairs.map((x) => `<tr><th>${sdeNames[x.a]}</th><td>${sdeNames[x.b]}</td><td>${x.up}</td><td>${x.down}</td><td>${x.up - x.down}</td><td>${signedPoints(x.pp)}</td><td>${intervalText(x.ci)}</td></tr>`).join("")}</tbody></table></div>
 <details class="v1Detail"><summary>按决策来源和缺陷类型查看通过数</summary><div class="agentScroll"><table class="rpTable"><thead><tr><th>方法</th><th>历史提交</th><th>开发者会话</th><th>后续修订</th><th>人为植入</th><th>真实函数</th></tr></thead><tbody>${Object.entries(
   d.arms,
 )
   .map(
     ([id, x]) =>
       `<tr><th>${sdeNames[id]}</th>${[...Object.values(x.bySource), ...Object.values(x.byTier)].map((v) => `<td>${fraction(v)}</td>`).join("")}</tr>`,
   )
   .join("")}</tbody></table></div></details>
 <div class="agentFoot">三组均能查 Git 和会话。Reflect 归档中有的直接给出修复思路。结果只说明提供这些文本时的首次修复表现，无法单独归因于检索算法。未开放首轮失败后的反馈。</div></div>`;
}
function sdeHeader() {
  return `<div class="rpStrip"><strong>本机实测 · SDE-Bench</strong><span>Codex 原生指令 · AMB base · gpt-6-luna high</span><a download href="${library}Notes/SDE61.csv">逐题 CSV ↗</a>${link("BenchmarkV1", "实验记录")}</div>
 <div class="rpTools"><div class="rpSwitch" id="sdeMode"><button data-sde="all" aria-pressed="true">全部 61 题</button><button data-sde="rest" aria-pressed="false">排除先导 12 题</button><button data-sde="family" aria-pressed="false">按 28 个题面聚类</button><button data-sde="fresh" aria-pressed="false">排除同题面后 33 题</button></div><span>各做 3 轮，首轮沿用先导实验的 36 次提交</span></div>
 <p class="caption">61 个任务共用 28 种缺陷描述，同一描述可能对应不同历史。后两项为探索性分析，按相同描述整组重采样。排除先导题面后剩 16 种描述。</p><div id="sdePrimary">${sdeResults(CITATIONS.sde61)}</div>`;
}

// Measured arms and protocol proposals deliberately live in different sets.
const memoryBook = JSON.parse($("#memoryMethods").textContent);
const memoryRepo = "https://github.com/floatingstarZ/Kokoro/blob/memory/v0.00.0/";
const fileSource = (name) => memoryRepo + "benchmarks/filesearch/" + name;
const fileGuide = (id) => "?view=method-guide&atlas=files&algo=" + encodeURIComponent(id);
const dataRoot = memoryRepo + "benchmarks/results/";
const sampleGroups = {
  all: [
    "Mini900",
    [140, 140, 140, 140, 140, 144, 56],
    "含开发 189 题和留出 711 题。老基线只测了核心五套。按五项均分排列，模型、提示与预算差异见各方法。",
  ],
  test: [
    "留出 711",
    [112, 110, 111, 108, 110, 118, 42],
    "第一轮留出。主比较为 Lite8 对 F8。旧基线按相同题号取子集，修订过日期或前缀的结果只作参考。",
  ],
  confirm: [
    "追加 300",
    [40, 40, 40, 40, 40, 72, 28],
    "第一轮追加公开题 X300，独立列示。这里没有同题 No Memory，Gain 留空。",
  ],
  Y528: [
    "留出 Y528",
    [80, 80, 80, 80, 80, 72, 56],
    "第二轮留出，预选比较为 Ask 对 W2。Index 得分最高属于事后观察。跨轮题目与历史可能重叠，不合并样本。",
  ],
};
const panelNames = {
  ...Object.fromEntries(Object.entries(sampleGroups).map(([k, [name]]) => [k, name])),
  dev: "开发 189 内",
  D189: "二轮开发 D189",
  K100: "选拔 K100",
  Z200: "标准提示 Z200",
  Days45: "日期目录 45",
  Days189: "日期目录 189",
  Read45: "阅读 45",
  Read189: "阅读 189",
  Links45: "关联检索 45",
  Unread45: "增量补读 45",
  Window45: "选窗 45",
  VerifyW: "W2 回放 189",
};
const showScore = (v, signed = false) =>
  Number.isFinite(v) ? (signed && v > 0 ? "+" : "") + v.toFixed(2) : "—";
const showCount = (v) => (Number.isFinite(v) ? Math.round(v).toLocaleString("en-US") : "—");
const memoryTypes = {
  程序检索: "teal",
  条件搜索: "indigo",
  分步搜索: "indigo",
  自主搜索: "blue",
  证据回放: "amber",
  套件特化: "amber",
  模型建库: "teal",
  原提示对照: "slate",
  作答对照: "slate",
  直接输入: "slate",
  无记忆: "slate",
  待核验: "slate",
};
const typeMark = (name) => `<span class="methodType mt-${memoryTypes[name]}">${name}</span>`;
const trackContract = () => `<div class="trackTerms">
  <div><b>起点</b><p>Main 只拿题面、任务规则和 Skill，开局零历史注入。允许不查。需要证据时由同一 Agent 搜索、打开原文、追问或停止。</p></div>
  <div><b>预算 M</b><p>每题记忆工具至多 5 次。返回合计至多 4,096 token，包含地址、元数据及重复内容。另报 Skill 长度、全程 token、调用数和 P95 耗时。</p></div>
  <div><b>公平对照</b><p>固定模型、档位、历史截止和判分。分别比较无工具、仅工具、工具加 Skill。各方法在开发集优化使用说明后冻结。选项可见性需单列，不能把选项词优势算给检索。</p></div>
  </div><p>当前仅有工具原型。M 限制记忆交付量，全程推理预算仍待锁定。此页所有已有分数来自早期协议。<a href="${fileGuide("TrackB")}">查看交互图和接口 →</a></p>`;

function sourceDirectory() {
  return `<details class="panel dataDirectory" id="datasetUrls">
    <summary>数据集 URL <span>7 个问答套件 · 1 个编码任务 · 固定版本与文件校验值</span></summary>
    <div><p>链接指向实验指定版本。前五套采用 AMB 转换后的问题与历史，扩展项使用各自的原始发布。Mini 题号、抽样方法及逐题结果见 <a target="_blank" rel="noopener" href="${dataRoot}README.md">结果与复核说明 ↗</a>。</p>
    ${Object.entries(memoryBook.datasets)
      .map(
        ([key, d]) => `<div class="sourceLine" data-source="${key}">
      <b>${escapeText(d.name)}<small>n = ${d.n}${key === "sde" ? " · 不计主榜" : ""}</small></b>
      <div><a href="${d.url}" target="_blank" rel="noopener">${d.url}</a>
        ${
          d.files.length
            ? `<details><summary>${d.files.length} 个数据文件和 SHA-256</summary>${d.files
                .map(
                  (f) =>
                    `<p><a target="_blank" rel="noopener" href="${f.url}">${escapeText(f.name)} ↗</a><code>${f.sha256}</code></p>`,
                )
                .join("")}</details>`
            : ""
        }
      </div></div>`,
      )
      .join("")}</div></details>`;
}
function installDataLinks(target) {
  target.insertAdjacentHTML("beforebegin", sourceDirectory());
  if (location.hash === "#datasetUrls") {
    $("#datasetUrls").open = true;
    requestAnimationFrame(() => $("#datasetUrls").scrollIntoView());
  }
}

function mainRows(panel) {
  const { cards, panels } = memoryBook;
  const types = {
    none: "无记忆",
    upstream: "证据回放",
    hindsight: "模型建库",
    mem0: "模型建库",
    rawrag: "程序检索",
    workspace: "程序检索",
    full: "直接输入",
    bm25: "程序检索",
    dense: "程序检索",
  };
  const previous = formalMethods.map(([id, name, ref]) => ({
    id,
    name,
    ref,
    kind: types[id] || "待核验",
    source: id === "hindsight" ? "native" : id,
    base: true,
  }));
  previous.push({
    id: "dense15",
    name: "Dense15 · 向量",
    kind: "程序检索",
    source: "dense15",
    base: true,
  });
  const rows = panel === "all" ? previous : previous.filter((r) => panels[panel][r.source]);
  for (const id of Object.keys(panels[panel])) {
    if (cards[id]) rows.push({ id, source: id, name: id, kind: cards[id].kind });
  }
  for (const row of rows) row.result = panels[panel][row.source];
  return rows.sort((a, b) => (b.result?.mi ?? -1) - (a.result?.mi ?? -1));
}

function mountMainTable(version, source, accepted, label) {
  const table = $("#mainTable");
  const picker = $("#scopePicker");
  const typeFilter = $("#methodFilter");
  const suites = [...formalBenchmarks, ...expansionBenchmarks];
  let panel = Object.hasOwn(sampleGroups, params.get("scope")) ? params.get("scope") : "all";
  let filter = params.get("type") || "";
  const { panels, cards, datasets } = memoryBook;
  // Keep both old validations and original high precision for the original v1 rows.
  for (const [id, cells] of Object.entries(accepted)) {
    const result = panels.all[id === "hindsight" ? "native" : id];
    for (const [i, [key]] of suites.entries()) {
      if (cells[key] != null && Math.abs(cells[key] - result.scores[i]) > 1e-6)
        throw Error("Inconsistent historical cell " + id + "/" + key);
    }
  }
  picker.innerHTML = Object.entries(sampleGroups)
    .map(([key, [title]]) => `<button type="button" data-scope="${key}">${title}</button>`)
    .join("");
  function render(sync) {
    const [title, counts, scopeText] = sampleGroups[panel];
    const candidates = mainRows(panel);
    const options = [...new Set(candidates.map((row) => row.kind))];
    if (!options.includes(filter)) filter = "";
    typeFilter.innerHTML =
      '<option value="">全部类型</option>' + options.map((k) => `<option>${k}</option>`).join("");
    typeFilter.value = filter;
    picker
      .querySelectorAll("button")
      .forEach((b) => b.setAttribute("aria-pressed", String(b.dataset.scope === panel)));
    const rows = candidates.filter((row) => !filter || row.kind === filter);
    const baseline = panels[panel].none?.mi;
    const csv = [
      [
        "Method",
        "Type",
        "Date",
        "Memory Index",
        ...formalBenchmarks.map(([, n]) => n),
        "Gain",
        ...expansionBenchmarks.map(([, n]) => n + " (extension)"),
        "Reference",
        "Protocol",
        "Version",
        "Sample",
        "N",
        "Mean tokens incl judge",
        "Response P95 (s)",
        "Search model calls",
        "Mean memory tokens",
        ...suites.map(([, n]) => n + " data URL"),
      ],
    ];
    const header = (k, name, ref, i) => {
      const date = ref
        ? citation(ref)
        : `<a class="cite" href="${source(k)}" target="_blank" rel="noopener">快照 2026.11 ↗</a>`;
      return `<th scope="col"${i >= 5 ? ' class="mcExt"' : ""}><a class="sourceTitle" title="打开固定版本数据" href="${datasets[k].url}" target="_blank" rel="noopener">${name} · n=${counts[i]}</a>${date}</th>`;
    };
    const cols = suites.map(([k, n, r], i) => header(k, n, r, i));
    const lines = rows.map(({ id, name, ref, kind, base, result }) => {
      const own = cards[id];
      const mi = result?.mi;
      const gain = mi == null || baseline == null ? null : mi - baseline;
      const marks = result?.scores ?? Array(7).fill(null);
      const nameTag = base ? label(id, name) : "Codex + " + id;
      const localDate = own ? (own.stage === "二轮" ? "2026-12-31" : "2026-12-30") : "";
      const protocol = !result
        ? "未评测"
        : own
          ? (panel === "Y528" ? "FS2 Y528" : "FS900 " + panel) + " · " + own.budget
          : id === "hindsight"
            ? "Mini900 原生 · 修订日期与前缀"
            : id === "upstream"
              ? "Mini700 归档回放"
              : "Mini700 历史基线";
      const code = own ? fileSource(own.code.split(" ")[0]) : "";
      const headline = own
        ? `<a class="toMethod" href="${fileGuide(id)}" title="${escapeText(own.name)}">${id}<span>${escapeText(own.name)}</span></a>`
        : id === "dense15"
          ? '<a class="toMethod" href="#rerankScores">Dense15 · 向量</a>'
          : `<button data-formal="${id}">${escapeText(name)}</button>`;
      const date = ref
        ? citation(ref)
        : own
          ? `<a class="cite" href="${code}" target="_blank" rel="noopener" title="${localDate} · 本地研究记录，查看实现">${localDate.slice(0, 7).replace("-", ".")} ↗</a>`
          : "—";
      csv.push([
        nameTag,
        kind,
        ref ? refs[ref].date : localDate,
        mi,
        ...marks.slice(0, 5),
        gain,
        ...marks.slice(5),
        ref ? refs[ref].url : code,
        protocol,
        version,
        title,
        result?.n,
        ...(result?.costs ?? [null, null, null, null]),
        ...suites.map(([k]) => datasets[k].url),
      ]);
      const cells = marks.map(
        (v, i) =>
          `<td data-suite="${suites[i][0]}"${i >= 5 ? ' class="mcExt" data-extra="' + suites[i][0] + '"' : ""}${v == null ? ' aria-label="未评测"' : ""}>${showScore(v)}</td>`,
      );
      return `<tr data-entry="${id}" class="${mi == null ? "missing" : "measured"}">
        <th scope="row">${headline}</th><td>${typeMark(kind)}</td><td>${date}</td>
        <td class="mainValue">${showScore(mi)}</td>${cells.slice(0, 5).join("")}
        <td class="mainValue">${showScore(gain, true)}</td>${cells.slice(5).join("")}</tr>`;
    });
    table.innerHTML = `<thead><tr><th scope="col">方法 · Codex +</th><th scope="col">方法类型</th><th scope="col">日期 / 引用</th><th scope="col" class="mainValue">Memory Index ↑</th>${cols.slice(0, 5).join("")}<th scope="col" class="mainValue">Gain ↑</th>${cols.slice(5).join("")}</tr></thead><tbody>${lines.join("")}</tbody>`;
    table.setAttribute("aria-label", title + " 核心结果与扩展基准，按五项均分排序");
    $("#scopeNote").textContent = scopeText;
    const n = rows.filter((r) => r.result?.mi != null).length;
    $("#rankingCount").textContent =
      `${n} 组实测${rows.length > n ? " · " + (rows.length - n) + " 待测" : ""}`;
    $("#mainCoverage").textContent =
      `${title} · 核心 ${counts.slice(0, 5).reduce((a, b) => a + b)} 题 · 5 项等权`;
    $("#mainExport").onclick = () => saveCsv(csv, "Memory-" + panel + (filter ? "-" + filter : ""));
    if (sync) {
      const url = new URL(location.href);
      url.hash = "";
      url.searchParams.set("scope", panel);
      if (filter) url.searchParams.set("type", filter);
      else url.searchParams.delete("type");
      history.replaceState(null, "", url);
    }
  }
  picker.onclick = (e) => {
    const b = e.target.closest("[data-scope]");
    if (b) {
      panel = b.dataset.scope;
      filter = "";
      render(true);
    }
  };
  typeFilter.onchange = () => {
    filter = typeFilter.value;
    render(true);
  };
  $("#trackTerms").innerHTML = trackContract();
  installDataLinks($("#sample900"));
  render(false);
}

// The arrows name the controller, the physical read and the answerer. They do
// not imply that a frozen experiment used an interactive Main session.
function methodSequence(id) {
  const card = memoryBook.cards[id];
  const active = id === "TrackB";
  const conditional = card.kind === "条件搜索";
  const fixed =
    ["程序检索", "作答对照"].includes(card.kind) ||
    ["OF1", "W2std", "OF8", "F1", "S4plain"].includes(id);
  const standard = ["原提示对照", "作答对照"].includes(card.kind);
  let actors, steps, note;
  if (active) {
    actors = [
      ["用户", "任务"],
      ["Main · Codex", "同一 LLM"],
      ["工具服务", "程序 · 计量"],
      ["记忆文件", "FTS5 + 原文"],
    ];
    steps = [
      [0, 1, "问题 + 可用 Skill"],
      [1, 2, "按需 search(词)"],
      [2, 3, "授权前缀内检索"],
      [3, 1, "原文片段、地址和余量", 1],
      [1, 2, "按需 open(地址)"],
      [2, 3, "读取同文件邻段"],
      [3, 1, "返回证据，累计扣量", 1],
      [1, 0, "停止并作答", 1],
    ];
    note =
      "方案示意。中间两次操作均可省略或重复。执行检索的程序只提供工具，读证据和回答的是同一 Main。";
  } else if (id === "HReplay") {
    actors = [
      ["评测程序", "匹配题号"],
      ["归档存储", "公开返回文本"],
      ["Reader", "Codex · LLM"],
      ["评分器", "按题型"],
    ];
    steps = [
      [0, 1, "匹配题目与截止点"],
      [1, 0, "返回归档原文", 1],
      [0, 2, "证据 + 标准提示"],
      [2, 3, "新生成的回答"],
      [3, 0, "同题判分", 1],
    ];
    note = "回放只替换证据的来源，不测原系统检索速度。";
  } else if (id === "S4state") {
    actors = [
      ["历史", "已授权前缀"],
      ["建库模型", "LLM"],
      ["条件图", "程序校验"],
      ["Reader", "Codex · LLM"],
    ];
    steps = [
      [0, 1, "当前时间点原话"],
      [1, 2, "行号与字段依赖"],
      [2, 0, "核对原文引用"],
      [0, 2, "合法地址", 1],
      [2, 3, "生效状态与短原文"],
      [3, 0, "提交作答", 1],
    ];
    note = "本图包含建库。依赖的提出由模型负责，校验与级联失效由程序执行。";
  } else if (["WindowAgent", "WindowRule"].includes(id)) {
    actors = [
      ["检索程序", "Index + W2"],
      ["两份证据", "共同与独有"],
      ["选窗器", fixed ? "程序" : "独立 LLM"],
      ["存档", "回答与判分"],
    ];
    steps = [
      [0, 1, "取两份真实窗口"],
      [1, 2, "三组差异预览"],
      [2, 3, "选 stay / open"],
      [3, 0, "读对应既有结果", 1],
    ];
    note = "仅选择步骤参与本次比较，回答和判分沿用原有存档。";
  } else if (fixed) {
    actors = [
      ["评测程序", "题面与范围"],
      ["检索程序", "排序与编排"],
      ["文件 / 索引", "原文 + FTS5"],
      ["Reader", "Codex · LLM"],
    ];
    steps = [
      [0, 1, "检索用问题"],
      [1, 2, id === "Index" ? "日期与词法" : id === "Links" ? "关联扩展" : "选候选地址"],
      [2, 1, "返回命中原文", 1],
      [1, 2, id === "W2" ? "检查首轮原文" : "按预算核对选段"],
      [2, 0, "交付可见证据", 1],
      [0, 3, standard ? "与对照相同的证据，切换作答说明" : "加入作答要求和已选证据"],
      [3, 0, "提交答案，独立计分", 1],
    ];
    note =
      card.kind === "作答对照"
        ? "检索沿用已有视图，图中展示证据来源。本次改变的是作答说明。"
        : "在线决策由程序执行。图中只标明作答模型，判分阶段另计。";
  } else {
    actors = [
      ["调度程序", "题面与权限"],
      ["文件 / 索引", "原文 + FTS5"],
      ["搜索模型", "独立 LLM"],
      ["Reader", "Codex · LLM"],
    ];
    const action = ["Q8", "Ask", "Gate"].includes(id)
      ? "补充查询词"
      : ["RM8", "R8"].includes(id)
        ? "只留补查词"
        : id === "S5"
          ? "临时目录及行号"
          : "选址或补查词";
    steps = [
      [0, 1, "首轮检索"],
      [1, 0, "候选与结构", 1],
      [0, 2, conditional ? "仅触发时发送检索请求" : "问题或候选预览"],
      [2, 0, action, 1],
      [0, 1, "校验并取证据"],
      [1, 3, standard ? "原证据 + 标准提示" : "选定原文 + 作答提示"],
      [3, 0, "独立作答，另行判分", 1],
    ];
    note =
      "图示为可触发的模型路径。" +
      (conditional ? "条件不满足时走程序分支。" : "不同档案可能省略部分步骤。") +
      "搜索与作答在不同会话，预览计入总消耗。";
  }
  const x = [99, 300, 501, 702],
    end = 68 + steps.length * 42;
  return `<figure class="memSequence"><div tabindex="0" role="region" aria-label="${id} 的参与者及时序">
    <svg role="img" aria-label="${id} 交互时序" viewBox="0 0 801 ${end + 8}">
    ${actors
      .map(
        (
          [head, sub],
          i,
        ) => `<g transform="translate(${x[i]},0)" class="${sub.includes("LLM") ? "model" : "program"}">
      <path d="M0 53 V${end}" stroke-dasharray="4 5" stroke="#c9d1e2"/>
      <rect x="-88" y="4" width="176" height="49" rx="7"/>
      <text y="24">${head}</text><text class="roleInfo" y="42">${sub}</text></g>`,
      )
      .join("")}
    ${steps
      .map(([a, b, msg, back], i) => {
        const y = 92 + i * 42,
          dir = b > a ? 1 : -1,
          stroke = back ? "#087562" : "#514ac1";
        return `<g><path d="M${x[a]} ${y} H${x[b] - dir * 6}" stroke="${stroke}" stroke-width="1.5"${back ? ' stroke-dasharray="5 3"' : ""}/>
        <path d="M${x[b]} ${y} l${-dir * 8} -4 v8 z" fill="${stroke}"/>
        <text x="${(x[a] + x[b]) / 2}" y="${y - 7}" class="sendInfo">${msg}</text></g>`;
      })
      .join("")}</svg></div><figcaption>${note}</figcaption></figure>`;
}

function methodResults(id) {
  const { panels, cards } = memoryBook;
  const other = cards[id].compare;
  const studies = Object.keys(panelNames).filter((key) => panels[key]?.[id]);
  if (!studies.length)
    return `<section class="fileSection"><h3>评测约定 · 待冻结</h3>${trackContract()}</section>`;
  const row = (key, m) => {
    const f = panels[key][m];
    return `<tr${m === id ? ' class="isCurrent"' : ""}><th>${panelNames[key]}</th><th>${m}</th>
    <td>${f.n}</td><td><b>${showScore(f.mi)}</b></td>${f.scores.map((s) => `<td>${showScore(s)}</td>`).join("")}
    <td>${showCount(f.costs[3])}</td><td>${showCount(f.costs[0])}</td><td>${showScore(f.costs[1])}</td><td>${showCount(f.costs[2])}</td></tr>`;
  };
  return `<section class="fileSection"><h3>实测与对照 <small>${id} · ${other}</small></h3>
    <div class="methodScroll" role="region" tabindex="0" aria-label="分题单成绩与平均成本">
      <table><thead><tr><th>题单</th><th>方法</th><th>题数</th><th>Index</th><th>Long</th><th>LoCoMo</th><th>Persona</th><th>BEAM</th><th>Life</th><th>MEME</th><th>MAB</th><th>可见 token</th><th>总 token</th><th>P95 秒</th><th>搜索调用</th></tr></thead>
      <tbody>${studies.map((key) => row(key, id) + (panels[key][other] ? row(key, other) : "")).join("")}</tbody></table></div>
      <p class="fileNote">同题单下并列显示可用对照，题数不同不能直接相减。Index 只取前五套等权。可见与总 token 均为每题均值，总量含判分，P95 为响应耗时，搜索调用按整组搜索模型次数统计。缺测用 — 。开发、回放与子样有重叠。</p>
    </section>`;
}

function methodExamples(id) {
  const cases = [
    [
      "age",
      "LongMemEval-S · c18a7dc8",
      "比大学毕业时年长几岁？",
      "@299 提到现在 32 岁，@392 给出毕业时 25 岁。两条合在一起才有 7 岁的差值。",
      "AM8",
      "RM8",
    ],
    [
      "day",
      "LongMemEval-S · ce6d2d27",
      "调酒课在星期几？",
      "6 月 16 日的周四后来改为周五。@9、@190、@199 同时可见仍能得到不同答案。这里要排查选段位置和读法。",
      "AM8",
      "F8",
    ],
    [
      "gift",
      "LoCoMo · conv-48_q57",
      "哪天送出了游戏机？",
      "8 月 19 日会话的 @403 提到 17 日。各组都收到该行，Ask 仍把月份答成 9 月。不能简单归因为没找到原文。",
      "Index",
      "Ask",
    ],
  ];
  const available = cases.filter(([key]) => memoryBook.examples[key][id]);
  if (!available.length) return "";
  return `<section class="fileSection"><h3>从原文到判分 <small>封存样例 · 回答摘要</small></h3>
    <div class="traceGrid">${available
      .map(([key, src, q, lead, a, b]) => {
        const group = memoryBook.examples[key];
        const picks = [...new Set([id, memoryBook.cards[id].compare, a, b])].filter(
          (k) => group[k],
        );
        return `<article><small>${src}</small><h4>${q}</h4><p>${lead}</p>
      ${picks
        .map((k) => {
          const [n, c, ids, answer, score] = group[k];
          return `<div class="traceAnswer"><div><b>${k}</b>　${showCount(n)} token · 搜索模型 ${c} 次</div>
          <span>${ids.length ? ids.map((n) => "@" + n).join(" · ") : "目标行未展示"}</span>
          <strong class="${score ? "ok" : "miss"}">${answer}　${score} 分</strong></div>`;
        })
        .join("")}</article>`;
      })
      .join(
        "",
      )}</div><p class="fileNote">仅列与这道题有关的目标地址及原判分。可见不代表采信，单题差异不支持因果归因。</p></section>`;
}

function mountFileGuide(container, search) {
  const { cards } = memoryBook;
  const requested = new URL(location.href).searchParams.get("algo");
  let active = Object.hasOwn(cards, requested) ? requested : "TrackB";
  const stages = {
    方案: "Track B · 设计",
    正式: "第一轮 · 正式",
    二轮: "第二轮 · 实验和对照",
    开发: "第一轮 · 开发",
  };
  container.innerHTML = `<div class="filesLayout">
    <aside><div class="filePicker"><label for="chooseFile">浏览方案</label><select id="chooseFile"></select></div>
      <div class="filesList" tabindex="0" aria-label="全部文件方案"></div></aside>
    <article class="fileDetail" aria-live="polite"></article></div>`;
  const side = container.querySelector(".filesList"),
    picker = container.querySelector("#chooseFile"),
    content = container.querySelector(".fileDetail");
  function paintFile(sync, bring = false) {
    const card = cards[active];
    const ref = card.compare;
    const story =
      card.stage === "二轮"
        ? "?view=file-search&study=v2"
        : card.stage === "开发"
          ? "?view=file-search&sample=dev"
          : "?view=file-search";
    const codeLink = (f) => `<a target="_blank" rel="noopener" href="${fileSource(f)}">${f} ↗</a>`;
    const build =
      active === "HReplay"
        ? "这组直接读取上游在每道题上已经返回的文本。可核对原始存档与题号，不能从存档重建当时的索引。"
        : "先只取提问时可见的历史，按会话或记录组织文件，保留原始顺序、角色和日期。长段落按 cl100k_base 切分，每段至多 450 token。FTS5 索引记录正文、说话人、日期和来源，行地址指回原文。";
    content.innerHTML = `<header><div class="fileMeta">${typeMark(card.kind)}<span>${stages[card.stage]}</span>
      <a class="compareFile" data-file="${ref}" href="${fileGuide(ref)}">对照 ${ref} →</a></div>
      <h2>${active} <span>${escapeText(card.name)}</span></h2><p>${escapeText(card.lead)}</p>
      <div class="fileBudget">${escapeText(card.budget)}</div></header>
      <div class="fileFlow"><div><h3>执行流程</h3><ol>${card.steps
        .split("｜")
        .map((s) => `<li>${escapeText(s)}</li>`)
        .join("")}</ol></div>
      <div><h3>${active === "TrackB" ? "交互设计" : "执行时序"}</h3>${methodSequence(active)}</div></div>
      <div class="fileCaution"><b>解读边界</b><p>${escapeText(card.limit)}</p></div>
      <details class="fileBuild"><summary>${active === "HReplay" ? "回放数据来源" : "文件组织与基础检索算法"}</summary><p>${build}</p>
        ${
          active === "HReplay"
            ? ""
            : `<p>基础程序按原始问题、补充查询和可选的说话人范围分别检索。FTS5 的 BM25 列权重依次为 1、0.05、0.35、0.12。每条路综合排名与相对最高分，再按原文地址累加，原始问题权重 1.2，补查权重 1。各方案再决定保留哪些命中、日期和邻段。</p>
        <p>${codeLink("library.py")}　${codeLink("retrieve.py")}　${codeLink("directio.py")}</p>`
        }</details>
      ${methodResults(active)}${methodExamples(active)}
      <footer class="fileSource"><b>对应实现</b>${card.code.split(" ").map(codeLink).join(" ")}<a href="${story}">查看整轮实验 →</a></footer>`;
    picker.value = active;
    side.querySelectorAll("[data-file]").forEach((a) => {
      if (a.dataset.file === active) a.setAttribute("aria-current", "true");
      else a.removeAttribute("aria-current");
    });
    const current = side.querySelector("[aria-current]");
    if (current && side.clientHeight) {
      const delta = current.getBoundingClientRect().top - side.getBoundingClientRect().top;
      if (delta < 0 || delta + current.offsetHeight > side.clientHeight)
        side.scrollTop += delta - side.clientHeight / 3;
    }
    if (sync) {
      const url = new URL(location.href);
      url.hash = "";
      url.searchParams.set("atlas", "files");
      url.searchParams.set("algo", active);
      history.replaceState(null, "", url);
    }
    if (bring && container.getBoundingClientRect().top < 0)
      container.scrollIntoView({ block: "start" });
  }
  function filterFiles(sync = true) {
    const query = search.value.trim().toLowerCase();
    const found = Object.keys(cards).filter((k) =>
      [k, cards[k].name, cards[k].kind, cards[k].lead, cards[k].steps, cards[k].code]
        .join(" ")
        .toLowerCase()
        .includes(query),
    );
    if (!found.length) {
      side.innerHTML = "";
      picker.innerHTML = "";
      picker.disabled = true;
      content.innerHTML =
        '<p class="emptyFiles">此处没有匹配的文件方案。可在下方复现档案中继续查找，或更换搜索词。</p>';
      return;
    }
    picker.disabled = false;
    if (!found.includes(active)) active = found[0];
    side.innerHTML = "";
    picker.innerHTML = "";
    for (const [stage, label] of Object.entries(stages)) {
      const subset = found.filter((k) => cards[k].stage === stage);
      if (!subset.length) continue;
      picker.insertAdjacentHTML(
        "beforeend",
        `<optgroup label="${label}">${subset.map((k) => `<option value="${k}">${k} · ${escapeText(cards[k].name)}</option>`).join("")}</optgroup>`,
      );
      side.insertAdjacentHTML(
        "beforeend",
        `<section><h3>${label}<span>${subset.length}</span></h3>${subset
          .map(
            (k) =>
              `<a href="${fileGuide(k)}" data-file="${k}"><b>${k}</b><span>${escapeText(cards[k].name)}</span></a>`,
          )
          .join("")}</section>`,
      );
    }
    paintFile(sync);
  }
  container.onclick = (e) => {
    e.stopPropagation();
    const key = e.target.closest("[data-file]")?.dataset.file;
    if (!key || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return;
    e.preventDefault();
    active = key;
    if (!side.querySelector('[data-file="' + active + '"]')) {
      search.value = "";
      search.oninput?.();
      filterFiles();
    } else paintFile(true, true);
  };
  container.onchange = (e) => {
    e.stopPropagation();
    if (e.target === picker) {
      active = picker.value;
      paintFile(true);
    }
  };
  container.filterFiles = filterFiles;
  filterFiles(false);
}

function setupMain() {
  const sample = CITATIONS.mini900;
  const {meme, mab} = sample;
  $("#sampleDetails").innerHTML = `
    <p><b>核心五项 · 700 问</b>　题号和历史与 Mini700 v1 保持一致，已有成绩直接复用。五项等权，扩展样本单列。</p>
    <p><b>MEME · ${meme.questions} 问</b>　32K 干扰版 v1.1，生活与软件项目各 6 段。按情境保留前测 60 问、后测 84 问，在变更发生后追加写入。后测包含精确回忆、聚合、追踪和删除各 12 问，级联 21 问，缺失 15 问。按六任务宏平均。</p>
    <p><b>MemoryAgentBench · ${mab.questions} 问</b>　${mab.histories} 份历史，${mab.sources} 个来源各 ${mab.quota} 问。剔除先前题号和接口测试题，内置 LongMemEval 按提问时点截断。四项能力等权。8 道冲突题中有 1 道未能完整追溯多跳关系，保留原题并单独复核。</p>
    <p><b>校验状态</b>　最初对新增 200 问做本地词面接线时未作答或判分。Hindsight 原生已完成 900 问，扩展项独立报告。另见 <a href="?view=file-search">文件记忆实验</a> 的七套实测。样本用于小规模测试，分项题量不足以支持稳定排名。</p>
    <p><code>./benchmarks/mini900</code>　${link("Expansion","数据、抽样与复核记录")}　<a href="?view=benchmark-guide#extensionGuide">评分方式 →</a></p>
    <p><code>MEME · ${meme.driver}<br>MemoryAgentBench · ${mab.driver}</code></p>`;
  if (location.hash === "#sample900") {
    $("#sample900").open = true;
    requestAnimationFrame(() => $("#sample900").scrollIntoView());
  }
  const study = {...CITATIONS.mini700,methods:CITATIONS.complete700.methods};
  const accepted = Object.fromEntries(
    Object.entries(study?.methods || {}).map(([key, row]) => [key, row.cells]),
  );
  accepted.hindsight = native900.cells;
  $("#extensionPanel").innerHTML = nativePanel()+comparisons()+rerankPanel()+memoryBySuite()+locomoPanel();
  $("#miniEvidence").innerHTML = study
    ? miniEvidence(study)
    : "<p>Mini700 已冻结。两阶段完成并独立复算后公布结果。</p>";
  const { revision, panels } = CITATIONS.matrix;
  const repo = CITATIONS.codex.amb.repo;
  $("#mainAmb").href = repo + "/tree/" + CITATIONS.fullCost.revision;
  const version = archive || current.version;
  $("#mainVersions").textContent = "版本记录 · " + version;
  $("#mainVersions").onclick = () => $("#versions").click();
  $("#mainPrint").onclick = () => window.print();
  $("#mainRules").onclick = () =>
    show(
      "Codex Agent + Memory · Protocol v1",
      "<h3>Track B · M · 待测</h3>" + trackContract() + "<h3>既有基线 · 协议 v1</h3>" +
      $("#mainContract ol").outerHTML +
        $("#mainContract p").outerHTML +
        '<p><a href="?view=workflow">研究流程 →</a></p>',
    );
  const source = (key) =>
    repo + "/blob/" + revision + "/" + panels[key].upstream.path;
  const label = (id, name) => "Codex " + (id === "none" ? "· " : "+ ") + name;
  mountMainTable(version, source, accepted, label);
  $("#dataJump").onclick = () => { $("#datasetUrls").open = true; };
  $("#mainTable").onclick = (e) => {
    const b = e.target.closest("button");
    if (!b) return;
    if (b.dataset.ref) return show("引用来源", reference(b.dataset.ref));
    const [id, name, ref, description, guide] = formalMethods.find(
      ([key]) => key === b.dataset.formal,
    );
    show(
      label(id, name),
      `<p>${description}</p>${["hindsight","upstream"].includes(id)?`<p><a href="?view=method-guide&atlas=cases&case=${CITATIONS.hindsightCase.id}&arm=hindsight">查看 Hindsight 建库、四路检索与判分 →</a></p>`:""}${CITATIONS.readerCases["conv-26_q125"].runs[id]?`<p><a href="?view=method-guide&atlas=cases&case=${CITATIONS.hindsightCase.id}&arm=${id}">查看记忆证据与 Codex 原答 →</a></p>`:""}<p><a href="?view=method-guide&atlas=build&a=main-${id}">记忆构建对照</a>　<a href="?view=method-guide&atlas=pair&a=main-${id}">记忆使用对照</a></p>${id === "hindsight" ? `<h3>Mini900 · 2026-12-30</h3><p>核心 ${native900.index.toFixed(2)}。MEME ${native900.cells.meme.toFixed(2)}，MemoryAgentBench ${native900.cells.mab.toFixed(2)}。900 问全部完成。LoCoMo 日期与 PersonaMem 可见前缀已修正，Gain 沿用历史无记忆参考。</p><p>${link("HindsightNative900","原生实测与失败定位")} · <a download href="${library}Notes/HindsightNative900.csv">900 题 CSV ↗</a></p><section class="receipt">评分与台账 SHA-256<code>${native900.scores}</code><code>${native900.ledger}</code><code>python3 -B benchmarks/verify_native900.py</code></section>` : ""}${study?.methods[id] ? miniDetail(id,study.methods[id], study) : ""}<p>${guide ? `<a href="?view=method-guide&item=${guide}">查看相关实现与复现档案 →</a>` : '<a href="?view=matrix">五组预实验 →</a>'}</p>${ref ? reference(ref) : ""}`,
    );
  };
}

// The pilot views read verified aggregates only. Formal scores remain separate.
const pilotNames = {
  none: "No Memory",
  bm25: "BM25",
  dense: "Dense · MiniLM",
  workspace: "KoKoRo Workspace",
  upstream4k: "Hindsight · 4K 回放",
  upstream: "Hindsight · 完整回放",
};
const pilotColors = {
  none: "#63738b",
  bm25: "#be630c",
  dense: "#1278bb",
  workspace: "#5944d5",
  upstream4k: "#0a8873",
  upstream: "#b23d71",
};
const dot = (k) =>
  `<i class="pilotDot" style="background:${pilotColors[k]}"></i>`;
const pilotKeys = Object.keys(pilotNames);
const pilotScore = (k) => CITATIONS.matrix.rows[k];
const pilotExtra = (k) => CITATIONS.pilotMetrics.rows[k];
const fmtPilot = (v, digits = 2) => (v == null ? "—" : v.toFixed(digits));
const money = (v) => (v == null ? "—" : "$" + v.toPrecision(4));
function setupResearch() {
  const [description, build] = {
    efficiency: [
      "同一批问题，比较每种方法的任务得分、读取量与 Codex 响应时间。",
      efficiencyPage,
    ],
    profile: [
      "比较 Hindsight 内部模型的四项操作，另列统一 Codex 的记忆问答诊断。",
      profilePage,
    ],
    tasks: [
      "比较历史决策对 Codex 修复回归的帮助，区分本机配对试验与官方原生插件。",
      tasksPage,
    ],
    protocol: [
      "固定 Codex 与评测条件，逐项记录每次实验的版本、预算和偏差。",
      protocolPage,
    ],
  }[pageKey];
  const pilot = pageKey === "efficiency";
  $("#researchPage").innerHTML =
    `<div class="title"><div><h1>${pageNames[pageKey]}</h1><p>${description}</p></div><div class="actions"><button id="rpVersion">版本记录 · ${archive || current.version}</button>${pageKey === "protocol" ? "" : '<button id="rpCSV">' + icon("download") + "导出 CSV</button>"}</div></div>
 ${pilot ? `<div class="rpStrip"><strong>预实验 · v008</strong><span>68 题 · 五组基准</span><span>Codex · gpt-6-luna · high</span><a href="?view=matrix">逐项核对 →</a></div>` : ""}<div id="rpContent"></div>`;
  $("#rpVersion").onclick = () => $("#versions").click();
  build();
}
function efficiencyPage() {
  const host = $("#rpContent");
  const fields = [
    "Method",
    "Accuracy ↑",
    "Write Tokens ↓",
    "Read Tokens ↓",
    "Latency P50 ↓",
    "Latency P95 ↓",
    "Cost ↓",
  ];
  const formalFields = fields.map((x) =>
    x.replace("Read Tokens", "Memory Tokens"),
  );
  const formalRows = formalMethods.map(([key, n]) => {
    const m = key === "hindsight" ? native900 : CITATIONS.complete700.methods[key];
    return [
      "Codex + " + n,
      m?.index?.toFixed(2),
      null,
      m && Math.round(m.memory),
      m && m.p50.toFixed(2) + " s",
      m && m.p95.toFixed(2) + " s",
      null,
    ];
  });
  const formal = () =>
    `<div class="panel"><div class="agentHead"><b>正式效率榜 · Protocol v1</b><a href="?view=protocol">统一实验标准 →</a></div><div class="agentScroll"><table class="rpTable"><thead><tr>${fields.map((x) => "<th>" + x.replace("Read Tokens", "Memory Tokens") + "</th>").join("")}</tr></thead><tbody>${formalRows.map(([n, ...values]) => `<tr><th scope="row">${n}</th>${values.map((x) => `<td>${x ?? "—"}</td>`).join("")}</tr>`).join("")}</tbody></table></div><div class="agentFoot">Memory Tokens 为每题传入 Codex 的记忆正文平均长度，按 cl100k_base 统计。各方法保留原生预算。P50、P95 记录并发运行中 Reader 从请求到完成的时延，含服务排队，不含建库、检索与判分。缺失项留空。</div></div>`;
  host.innerHTML = `<div class="rpTools"><div class="rpSwitch" id="effMode"><button data-eff="pilot" aria-pressed="true">预实验实测</button><button data-eff="formal" aria-pressed="false">正式实验</button></div><label id="fullToggle"><input type="checkbox" id="effFull"> 含高预算完整回放</label></div>
 <div id="effFormal" hidden>${formal()}${nativeCost()}${writeCosts()}${rerankPanel(true)}${memoryBySuite()}${locomoPanel()}</div>
 <div id="effPilot">
 <div class="rpGrid">
 <section class="panel rpChart"><div><h2>Accuracy × Cost</h2><button id="rates">设置单价</button></div><div id="costPlot"></div><div class="plotVal" id="costVal"></div></section>
 <section class="panel rpChart"><div><h2>Accuracy × Latency</h2><div class="rpSwitch" id="effTime"><button data-time="p50" aria-pressed="true">P50</button><button data-time="p95" aria-pressed="false">P95</button></div></div><div id="timePlot"></div><div class="plotVal" id="timeVal"></div></section>
 </div>
 <form class="panel" id="rateForm" hidden><p>按每百万 token 美元单价估算单次 Codex 费用。只纳入有回执的请求，未计记忆系统费用。单价仅在本页有效。</p>
 ${["普通输入", "缓存输入", "输出"].map((s, i) => `<label>${s} <input id="rate${i}" type="number" min="0" max="1000000" step="any" required placeholder="USD / 1M"></label>`).join("")}
 <button type="submit">应用估算</button><button type="reset">清除单价</button></form>
 <section class="panel"><div class="agentHead"><b id="effCaption"></b><button id="effInfo">统计口径与缺项 ↗</button></div><div class="agentScroll" tabindex="0"><table class="rpTable" id="effTable" aria-label="首轮预实验效率"></table></div><div id="effReadout" class="agentFoot" aria-live="polite"></div></section>
 <p class="caption">Accuracy 采用五组等权任务得分，含部分分。Read Tokens 是每题交给 Codex 的记忆文本均值。耗时含读者启动和作答，不含建库、检索与判分。首轮失败计零，耗时保留。</p>
 <p class="caption">没有写入 token 或完整账单，表中以 — 标记。默认用读取量观察资源消耗，设置单价后可切换到 Codex 估算费用。<a href="?view=matrix">查看首轮与异常补测 →</a></p></div>`;
  let pct = "p50",
    rates = null,
    selected = "workspace",
    mode = "pilot";
  const ids = () =>
    pilotKeys.filter((k) => k !== "upstream" || $("#effFull").checked);
  function cost(k) {
    if (!rates) return null;
    const {
      input_tokens: i,
      cached_input_tokens: c,
      output_tokens: o,
    } = pilotExtra(k).tokens;
    return (
      ((i - c) * rates[0] + c * rates[1] + o * rates[2]) /
      1e6 /
      pilotScore(k).metered
    );
  }
  const time = (k) => (pct === "p50" ? pilotScore(k).p50 : pilotExtra(k).p95);
  function highlight(k) {
    selected = k;
    host
      .querySelectorAll("[data-pick]")
      .forEach((el) => el.classList.toggle("chosen", el.dataset.pick === k));
    const r = pilotScore(k);
    const name = `<span>${dot(k)}${pilotNames[k]}</span>`;
    $("#costVal").innerHTML =
      name +
      `<b>${rates ? money(cost(k)) + " / 次" : r.mem.toLocaleString("en-US") + " tokens"} · ${fmtPilot(r.score)} 分</b>`;
    $("#timeVal").innerHTML =
      name + `<b>${fmtPilot(time(k))} s · ${fmtPilot(r.score)} 分</b>`;
    $("#effReadout").innerHTML =
      `<b>${pilotNames[k]}</b>　得分 ${fmtPilot(r.score)}　·　平均读取 ${r.mem} token　·　${pct.toUpperCase()} ${fmtPilot(time(k))} 秒　·　用量回执 ${r.metered}/68　·　无效 ${r.errors} 条${rates ? "　·　Codex 估算 " + money(cost(k)) + "/次" : ""}`;
  }
  function scatter(id, measure, unit, kind) {
    const keys = ids(),
      values = keys.map(measure);
    const hi = Math.max(...values),
      lo = Math.min(...values);
    const pad = (hi - lo || hi || 1) * 0.12;
    const low = Math.max(0, lo - pad),
      high = hi + pad;
    const x = (v) => 56 + (380 * (v - low)) / (high - low);
    const y = (v) => 186 - (v - 10) * 4;
    const tick = (v) =>
      kind === "cost"
        ? v === 0
          ? "0"
          : v.toPrecision(3)
        : kind === "mem"
          ? Math.round(v).toLocaleString("en-US")
          : v.toFixed(1);
    const coords = keys.map((k) => [x(measure(k)), y(pilotScore(k).score)]);
    const labels = {
      none: "无历史",
      bm25: "BM25",
      workspace: "KoKoRo",
      dense: "Dense",
      upstream4k: "Hindsight 4K",
      upstream: "完整回放",
    };
    const boxes = coords.map(([x, y]) => [x - 7, y - 7, x + 7, y + 7]);
    function annotation(k, cx, cy) {
      const width = labels[k].length * 7 + 16;
      for (const dy of [0, -14, 14, -25, 25]) {
        for (const direction of cx > 300 ? [-1, 1] : [1, -1]) {
          const x = cx + direction * 11,
            y = cy + dy;
          const left = direction > 0 ? x : x - width,
            right = left + width;
          if (
            left < 47 ||
            right > 462 ||
            y < 10 ||
            y > 180 ||
            boxes.some(
              ([a, b, c, d]) => left < c && right > a && y - 7 < d && y + 7 > b,
            )
          )
            continue;
          boxes.push([left, y - 7, right, y + 7]);
          return `<text class="pointName" x="${x - cx}" y="${dy + 4}" text-anchor="${direction > 0 ? "start" : "end"}">${labels[k]}</text>`;
        }
      }
      return "";
    }
    const svg = `<svg class="pilotPlot" role="group" aria-label="任务分与${unit}" viewBox="0 0 476 239">
  ${[10, 20, 30, 40, 50].map((t) => `<line x1="56" y1="${y(t)}" x2="436" y2="${y(t)}"/><text x="40" y="${y(t) + 4}" text-anchor="end">${t}</text>`).join("")}
  ${Array.from({ length: 5 }, (_, i) => `<text text-anchor="middle" x="${56 + 95 * i}" y="204">${tick(low + ((high - low) * i) / 4)}</text>`).join("")}
  <text x="15" y="111" transform="rotate(-90 15 111)" text-anchor="middle">得分 ↑</text><text x="246" y="230" text-anchor="middle">${unit} ↓</text>
  ${keys
    .map((k, i) => {
      const [cx, cy] = coords[i],
        text =
          pilotNames[k] +
          " · " +
          fmtPilot(pilotScore(k).score) +
          " 分 · " +
          (kind === "cost" ? money(measure(k)) : fmtPilot(measure(k)));
      return `<g tabindex="0" role="button" data-pick="${k}" aria-label="${text}" transform="translate(${cx} ${cy})" style="color:${pilotColors[k]}"><title>${text}</title><circle class="halo" r="12"/><circle r="6" fill="currentColor" stroke="white" stroke-width="1.5"/>${annotation(k, cx, cy)}</g>`;
    })
    .join("")}</svg>`;
    $(id).innerHTML = svg;
  }
  function draw() {
    if (!ids().includes(selected)) selected = "workspace";
    scatter(
      "#costPlot",
      rates ? cost : (k) => pilotScore(k).mem,
      rates ? "Codex 估算 · USD / 次" : "读取量 · token / 题",
      rates ? "cost" : "mem",
    );
    scatter("#timePlot", time, "Codex " + pct.toUpperCase() + " · 秒", "time");
    $("#effCaption").textContent =
      ids().length +
      " 组配置 · " +
      ($("#effFull").checked ? "含高预算参照" : "4,096 token 上限");
    const fields2 = [...fields, ...(rates ? ["估算 USD / 次"] : [])];
    $("#effTable").innerHTML =
      `<thead><tr>${fields2.map((x) => '<th scope="col">' + x + "</th>").join("")}</tr></thead><tbody>${ids()
        .sort((a, b) => pilotScore(b).score - pilotScore(a).score)
        .map((k) => {
          const r = pilotScore(k);
          return `<tr data-pick="${k}"><th scope="row"><button>${dot(k)}${pilotNames[k]}</button></th><td><b>${fmtPilot(r.score)}</b></td><td>—</td><td>${r.mem.toLocaleString("en-US")}</td><td>${fmtPilot(r.p50)} s</td><td>${fmtPilot(pilotExtra(k).p95)} s</td><td>—</td>${rates ? "<td>" + money(cost(k)) + "</td>" : ""}</tr>`;
        })
        .join("")}</tbody>`;
    highlight(selected);
  }
  function pick(e) {
    const el = e.target.closest("[data-pick]");
    if (el) highlight(el.dataset.pick);
  }
  for (const type of ["pointerover", "click", "focusin"])
    host.addEventListener(type, pick);
  host.addEventListener("keydown", (e) => {
    if (e.target.matches("g[data-pick]") && ["Enter", " "].includes(e.key)) {
      e.preventDefault();
      pick(e);
    }
  });
  $("#effMode").onclick = (e) => {
    if (!e.target.dataset.eff) return;
    mode = e.target.dataset.eff;
    $("#effPilot").hidden = $("#fullToggle").hidden = mode !== "pilot";
    $(".rpStrip").hidden = mode === "formal";
    $("#effFormal").hidden = mode === "pilot";
    host
      .querySelectorAll("[data-eff]")
      .forEach((el) =>
        el.setAttribute("aria-pressed", el.dataset.eff === mode),
      );
  };
  $("#effFull").onchange = draw;
  $("#effTime").onclick = (e) => {
    if (!e.target.dataset.time) return;
    pct = e.target.dataset.time;
    host
      .querySelectorAll("[data-time]")
      .forEach((el) =>
        el.setAttribute("aria-pressed", el.dataset.time === pct),
      );
    draw();
  };
  $("#rates").onclick = () => {
    const f = $("#rateForm");
    f.hidden = !f.hidden;
    if (!f.hidden) $("#rate0").focus();
  };
  $("#rateForm").onsubmit = (e) => {
    e.preventDefault();
    rates = [0, 1, 2].map((i) => $("#rate" + i).valueAsNumber);
    draw();
  };
  $("#rateForm").onreset = () => {
    rates = null;
    draw();
  };
  $("#effInfo").onclick = () =>
    show(
      "效率计量 · v008",
      `<p>每组 68 次。记忆文本用 o200k_base 计数。P50 为耗时中位数，P95 取升序第 65 条。并行运行与 CLI 异常会影响尾部耗时。39 条错误事件和 12 条选择题格式异常均保留在首轮。</p><p>估算只含 Codex。将普通输入、缓存输入、输出分别乘以每百万 token 单价，加总后除以一百万及用量回执数。回执缺失可能造成偏差。预实验未测写入和完整管线成本。</p><section class="receipt">账本 SHA-256<code>${CITATIONS.pilotMetrics.ledger}</code><code>python3 -B benchmarks/pilot_metrics.py</code></section>${link("Matrix", "实验记录")}`,
    );
  $("#rpCSV").onclick = () =>
    saveCsv(
      mode === "formal"
        ? [formalFields, ...formalRows.map((row) => row.map((v) => v ?? ""))]
        : [
            [
              ...fields,
              "reader_usd_estimate",
              "metered",
              "ordinary_usd_per_m",
              "cached_usd_per_m",
              "output_usd_per_m",
              "source",
            ],
            ...ids().map((k) => {
              const r = pilotScore(k);
              return [
                pilotNames[k],
                r.score,
                null,
                r.mem,
                r.p50,
                pilotExtra(k).p95,
                null,
                cost(k),
                r.metered,
                ...(rates || [null, null, null]),
                "v008 pilot",
              ];
            }),
          ],
      "efficiency-" + mode,
    );
  draw();
  if (CITATIONS.mini700) $('[data-eff="formal"]').click();
}
function profilePage() {
  const host = $("#rpContent");
  host.innerHTML = `<div class="rpTools"><div class="rpSwitch" id="profileNav"><button data-chart="ops">Hindsight 四项操作</button><button data-chart="pilot">旧版题型图 · v008</button></div><a href="?view=tasks">Codex 修复任务 →</a></div><div id="chartBody"></div>`;
  const show = (key) => {
    $("#profileNav")
      .querySelectorAll("button")
      .forEach((b) => b.setAttribute("aria-pressed", b.dataset.chart === key));
    if (key === "ops") operationsChart();
    else pilotProfile();
  };
  $("#profileNav").onclick = (e) => {
    if (e.target.dataset.chart) show(e.target.dataset.chart);
  };
  show("ops");
}
function operationsChart() {
  const { models, counts, reflect, locomo } = CITATIONS.operations;
  const labels = ["Retain", "Consolidation", "Reflect", "Refresh pages"];
  const title = ["写入", "整合", "推理", "知识页更新"];
  const colors = ["#5a4bdb", "#07816c"];
  const opts = Object.keys(models)
    .map((k) => `<option>${escapeText(k)}</option>`)
    .join("");
  const host = $("#chartBody");
  host.onclick = null;
  const names = ["No Memory", "KoKoRo · Workspace", "完整语料"];
  const arms = ["none", "workspace", "full"];
  const take = (a, c) =>
    reflect.rows.filter((r) => r[2] === a && (!c || c === r[1]));
  const ratio = (rr) => `${rr.filter((x) => x[3]).length} / ${rr.length}`;
  host.innerHTML = `<div class="rpStrip"><strong>官方结果复算</strong><span>104 个用例 × 2 轮</span><span>20 个内部模型 · 无额外决策模型</span><a href="https://benchmarks.hindsight.ai/leaderboards/all-operations" target="_blank" rel="noopener">官方榜单 ↗</a></div>
 <div class="rpGrid rpProfile"><section class="panel" id="opsPlot"></section><section class="panel">
 <div class="agentHead"><b>分项通过率</b><small>四项等权 · 0–100%</small></div>
 <div class="opsChoices">${colors.map((c, i) => `<label style="color:${c}"><b>${i ? "B" : "A"}</b><select aria-label="选择内部模型 ${i ? "B" : "A"}">${opts}</select></label>`).join("")}</div>
 <div class="agentScroll"><table class="rpTable" id="opsScores"></table></div>
 <div class="agentFoot">仅比较 Hindsight 内部模型。均值不含成本，调用数不含裁判。分母为两轮判定次数。</div></section></div>
 <div class="panel"><div class="agentHead"><b>Reflect13 · 本机配对诊断</b><small>Clean Codex · gpt-6-luna high</small></div>
 <div class="agentScroll"><table class="rpTable"><thead><tr><th>通过题数</th>${["精确辨别", "更新", "聚合", "边界判断", "来源权威", "合计"].map((k) => `<th>${k}</th>`).join("")}</tr></thead><tbody>${arms.map((a, i) => `<tr><th>${names[i]}</th>${["precision", "update", "aggregation", "no_overreach", "source_authority", null].map((k) => `<td>${ratio(take(a, k))}</td>`).join("")}</tr>`).join("")}</tbody></table></div>
 <div class="agentFoot">取官方 17 题中可独立回答的 13 题，排除 2 项页面依赖与 2 项内部调度。完整语料用于检查检索损失。与上图的原生 Reflect 分开计算。 <a href="${library}Notes/Reflect13.csv">逐题 CSV ↗</a></div></div>
 <p class="caption">对话榜另计 · LoCoMo-fixed 官方 Reflect 答对 ${locomo[0]} / ${locomo[1]} 题，未并入 Mini700。${link("HindsightOps", "协议、版本与复算")}</p>`;
  const picks = [...host.querySelectorAll("select")];
  picks[0].value = "gpt-6-luna";
  picks[1].value = "gemma-4-26b-a4b";
  function draw() {
    const keys = picks.map((p) => p.value);
    const point = (i, t) => [
      230 + [0, 1, 0, -1][i] * t * 1.12,
      164 + [-1, 0, 1, 0][i] * t * 1.12,
    ];
    const points = (t) => labels.map((_, i) => point(i, t)).join(" ");
    const pct = (k, i) => (models[k].passed[i] * 50) / counts[i];
    $("#opsPlot").innerHTML =
      `<svg class="pilotPlot radarPlot" role="img" viewBox="0 0 460 320" aria-label="Hindsight 四项通过率，下表提供详细数据">${[25, 50, 75, 100].map((t) => `<polygon points="${points(t)}"/><text x="223" text-anchor="end" y="${164 - t * 1.12}">${t}</text>`).join("")}
  ${labels.map((x, i) => `<line x1="230" y1="164" x2="${point(i, 100)[0]}" y2="${point(i, 100)[1]}"/><text class="axisTitle" x="${[230, 398, 230, 60][i]}" y="${[26, 169, 306, 169][i]}" text-anchor="middle">${x}</text>`).join("")}
  ${keys
    .map((k, j) => {
      const p = labels.map((_, i) => point(i, pct(k, i)));
      return `<g style="color:${colors[j]}"><polygon style="fill:currentColor;fill-opacity:.09;stroke:currentColor;stroke-width:2.5" points="${p.join(" ")}"/>${p.map(([x, y], i) => `<circle cx="${x}" cy="${y}" r="4" stroke="white" fill="currentColor"><title>${escapeText(k)} · ${labels[i]} · ${pct(k, i).toFixed(1)}%</title></circle>`).join("")}</g>`;
    })
    .join("")}</svg>`;
    $("#opsScores").innerHTML =
      `<thead><tr><th>操作</th><th>题数</th><th style="color:${colors[0]}">A</th><th style="color:${colors[1]}">B</th></tr></thead><tbody>${title.map((l, i) => `<tr><th>${l}</th><td>${counts[i]}</td>${keys.map((k) => `<td>${pct(k, i).toFixed(1)}% <small>${models[k].passed[i]}/${2 * counts[i]}</small></td>`).join("")}</tr>`).join("")}<tr><th>等权均值</th><td>104</td>${keys.map((k) => `<td><b>${models[k].mean.toFixed(2)}%</b></td>`).join("")}</tr><tr><th>模型调用</th><td>两轮</td>${keys.map((k) => `<td>${models[k].calls}</td>`).join("")}</tr></tbody>`;
  }
  picks.forEach((p) => (p.onchange = draw));
  draw();
  $("#rpCSV").onclick = () =>
    saveCsv(
      [
        [
          "Hindsight model",
          ...labels.map((x, i) => `${x} passed of ${counts[i] * 2}`),
          "Mean %",
          "Calls",
          "Tokens",
          "Source",
        ],
        ...Object.entries(models).map(([n, v]) => [
          n,
          ...v.passed,
          v.mean,
          v.calls,
          v.tokens,
          CITATIONS.operations.board,
        ]),
      ],
      "operations",
    );
}
function codingPanel() {
  const { mini, coding } = CITATIONS.operations;
  const local = ["No Memory", "KoKoRo · Workspace", "Hindsight · 归档首包"];
  const success = (rows) =>
    `${rows.filter((x) => x[3]).length} / ${rows.length}`;
  return `<div class="rpStrip"><strong>已计入首轮 · Mini12</strong><span>Codex · gpt-6-luna high</span><span>12 题 × 3 组 · 同题首次修复</span><a href="${library}Notes/SDE12.csv">逐题 CSV ↗</a></div>
 <div class="panel"><div class="agentHead"><b>首次通过全部测试</b><small>按项目决策的来源划分</small></div><div class="agentScroll"><table id="sdeLocal" class="rpTable"><thead><tr><th>记忆条件</th><th>历史提交</th><th>开发者会话</th><th>后续修订</th><th>合计</th><th>首次成功率</th><th>平均记忆 tokens</th><th>平均用时</th></tr></thead><tbody>${[
   "none",
   "workspace",
   "hindsight",
 ]
   .map((a, i) => {
     const part = mini.filter((r) => r[2] === a);
     return `<tr><th>${local[i]}</th>${["history", "conversation", "conversation-amended", null].map((k) => `<td>${success(part.filter((x) => !k || x[1] === k))}</td>`).join("")}<td><b>${((100 * part.filter((r) => r[3]).length) / part.length).toFixed(1)}%</b></td><td>${(part.reduce((s, r) => s + r[8], 0) / part.length).toFixed(1)}</td><td>${(part.reduce((s, r) => s + r[5], 0) / part.length).toFixed(1)} s</td></tr>`;
   })
   .join("")}</tbody></table></div>
 <div class="agentFoot">同一 AMB 提示位置，完整 Git 与原始会话均可访问。Hindsight 回放首轮存档，${mini.filter((r) => r[2] === "hindsight" && !r[4]).length} 题空包。记忆按 o200k_base 计。用时含容器启动，不含记忆构建与判分。仅检验历史决策能否帮助首次修复。${link("HindsightOps", "查看实验记录")}</div></div>
 <div class="panel"><div class="agentHead"><b>官方记录复算 · SDE-Bench</b><small>Codex · gpt-5.4-mini · 61 题 × 3 轮</small></div><div class="agentScroll"><table class="rpTable"><thead><tr><th>原生配置</th><th>首次成功数 / 轮</th><th>首次成功率</th><th>最终通过</th><th>平均纠正次数</th><th>平均用时</th></tr></thead><tbody>${[
   "vanilla",
   "hindsight",
   "hindsight-gemma",
 ]
   .map((k, i) => {
     const x = coding[k];
     return `<tr><th>${["No Memory", "Hindsight · Gemini", "Hindsight · Gemma"][i]}</th><td>${x.first.join(" · ")}</td><td>${((100 * x.first.reduce((a, b) => a + b)) / 183).toFixed(1)}%</td><td>${x.solved} / 183</td><td>${x.corrections}</td><td>${x.seconds} s</td></tr>`;
   })
   .join("")}</tbody></table></div>
 <div class="agentFoot">上游原生插件允许失败反馈，最多 5 次。各轮使用相同的 61 题。<a href="https://benchmarks.hindsight.ai/leaderboards/coding-agents">官方榜 ↗</a></div></div>`;
}

function pilotProfile() {
  const { counts, groups } = CITATIONS.pilotMetrics,
    axes = Object.keys(counts),
    labels = ["历史回忆", "跨会话推理", "时间与更新", "个性化", "经验迁移"];
  const chosen = new Set(["workspace", "dense"]);
  const host = $("#chartBody");
  host.innerHTML = `<div class="rpTools rpPicks">${pilotKeys.map((k) => `<button data-series="${k}">${dot(k)}${pilotNames[k]}</button>`).join("")}</div>
 <div class="rpGrid rpProfile"><section class="panel" id="profilePlot"></section>
 <section class="panel"><div class="agentHead"><b>能力切片 · 0–100 分</b><small>点击维度查看题型</small></div><div class="agentScroll"><table class="rpTable" id="profileScores"></table></div><div class="agentFoot">经验迁移暂缺对应题目，图中保留空轴。所有方法采用同一题型映射。</div></section></div>
 <p class="caption">这是对 v008 首轮结果的事后分析。选取 55 道能按题型归类的问题，维度内按题等权，失败保留为零。其余 13 题未归类。正式实验前需固定能力映射和权重。<a href="?view=protocol">实验标准 →</a></p>`;
  function render() {
    const keys = pilotKeys.filter((k) => chosen.has(k));
    host.querySelectorAll("[data-series]").forEach((b) => {
      b.setAttribute("aria-pressed", chosen.has(b.dataset.series));
      b.disabled = chosen.size === 1 && chosen.has(b.dataset.series);
    });
    const xy = (i, v) => [
      230 + Math.sin(i * Math.PI * 0.4) * v * 1.22,
      166 - Math.cos(i * Math.PI * 0.4) * v * 1.22,
    ];
    const names = [
      [230, 21],
      [397, 129],
      [318, 292],
      [125, 292],
      [62, 129],
    ];
    $("#profilePlot").innerHTML =
      `<svg class="pilotPlot radarPlot" viewBox="0 0 460 316" role="img" aria-label="记忆能力，完整数据见右侧表格">
 ${[25, 50, 75, 100].map((t) => `<polygon points="${axes.map((_, i) => xy(i, t)).join(" ")}"/><text x="218" text-anchor="end" y="${170 - t * 1.22}">${t}</text>`).join("")}
 ${axes.map((a, i) => `<line x1="230" y1="166" x2="${xy(i, 100)[0]}" y2="${xy(i, 100)[1]}"/><text class="axisTitle" x="${names[i][0]}" y="${names[i][1]}" text-anchor="middle">${a}</text>`).join("")}
 ${keys
   .map((k) => {
     const pts = axes.flatMap((a, i) =>
       counts[a] ? [xy(i, pilotExtra(k).axes[a])] : [],
     );
     return `<g style="color:${pilotColors[k]}"><polyline stroke="currentColor" fill="none" stroke-width="2.5" points="${pts.join(" ")}"/>${pts.map(([x, y], i) => `<circle cx="${x}" cy="${y}" r="4" fill="currentColor" stroke="white"><title>${pilotNames[k]} · ${axes[i]} · ${pilotExtra(k).axes[axes[i]]}</title></circle>`).join("")}</g>`;
   })
   .join("")}</svg>`;
    $("#profileScores").innerHTML =
      `<thead><tr><th>维度</th><th>题数</th>${keys.map((k) => "<th>" + dot(k) + pilotNames[k] + "</th>").join("")}</tr></thead><tbody>${axes.map((a, i) => `<tr><th><button data-axis="${a}">${labels[i]} ↗</button></th><td>${counts[a] || "—"}</td>${keys.map((k) => "<td>" + fmtPilot(pilotExtra(k).axes[a]) + "</td>").join("")}</tr>`).join("")}</tbody>`;
  }
  host.onclick = (e) => {
    const b = e.target.closest("button");
    if (!b) return;
    const { axis, series } = b.dataset;
    if (series) {
      if (chosen.has(series)) {
        if (chosen.size > 1) chosen.delete(series);
      } else chosen.add(series);
      render();
    }
    if (axis)
      show(
        axis,
        counts[axis]
          ? `<p>共 ${counts[axis]} 题。按以下原始题型归入，采用每题首轮任务分。</p>` +
              Object.entries(groups[axis])
                .map(
                  ([s, g]) =>
                    `<p><b>${formalBenchmarks.find(([k]) => k === s)[1]}</b>　${g.join("、")}</p>`,
                )
                .join("")
          : "<p>需要观察 Codex 能否把已学到的经验用于新的任务。现有问答题不能直接测量这一能力。</p>",
      );
  };
  $("#rpCSV").onclick = () =>
    saveCsv(
      [
        ["Method", ...axes.map((a) => a + " n=" + counts[a]), "source"],
        ...pilotKeys
          .filter((k) => chosen.has(k))
          .map((k) => [
            pilotNames[k],
            ...axes.map((a) => pilotExtra(k).axes[a]),
            "v008 exploratory",
          ]),
      ],
      "profile",
    );
  render();
}
function tasksPage() {
  const fields = [
    "Method",
    "LongMemEval-V2 ↑",
    "SDE-Bench ↑",
    "首次成功率 ↑",
    "平均干预次数 ↓",
    "错误注入率 ↓",
  ];
  const names = ["Codex", "Codex + RAG", "Codex + Hindsight", "Codex + KoKoRo"];
  $("#rpContent").innerHTML =
    sdeHeader() +
    codingPanel() +
    `<details class="opsTemplate"><summary>后续评测模板 · 其他接入方式</summary><div class="rpStrip"><strong>后续指标 · v1</strong><span>原生 Codex</span><span>真实任务</span><a href="?view=protocol">实验标准 →</a></div>
 <div class="rpTools"><div id="taskModes" class="rpSwitch">${["统一注入", "主动工具", "原生插件"].map((name, i) => `<button aria-pressed="${!i}" data-taskmode="${name}">${name}</button>`).join("")}</div></div>
 <div class="panel"><div class="agentHead"><b id="taskMode">统一注入</b><span>干预与错误注入待测</span></div>
 <div class="agentScroll"><table class="rpTable"><thead><tr>${fields.map((f) => "<th>" + f + "</th>").join("")}</tr></thead><tbody>${names.map((n) => '<tr><th scope="row">' + n + "</th>" + "<td>—</td>".repeat(5) + "</tr>").join("")}</tbody></table></div>
 <div class="agentFoot" id="taskNote"></div></div>
 <div class="rpGrid"><article class="panel taskBlock"><h2>LongMemEval-V2</h2><p>检验记忆如何支持多轮任务。已有的小规模选择题评测单独保留，不转入首次成功率。</p><a href="?view=v2">查看已有分项 →</a></article>
 <article class="panel taskBlock"><h2>SDE-Bench</h2><p>在隔离的代码工作区检验任务完成情况。记录首次执行结果、后续干预以及注入错误记忆的影响。</p><a data-note="HindsightAMB" href="${noteUrl("HindsightAMB")}">AMB 核对记录 ↗</a></article></div>
 <p class="caption">首次成功、人工干预和错误注入的定义及分母在正式运行前确定。三种接入方式分别统计。</p></details>`;
  const description = {
    统一注入: "将召回内容按相同位置与格式交给 Codex。",
    主动工具: "Codex 自主决定何时调用统一的记忆工具。",
    原生插件: "每种方法使用其原生接口和触发机制。",
  };
  let mode = "统一注入";
  $("#taskNote").textContent = description[mode];
  $("#taskModes").onclick = (e) => {
    if (!e.target.dataset.taskmode) return;
    mode = e.target.dataset.taskmode;
    $("#taskMode").textContent = mode;
    $("#taskNote").textContent = description[mode];
    document
      .querySelectorAll("[data-taskmode]")
      .forEach((b) =>
        b.setAttribute("aria-pressed", b.dataset.taskmode === mode),
      );
  };
  let selected = CITATIONS.sde61;
  $("#sdeMode").onclick = (e) => {
    const mode = e.target.dataset.sde;
    if (!mode) return;
    selected = {
      all: CITATIONS.sde61,
      rest: CITATIONS.sde61.remaining49,
      family: CITATIONS.sde61.cluster28,
      fresh: CITATIONS.sde61.remaining33,
    }[mode];
    document
      .querySelectorAll("[data-sde]")
      .forEach((b) => b.setAttribute("aria-pressed", b.dataset.sde === mode));
    $("#sdePrimary").innerHTML = sdeResults(selected);
  };
  $("#rpCSV").onclick = () =>
    saveCsv(
      [
        [
          "cluster_unit",
          "method",
          "r1_good",
          "r2_good",
          "r3_good",
          "first_pass",
          "attempts",
          "percent",
          "ci_low",
          "ci_high",
          "mean_memory_o200k",
          "seconds",
          "manifest",
        ],
        ...Object.entries(selected.arms).map(([id, x]) => [
          selected === CITATIONS.sde61.cluster28 ||
          selected === CITATIONS.sde61.remaining33
            ? "bug_report"
            : "task_id",
          sdeNames[id],
          ...x.byRound.map((v) => v[0]),
          x.good,
          x.n,
          x.accuracy,
          ...x.ci,
          x.memory,
          x.seconds,
          CITATIONS.sde61.manifest,
        ]),
      ],
      "sde-" +
        document.querySelector("#sdeMode [aria-pressed=true]").dataset.sde,
    );
}
function reader03Panel() {
  const d = CITATIONS.reader03;
  if (!d) return "";
  const f = (x) => Math.round(x).toLocaleString("en-US");
  const labels = {
    CLI: "前轮 Codex CLI",
    A: "原生默认指令",
    B: "显式清空指令",
    C: "空指令 + 隔离",
  };
  const delta = (a) => (a > 0 ? "+" + a : String(a));
  return `<section id="reader03" class="taskBlock" style="scroll-margin-top:24px">
 <div class="rpStrip"><strong>Reader 03</strong><span>KoKoRo Experiment Profile · PersonaMem 32K · 12 人</span>${link("Reader03", "逐题答案、配置与复算")}</div>
 <h2>清空 Codex 默认指令后，输入和答题效果怎样变化？</h2>
 <p>同一批题、同一份历史版 AMB 提示。每组分别带入 Hindsight 归档全文或不提供历史。输入按 Codex 上报的整次请求取平均，包含任务和运行环境。</p>
 <div class="panel"><div class="agentScroll"><table id="reader03Table" class="rpTable" aria-label="默认提示和隔离模式配对消融">
 <thead><tr>${["组别", "设置", "有记忆输入 tokens", "无记忆输入 tokens", "有记忆答对", "无记忆答对", "记忆净增", "改对 / 改错"].map((x) => "<th>" + x + "</th>").join("")}</tr></thead>
 <tbody>${Object.entries(d.summary)
   .map(
     ([arm, x]) =>
       `<tr class="${arm === "C" ? "chosen" : ""}"><th scope="row">${arm}</th><td>${labels[arm]}</td><td>${f(x.inputs[0])}</td><td>${f(x.inputs[1])}</td><td>${x.memory}/12</td><td>${x.none}/12</td><td>${delta(x.memory - x.none)} 题</td><td>${x.gain.up} / ${x.gain.down}</td></tr>`,
   )
   .join("")}</tbody></table></div>
 <div class="agentFoot">每行的改对和改错均按该组加入记忆前后计算。CLI 复用 Reader 02，A、B、C 在同一版 KoKoRo App Server 接口下重测。三组均无实际工具调用。</div></div>
 <div class="alignNotes"><div><h3>A → B · 只清空默认指令</h3><p>有记忆时平均少 ${f(-d.pairs.BA[0].mean)} 个输入 tokens，${d.pairs.BA[0].changes} 题改变选项，改对 ${d.pairs.BA[0].up} 题，改错 ${d.pairs.BA[0].down} 题。</p></div>
 <div><h3>B → C · 再隔离运行环境</h3><p>有记忆时平均再少 ${f(-d.pairs.CB[0].mean)} 个输入 tokens，${d.pairs.CB[0].changes} 题改变选项，改对 ${d.pairs.CB[0].up} 题，改错 ${d.pairs.CB[0].down} 题。</p></div></div>
 <p>仅测 GPT-6-Luna high 单轮选择题。按预设重试 ${d.retries} 次，表中输入为首个有效请求的用量。若首试失败计零，A、B、C 无历史答对数分别为 ${["A", "B", "C"].map((a) => d.summary[a].first[1]).join("、")}，有历史得分不变。C 仍保留 AMB 任务指令与选项结构。模拟端点只见一条用户输入，线上运行以服务上报用量为准。该诊断不进主榜。</p></section>`;
}

function reader02Panel() {
  const d = CITATIONS.reader02;
  if (!d) return "";
  const captions = {
    R0: "Gemini · 上游存档",
    R1: "Codex · 现版模板",
    R2: "Codex · 历史模板",
    R3: "Codex · 历史模板",
    R4: "Codex · 历史模板",
    R5: "Codex · 历史模板",
  };
  const evidence = [
    "上游存档",
    "Hindsight 全文",
    "Hindsight 全文",
    "全部历史",
    "无历史",
    "人工精选原话",
  ];
  return `<section id="reader02" class="taskBlock" style="scroll-margin-top:24px">
  <div class="rpStrip"><strong>Reader 02</strong><span>PersonaMem 32K · 12 人各 1 题</span>${link("Reader02", "查看逐题答案和复算")}</div>
  <h2>换提示词，还是换证据？</h2>
  <p>R1 和 R2 只换模板。R3 至 R5 沿用 R2 模板，分别改变证据。各题直接匹配字母，排除裁判模型影响。</p>
  <div class="panel"><div class="agentScroll"><table id="reader02Table" class="rpTable" aria-label="Reader 02 提示词与记忆证据消融">
  <thead><tr>${["组别", "作答配置", "证据", "证据 tokens 均值", "答对", "准确率", "95% 区间", "参照", "改对 / 改错"].map((t) => "<th>" + t + "</th>").join("")}</tr></thead>
  <tbody>${Object.entries(d.summary)
    .map(
      ([arm, v], i) =>
        `<tr class="${i === 2 ? "chosen" : ""}"><th scope="row">${arm}</th><td>${captions[arm]}</td><td>${evidence[i]}</td><td>${i ? v.tokens.toLocaleString("en-US") : "—"}</td><td>${v.n}/${d.n}</td><td><b>${((100 * v.n) / d.n).toFixed(1)}%</b></td><td>${v.ci.join("–")}%</td><td>${i > 1 ? v.ref : "—"}</td><td>${i > 1 ? v.up + " / " + v.down : "—"}</td></tr>`,
    )
    .join("")}</tbody></table></div>
  <div class="agentFoot">R0、R1 沿用原记录。R2 至 R5 新增 48 次独立单轮作答，GPT-6-Luna high。区间采用 Wilson 方法。R4 允许无历史正常作答，R5 经人工选材，证据长度不等。小样本仅作诊断。</div></div></section>`;
}

function alignmentPanel() {
  if (!CITATIONS.alignment) return "";
  const d = CITATIONS.alignment,
    b = d.binary;
  const names = {
    long: "LongMemEval-S",
    locomo: "LoCoMo 10",
    replay: "PersonaMem 32K",
    beam: "BEAM 100K",
    life: "LifeBench EN",
  };
  const v = (x) => (Math.round((x + 1e-9) * 100) / 100).toFixed(2);
  const change = (x) => (x > 0 ? "+" : "") + v(x);
  const scoreRow = (label, values, count, context, match, group = false) =>
    `<tr class="${group ? "chosen" : ""}"><th scope="row">${label}</th><td>${count}</td><td>${v(values[0])}</td><td>${v(values[1])}</td><td>${change(values[1] - values[0])}</td><td><b>${v(values[2])}</b></td><td>${change(values[2] - values[1])}</td><td>${match}</td><td>${context}</td></tr>`;
  const rows = Object.entries(d.rows)
    .map(([s, r]) =>
      scoreRow(
        names[s],
        r.scores,
        r.n,
        Math.round(r.context).toLocaleString("en-US"),
        s === "beam"
          ? "MAE " + v(r.judge.mae)
          : s === "replay"
            ? "字母 20/20"
            : r.judge.same + "/" + r.n,
      ),
    )
    .join("");
  return `<section id="alignment" aria-labelledby="alignTitle">
  <div class="rpStrip"><strong>校准实验 01</strong><span>2026.12.29 · Hindsight · AMB ${d.revision.slice(0, 7)}</span>${link("Alignment", "复算与分歧案例")}</div>
  <h2 id="alignTitle">同一批记忆，换裁判和换答题模型各差多少分？</h2>
  <p>五组共 68 题，按组等权。所有分值按百分制展示。结果只用于检查评测流程，未计入主榜。</p>
  <div class="alignSteps">${[
    ["A · 上游归档", "Gemini 3.1 Pro Preview 原答，沿用归档判分。"],
    ["J · 同回答重判", "保留原答，按锁定版 AMB 交给 GPT-6.1-Sol。"],
    [
      "R · Codex 重答",
      "用归档全文和 AMB 模板让 GPT-6-Luna 作答，沿用 J 评分。",
    ],
  ]
    .map(
      ([label, tip], i) =>
        `<article><div>${label}</div><b>${v(d.macro[i])}</b>${i ? `<span> ${change(d.macro[i] - d.macro[i - 1])} 分</span>` : ""}<p>${tip}</p></article>`,
    )
    .join("")}</div>
  <div class="panel"><div class="agentScroll"><table class="rpTable" id="alignTable" aria-label="上游归档、原回答重判与 Codex 重答比较"><thead><tr>${["基准", "题数", "A 归档", "J 重判", "J − A", "R 重答", "R − J", "J 与 A 一致性", "平均记忆 tokens"].map((h) => "<th>" + h + "</th>").join("")}</tr></thead><tbody>${rows}${scoreRow("五组等权", d.macro, 68, "—", "—", true)}</tbody></table></div>
  <div class="agentFoot">同一题原始 context 全文，按 cl100k_base 计数。J − A 包含历史评分规则变更。R − J 包含作答模型、输入模板与运行环境差异，不能用来估算检索增益。</div></div>
  <div class="alignNotes"><div><h3>二元裁判 · ${b.same}/${b.n} 一致</h3><p>LongMemEval、LoCoMo、LifeBench 共 ${v(b.agree)}% 一致，κ = ${v(b.kappa)}。题级 Wilson 95% 区间为 ${v(b.ci[0])}% 至 ${v(b.ci[1])}%。原错改对 ${b.up} 题，原对改错 ${b.down} 题。PersonaMem 只比字母，单列。</p></div>
  <div><h3>BEAM · 逐条给分</h3><p>平均绝对误差 ${v(d.rows.beam.judge.mae)} 分。事件排序题从比较顺序改为逐项检查提及，单题差 ${change(d.beam[0].delta)} 分。其余 ${d.beam[1].n} 题平均绝对误差 ${v(d.beam[1].mae)} 分。</p></div></div>
  <details><summary>核对预算、调用记录和证据摘要</summary>
  <p>本次复用 EvalRunner 的 skip_answer 和 skip_retrieval。读取已存文本，不重建 Hindsight 记忆库。模型使用 high 档，Reader 只返回答案。没有原始召回 JSON，历史上下文无法逐字还原。</p>
  <p>锁定版记忆 / 原文块默认上限分别为 LongMemEval 与 LoCoMo 32768 / 16384，PersonaMem 4096 / 10240，BEAM 12288 / 8192，LifeBench 16384 / 16384。这些参数控制服务端召回，表中的实际长度还包含格式等内容。</p>
  <p>${d.unique} 份独立模型请求记录，共 ${Object.values(d.attempts).reduce((x, y) => x + y, 0)} 次尝试。重复请求复用缓存。原始回答与判分保留在本机。</p>
  <div class="receipt">事前设计 SHA-256<code>${d.plan}</code>逐题证据摘要 SHA-256<code>${d.evidence}</code>本机离线复算<code>.kokoro/benchmarks/alignment/env/bin/python -B benchmarks/verify_alignment.py</code></div>
  <a href="https://github.com/hindsightai/agent-memory-benchmark/blob/${d.revision}/src/memory_bench/runner.py#L170-L268" target="_blank" rel="noopener">AMB 回放与判分入口 ↗</a></details></section>`;
}

function costPanel() {
  const d = CITATIONS.fullCost;
  if (!d) return "";
  const titles = {
    long: "LongMemEval-S",
    locomo: "LoCoMo 10",
    replay: "PersonaMem 32K",
    beam: "BEAM 100K",
    life: "LifeBench EN",
  };
  const m = (x) => (x / 1e6).toFixed(2) + " M",
    hours = (x) => x.toFixed(2) + " h";
  const row = (label, x, total = false) =>
    `<tr class="${total ? "chosen" : ""}"><th scope="row">${label}</th><td>${x.n.toLocaleString("en-US")}</td><td>${x.judges.toLocaleString("en-US")}</td><td>${m(x.readerIn)}</td><td>${m(x.judgeIn)}</td><td>${m(x.readerOut + x.judgeOut)}</td><td><b>${m(x.tokens)}</b></td><td>${hours(x.seconds / 14400)}</td></tr>`;
  return `<section id="fullCost" class="taskBlock">
 <div class="rpStrip"><strong>离线估算 · 未启动 Full</strong><span>Hindsight 归档长度 · 5,032 题 · 每题一次</span>${link("FullCost", "估算依据与复算")}</div>
 <h2>跑一轮需要多少时间和 token？</h2>
 <p>按实测调用时长和五组归档估算作答与判分。下方可切换样本规模、方法数及共享并发。仅在浏览器计算。</p>
 <p>以下为 v014 运行前估算，实测见主表。若 Hindsight 和 KoKoRo 的返回长度相近，加一次 No Memory，共用四路并发并留 25% 时间余量，Full 约 458.29 M token、23.79 小时。Mini 每组 80 题约 35.48 M token、2 小时。两项均需另计建库与检索。</p>
 <div class="costControls">
 <label>题量<select id="costScale"><option value="full">Full · 5,032</option><option value="60">Mini · 300</option><option value="80">Mini · 400</option><option value="100">Mini · 500</option><option value="140">Mini · 700</option></select></label>
 <label>记忆方法数<select id="costMethods">${[1, 2, 3, 4, 5, 6, 7, 8, 9, 10].map((n) => `<option>${n}</option>`).join("")}</select></label>
 <label>合计并发<select id="costWorkers">${[1, 2, 4, 8, 16].map((n) => `<option ${n === 4 ? "selected" : ""}>${n}</option>`).join("")}</select></label>
 <label>执行余量<select id="costPad"><option value="0">理想排队</option><option value="0.25">+25%</option><option value="0.5">+50%</option></select></label>
 <label><input id="costNone" type="checkbox"> 另加 No Memory 一次</label>
 </div>
 <div class="alignSteps" id="costCards" aria-live="polite"></div>
 <p id="costAssumptions"></p>
 <div class="panel"><div class="agentHead"><b>固定参照 · 一个方法跑 Full · 并发 4</b><span>含输入与输出，M 表示百万 token</span></div><div class="agentScroll">
 <table class="rpTable" id="costTable" aria-label="五组 Full 单方法估算"><thead><tr>${["基准", "作答数", "模型判分数", "作答输入", "裁判输入", "合计输出", "总 tokens", "理想用时"].map((t) => "<th>" + t + "</th>").join("")}</tr></thead><tbody>${Object.entries(
   d.rows,
 )
   .map(([k, r]) => row(titles[k], r))
   .join("")}${row("合计", d.total, true)}</tbody></table></div>
 <div class="agentFoot">表内采用未舍入数据计算。PersonaMem 程序判分，BEAM 按 1,051 条 Rubric 计。Hindsight 归档的记忆正文共 ${m(d.total.archive)} tokens，使用 cl100k_base 单列，不再加到合计中。</div></div>
 <div class="alignNotes"><div><h3>原生运行还要建库和检索</h3><p>上游五组归档的摄入计时相加为 ${hours(d.total.ingest)}，逐题检索耗时相加为 ${hours(d.total.search)}。二者未加入计算器。把历史计时与四路评测直接串联约 ${hours(d.total.ingest + d.total.search + d.total.seconds / 14400)}，仅作量级参照。记忆内部模型、嵌入和重排的 token 未知。</p></div>
 <div><h3>每题多返回一万 token</h3><p>单方法 Full 的读者输入约多 50.32 M。长历史或原生 JSON 可能更贵。上表逐题计算了归档提示长度，服务端开销、输出、裁判和时间按预实验外推。未扣缓存折扣，未测高并发限流或新输出结构的额外开销。</p></div></div>
 </section>`;
}

function setupCost() {
  const host = $("#fullCost");
  if (!host) return;
  function refresh() {
    const d = CITATIONS.fullCost,
      scale = $("#costScale").value,
      methods = +$("#costMethods").value,
      workers = +$("#costWorkers").value,
      extra = Number($("#costNone").checked),
      pad = +$("#costPad").value;
    let tok = 0,
      secs = 0,
      reader = 0,
      judge = 0;
    for (const r of Object.values(d.rows)) {
      const factor = scale === "full" ? 1 : +scale / r.n;
      tok +=
        factor *
        (methods * r.tokens + extra * (r.tokens - r.readerIn + r.noMemoryIn));
      secs += factor * r.seconds * (methods + extra);
      reader += factor * r.n * (methods + extra);
      judge += factor * r.judges * (methods + extra);
    }
    const t = secs / 3600 / workers,
      fmt = (x) => Math.round(x).toLocaleString("en-US");
    $("#costCards").innerHTML = [
      [
        "作答 + 判分",
        (tok / 1e6).toFixed(2) + " M",
        "总 token，未计记忆内部用量",
      ],
      [
        "模型请求",
        fmt(reader + judge),
        fmt(reader) + " 次作答 · " + fmt(judge) + " 次裁判",
      ],
      [
        "预计用时",
        (t * (1 + pad)).toFixed(2) + " h",
        "理想 " + t.toFixed(2) + " 小时，另留 " + 100 * pad + "% 时间",
      ],
    ]
      .map(
        ([k, v, tip]) =>
          `<article><div>${k}</div><b>${v}</b><p>${tip}</p></article>`,
      )
      .join("");
    $("#costAssumptions").textContent =
      (scale === "full"
        ? "全量题单。"
        : "Mini 每组 " + scale + " 题是规划情景，正式面板为每组 140 题。") +
      "各方法暂按与 Hindsight 同等长度估算。" +
      (extra ? "无记忆仅扣除历史输入，复用同一份基线。" : "未计无记忆基线。") +
      (workers > 4
        ? "高并发只作线性推算，尚未验证吞吐。"
        : "并发指全部方法共享的请求槽。");
  }
  host.addEventListener("change", refresh);
  refresh();
}

function protocolPage() {
  const rev = CITATIONS.fullCost?.revision || CITATIONS.matrix.revision;
  const src =
    "https://github.com/hindsightai/agent-memory-benchmark/blob/" +
    rev +
    "/src/memory_bench/";
  const entries = [
    [
      "主报告",
      "Mini · 五组等权",
      "Mini700 每组 140 题，按题型分层和历史分散抽样。排除 68 道开发题，394 道题共享开发历史。Full 未启动。",
    ],
    [
      "问答读者",
      "KoKoRo · Reader 03 C",
      "Codex 0.180.0 · gpt-6-luna high · App Server。每题独立临时目录、新线程，关闭记忆与工具。",
    ],
    [
      "系统指令",
      "显式清空两层指令",
      "prompt_role=developer，baseInstructions 与 developerInstructions 均为空，tools=none。保留基准任务提示。",
    ],
    [
      "Task Prompt",
      "AMB " + rev.slice(0, 7),
      "同基准、同题型共用原生 build_rag_prompt。仅方法返回的记忆内容不同。留存模板、版本与逐题输入摘要。",
    ],
    [
      "Output Schema",
      "复用 AMB 字段",
      "开放题 answer，选择题 choice，必填 reasoning 字符串仅存简短可核对的依据或空串。判分只读答案。",
    ],
    [
      "Memory",
      "各方法原生版本与格式",
      "公开版和复现版均登记。只用 Dev 选优，固定版本与参数后跑 Mini。保留事实、原文、时间和来源，不补写内容。",
    ],
    [
      "Memory Tokens",
      "放开统一裁剪上限",
      "保留方法原生预算，以读者窗口为硬边界。记录最终证据 cl100k_base token 和整次实际用量，溢出单列。",
    ],
    [
      "Judge",
      "AMB 原生规则",
      "gpt-6.1-sol high。每题独立评分，PersonaMem 比字母，BEAM 逐条 Rubric 取均值。",
    ],
    [
      "对照",
      "No Memory 正常作答",
      "空历史也送到 Reader 和评分器。Full Context 单列。各方法同历史、时间边界、题单和选项。",
    ],
    [
      "复算",
      "按题配对，每题一次，最多 16 路",
      "作答和判分分开封存，原始请求和最终响应仅留本机。技术失败最多补一次，不按得分重试。早期批次的并发和原始记录缺项见手册。",
    ],
  ];
  $("#rpContent").innerHTML =
    `<div class="rpStrip"><strong>Protocol v1 · Mini 主报</strong><a href="#fullCost">Full 用量估算 ↓</a><a href="#alignment">裁判校准 ↓</a><a href="#reader02">Reader 消融 ↓</a><a href="#reader03">默认指令 ↓</a><a href="?view=main">论文主表 →</a></div>
 <div class="panel"><div class="agentScroll"><table class="rpTable rpProtocol"><thead><tr><th>实验条件</th><th>固定设计</th><th>记录与核对</th></tr></thead><tbody>${entries.map(([a, b, c]) => `<tr><th scope="row">${a}</th><td>${b}</td><td>${c}</td></tr>`).join("")}</tbody></table></div>
 <div class="agentFoot">Mini700 使用 C 组隔离配置和 AMB 结构字段。作答与判分分开封存。预实验数字不转入主榜。Mem0 逐历史 ADD 后检索至多 200 条。RAW-RAG 使用 256 token 窗、32 token 重叠，重排至多 128 个候选后取 15 窗并展开为完整发言。LoCoMo 两组均复用 v017。 ${link("Mini700Five","完整复现条件")}。 ${link("Mini700", "一键评测和复算")}</div></div>
 <div class="panel"><div class="agentHead"><b>编码任务 · 保留 Codex 官方指令</b><a href="?view=tasks">SDE-Bench 实测 →</a></div><div class="agentFoot">编码任务使用 Codex CLI 0.180.0 默认指令，gpt-6-luna high，关闭 apps。隔离容器内保留编码工具、Git 与历史会话。AMB base 提示在 provided 位置注入记忆，首次提交后在干净环境执行可见和隐藏测试，禁用失败反馈。每题 3 轮，按任务聚类。此配置独立于问答读者。 ${link("BenchmarkV1", "固定版本及差异")}</div></div>
 <details class="protocolDetail"><summary>逐基准 Prompt、判分、版本与入榜条件</summary>
 <div class="agentScroll"><table class="rpTable"><thead><tr><th>基准与模板源码</th><th>读者任务</th><th>计分</th></tr></thead><tbody>${[
   [
     "LongMemEval-S",
     "longmemeval",
     "保留问题日期、时间与知识更新提示",
     "按题型判断 0 或 1，含时间容差",
   ],
   [
     "LoCoMo 10",
     "locomo",
     "固定说话者与截止时间，统一日期规则",
     "语义判分，允许等价表达与合理拒答",
   ],
   [
     "PersonaMem 32K",
     "personamem",
     "检索不带选项，作答保留原始四选一顺序",
     "归一化选项字母，不调用裁判",
   ],
   [
     "BEAM 100K",
     "beam",
     "统一问题模板，不向读者提供评分细则",
     "各条 0 / 0.5 / 1，题内均值后再按题平均",
   ],
   [
     "LifeBench EN",
     "lifebench",
     "保留时间、选项和原问题",
     "全部语义评分，含日期和不可回答题",
   ],
 ]
   .map(
     ([name, file, q, j]) =>
       `<tr><th><a target="_blank" rel="noopener" href="${src}dataset/${file}.py">${name} ↗</a></th><td>${q}</td><td>${j}</td></tr>`,
   )
   .join("")}</tbody></table></div>
 <p>核对 2026-12-22 的 AMB 源码，与校准版 9905feb 的五组提示、评分模板和 RAG 输出字段一致。保留同一评分器和输出结构。仅为 No Memory 绕过空上下文直接判错分支。其他方法空召回按 AMB 计零，另报空召回率。</p>
 <p>Dev 只做配置选择，版本并列优先公开实现。Mini700 在运行前固定题号和类别，保留全集的历史分布，明确标注共享历史风险。Full 若包含已见 Dev 和 Mini，另报未见部分。方法不足五组不计算总分。以历史为单位做配对重采样，单列改对、改错与失败。</p>
 <p>写入、检索、读者与裁判开销分别记录。保留原生返回格式，金标、答案暗示和未来信息不可注入。窗口不足时先记录超窗并按预先固定的原生降级规则处理，无规则则单列失败，不静默截断。主动工具与持续运行任务独立报告。</p>
 <p><a target="_blank" rel="noopener" href="${src}modes/rag.py">AMB 输出结构 ↗</a>　<a target="_blank" rel="noopener" href="${src}runner.py">评分入口 ↗</a>　<a href="?view=workflow">复现流程 →</a></p></details>
 ${costPanel()}${alignmentPanel()}${reader02Panel()}${reader03Panel()}`;
  setupCost();
  if (
    ["#fullCost", "#alignment", "#reader02", "#reader03"].includes(
      location.hash,
    )
  )
    requestAnimationFrame(() =>
      document.getElementById(location.hash.slice(1))?.scrollIntoView(),
    );
}
// Evidence from the frozen Reader and Judge receipts. No rescoring on the main table.
const caseReviews = {
  "aae3761f": ["已返回但未聚合", "三趟自驾花了多少小时？", 2,
    "Hindsight 回放同时提供了Outer Banks 4 小时、田纳西州 5 小时、华盛顿 6 小时。Codex 却围绕三条拟议行程作答。Mem0 和 RAW-RAG 都答出 15 小时。这里能确认三条证据都在输入中，不能归咎于原生检索漏召。",
    "把已完成和计划中的行程分栏，按目的地去重并保留每条时长。保持事实集合和长度上限不变，比较原顺序、随机顺序、按事件状态分组。观察计划混入率和总时长正确率。"],
  "69fee5aa": ["增量未合并", "已有 37 枚硬币，后来又添了一枚", 2,
    "5 月 27 日记录了 37 枚，5 月 29 日说刚添了一枚。Hindsight 回放下的答案同时提到了 37 和新增的硬币，却无法判断两条记录的先后关系。其他四种带记忆方案均给出 38。",
    "保留集合名称、盘点日期和新增事件。以“又新增一枚”和“总数更新为 38”作配对，防止把已包含增量的总数重复累加。"],
  "41275add": ["摘要缺细节", "记得视频来自哪家机构，却找不到标题和链接", 3,
    "第 256 条有完整标题和链接。Mem0 写入了 198 条事实，检索返回 96 条，其中保留了 Mayo Clinic。逐条查库未找到原视频 ID 或完整标题开头。仅增加返回条数无法找回库中缺失的原始链接。",
    "为助手给出的链接、文件名和清单项保存原文位置。命中机构时按来源回读具体推荐，负例用同一机构的另一条推荐，检查能否返回正确链接。"],
  "8cf51dda": ["首包裁剪", "命中原回复，却截在目标清单之前", 1,
    "KoKoRo 的 B 槽已选中第 383 条助手回复。连同前缀共展示 499 个字符，原文第 582 个字符才出现 Objectives。读者看不到三个目标。RAW-RAG 和 Dense15 展开整条发言，均答对。",
    "保留三槽和原字符预算，只改变槽内展示。对照开头截取和按问题选取标题附近的连续段落，分别检查来源命中、完整条目可见、最终答对。不要给裁剪器提供标答或标题位置。"],
  "184da446": ["向量排名靠后", "阅读进度从 200 页更新到 220 页", 5,
    "两条原话的主话题分别是医学和新能源，阅读进度只在句尾出现。包含新旧进度的窗口在向量结果中排第 16 和第 39，Dense15 恰好都漏掉。BGE 重排将它们提到第 1 和第 2，最终回答 220 页。",
    "在同一批候选中对照向量排序、书名精确加权和 BGE 重排。保持 15 个返回窗口，记录新旧记录能否同时进入、最后作答和检索延迟。"],
  "conv-48_q87": ["标答有误", "Deborah 去了哪些国家？", 2,
    "第 136、516 条是 Deborah 说自己去过巴厘岛和里约。第 615 条提到泰国，说话人是 Jolene。Hindsight 回放、Mem0 和两种 RAG 都答了印度尼西亚与巴西，按旧标答都得零分。AMB 的 LoCoMo-fixed 也排除了此题。",
    "复核说话人和地点归属。原榜保留旧分，下个版本独立报告修订集。不要据此训练系统把 Jolene 的旅行记给 Deborah。"],
  "15_temporal_reasoning_0": ["判分不一致", "相隔一天，为什么分数不同？", 4,
    "原文同时给了 4 月 30 日和 5 月 1 日。三组答「1 day.」得 0.75，RAW-RAG 答「1 day passed.」得 0.50。两种答案都只给了间隔。分歧只来自第二条量规，裁判分别给了半分与零分。Dense15 写出两端日期，得满分。",
    "将等义答案配对，隐藏方法名后用同一日期规则复判。将间隔和起止日分别记分。Reader 有证据时附上起止日，同时观察是否增加错误日期。"],
  "a9d57942-e8ab-4da3-8d7c-215e6fc4f72c": ["截止越界", "写作课之后，助手该怎样回应？", 4,
    "原版只允许前 165 条。第 166 条是随后出现的助手回复。它的开头出现在 Hindsight 回放、RAW-RAG 和 Dense15 的输入里。三者分别选 B、D、D。B 是标答，越界不保证答对。",
    "写入前按每题截止位置构建历史前缀。按用户、截止位置和前缀摘要复用索引。共享整段历史再过滤检索结果，无法撤回已经合并进摘要的后续事实。"],
  "1_event_ordering_1": ["评分盲点", "部署和测试的顺序反了，仍然满分", 3,
    "参考顺序先部署配置、再集成测试。Mem0 把测试放在第 4 项，把部署放在第 5 项，五条量规却都拿了 1。现有 AMB 配置逐条检查主题是否出现，缺少对相对顺序的直接检查。",
    "保留原 Rubric，另报事件覆盖率和命中事件对的顺序准确率。先用同一份答案倒序做负例，确认顺序指标能识别变化。"],
  "b46e15ed": ["规则容差", "答一个月和两个月都得分", 1,
    "第二场活动在 2 月 15 日，提问在 4 月 18 日。标答是 2 个月，KoKoRo 回答 1 个月。原裁判明确按允许相差一个单位的规则通过。",
    "保留 AMB 的宽松分。对能确定单位和两端日期的题并列报告严格分，避免用宽松分断言时间计算准确。"],
  "8aef76bc": ["建库遗漏", "助手曾推荐哪种花瓶密封剂？", 3,
    "第 2 条助手原文写明 Mod Podge。Mem0 收到了这条原文，但 193 条写入事实中均找不到 Mod Podge、sealant、vase 或 newspaper。返回的 56 条也没有给出产品名。其他四种带记忆的方法都答对。",
    "保留助手建议与原文位置。遇到「你上次推荐」时，并行检索助手原话。先在 16 道助手回忆题上诊断，再用新历史等预算验证，避免把助手建议写成用户偏好。"],
  "4dfccbf8": ["检索与作答", "和 Rachel 聊过课程，还是开始上课？", 4,
    "第 404 条写明开始上课。RAW-RAG 送入了练习细节，缺少这句原话，最后只说讨论了课程。Dense15 同样没有命中这句，却回答上过课并得分。这里不能把全部分差归因于重排。",
    "固定上下文长度，用第 404 条替换一条低相关证据，再用同长度的无关记录做对照。分别观察关键证据命中率和作答变化。"],
  "e66b632c": ["选错版本", "问的是上一次 5K 纪录", 4,
    "较早成绩是 27 分 45 秒，新纪录是 26 分 30 秒。RAW-RAG 和 KoKoRo 给模型的文本都包含两组数字，最终却取了新纪录。Mem0 和 Hindsight 回放答对。",
    "把时间、活动和成绩配成一组，先判断问题要最新值还是上一版。固定证据并交换展示顺序，同时用询问最新纪录的镜像题检查回退。"],
  "a96c20ee_abs": ["错误联想", "课程海报一定是在哈佛展示的吗？", 2,
    "原文说的是论文研究海报和第一次学术会议。问题换成了本科课程项目。KoKoRo、Hindsight 回放和 Mem0 都答哈佛，No Memory 反而拒答正确。地点有出处，项目身份缺少依据。",
    "检索后核验项目、事件、地点是否属于同一件事。配对测试「论文研究」与「本科课程」两种问法，既统计误答，也统计有证据却拒答的比例。"],
  "于晓薇_q18": ["问题有歧义", "医疗基金定投何时开始？", 2,
    "3 月 15 日的对话写了已设立亚洲医疗基金定投。4 月 10 日的备忘录记录实际执行，短信还提到全球医疗基金。标答取执行日，Mem0 答对。不能假定不同基金和不同动作是同一笔交易。",
    "把产品、动作和时间分别记录。拆成首次设立和首次执行两问，保留来源。题目未明确基金或动作时，允许列出两条有条件的答案并做人工复核。"],
  "6c4bc600-04c0-41be-841a-a1e149edd522": ["偏好冲突", "曾喜欢写书评，后来又失去了兴趣", 4,
    "第 6 条提到写书评带来的启发，第 33 条说写博客已经像负担。RAW-RAG 召回了后者，选择绘画。标答 D 推荐读书日志。No Memory 和 Dense15 也选了 D，答对本身不能证明找到了支持证据。",
    "先隔离每题的历史前缀，再区分私人阅读记录和公开写作。按偏好冲突与稳定偏好分组，在不给检索器选项的条件下比较。"],
};

function setupBadCases() {
  const d = CITATIONS.badCases, esc = escapeText;
  const names = ["No Memory", "KoKoRo 首包", "Hindsight 回放", "Mem0 OSS", "RAW-RAG", "Dense15 消融"];
  const suites = Object.fromEntries(formalBenchmarks.map(([k,n]) => [k,n]));
  const selected = params.get("case");
  let key = Object.hasOwn(caseReviews,selected) ? selected : "8aef76bc";
  let arm = d.methods.indexOf(params.get("arm"));
  if (arm < 0) arm = caseReviews[key][2];
  const root = $("#researchPage");
  root.hidden = false;
  const count = (rows,fn) => rows.filter(fn).length;
  const shared = count(d.rows, r=>r[3].slice(1).every(v=>v<1));
  const failed = count(d.rows, r=>r[3].slice(1).some(v=>v<1));
  const rejected = d.rows.filter(r=>r[4].excluded);
  const cutoff = d.rows.filter(r=>r[4].seen?.some(Boolean));
  const table = (id,cols,body) => `<div class="agentScroll"><table id="${id}" class="rpTable"><thead><tr>${cols.map(t=>`<th>${t}</th>`).join("")}</tr></thead><tbody>${body}</tbody></table></div>`;
  const row = (name,cells) => `<tr><th scope="row">${name}</th>${cells.map(t=>`<td>${t}</td>`).join("")}</tr>`;
  const comb = Object.entries(suites);
  const pp = (rows,i) => (100*rows.reduce((a,r)=>a+r[3][i],0)/rows.length).toFixed(2);
  const loc = d.rows.filter(r=>r[0]==="locomo");
  const clean = loc.filter(r=>!r[4].excluded);
  const mainCases = ["8aef76bc","41275add","aae3761f","69fee5aa","a96c20ee_abs","8cf51dda","184da446","4dfccbf8","e66b632c","于晓薇_q18","6c4bc600-04c0-41be-841a-a1e149edd522"];
  const extraCases = Object.keys(caseReviews).filter(id=>!mainCases.includes(id));
  const pathRows = d.rows.filter(([s,k])=>s==="long" && d.coverage[k]);
  function coverageTable(group="") {
    const list=pathRows.filter(r=>!group||r[2]===group);
    const body=["KoKoRo · 3 槽","MiniLM · 候选池","Dense15 · 15 窗","RAW-RAG · 15 窗"].map((label,j)=>{
      const method=[1,null,5,4][j];
      const hits=list.map(r=>{
        const v=d.coverage[r[1]];
        return [v.hits[j].length,v.target.length,r[3][method]];
      });
      const full=hits.filter(([n,t])=>n===t);
      const zero=count(hits,x=>!x[0]);
      return row(label,[zero,hits.length-zero-full.length,full.length+" / "+hits.length,
        method===null?"—":count(full,x=>!x[2])]);
    }).join("");
    return table("bcPaths",["来源选择","未命中","部分命中","全部命中","全部命中仍答错"],body);
  }
  const methods = [
    ["8aef76bc","Mem0","摘要漏掉细节","助手回忆错 9 / 16"],
    ["aae3761f","Hindsight 回放","已有证据未合并","跨会话错 7 / 33"],
    ["8cf51dda","KoKoRo","三槽漏选或截断","跨会话只找全 10 / 33"],
    ["184da446","Dense15","关键窗口排在第 16","来源找全 85 / 132"],
    ["e66b632c","RAW-RAG","新旧记录选错","找全后仍错 12 题"]
  ];
  const caseButton = id=>`<button data-bad="${id}"><small>${suites[d.rows.find(r=>r[1]===id)[0]]} · ${caseReviews[id][0]}</small>${caseReviews[id][1]}</button>`;
  function trail(id,i) {
    const x=d.coverage[id];
    if (!x || !i) return "";
    const positions=ns=>ns.map(n=>"#"+n).join("、")||"未命中";
    const hint={
      1:"三槽选中的标注来源　"+positions(x.hits[0]),
      2:"只核对上游返回文本，无法重建该次原生检索内部排序。",
      3:x.mem0?"回查命中批次共 "+x.mem0.opened+" 条原话。独立 BM25 取前三条为 "+positions(x.mem0.top)+"，未送入本次作答。":"本次按事实返回。事实与原始发言没有逐条对应关系。",
      4:"候选池　"+positions(x.hits[1])+"　→　重排前 15 窗　"+positions(x.hits[3]),
      5:"候选池　"+positions(x.hits[1])+"　→　向量前 15 窗　"+positions(x.hits[2])
    };
    return `<div class="bcTrail">原标注来源　${positions(x.target)}<br>${hint[i]}</div>`;
  }

  root.innerHTML = `<div class="title"><div><h1>Bad Case 分析</h1><p>Mini700 · 五项基准 · 五种记忆方案与无记忆对照 · 2026-12-30</p></div>
    <div class="actions"><button id="bcCSV">导出逐题复核 CSV</button><button id="bcVersions">版本记录</button></div></div>
    <div id="bc">
    <section class="panel" id="bcIntro">
      <div class="agentHead"><b>记忆在哪一步丢了信息？</b><a href="#bcSource">查 132 题来源覆盖 ↓</a></div>
      <div class="bcMethods">${methods.map(([id,method,issue,stat])=>`<button data-focus="${id}"><b>${method}</b><span>${issue}</span><small>${stat} →</small></button>`).join("")}</div>
      <div class="agentFoot">以上用 LongMemEval-S 诊断。五项共 700 题，其中 ${failed} 题至少一种带记忆方法未满分，${shared} 题五种都未满分。<a href="#bcAudit" id="bcNoteLink">评测疑点已单列记录 ↓</a></div>
    </section>
    <div class="bcLayout"><section class="panel" id="bcPick"><div class="agentHead"><b>方法案例</b><span>${mainCases.length} 题</span></div>
    ${mainCases.map(caseButton).join("")}
    <details id="bcOld"><summary>附录 · 评测案例（${extraCases.length}）</summary>${extraCases.map(caseButton).join("")}</details></section>
    <article class="panel" id="bcCase"></article></div>
    <section class="panel" id="bcSource"><div class="agentHead"><b>来源覆盖 · LongMemEval-S</b><select aria-label="选择诊断题型" id="bcGroup"><option value="">全部有标注的题 · 132</option>${[...new Set(pathRows.map(r=>r[2]))].map(g=>`<option value="${esc(g)}">${esc(g)} · ${count(pathRows,r=>r[2]===g)}</option>`).join("")}</select></div>
      <div id="bcCoverage">${coverageTable()}</div>
      <div class="bcCopy"><p>对齐原始发言编号，检查一题的所有 has_answer 发言是否被选中。未纳入 8 道无答案题。来源选中后仍可能被裁剪，其他发言也可能提供替代证据。候选池没有单独作答。Mem0 与 Hindsight 回放没有同粒度的来源标记。</p>
      <h3>只增加槽位，能解决多少问题？</h3>
      <p>33 道跨会话题中，5 道需要超过 3 条标记发言。KoKoRo 有 23 题没找全，其中至少 18 题的来源数量本来就不超过 3。先检查排序和重复占槽，再测扩容。</p>
      <h3>相同的候选池，重排改变了什么？</h3>
      <p>加 BGE 重排后，30 题从未集齐变成集齐，18 题由错转对。另有 1 题失去完整覆盖，仍然答对。两组都集齐的 84 题中，3 题改对、3 题改错。选择哪些窗口和怎样呈现都值得单独测。</p>
      <button class="maLink" id="bcSourceCSV">导出 132 题来源编号与对照结果 ↓</button></div>
    </section>
    <section class="panel" id="bcTrial"><div class="agentHead"><b>原文回查 · 隔离小试验</b>${link("MethodFailures","方案与复验")}</div>
      ${table("bcProbe",["标注来源进入前三条","单条 BM25","提问与回复合并索引","只回查 Mem0 命中批次"],[["助手回忆","single-session-assistant"],["用户回忆","single-session-user"]].map(([name,group])=>{
        const list=pathRows.filter(r=>r[2]===group).map(r=>d.coverage[r[1]]);
        return row(name,[0,1,2].map(j=>count(list,r=>r.target.every(t=>(j===2?r.mem0.top:r.trial[j][0]).includes(t)))+" / "+list.length));
      }).join(""))}
      <div class="bcCopy"><p>把上一条同日用户提问并入助手回复的索引，词数增加 14.2%，两组命中题号均未变化。暂不采用拼接方案。</p>
      <p>另做探索性回查。Mem0 答错的 9 道助手题里，按命中的写入批次取回原文，再用 BM25 排序，8 题的标注发言排进前三。直接检索原文也命中 8 题。批次覆盖了 3,814 / 4,503 条原话，范围太大，优先验证更精确的事实到原文链接。</p>
      <p>以上只测来源命中，未调用 Codex 重答。下一步固定 Reader 和输入预算，用未见历史比较原事实、原事实加原文、原事实加随机原文，分别报告细节可见率、最终准确率和耗时。</p></div>
    </section>
    <section class="panel" id="bcCompare"><div class="agentHead"><b>各方法在哪些题上丢分？</b>
    <select aria-label="筛选基准" id="bcSuite"><option value="">五项合计 · 700 题</option>${comb.map(([s,n])=>`<option value="${s}">${n} · 140 题</option>`).join("")}</select></div>
    <div id="bcLoss"></div>
    <div class="agentFoot">部分得分只出现在 BEAM。损失按每题 1 减实得分求和，最大损失题型受题量影响。低于无记忆是配对现象，单凭分差无法确定原因。</div>
    </section>
    <details class="panel" id="bcAudit"><summary>附录 · 评测记录与复核口径</summary>
    <div class="agentFoot">保留冻结成绩。${link("BadCases","原复核记录")}</div>
    <div class="bcCopy"><h3>LoCoMo · 提问日期早于对话结束</h3>
    <p>10 段对话的当前日期都对应第 9 个时间点，实际各有 19 至 32 个。140 题的 840 份 Reader 输入都带了该日期。这个问题会影响相对时间的解释，实际分差尚未重测。</p>
    <details><summary>查看日期及修订版排除题号</summary>
    ${table("bcDates",["对话","输入日期","历史末日","时间点数"],Object.entries(d.dates).map(([u,[,n,a,b]])=>row(esc(u),[a,b,n])).join(""))}
    <p>${rejected.map(r=>esc(r[1])).join(" · ")}</p></details>
    <p>与 AMB 的 LoCoMo-fixed 排除清单交叉核对，原样本命中 5 题。下面只移除这 5 题，保留另外 135 题的旧回答与旧日期。该列仅作敏感性分析。</p>
    ${table("bcSensitivity",["方法","LoCoMo 原 140 题","移除后 135 题","PersonaMem 越界文本命中 / 140"],names.map((n,i)=>row(n,[pp(loc,i),pp(clean,i),count(cutoff,r=>r[4].seen[i]>0)])).join(""))}
    <h3>PersonaMem · 先切历史，再建库</h3>
    <p>按<a href="https://huggingface.co/datasets/bowen-upenn/PersonaMem-v1/tree/${d.persona}" target="_blank" rel="noopener">原版 32K 题表 ↗</a>的 end_index_in_shared_context 切片，140 题的共享历史都多出 1 至 26 条。至少 ${cutoff.length} 题在一种或多种记忆输入中命中了截止后发言的前 64 个字符，且该片段未在允许的历史中出现。只查连续原文，无法排除摘要转述，也不能据此推断成绩虚高。</p>
    <details><summary>作答和判分记录如何核对？</summary><p>按题号、方法、历史与题型关联账本，核验请求摘要及答案。选择题直接比选项，BEAM 按题内量规取均值，其他题复读布尔裁决。Reader 输入中 ${d.origins.infer_raw} 份有原始请求，${d.origins.infer_reconstructed} 份根据早期记录重建。判分引用含复用，${d.origins.judge_raw} 份对应原始请求，${d.origins.judge_reconstructed} 份为重建请求。逐条复算只验证记录与算分一致，语义争议另列。</p></details>
    </div></details></div>`;
  $("#bcNoteLink").onclick=()=>$("#bcAudit").open=true;
  $("#bcGroup").onchange=e=>$("#bcCoverage").innerHTML=coverageTable(e.target.value);
  $("#bcSourceCSV").onclick=()=>saveCsv([
    ["qid","type","targets","workspace","candidate_pool","dense15","rawrag","bm25","paired","mem0_reopen","ws_score","dense_score","raw_score"],
    ...pathRows.map(([,k,g,s])=>{
      const r=d.coverage[k];
      return [k,g,...[r.target,...r.hits,r.trial?.[0][0],r.trial?.[1][0],r.mem0?.top].map(v=>v?.join(" ")||""),s[1],s[5],s[4]];
    })
  ],"source-coverage");
  $("#bcVersions").onclick=()=>$("#versions").click();
  $("#bcCSV").onclick=()=>saveCsv([
    ["suite","qid","type",...d.methods,"locomo_excluded","locomo_early","persona_end","extra_turns",...d.methods.map(m=>m+"_matched_turn")],
    ...d.rows.map(([s,k,g,v,f])=>[s,k,g,...v,f.excluded,f.early,f.end,f.beyond,...(f.seen||d.methods.map(()=>""))])
  ],"bad-cases");
  function compare(){
    const suite=$("#bcSuite").value;
    const rows=d.rows.filter(r=>!suite||r[0]===suite);
    const body=names.map((name,i)=>{
      const totals=new Map();
      for(const [s,,g,v] of rows){
        const label=suites[s]+" · "+g;
        totals.set(label,(totals.get(label)||0)+(1-v[i]));
      }
      const [label,max]=[...totals].sort((a,b)=>b[1]-a[1])[0];
      const loss=rows.reduce((n,r)=>n+1-r[3][i],0);
      return row(name,[count(rows,r=>!r[3][i]), count(rows,r=>r[3][i]>0&&r[3][i]<1),
        i?count(rows,r=>r[3][i]<r[3][0]):"—",`<meter value="${loss}" max="${rows.length}"></meter> ${loss.toFixed(1)}`,esc(label)+" · "+max.toFixed(1)]);
    }).join("");
    $("#bcLoss").innerHTML=table("bcTotals",["方法","零分","部分分","低于无记忆","总损失","损失最大题型"],body);
  }
  $("#bcSuite").onchange=compare;
  compare();
  function renderCase(){
    const [tag,title,,finding,test]=caseReviews[key];
    const [suite,,group,,flags]=d.rows.find(r=>r[1]===key);
    const x=d.cases[key], turn=x.runs[arm];
    const deep = ["e66b632c","4dfccbf8"].includes(key);
    const scores=names.map((n,i)=>{
      const {score}=x.runs[i];
      return `<button data-run="${i}" aria-pressed="${arm===i}"><span>${n}</span><b class="${score===1?"good":score===0?"miss":"part"}">${Number(score.toFixed(3))}</b></button>`;
    }).join("");
    $("#bcCase").innerHTML=`<div class="bcCopy"><div class="bcKicker">${suites[suite]} · ${esc(group)} · ${esc(key)}</div>
      <h2>${title}</h2><p class="bcQuestion">${esc(suite==="replay"?x.question.split("\n\n(a)")[0]:x.question)}</p>
      ${suite==="replay"?`<details><summary>展开原题与四个选项</summary><p class="bcPre">${esc(x.question)}</p></details>`:""}
      <p><b>原标答　</b>${esc(String(x.target))}</p>
      <div class="bcFinding"><b>${tag}</b>　${finding}</div>
      <h3>历史原文 <small>按冻结顺序编号</small></h3>
      ${x.source.map(([id,date,t])=>`<p class="bcQuote"><b>#${id} ${esc(date)}</b>　${esc(t)}</p>`).join("")}
      <h3>各方法得分 <small>点选查看证据和实际输出</small></h3><div class="bcRuns">${scores}</div>
      ${trail(key,arm)}
      <div class="bcRun"><b>${names[arm]} · Codex 输出</b>
      <p class="bcPre">${esc(turn.value)}</p>
      ${flags.seen?.[arm]?`<p class="miss">允许前 ${flags.end} 条，输入命中第 ${flags.seen[arm]} 条。</p>`:""}
      <details><summary>查看返回给 Codex 的记忆片段</summary>
      ${arm?`<small>按关键词定位，未匹配不能证明没有同义证据。检索词为 ${esc(x.pattern.split("|").join("、"))}。</small>`:""}
      ${turn.passages.map(t=>`<p class="bcQuote">${esc(t)}</p>`).join("")||(arm?"<p>没有匹配片段。</p>":"<p>无记忆对照只接收题面。</p>")}
      </details>
      ${turn.grades.map((g,j)=>`<p class="bcReason">${x.rubric.length?`<b>${g.score} / 1　${esc(x.rubric[j])}</b><br>`:"<b>Judge　</b>"}${esc(g.reason||"")}</p>`).join("")||"<p>本地比对选项，无模型裁判。</p>"}
      <details><summary>核对请求指纹</summary><small>Reader · ${turn.reader}<br>${turn.keys.map(k=>"Judge · "+k).join("<br>")}</small></details></div>
      <div class="bcAction"><b>可验证的改进</b><p>${test}</p></div>
      ${deep?`<a href="?view=method-guide&atlas=cases&case=${key}&arm=${d.methods[arm]}">查看完整建库与检索过程 →</a>`:""}
    </div>`;
    root.querySelectorAll("[data-focus]").forEach(el=>el.setAttribute("aria-pressed",el.dataset.focus===key));
    $("#bcOld").open=extraCases.includes(key);
    root.querySelectorAll("[data-bad]").forEach(el=>el.setAttribute("aria-pressed",el.dataset.bad===key));
  }
  root.addEventListener("click",e=>{
    const pick=e.target.closest("[data-bad],[data-focus]"), run=e.target.closest("[data-run]");
    if(!pick&&!run)return;
    if(pick){key=pick.dataset.bad||pick.dataset.focus;arm=caseReviews[key][2];}
    else arm=Number(run.dataset.run);
    renderCase();
    if(location.protocol!=="file:")history.replaceState(null,"","?view=bad-cases&case="+encodeURIComponent(key)+"&arm="+d.methods[arm]);
    if(pick)$("#bcCase").scrollIntoView({block:"start"});
    else root.querySelector('[data-run][aria-pressed="true"]').focus({preventScroll:true});
  });
  renderCase();
  if(location.hash==="#bcAudit")$("#bcAudit").open=true;
  if(["#bcAudit","#bcSource","#bcTrial"].includes(location.hash))$(location.hash).scrollIntoView();
}


function setupDiscussion() {
  const entries = [...document.querySelectorAll("template[data-discussion]")];
  const selected = entries.find(t => t.dataset.discussion === params.get("version")) || entries.at(-1);
  $("#discussion").hidden = false;
  for (const entry of entries) {
    const tab = document.createElement("a");
    tab.href = "?view=discussion&version=" + entry.dataset.discussion;
    tab.textContent = entry.dataset.discussion + "_" + entry.dataset.label;
    $("#discussionTabs").append(tab);
    if (entry === selected) {
      tab.setAttribute("aria-current", "page");
      tab.scrollIntoView({ block: "nearest", inline: "nearest" });
      document.title = tab.textContent + " · 讨论 · KoKoRo Memory";
      $("#discussionDownload").download = tab.textContent + ".md";
    }
  }
  const article = selected.content.querySelector("article").cloneNode(true);
  const raw = selected.content.querySelector("[data-source]").textContent;
  $("#discussionDownload").href = URL.createObjectURL(new Blob([raw], { type: "text/markdown;charset=utf-8" }));
  $("#discussionNote").hidden = selected.dataset.discussion !== "ver1";
  $("#discussionByline").textContent = selected.dataset.date + "　/　KoKoRo Memory　·　公开研究摘要";
  $("#discussionByline").after(article);
  const outline = $("#discussionOutline");
  const compact = matchMedia("(max-width: 840px)");
  outline.parentElement.open = !compact.matches;
  const sections = [...article.querySelectorAll("h2")];
  sections.forEach((heading, i) => {
    const a = document.createElement("a");
    a.href = "?view=discussion&version=" + selected.dataset.discussion + "#section-" + (i + 1);
    heading.id = "section-" + (i + 1);
    a.textContent = heading.textContent;
    if (params.get("version") === selected.dataset.discussion) a.href = "#" + heading.id;
    a.onclick = () => { if (compact.matches) outline.parentElement.open = false; };
    outline.append(a);
  });
  for (const table of article.querySelectorAll("table")) {
    const box = document.createElement("div");
    box.className = "discussionTable";
    table.replaceWith(box);
    box.append(table);
  }
  function markSection() {
    const index = Math.max(0, sections.findLastIndex(h => h.getBoundingClientRect().top <= 90));
    [...outline.children].forEach((a, i) => a.classList.toggle("reading", i === index));
  }
  const target = sections.find(h => "#" + h.id === location.hash);
  if (target) target.scrollIntoView();
  markSection();
  window.addEventListener("scroll", markSection, { passive: true });
}

function setupPage() {
  if (pageKey === "results") {
    changeView(params.get("view"), false);
    const m = params.get("method"),
      metric = params.get("metric");
    if (ids.includes(m)) {
      $("#query").value = methods[m][0];
      render();
    }
    if (visible.some((c) => c.id === metric)) {
      active = visible.find((c) => c.id === metric);
      render();
      const container = $(".scroll"),
        cell = $("#matrix .selected");
      container.scrollLeft = Math.max(
        0,
        cell.offsetLeft - $("#matrix .first").offsetWidth,
      );
    }
    if (params.get("view") === "fresh") $("#updates").click();
    return;
  }
  $("#results").hidden = true;
  $("nav .here").removeAttribute("aria-current");
  $("nav .here").classList.remove("here");
  const nav = $("nav [data-page=" + pageKey + "]");
  nav.classList.add("here");
  nav.setAttribute("aria-current", "page");
  document.title = pageNames[pageKey] + " · KoKoRo Memory";
  if (nav.parentElement.scrollWidth > nav.parentElement.clientWidth)
    nav.scrollIntoView({ inline: "center", block: "nearest" });
  if (pageKey === "file-search") return setupFileSearch();
  if (pageKey === "discussion") return setupDiscussion();
  if (pageKey === "bad-cases") return setupBadCases();
  if (["profile", "efficiency", "tasks", "protocol"].includes(pageKey)) {
    $("#researchPage").hidden = false;
    setupResearch();
    return;
  }
  if (pageKey === "main") {
    $("#mainBoard").hidden = false;
    setupMain();
    if (location.hash === "#native900") requestAnimationFrame(() => $("#native900").scrollIntoView());
    if (location.hash === "#mainContract") {
      $("#mainContract").open = true;
      $("#mainContract").scrollIntoView();
    }
    return;
  }
  if (pageKey === "matrix") {
    $("#matrixBoard").hidden = false;
    setupMatrix();
    return;
  }
  if (pageKey === "codex") {
    $("#codex").hidden = false;
    setupCodex();
    return;
  }
  if (pageKey === "overview") {
    $("#overview").hidden = false;
    setupOverview();
    if (location.hash === "#discovery") $("#discovery").scrollIntoView();
    return;
  }
  if (pageKey === "method-guide" || pageKey === "benchmark-guide") {
    $("#guide").hidden = false;
    setupGuide();
    return;
  }
  if (pageKey === "workflow") {
    $("#workflow").hidden = false;
    const nums = [
      [Object.keys(catalog).length, "项基准", "benchmarks"],
      [ids.length + pending.length, "项方法配置", "methods"],
      [receipts.length, "组证据", "records"],
      [scoreCount, "个数值", "all"],
    ];
    $("#coverageSummary").innerHTML = nums
      .map(([n, t, k]) => `<a href="?view=${k}"><b>${n}</b> ${t} ↗</a>`)
      .join("");
    $("#printFlow").onclick = () => window.print();
  } else {
    $("#registry").hidden = false;
    $("#traceGuide").hidden = pageKey !== "records";
    setupRegistry();
  }
  if (archive)
    $(
      "#" + (pageKey === "workflow" ? "workflow" : "registry") + " h1",
    ).textContent += " · " + archive;
}
setupPage();
// The private Notes server is optional. A downloadable build carries the
// reviewed numeric exports; an ordinary clone reads the adjacent results/.
function installPortableLinks() {
  const payload = $("#memoryDownloads");
  const packages = {
    "file-memory.csv.gz": "文件实验 27,866 行",
    "baselines.csv.gz": "基线 5,100 行",
    "native-retrieval.csv.gz": "原生 Recall 900 行",
    "sde61.csv": "SDE 61",
    "sde12.csv": "SDE 12",
    "reflect13.csv": "Reflect 13",
    "receipts.csv": "运行校验摘要",
    "replay-routes.csv": "选择路径",
    "window-choices.csv": "选窗开销",
    "datasets.json": "数据来源 JSON",
    SHA256SUMS: "结果校验清单",
  };
  const docs = {
    "LabLeader.md": "LEADERBOARD.md",
    "MemoryLab.md": "LAB.md",
    "LabQA.md": "QA.md",
    "LabPaired.md": "PAIRED.md",
    "LabNAMR.md": "NAMR.md",
    "LabRecent.md": "RECENT.md",
    "LabV2.md": "V2.md",
    "LabV2Sources.md": "V2_SOURCES.md",
    "BenchmarkV1.md": "BENCHMARK_V1.md",
    "LabFresh.md": "FRESH.md",
    "LabImprint.md": "IMPRINT.md",
    "LabLifecycle.md": "LIFECYCLE.md",
    "LabMethods.md": "METHODS.md",
    "Mini700Five.md": "results/README.md",
    "HindsightNative900.md": "results/README.md",
    "MethodFailures.md": "METHOD_FAILURES.md"
  };
  const localMap = {
    "HindsightNative900.csv": "native-retrieval.csv.gz",
    "LoCoMo140.csv": "baselines.csv.gz",
    "Mini700-five.csv": "baselines.csv.gz",
    "SDE12.csv": "sde12.csv",
    "SDE61.csv": "sde61.csv",
    "Reflect13.csv": "reflect13.csv",
  };
  const inside = payload ? JSON.parse(payload.textContent) : {};
  function fileLink(anchor, name) {
    if (payload && Object.hasOwn(inside, name)) {
      anchor.href = dataRoot + name;
      anchor.dataset.packedAsset = name;
      anchor.removeAttribute("target");
      anchor.removeAttribute("download");
    } else {
      anchor.href = base + "../results/" + name;
      anchor.download = name;
    }
  }
  const directory = $("#datasetUrls>div");
  if (directory) {
    const exports = document.createElement("div");
    exports.className = "memDownloads";
    for (const [name, title] of Object.entries(packages)) {
      const a = document.createElement("a");
      fileLink(a, name);
      a.textContent = title;
      a.title = name;
      exports.append(a);
    }
    directory.firstElementChild.after(exports);
  }
  if (payload) {
    document.addEventListener("click", async (e) => {
      const a = e.target.closest("a[data-packed-asset]");
      if (!a || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return;
      e.preventDefault();
      const name = a.dataset.packedAsset;
      const bytes = Uint8Array.from(atob(inside[name]), (c) => c.charCodeAt(0));
      const compressed = new Blob([bytes]);
      const out = document.createElement("a");
      const expand = !name.endsWith(".gz") && "DecompressionStream" in window;
      const blob = expand
        ? await new Response(
            compressed.stream().pipeThrough(new DecompressionStream("gzip")),
          ).blob()
        : compressed;
      out.href = URL.createObjectURL(blob.slice(0, blob.size, "application/octet-stream"));
      out.download = expand || name.endsWith(".gz") ? name : name + ".gz";
      out.click();
      setTimeout(() => URL.revokeObjectURL(out.href), 10000);
    });
  }
  function adapt(a) {
    const href = a.getAttribute("href") || "";
    if (payload && href === "./index.html") {
      a.href = "?view=main";
      return;
    }
    if (href.startsWith("./releases/")) {
      a.replaceWith(
        Object.assign(document.createElement("b"), {
          textContent: a.textContent.replace(" ↗", " · 历史记录"),
        }),
      );
      return;
    }
    if (href.startsWith(library + "leaderboard/")) {
      a.href = href.slice((library + "leaderboard/").length) || "?view=main";
      return;
    }
    if (href === library) {
      a.href = dataRoot + "README.md";
      a.textContent = "结果与复核 ↗";
      return;
    }
    if (!href.startsWith(library + "Notes/") && !href.startsWith("/Notes/")) return;
    const filename = href.split("/").at(-1);
    if (Object.hasOwn(docs, filename)) {
      a.href = memoryRepo + "benchmarks/" + docs[filename];
      a.target = "_blank";
      a.rel = "noopener";
      return;
    }
    if (Object.hasOwn(localMap, filename)) {
      const name = localMap[filename];
      fileLink(a, name);
      a.textContent = packages[name] + " · " + name;
    } else if (
      /^FileSearch-(fs900-final1|fs2-y528)(-pairs|-checks|-paired)?\.(csv|sha256|json)$/.test(
        filename,
      )
    ) {
      fileLink(a, filename);
    } else {
      a.removeAttribute("href");
      a.removeAttribute("target");
      a.title = "研究工作区资料，仅提供已公开的复核记录";
      a.textContent = a.textContent.replace(/ *↗$/, "") + " · 未收录";
      a.classList.add("localOnly");
    }
  }
  function apply(node) {
    if (node.nodeType !== Node.ELEMENT_NODE) return;
    if (node.matches("a[href]")) adapt(node);
    else node.querySelectorAll("a[href]").forEach(adapt);
  }
  apply(document.body);
  new MutationObserver((events) => events.forEach((ev) => ev.addedNodes.forEach(apply))).observe(
    document.body,
    { childList: true, subtree: true },
  );
}
installPortableLinks();

/* File search start */
function setupFileSearch() {
  const root = document.getElementById("fsBoard");
  if (new URL(location.href).searchParams.get("study") === "v2") return setupSecondStudy(root);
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
/* File search end */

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
