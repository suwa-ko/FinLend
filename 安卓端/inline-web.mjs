import { createHash } from 'node:crypto'
import { mkdirSync, readFileSync, writeFileSync } from 'node:fs'
import { join } from 'node:path'

const [source, destination, base] = process.argv.slice(2)
const html = readFileSync(join(source, 'index.html'), 'utf8')
const scriptTag = /<script\b[^>]*\bsrc="([^"]+)"[^>]*><\/script>/g
const styleTag = /<link\b[^>]*\brel="stylesheet"[^>]*\bhref="([^"]+)"[^>]*>/g

function readAsset(url, extension) {
  const relative = url.slice(base.length)
  if (!url.startsWith(base) || !/^assets\/[A-Za-z0-9_.-]+$/.test(relative) || !relative.endsWith(extension)) {
    throw new Error(`Unexpected Android asset: ${url}`)
  }
  return readFileSync(join(source, relative), 'utf8').replace(/\r\n?/g, '\n')
}

const scripts = [...html.matchAll(scriptTag)]
if (scripts.length !== 1 || html.includes('rel="modulepreload"')) {
  throw new Error('Android requires one self-contained JavaScript bundle.')
}
const script = readAsset(scripts[0][1], '.js')
if (/<\/script/i.test(script)) throw new Error('Cannot safely embed the Android script.')
const hash = createHash('sha256').update(script).digest('base64')
const policy = `default-src 'self'; script-src 'sha256-${hash}'; connect-src https:; style-src 'unsafe-inline'; img-src 'self' blob: data:; frame-src 'none'; object-src 'none'; base-uri 'none'`
const embedded = html
  .replace('<head>', `<head>\n    <meta http-equiv="Content-Security-Policy" content="${policy}">`)
  .replace(scriptTag, () => `<script type="module">${script}</script>`)
  .replace(styleTag, (_, url) => {
    const style = readAsset(url, '.css')
    if (/<\/style/i.test(style)) throw new Error('Cannot safely embed the Android stylesheet.')
    return `<style>${style}</style>`
  })

mkdirSync(destination, { recursive: true })
writeFileSync(join(destination, 'index.html'), embedded)
