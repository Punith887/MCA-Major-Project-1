const fs = require('node:fs')
const os = require('node:os')
const doc = fs.readFileSync('/release.md')
require('node:http').createServer((req,res) => {
  if(req.url === '/api/health') {
    res.setHeader('Content-Type','application/json')
    return res.end(JSON.stringify({status:'ok',service:'core-docs',container_id:os.hostname(),version:fs.readFileSync('/revision','utf8').trim()}))
  }
  if(req.url !== '/') { res.writeHead(404); return res.end() }
  res.setHeader('Content-Type','text/plain; charset=utf-8')
  res.end(doc)
}).listen(8012)
