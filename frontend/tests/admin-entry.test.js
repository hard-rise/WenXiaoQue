import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';

test('membership review is linked only from the management navigation',()=>{
  const app=readFileSync(new URL('../src/App.vue',import.meta.url),'utf8');
  const [editor,reader]=app.split('<nav v-else aria-label="主导航">');
  assert.match(editor,/管理导航[\s\S]+to="\/manage\/memberships"/);
  assert.doesNotMatch(reader,/\/manage\/memberships|会员审核/);
});
