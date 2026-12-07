import test from 'node:test';
import assert from 'node:assert/strict';
import {userDraftKey, readDraft, writeDraft} from '../src/utils/draftStorage.js';

test('草稿按账号和角色隔离，中文、多行及清空后的正文可恢复', () => {
  const values=new Map();
  globalThis.localStorage={getItem:key=>values.get(key)??null,setItem:(key,value)=>values.set(key,value)};
  const a=userDraftKey({username:'student',role:'intern'},'stage-reports');
  const b=userDraftKey({username:'enterprise',role:'enterprise'},'stage-reports');
  assert.notEqual(a,b);
  assert.equal(writeDraft(a,'自己的答案\n第二行'),true);
  assert.equal(readDraft(a,''),'自己的答案\n第二行');
  assert.equal(readDraft(b,''),'');
  writeDraft(a,'');
  assert.equal(readDraft(a,'旧答案'),'');
  writeDraft(b,{mode:'exam',budget:0.5,files:[{path:'candidate.py',content:'def calc(x):\n return x'}]});
  assert.equal(readDraft(b,{}).files[0].content,'def calc(x):\n return x');
});

test('损坏的浏览器记录不阻止页面打开，存储失败会发出提示事件', () => {
  globalThis.localStorage={getItem:()=>'{broken',setItem:()=>{throw new Error('quota');}};
  assert.equal(readDraft('draft','安全默认值'),'安全默认值');
  let eventName;
  globalThis.window={dispatchEvent:event=>{eventName=event.type;}};
  assert.equal(writeDraft('draft','答案'),false);
  assert.equal(eventName,'devsandbox-draft-save-failed');
});
