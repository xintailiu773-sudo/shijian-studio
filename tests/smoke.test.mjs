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
const script = scriptMatch[1];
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
  assert.match(script, /if\(Array\.isArray\(data\.accounts\)\)/);
  assert.match(script, /if\(Array\.isArray\(data\.drafts\)\)/);
  assert.match(script, /if\(Array\.isArray\(data\.versions\)\)/);
  assert.match(script, /if\(Array\.isArray\(data\.events\)\)/);
});
