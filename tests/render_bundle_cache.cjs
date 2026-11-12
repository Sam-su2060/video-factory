// G1c completed-output experiment only. No Webpack cache, hooks or runtime adoption.
const fs = require('node:fs');
const path = require('node:path');
const crypto = require('node:crypto');
const {createRequire} = require('node:module');
const {renderOptions} = require('./render_benchmark.cjs');
const PROTOCOL = 'render-bundle-cache-v1';
const MIB = 1024**2;
// Installed browser input only; never a bundle/output/workspace allowance.
const BROWSER_BYTES = 256*MIB, BROWSER_CHUNK_BYTES = 65536, BROWSER_HASH_SECONDS = 5;
const REFUSALS = new Set([
  'cache_deadline','cache_directory','cache_directory_mode','cache_file','cache_file_mode','cache_file_changed',
  'cache_depth','cache_count','cache_name','cache_generated_asset','cache_bytes','cache_copy_changed',
  'stable_public_kind','undeclared_stable_asset','installed_identity_refused','foreign_or_partial_cache',
  'cache_entry_count','partial_cache_entry','cache_manifest_encoding','cache_manifest_inputs','cache_manifest_changed',
  'cache_entry_bytes','source_changed','bundle_symlink','bundle_output_path','empty_bundle','bundle_public_leak',
  'bundle_changed','cache_already_published','asset_kind','undeclared_or_stale_props','view_changed','workspace_depth',
  'workspace_count','workspace_link','workspace_file','workspace_bytes','workspace_tmpfs','source_file','dependency_link',
  'request_protocol','installed_api_changed','installed_component','installed_browser','installed_platform',
  'source_inventory_changed','download_forbidden','composition','transport_bytes','invalidation_key','invalidation_reason',
  'identity_refusal_compiled','identity_not_refused','stale_A_not_refused','sample_parity','job_assets_not_distinct',
  'browser_input_file','browser_input_changed','browser_input_growth','browser_hash_deadline',
  'cache_io_refused','bundle_cache_refused']);
const IO_CODES = new Set(['EACCES','ENOENT','EIO','ENOSPC','EFBIG','EMFILE','ENFILE','ELOOP','EPERM','ENOTDIR','EISDIR']);
const LIMITS = {file:32*MIB, entry:64*MIB, cache:256*MIB, workspace:768*MIB,
  png:8*MIB, transport:64*MIB, files:4096, depth:16};
const SAMPLES = [120,150,180,220,250,280];
const EVIDENCE = ['bundle.d.ts','bundle.js','copy-dir.js','webpack-config.js','read-recursively.js'];
const RENDERER_EVIDENCE = ['render-still.d.ts','render-still.js','select-composition.d.ts','select-composition.js',
  'open-browser.d.ts','open-browser.js','make-cancel-signal.d.ts','make-cancel-signal.js'];
const RECIPE = {entry:'src/index.ts', enableCaching:false, publicDir:'explicit_admitted_directory',
  composition:'AgentSkillsVideo', frames:SAMPLES, scale:4/3, imageFormat:'png', gl:'swiftshader'};
const hash = value => crypto.createHash('sha256').update(value).digest('hex');
const canonical = value => JSON.stringify(value && typeof value === 'object' ? Array.isArray(value) ?
  value.map(v => JSON.parse(canonical(v))) : Object.fromEntries(Object.keys(value).sort().map(k =>
    [k,JSON.parse(canonical(value[k]))])) : value);
const same = (a,b) => canonical(a) === canonical(b);
function check(ok, reason) {
  if (!ok) { const error=new Error(reason); error.cacheRefusal=reason; throw error; }
}
function failurePacket(error) {
  const reason=REFUSALS.has(error?.cacheRefusal) ? error.cacheRefusal :
    IO_CODES.has(error?.code) ? 'cache_io_refused' : 'bundle_cache_refused';
  return {protocol:PROTOCOL,diagnostic_status:'failed',reason,io:reason === 'cache_io_refused' ? error.code : null};
}
function deadline(end) { check(Number.isFinite(end) && performance.now() < end,'cache_deadline'); }
function browserBinding(file,end) {
  const timely=() => check(Number.isFinite(end) && performance.now() < end,'browser_hash_deadline');
  timely();
  const before=fs.lstatSync(file);
  check(before.isFile() && !before.isSymbolicLink() && before.nlink === 1 &&
    Number.isSafeInteger(before.size) && before.size > 0 && before.size <= BROWSER_BYTES,'browser_input_file');
  const equal=s => s.isFile() && s.nlink === 1 && ['dev','ino','size','mode','uid','gid','mtimeMs','ctimeMs'].every(k => s[k] === before[k]);
  const fd=fs.openSync(file,fs.constants.O_RDONLY | fs.constants.O_NOFOLLOW);
  try {
    check(equal(fs.fstatSync(fd)),'browser_input_changed');
    const buffer=Buffer.alloc(BROWSER_CHUNK_BYTES), digest=crypto.createHash('sha256');
    let size=0;
    while (true) {
      timely();
      const count=fs.readSync(fd,buffer,0,Math.min(buffer.length,before.size-size+1,BROWSER_BYTES-size+1),null);
      timely();
      if (!count) break;
      size+=count;
      check(size <= before.size && size <= BROWSER_BYTES,'browser_input_growth');
      digest.update(buffer.subarray(0,count));
    }
    check(size === before.size && equal(fs.fstatSync(fd)) && equal(fs.lstatSync(file)),'browser_input_changed');
    timely();
    return {bytes:size,sha256:digest.digest('hex')};
  } finally { fs.closeSync(fd); }
}
function privateDir(directory,sealPermissions=false,sealed=false) {
  const s = fs.lstatSync(directory);
  check(s.isDirectory() && !s.isSymbolicLink() && s.uid === process.getuid(),'cache_directory');
  if (sealPermissions) fs.chmodSync(directory,0o700);
  else check(!(s.mode & 0o077),'cache_directory');
  if (sealed) check((s.mode & 0o7777) === 0o500,'cache_directory_mode');
}
function read(file, end, limit=LIMITS.file, privateFile=true,sealed=false) {
  deadline(end);
  const before = fs.lstatSync(file);
  check(before.isFile() && !before.isSymbolicLink() && before.nlink === 1 &&
    (!privateFile || before.uid === process.getuid() && !(before.mode & 0o077)) && before.size <= limit,'cache_file');
  if (sealed) check((before.mode & 0o7777) === 0o400,'cache_file_mode');
  const fd = fs.openSync(file,fs.constants.O_RDONLY | fs.constants.O_NOFOLLOW);
  try {
    const equal = s => s.isFile() && s.nlink === 1 && s.ino === before.ino && s.dev === before.dev &&
      s.size === before.size && s.mtimeMs === before.mtimeMs && (!sealed || (s.mode & 0o7777) === 0o400);
    check(equal(fs.fstatSync(fd)),'cache_file_changed');
    const raw = Buffer.alloc(before.size+1);
    let size=0, n;
    while (size < raw.length && (n=fs.readSync(fd,raw,size,Math.min(65536,raw.length-size),null)) > 0) {
      size += n; deadline(end);
    }
    check(size === before.size && equal(fs.fstatSync(fd)),'cache_file_changed');
    deadline(end);
    return raw.subarray(0,size);
  } finally { fs.closeSync(fd); }
}
function inventory(directory,end,{budget=LIMITS.entry, generated=false, content=true, source=false,sealPermissions=false,sealed=false}={}) {
  let total=0, count=0;
  const files=[];
  function visit(folder,prefix='',depth=0) {
    deadline(end); privateDir(folder,sealPermissions,sealed); check(depth <= LIMITS.depth,'cache_depth');
    const dir=fs.opendirSync(folder);
    try {
      let ent;
      while ((ent=dir.readSync()) !== null) {
        deadline(end); check(++count <= LIMITS.files,'cache_count');
        if (source && !prefix && ['node_modules','public'].includes(ent.name)) continue;
        check(/^[a-zA-Z0-9_.@+-]{1,128}$/.test(ent.name) && !['.','..'].includes(ent.name),'cache_name');
        const name=prefix+ent.name, file=path.join(folder,ent.name), stat=fs.lstatSync(file);
        check(generated || !name.split('/').some(p => p === 'generated' || /^job[_-]/i.test(p)),'cache_generated_asset');
        if (stat.isDirectory() && !stat.isSymbolicLink()) visit(file,name+'/',depth+1);
        else {
          check(stat.isFile() && !stat.isSymbolicLink() && stat.nlink === 1 && stat.uid === process.getuid() &&
            stat.size <= LIMITS.file,'cache_file');
          total+=stat.size; check(total <= budget,'cache_bytes');
          // Pinned bundle.js copyFileSync preserves installed favicon/WASM modes.
          // Only fresh trusted compiler output inside the exclusive private pending
          // parent may be tightened; never chmod/adopt an existing cache or input.
          if (sealPermissions) fs.chmodSync(file,0o600);
          else check(!(stat.mode & 0o077),'cache_file');
          if (sealed) check((stat.mode & 0o7777) === 0o400,'cache_file_mode');
          files.push({path:name,bytes:stat.size,...(content ? {sha256:hash(read(file,end,LIMITS.file,true,sealed))} : {})});
        }
      }
    } finally { dir.closeSync(); }
  }
  visit(directory);
  deadline(end);
  return files.sort((a,b) => a.path < b.path ? -1 : a.path > b.path ? 1 : 0);
}
function write(file,bytes) {
  fs.mkdirSync(path.dirname(file),{recursive:true,mode:0o700});
  fs.writeFileSync(file,bytes,{flag:'wx',mode:0o600});
}
function copyFiles(source,target,files,end) {
  fs.mkdirSync(target,{mode:0o700});
  for (const item of files) {
    const raw=read(path.join(source,item.path),end);
    check(raw.length === item.bytes && hash(raw) === item.sha256,'cache_copy_changed');
    write(path.join(target,item.path),raw);
  }
}
function declarations(kind) {
  check(['empty','A','B'].includes(kind),'stable_public_kind');
  return kind === 'empty' ? {} : {'cache-fixture.txt':Buffer.from(`synthetic stable public ${kind}\n`)};
}
function declaredInventory(values) {
  return Object.keys(values).sort().map(name => ({path:name,bytes:values[name].length,sha256:hash(values[name])}));
}
function admitPublic(directory,kind,end) {
  const files=inventory(directory,end);
  check(same(files,declaredInventory(declarations(kind))),'undeclared_stable_asset');
  return files;
}
function keyOf(inputs) { return hash(PROTOCOL+'\0completed-output\0'+canonical(inputs)); }
function admitIdentity(inputs,installed) {
  check(same(inputs.identity,installed),'installed_identity_refused');
  check(inputs.source.find(f => f.path === 'package-lock.json')?.sha256 === installed.lockSha256 &&
    inputs.source.find(f => f.path === 'package.json')?.sha256 === installed.packageSha256,'installed_identity_refused');
}
function newStore(workspace,end) {
  privateDir(workspace); deadline(end);
  const store=path.join(workspace,'cache');
  fs.mkdirSync(store,{mode:0o700}); // exclusive; never adopt a supplied/imported cache
  return store;
}
function storeCheck(store,end,allowedPending=null) {
  deadline(end);
  check(allowedPending === null || allowedPending === '.pending','foreign_or_partial_cache');
  privateDir(store);
  const entries=fs.readdirSync(store);
  check(entries.length <= 5,'cache_entry_count');
  for (const name of entries) {
    check(/^[a-f0-9]{64}$/.test(name) || name === allowedPending,'foreign_or_partial_cache');
    privateDir(path.join(store,name));
  }
  inventory(store,end,{budget:LIMITS.cache,content:false});
  // Validate every published key, not just the requested one. Only our explicitly
  // owned pending directory may lack a completed marker/sealed output.
  const published=new Map();
  for (const key of entries) {
    if (key !== allowedPending) published.set(key,readCompletedEntry(store,key,end));
  }
  return published;
}
function readCompletedEntry(store,key,end) {
  const entry=path.join(store,key);
  privateDir(entry,false,true);
  const entries=fs.readdirSync(entry).sort();
  check(same(entries,['complete.json','output']),'partial_cache_entry');
  const raw=read(path.join(entry,'complete.json'),end,MIB,true,true);
  const manifest=JSON.parse(raw);
  check(raw.toString('utf8') === canonical(manifest),'cache_manifest_encoding');
  const inputs=manifest?.inputs;
  const object = value => value !== null && typeof value === 'object' && !Array.isArray(value);
  check(object(inputs) && same(Object.keys(inputs).sort(),['adapterSources','identity','recipe','source','stablePublic']) &&
    object(inputs.identity) && object(inputs.adapterSources) && Array.isArray(inputs.source) &&
    Array.isArray(inputs.stablePublic) && same(inputs.recipe,RECIPE) && keyOf(inputs) === key,'cache_manifest_inputs');
  check(object(inputs.identity.browser) && ['packageSha256','lockSha256'].every(name =>
    typeof inputs.identity[name] === 'string' && /^[a-f0-9]{64}$/.test(inputs.identity[name])) &&
    typeof inputs.identity.browser.binarySha256 === 'string' && /^[a-f0-9]{64}$/.test(inputs.identity.browser.binarySha256) &&
    Object.keys(inputs.adapterSources).length > 0 && Object.keys(inputs.adapterSources).length <= 512 &&
    Object.values(inputs.adapterSources).every(value => typeof value === 'string' && /^[a-f0-9]{64}$/.test(value)),
    'cache_manifest_inputs');
  for (const records of [inputs.source,inputs.stablePublic]) {
    check(records.length <= LIMITS.files,'cache_manifest_inputs');
    const names=[]; let total=0;
    for (const item of records) {
      deadline(end);
      check(object(item) && same(Object.keys(item).sort(),['bytes','path','sha256']) && typeof item.path === 'string' &&
        item.path.split('/').length <= LIMITS.depth+1 && item.path.split('/').every(p =>
          /^[a-zA-Z0-9_.@+-]{1,128}$/.test(p) && !['.','..'].includes(p)) &&
        Number.isSafeInteger(item.bytes) && item.bytes >= 0 && item.bytes <= LIMITS.file &&
        typeof item.sha256 === 'string' && /^[a-f0-9]{64}$/.test(item.sha256),'cache_manifest_inputs');
      names.push(item.path); total+=item.bytes;
    }
    check(total <= LIMITS.entry && same(names,[...new Set(names)].sort()),'cache_manifest_inputs');
  }
  admitIdentity(inputs,inputs.identity);
  const files=inventory(path.join(entry,'output'),end,{sealed:true});
  check(same(files.filter(f => f.path.startsWith('public/')).map(f => ({...f,path:f.path.slice(7)})),
    inputs.stablePublic),'cache_manifest_changed');
  check(raw.length+files.reduce((n,f) => n+f.bytes,0) <= LIMITS.entry,'cache_entry_bytes');
  check(files.length > 0 && same(manifest,{protocol:PROTOCOL,key,inputs,files}),'cache_manifest_changed');
  return {entry,files,manifest};
}
function completed(store,key,inputs,end) {
  const result=storeCheck(store,end).get(key);
  check(result && same(result.manifest.inputs,inputs),'cache_manifest_changed');
  return result;
}
function freezer(directory) {
  for (const ent of fs.readdirSync(directory,{withFileTypes:true})) {
    const file=path.join(directory,ent.name);
    if (ent.isDirectory()) freezer(file); else fs.chmodSync(file,0o400);
  }
  fs.chmodSync(directory,0o500);
}
function cacheEngine(store,bundle,installed,end,guard) {
  let calls=0;
  async function obtain(project,publicDir,inputs,{control=false}={}) {
    const validateInputs=() => {
      guard(); deadline(end); admitIdentity(inputs,installed);
      check(same(inventory(project,end,{source:true}),inputs.source),'source_changed');
      check(same(inventory(publicDir,end),inputs.stablePublic),'undeclared_stable_asset');
    };
    validateInputs();
    const key=keyOf(inputs), before=calls, start=performance.now();
    const published=storeCheck(store,end);
    let result, compileSeconds=0, lookupSeconds=0;
    if (!control && published.has(key)) {
      result=published.get(key);
      check(same(result.manifest.inputs,inputs),'cache_manifest_changed');
      lookupSeconds=(performance.now()-start)/1000;
    } else {
      const pending=control ? path.join(path.dirname(store),'control') : path.join(store,'.pending');
      fs.mkdirSync(pending,{mode:0o700});
      const output=path.join(pending,'output'); fs.mkdirSync(output,{mode:0o700});
      const started=performance.now();
      ++calls;
      const served=await bundle({entryPoint:path.join(project,RECIPE.entry),rootDir:project,outDir:output,
        publicDir,enableCaching:false,onProgress:() => {},onSymlinkDetected:() => {check(false,'bundle_symlink');}});
      compileSeconds=(performance.now()-started)/1000;
      check(served === output,'bundle_output_path');
      guard(); deadline(end);
      const files=inventory(output,end,{sealPermissions:true});
      check(files.length > 0,'empty_bundle');
      const publicFiles=files.filter(f => f.path.startsWith('public/')).map(f => ({...f,path:f.path.slice(7)}));
      check(same(publicFiles,inputs.stablePublic),'bundle_public_leak');
      const manifest={protocol:PROTOCOL,key,inputs,files};
      const encoded=canonical(manifest);
      check(Buffer.byteLength(encoded)+files.reduce((n,f) => n+f.bytes,0) <= LIMITS.entry,'cache_entry_bytes');
      write(path.join(pending,'complete.json'),encoded);
      // Recheck inputs and all output bytes immediately before publication.
      validateInputs();
      check(same(inventory(output,end),files),'bundle_changed');
      if (!control) {
        storeCheck(store,end,'.pending');
        check(!fs.existsSync(path.join(store,key)),'cache_already_published');
        freezer(pending); deadline(end);
        fs.renameSync(pending,path.join(store,key));
        result=completed(store,key,inputs,end);
      } else { freezer(pending); result={entry:pending,files,manifest}; }
    }
    validateInputs();
    return {...result,key,bundle_calls_before:before,bundle_calls_after:calls,
      hit:!control && calls === before,compile_seconds:compileSeconds,lookup_validation_seconds:lookupSeconds};
  }
  return {obtain,get calls() {return calls;}};
}
function asset(kind) {
  check(['A','B'].includes(kind),'asset_kind');
  return {path:`generated/job_fixture_${kind}/diagram.svg`,bytes:Buffer.from(
    `<svg xmlns="http://www.w3.org/2000/svg" width="1200" height="600"><rect width="1200" height="600" fill="${kind === 'A' ? '#cc2222' : '#2255cc'}"/><text x="150" y="350" font-size="120" fill="white">Synthetic ${kind}</text></svg>`)};
}
function propsFor(baseline,kind=null) {
  const props=JSON.parse(canonical(baseline));
  if (kind) props.sections[1].diagram_asset_path=asset(kind).path;
  return props;
}
function admitProps(props,baseline,kind=null) {
  check(same(props,propsFor(baseline,kind)),'undeclared_or_stale_props');
}
function viewOf(result,workspace,name,kind,end) {
  const start=performance.now(), target=path.join(workspace,'view-'+name);
  copyFiles(path.join(result.entry,'output'),target,result.files,end);
  const assets=kind ? [asset(kind)] : [];
  for (const item of assets) write(path.join(target,'public',item.path),item.bytes);
  const manifest=inventory(target,end,{generated:true});
  const expected=[...result.files,...assets.map(a => ({path:'public/'+a.path,bytes:a.bytes.length,sha256:hash(a.bytes)}))]
    .sort((a,b) => a.path < b.path ? -1 : a.path > b.path ? 1 : 0);
  check(same(manifest,expected),'view_changed');
  return {target,manifest,assets:assets.map(a => ({path:a.path,bytes:a.bytes.length,sha256:hash(a.bytes)})),
    view_copy_seconds:(performance.now()-start)/1000};
}
function viewCheck(view,end) { check(same(inventory(view.target,end,{generated:true}),view.manifest),'view_changed'); }
function workspaceGuard(workspace,projects,end) {
  deadline(end);
  // Only the two explicitly created dependency links are admitted. Never follow them.
  let total=0,count=0;
  function visit(folder,depth=0) {
    check(depth <= LIMITS.depth,'workspace_depth');
    for (const ent of fs.readdirSync(folder,{withFileTypes:true})) {
      deadline(end); check(++count <= 8192,'workspace_count');
      const file=path.join(folder,ent.name), s=fs.lstatSync(file);
      if (s.isSymbolicLink()) {
        check(projects.some(p => file === path.join(p,'node_modules')) &&
          fs.readlinkSync(file) === '/app/remotion/node_modules','workspace_link');
      } else if (s.isDirectory()) visit(file,depth+1);
      else { check(s.isFile() && s.nlink === 1 && s.size <= LIMITS.file,'workspace_file'); total+=Math.max(s.size,s.blocks*512); }
      check(total <= LIMITS.workspace,'workspace_bytes');
    }
  }
  visit(workspace);
  const volume=fs.statfsSync(workspace);
  check(volume.type === 0x01021994 && volume.bsize*volume.blocks <= 1024**3 &&
    volume.bsize*volume.bavail >= 16*MIB,'workspace_tmpfs');
}
function snapshot(handoff,workspace,label,sources,end) {
  const project=path.join(workspace,'project-'+label); fs.mkdirSync(project,{mode:0o700});
  for (const [name,digest] of Object.entries(sources).filter(([n]) => n.startsWith('remotion/'))) {
    // Frozen handoff is read-only group-readable, unlike private workspace files.
    const file=path.join(handoff,name), stat=fs.lstatSync(file);
    check(stat.isFile() && stat.nlink === 1 && stat.size <= 8*MIB,'source_file');
    deadline(end); const raw=fs.readFileSync(file); check(hash(raw) === digest,'source_changed');
    write(path.join(project,name.slice(9)),raw);
  }
  if (label === 'comment') fs.appendFileSync(path.join(project,RECIPE.entry),'\n// G1c inert source-comment miss\n');
  const files=inventory(project,end);
  fs.symlinkSync('/app/remotion/node_modules',path.join(project,'node_modules'),'dir');
  check(fs.realpathSync(path.join(project,'node_modules')) === '/app/remotion/node_modules','dependency_link');
  // Traps are never admitted stable-public inputs and must not enter any bundle.
  for (const kind of ['A','B']) write(path.join(project,'public',asset(kind).path),asset(kind).bytes);
  return {project,files};
}
async function main() {
  process.umask(0o077);
  const req=createRequire('/app/remotion/package.json'), handoff='/benchmark-handoff', end=performance.now()+105000;
  const request=JSON.parse(fs.readFileSync(handoff+'/request.json','utf8'));
  check(request.protocol === PROTOCOL && /^sha256:[a-f0-9]{64}$/.test(request.image),'request_protocol');
  for (const name of EVIDENCE) check(hash(read('/app/remotion/node_modules/@remotion/bundler/dist/'+name,end,8*MIB,false)) ===
    request.sources['bundler-evidence/'+name],'installed_api_changed');
  for (const name of RENDERER_EVIDENCE) check(hash(read('/app/remotion/node_modules/@remotion/renderer/dist/'+name,end,8*MIB,false)) ===
    request.sources['renderer-evidence/'+name],'installed_api_changed');
  const components={};
  for (const [label,name] of [['remotion','remotion'],['renderer','@remotion/renderer'],['bundler','@remotion/bundler'],
    ['compositor','@remotion/compositor-linux-x64-gnu']]) {
    components[label]=req(name+'/package.json').version; check(components[label] === '4.0.424','installed_component');
  }
  const browser=JSON.parse(read('/app/remotion/browser.json',end,4096,false));
  check(browser.remotion === '4.0.424' && browser.version === '144.0.7559.20' &&
    browser.path.startsWith('/app/remotion/node_modules/.remotion/') && !browser.path.split('/').includes('..') &&
    browserBinding(browser.path,Math.min(end,performance.now()+BROWSER_HASH_SECONDS*1000)).sha256 === browser.binarySha256,'installed_browser');
  const identity={image:request.image,node:process.version,platform:{os:process.platform,arch:process.arch,
    glibc:process.report.getReport().header.glibcVersionRuntime},components,browser,
    packageSha256:hash(read('/app/remotion/package.json',end,8*MIB,false)),
    lockSha256:hash(read('/app/remotion/package-lock.json',end,8*MIB,false))};
  check(/^v24\./.test(identity.node) && identity.platform.os === 'linux' && identity.platform.arch === 'x64','installed_platform');
  const workspace=fs.mkdtempSync('/tmp/bundle-cache-');
  const base=snapshot(handoff,workspace,'base',request.sources,end), comment=snapshot(handoff,workspace,'comment',request.sources,end);
  check(same(request.source_inventory,{base:base.files,comment:comment.files}),'source_inventory_changed');
  const projects=[base.project,comment.project];
  let watchFailure=null, cancel=() => {};
  const guard=() => {if (watchFailure) throw watchFailure; workspaceGuard(workspace,projects,end);};
  const timer=setInterval(() => {try {guard();} catch (error) {watchFailure=error; cancel();}},50);
  try {
    const publics={};
    for (const kind of ['empty','A','B']) {
      const directory=path.join(workspace,'stable-'+kind); fs.mkdirSync(directory,{mode:0o700});
      for (const [name,raw] of Object.entries(declarations(kind))) write(path.join(directory,name),raw);
      publics[kind]={directory,files:admitPublic(directory,kind,end)};
    }
    const inputs=(source,kind='empty') => ({source:source.files,identity,recipe:RECIPE,
      adapterSources:request.sources,stablePublic:publics[kind].files});
    const baseline=JSON.parse(fs.readFileSync(handoff+'/baseline_script.json','utf8'));
    const store=newStore(workspace,end), engine=cacheEngine(store,req('@remotion/bundler').bundle,identity,end,guard);
    const cases=[], pngs={}; let transported=0;
    const renderer=req('@remotion/renderer');
    async function runCase(name,source,kind='empty',control=false,job=null) {
      const input=inputs(source,kind);
      const result=await engine.obtain(source.project,publics[kind].directory,input,{control});
      const view=viewOf(result,workspace,name,job,end), props=propsFor(baseline,job);
      admitProps(props,baseline,job); viewCheck(view,end); guard();
      const frames=['cold','hit','control'].includes(name) ? SAMPLES : job ? [250] : [];
      if (frames.length) {
        const options={browserExecutable:browser.path,onBrowserDownload:() => {check(false,'download_forbidden');},
          chromiumOptions:{gl:'swiftshader'}};
        const instance=await renderer.openBrowser('chrome',options);
        const signal=renderer.makeCancelSignal(); cancel=signal.cancel;
        try {
          const composition=await renderer.selectComposition({serveUrl:view.target,id:RECIPE.composition,inputProps:props,
            puppeteerInstance:instance,...options});
          check(composition.width === 1920 && composition.height === 1080 && composition.fps === 30 && composition.durationInFrames >= 300,'composition');
          for (const frame of frames) {
            guard(); viewCheck(view,end); admitProps(props,baseline,job);
            const output=path.join(workspace,`${name}-${frame}.png`);
            await renderer.renderStill({serveUrl:view.target,composition,inputProps:props,frame,scale:4/3,imageFormat:'png',
              output,puppeteerInstance:instance,...options,binariesDirectory:renderOptions('P2').binariesDirectory,
              timeoutInMilliseconds:60000,cancelSignal:signal.cancelSignal});
            const raw=read(output,end,LIMITS.png); transported+=raw.length;
            check(transported <= LIMITS.transport,'transport_bytes');
            pngs[`${name}-${frame}`]={bytes:raw.length,sha256:hash(raw),base64:raw.toString('base64')};
          }
        } finally { cancel=() => {}; await instance.close({silent:true}); }
      }
      viewCheck(view,end); admitPublic(publics[kind].directory,kind,end);
      if (!control) completed(store,result.key,input,end);
      guard();
      cases.push({name,key:result.key,producer:result.manifest,hit:result.hit,bundle_calls_before:result.bundle_calls_before,
        bundle_calls_after:result.bundle_calls_after,compile_seconds:result.compile_seconds,
        lookup_validation_seconds:result.lookup_validation_seconds,view_copy_seconds:view.view_copy_seconds,
        view:view.manifest,assets:view.assets,samples:frames});
    }
    await runCase('cold',base); await runCase('hit',base); await runCase('control',base,'empty',true);
    await runCase('source-miss',comment); await runCase('public-A',base,'A'); await runCase('public-B',base,'B');
    await runCase('job-A',base,'empty',false,'A'); await runCase('job-B',base,'empty',false,'B');
    const invalidations={};
    for (const dimension of ['lock','browser']) {
      const changed=JSON.parse(canonical(inputs(base)));
      if (dimension === 'lock') changed.source.find(f => f.path === 'package-lock.json').sha256='0'.repeat(64);
      else changed.identity.browser.binarySha256='0'.repeat(64);
      check(keyOf(changed) !== cases[0].key,'invalidation_key');
      let refused=false;
      const before=engine.calls;
      try {await engine.obtain(base.project,publics.empty.directory,changed);} catch (e) {
        check(e.message === 'installed_identity_refused','invalidation_reason'); refused=true;
      }
      check(engine.calls === before,'identity_refusal_compiled');
      check(refused,'identity_not_refused'); invalidations[dimension]={key:keyOf(changed),refused:true,bundle_calls:engine.calls};
    }
    let stale=false; try {admitProps(propsFor(baseline,'A'),baseline,'B');} catch (_) {stale=true;}
    check(stale,'stale_A_not_refused');
    for (const frame of SAMPLES) check(pngs[`cold-${frame}`].sha256 === pngs[`hit-${frame}`].sha256 &&
      pngs[`cold-${frame}`].sha256 === pngs[`control-${frame}`].sha256,'sample_parity');
    check(pngs['job-A-250'].sha256 !== pngs['job-B-250'].sha256,'job_assets_not_distinct');
    guard(); storeCheck(store,end);
    const entries=cases.filter(c => !c.hit && c.name !== 'control').map(c => completed(store,c.key,c.producer.inputs,end).manifest);
    return {identity,recipe:RECIPE,bundleCacheEnabled:false,cases,entries,invalidations,stale_A_refused:stale,
      bundle_calls:engine.calls,pngs,transport_bytes:transported,workspace_bytes:LIMITS.workspace};
  } finally {clearInterval(timer);}
}
module.exports={PROTOCOL,LIMITS,SAMPLES,EVIDENCE,RENDERER_EVIDENCE,RECIPE,hash,canonical,keyOf,inventory,read,write,copyFiles,
  BROWSER_BYTES,BROWSER_CHUNK_BYTES,BROWSER_HASH_SECONDS,REFUSALS,IO_CODES,browserBinding,failurePacket,
  declarations,declaredInventory,admitPublic,admitIdentity,newStore,cacheEngine,completed,storeCheck,asset,propsFor,
  admitProps,viewOf,viewCheck,workspaceGuard,main};
if (require.main === module) main().then(value => process.stdout.write(JSON.stringify(value))).catch(error => {
  process.stdout.write(JSON.stringify(failurePacket(error)));
  console.error('offline_bundle_cache_refused'); process.exitCode=1;
});
