import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import test from 'node:test';
import vm from 'node:vm';

const source=readFileSync(new URL('../apps/web/static/harness-live.js',import.meta.url),'utf8');
const settle=()=>new Promise(resolve=>setImmediate(resolve));

function browser(pathname){
  const listeners={}, window={}, project={value:'demo'};
  const state={reloads:0, data:{dag:'a',session:null,files:[]}, playing:false};
  const reload={
    addEventListener(name,cb){listeners[name]=cb},
    click(){state.reloads++;listeners.click()}
  };
  const document={
    addEventListener(name,cb){listeners[name]=cb},
    getElementById:id=>id==='project'?project:reload,
    querySelector:()=>null,
    querySelectorAll:selector=>selector==='video,audio'&&state.playing?[{paused:false}]:[]
  };
  vm.runInNewContext(source,{
    location:{pathname},document,window,
    setInterval:callback=>{state.poll=callback},
    fetch:async()=>({ok:true,json:async()=>state.data})
  });
  return Object.assign(state,{document,project,window,listeners});
}

test('preview follows relevant outputs and defers refresh during playback or edits',async()=>{
  const ui=browser('/preview/props');
  await settle();
  ui.data={session:{status:'running'},files:[{path:'story/episode.md',version:'1'}]};
  await ui.poll();
  assert.equal(ui.reloads,0);
  ui.data={...ui.data,files:[{path:'assets/concepts/props/watch.png',version:'2'}]};
  ui.playing=true;
  await ui.poll();
  assert.equal(ui.reloads,0);
  ui.playing=false;
  await ui.poll();
  await ui.poll();
  assert.equal(ui.reloads,1);
  ui.listeners.input({target:{matches:()=>true}});
  ui.data={...ui.data,files:[{path:'assets/concepts/props/watch.png',version:'3'}]};
  await ui.poll();
  assert.equal(ui.reloads,1);
});

test('hidden tabs catch up on DAG changes, including writes without a console run',async()=>{
  const ui=browser('/preview/workflow');
  await settle();
  ui.document.hidden=true;
  ui.data={...ui.data,dag:'b'};
  await ui.poll();
  assert.equal(ui.reloads,0);
  ui.document.hidden=false;
  await ui.listeners.visibilitychange();
  assert.equal(ui.reloads,1);
});

test('ignore late responses from a previously selected project',async()=>{
  const ui=browser('/');
  const frames=[];
  ui.window.HarnessLive.watch((next,prev)=>frames.push({next,prev}));
  ui.project.value='other';
  await settle();
  assert.equal(frames.length,0);
  await ui.poll();
  assert.equal(frames.length,1);
  assert.equal(frames[0].prev,null);
});
