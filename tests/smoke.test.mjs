import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import vm from 'node:vm';
import { fileURLToPath } from 'node:url';
import { dirname, join } from 'node:path';

const root = dirname(fileURLToPath(import.meta.url));
const html = readFileSync(join(root, '..', 'index.html'), 'utf8');
const scriptMatch = html.match(/<script>([\s\S]*?)<\/script>/);
assert.ok(scriptMatch, 'index.html should contain the application script');
const collaboration = readFileSync(join(root, '..', 'collaboration.js'), 'utf8');
const authorStyle = readFileSync(join(root, '..', 'author-style.js'), 'utf8');
const script = [scriptMatch[1], collaboration, authorStyle].join('\n');
const staticMarkup = html.split('<script>')[0];
const ids = [...staticMarkup.matchAll(/\bid="([^"]+)"/g)].map((m) => m[1]);
const selectors = [...script.matchAll(/\$\('([^']+)'\)/g)].map((m) => m[1]);

test('application JavaScript parses', () => {
  assert.doesNotThrow(() => new vm.Script(script));
});

test('static HTML element IDs are unique', () => {
  const duplicates = ids.filter((id, index) => ids.indexOf(id) !== index);
  assert.deepEqual([...new Set(duplicates)], []);
});

test('every JavaScript DOM selector is declared in static markup or an editor template', () => {
  const idSet = new Set(ids);
  const missing = [...new Set(selectors.filter((id) => !idSet.has(id) && !script.includes('id="' + id + '"')))];
  assert.deepEqual(missing, []);
});

test('creative content uses IndexedDB and has no app-level network uploader', () => {
  assert.match(script, /indexedDB\.open\(DB_NAME,DB_VERSION\)/);
  assert.match(script, /DB_NAME='shijian-local-v1'/);
  for (const primitive of [/\bfetch\s*\(/, /\bXMLHttpRequest\b/, /\bsendBeacon\b/, /\bWebSocket\b/, /\bEventSource\b/]) {
    assert.doesNotMatch(script, primitive);
  }
});

test('account isolation and calendar features are present', () => {
  assert.match(script, /function accountRecords\(\)\{return records\.filter\(r=>\(r\.accountId\|\|'default'\)===currentAccountId\)\}/);
  assert.match(script, /function renderCalendar\(\)/);
  assert.match(script, /plannedDate/);
  assert.match(script, /publishDate/);
});

test('full backup and restore cover accounts, records, drafts, versions, and events', () => {
  assert.match(script, /accounts,records,drafts,versions,events/);
  assert.match(script, /backupTables=\[ACCOUNTS,STORE,DRAFTS,VERSIONS,EVENTS\]/);
  assert.match(script, /tx\.objectStore\(table\)\.add\(row\)/);
});

test('manual collaboration is loaded and included in the offline shell', () => {
  const worker = readFileSync(join(root, '..', 'sw.js'), 'utf8');
  assert.match(staticMarkup, /<script src="\.\/collaboration\.js"><\/script>/);
  assert.match(worker, /'\.\/collaboration\.js'/);
  assert.match(staticMarkup, /<script src="\.\/author-style\.js"><\/script>/);
  assert.match(worker, /'\.\/author-style\.js'/);
});


test('the application and the planning templates use the same A–L outline', () => {
  const skill = readFileSync(join(root, '..', '.agents', 'skills', 'content-planning-coach',
    'references', 'editorial-brief-template.md'), 'utf8');
  const handbook = readFileSync(join(root, '..', 'docs', 'CHATGPT_WORKFLOW_TEMPLATES.md'), 'utf8');
  const app = collaboration.split("history: 'planningBriefs'")[1].split('只交付策划书')[0];
  const order = Array.from('ABCDEFGHIJKL');
  assert.deepEqual([...app.matchAll(/^([A-L])\. /gm)].map(match => match[1]), order);
  assert.deepEqual([...skill.matchAll(/^\| ([A-L])\. /gm)].map(match => match[1]), order);
  assert.deepEqual([...handbook.split('策划时按 A–L 交付。')[1].matchAll(/^([A-L])\. /gm)].map(match => match[1]), order);
  for (const guide of [app, skill, handbook.split('策划时按 A–L 交付。')[1]]) {
    assert.match(guide, /3–5 个有效部分/);
    assert.match(guide, /最多 3 个标题方向/);
    assert.match(guide, /最多 2 种开头构思/);
  }
});
