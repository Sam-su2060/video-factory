// Run the real fonts.ts through the pinned TypeScript compiler. Reproduce the
// renderer bundle's synchronous post-import delay-handle reset, without sleeps.
const fs=require('node:fs');
const path=require('node:path');
const vm=require('node:vm');
const assert=require('node:assert/strict');
const {createRequire}=require('node:module');
const req=createRequire(path.resolve('package.json'));
const ts=req('typescript');
const source=fs.readFileSync(path.resolve('src/fonts.ts'),'utf8');
const compiled=ts.transpileModule(source,{compilerOptions:{module:ts.ModuleKind.CommonJS,esModuleInterop:true}}).outputText;

async function test(rejectFonts) {
  let handles=[], next=0;
  const timers=new Set(), microtasks=[], pending=[], added=[], cancelled=[];
  const remotion={delayRender:()=>{const handle=++next;handles.push(handle);timers.add(handle);return handle;},
    continueRender:handle=>{handles=handles.filter(value=>{if(value===handle) timers.delete(value);return value!==handle;});},
    cancelRender:error=>cancelled.push(error)};
  class FontFace {
    constructor(family) {this.family=family;}
    load() {return new Promise((resolve,reject)=>pending.push(()=>rejectFonts?reject(new Error('font fixture failure')):resolve(this)));}
  }
  vm.runInNewContext(compiled,{exports:{},require:id=>id==='remotion'?remotion:'fixture-local-font.woff2',FontFace,
    document:{fonts:{add:font=>added.push(font.family)}},queueMicrotask:callback=>microtasks.push(callback)});
  assert.equal(handles.length,0,'Import must not register handles before renderer bootstrap');
  handles=[]; // Exact destructive initialization found in the pinned bundle.
  for(const callback of microtasks) callback();
  assert.equal(handles.length,4);assert.equal(timers.size,4);assert.equal(added.length,0);
  for(const settle of pending) settle();
  await Promise.resolve();await Promise.resolve();
  if(rejectFonts) {assert.equal(cancelled.length,4);assert.equal(added.length,0);}
  else {assert.deepEqual(added,['DM Sans','JetBrains Mono','Instrument Serif','Instrument Serif']);assert.equal(handles.length,0);assert.equal(timers.size,0);assert.equal(cancelled.length,0);}
}
(async()=>{await test(false);await test(true);console.log('PASS: post-bootstrap local fonts wait, clear every timer, and fail closed on font errors');})().catch(error=>{console.error(error);process.exitCode=1;});
