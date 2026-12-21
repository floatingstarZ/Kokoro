// Serve the same first-party files as the page. These fixtures never attach xterm.
const fs=require("node:fs");
const path=require("node:path");
const root=path.join(__dirname,"../../src/kokoro/web/static");
const files=new Set(fs.readdirSync(root).filter(name=>/\.(html|css|js)$/.test(name)));

module.exports=(route,file)=>route.fulfill(files.has(file)?{path:path.join(root,file)}:{status:204});
