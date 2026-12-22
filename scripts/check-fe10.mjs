import { pathToFileURL } from 'node:url'
import assert from 'node:assert/strict'
import { readFileSync, readdirSync } from 'node:fs'
import { posix } from 'node:path'
import { gzipSync } from 'node:zlib'
import ts from 'typescript'

const read = file => readFileSync(file, 'utf8')

export function checkFe10() {
  const html = read('dist/index.html')
  const initial = new Set()
  for (const [tag] of html.matchAll(/<(?:script|link)\b[^>]*>/gi)) {
    if (!/\b(?:type=["']module["']|rel=["']modulepreload["'])/i.test(tag)) continue
    const url = tag.match(/\b(?:src|href)=["']([^"']+)/)?.[1]
    assert(url)
    initial.add(posix.resolve('/', url))
  }
  assert(initial.size)
  for (const file of initial) {
    const ast = ts.createSourceFile(file, read('dist' + file), ts.ScriptTarget.Latest)
    for (const node of ast.statements) {
      if (!(ts.isImportDeclaration(node) || ts.isExportDeclaration(node))) continue
      if (node.moduleSpecifier) initial.add(posix.resolve(posix.dirname(file), node.moduleSpecifier.text))
    }
  }
  const files = readdirSync('dist/assets').filter(f => /\.(js|css)$/.test(f)).map(f => '/assets/' + f)
  const snapshot = JSON.parse(read('src/data/eval_snapshot.example.json'))
  const schema = JSON.parse(read('src/data/eval_snapshot.schema.json'))
  function locate(marker) {
    assert(marker)
    const hits = files.filter(f => f.endsWith('.js') && read('dist' + f).includes(marker))
    assert.equal(hits.length, 1)
    assert(!initial.has(hits[0]))
    return hits[0]
  }
  const snapshotPath = locate(snapshot.as_of_commit)
  locate(schema.$id)
  return { snapshotPath, initial, files }
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  const { snapshotPath, initial, files } = checkFe10()
  console.log('Initial JS', [...initial])
  console.log('Snapshot', snapshotPath)
  let raw = 0, gzip = 0
  for (const file of files) {
    const data = readFileSync('dist' + file)
    const compressed = gzipSync(data).length
    console.log(file, data.length, compressed)
    raw += data.length
    gzip += compressed
  }
  console.log('Total JS + CSS', raw, gzip)
}
