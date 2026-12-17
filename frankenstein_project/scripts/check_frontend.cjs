const fs = require('node:fs');
const path = require('node:path');
const { spawnSync } = require('node:child_process');

const root = path.resolve(__dirname, '../frontend/dist');
const html = fs.readFileSync(path.join(root, 'index.html'), 'utf8');
const assets = [...html.matchAll(/(?:src|href)="(\/assets\/[^"?]+)(?:\?[^" ]*)?"/g)].map(match => match[1]);
for (const asset of assets) {
  if (!fs.statSync(path.join(root, asset)).isFile()) throw new Error(`Missing asset: ${asset}`);
}
const ids = [...html.matchAll(/\bid="([^"]+)"/g)].map(match => match[1]);
if (new Set(ids).size !== ids.length) throw new Error('Duplicate HTML element IDs');
const scripts = fs.readdirSync(path.join(root, 'assets/js'), { recursive: true }).filter(name => name.endsWith('.js'));
for (const script of scripts) {
  const result = spawnSync(process.execPath, ['--check', '--input-type=module'], {
    input: fs.readFileSync(path.join(root, 'assets/js', script)), encoding: 'utf8',
  });
  if (result.status !== 0) throw new Error(`${script}: ${result.stderr}`);
}
console.log(`Validated ${assets.length} asset links, ${scripts.length} scripts and ${ids.length} unique element IDs. frontend/dist is the canonical static source.`);
