// G1b capture-only diagnostic. No module/global patches or encoder hooks.
const fs = require('node:fs');
const crypto = require('node:crypto');
const vm = require('node:vm');
const {createRequire} = require('node:module');
const {renderOptions, resolvedStart} = require('./render_benchmark.cjs');
const PROTOCOL = 'render-capture-profile-v2';
const OUTPUT_DIR = '/tmp/profile-capture';
const FRAME_BYTES = 8*1024**2, SPOOL_BYTES = 768*1024**2, TMPFS_BYTES = 1024**3;
const WATCH_INTERVAL_MS = 50, MINIMUM_FREE_BYTES = 16*1024**2;
const SAMPLES = [120,150,180,220,250,280];
const EVIDENCE = ['render-frames.d.ts','render-frames.js','render-frame-with-option-to-reject.js',
  'render-frame-and-retry-target-close.js','get-frame-padded-index.js','screenshot-task.js'];
const hash = value => crypto.createHash('sha256').update(value).digest('hex');

function captureOptions() {
  const options = renderOptions('P2');
  return Object.fromEntries(['frameRange','scale','muted','timeoutInMilliseconds','binariesDirectory',
    'imageFormat','concurrency'].map(key => [key, options[key]]).concat([
      ['outputDir',OUTPUT_DIR],['imageSequencePattern','source-[frame].[ext]'],['everyNthFrame',1]]));
}

function refuse(reason, frame=null, count=null, bytes=null) {
  const error = new Error(reason);
  const numeric = value => Number.isSafeInteger(value) && value >= 0 ? value : null;
  error.refusal = {reason,frame:numeric(frame),count:numeric(count),bytes:numeric(bytes)};
  throw error;
}

function collector() {
  const timings = new Map();
  let count = 0, finished = false;
  return {
    onFrameUpdate(ordinal, frame, milliseconds) {
      const safeFrame = Number.isSafeInteger(frame) ? frame : null;
      if (finished || safeFrame === null || frame < 120 || frame > 299) refuse('timing_source',safeFrame,count);
      if (timings.has(frame)) refuse('timing_duplicate',frame,count);
      if (ordinal !== count + 1 || ordinal > 180 ||
          typeof milliseconds !== 'number' || !Number.isFinite(milliseconds) || milliseconds < 0) {
        refuse('timing_callback',frame,count);
      }
      timings.set(frame, {source_frame:frame, output_index:frame-120, completion_ordinal:ordinal,
        successful_attempt_wall_ms:milliseconds});
      count++;
    },
    finish() {
      if (finished || timings.size !== 180 || count !== 180) refuse('timing_incomplete',null,count);
      finished = true;
      return [...timings.values()].sort((a,b) => a.source_frame-b.source_frame);
    }
  };
}

function inventory(directory, complete) {
  const root = fs.lstatSync(directory);
  if (!root.isDirectory() || root.isSymbolicLink() || (root.mode & 0o077)) refuse('spool_directory');
  const volume = fs.statfsSync(directory);
  const capacity = volume.bsize*volume.blocks, free = volume.bsize*volume.bavail;
  if (volume.type !== 0x01021994 || capacity > TMPFS_BYTES || free < MINIMUM_FREE_BYTES) refuse('spool_tmpfs',null,null,free);
  const files = [], dir = fs.opendirSync(directory);
  let total = 0, physical = 0, entry;
  try {
    while ((entry = dir.readSync()) !== null) {
      if (files.length === 180) refuse('spool_file_count',null,181,total);
      const match = /^source-(1[2-9][0-9]|2[0-9][0-9])\.png$/.exec(entry.name);
      if (!match) refuse('spool_name',null,files.length,total);
      const frame = Number(match[1]), path = `${directory}/${entry.name}`, stat = fs.lstatSync(path);
      if (!stat.isFile() || stat.isSymbolicLink() || stat.nlink !== 1 || (stat.mode & 0o077)) {
        refuse('spool_file_type',frame,files.length,total);
      }
      if (!Number.isSafeInteger(stat.size) || stat.size < (complete ? 1 : 0) || stat.size > FRAME_BYTES) {
        refuse('spool_frame_bytes',frame,files.length,stat.size);
      }
      total += stat.size;
      physical += stat.blocks*512;
      if (total > SPOOL_BYTES || physical > SPOOL_BYTES) refuse('spool_total_bytes',frame,files.length+1,Math.max(total,physical));
      files.push({frame,path,size:stat.size,dev:stat.dev,ino:stat.ino,mtimeMs:stat.mtimeMs,blocks:stat.blocks});
    }
  } finally { dir.closeSync(); }
  if (complete && files.length !== 180) refuse('spool_file_count',null,files.length,total);
  return {files:files.sort((a,b) => a.frame-b.frame),total,physical,capacity};
}

function watchSpool(directory, cancel) {
  let failure = null;
  const timer = setInterval(() => {
    if (failure) return;
    try { inventory(directory,false); } catch (error) {
      failure = error;
      cancel();
    }
  },WATCH_INTERVAL_MS);
  return {stop() { clearInterval(timer); if (failure) { failure.watchguard = true; throw failure; } }};
}

function hashSpool(directory, timings) {
  // All180 metadata entries are admitted BEFORE any PNG is read/hashed.
  const before = inventory(directory,true), samples = {}, records = [];
  if (timings.length !== 180 || before.files.some((file,index) => timings[index]?.source_frame !== file.frame)) {
    refuse('spool_timing_join',null,timings.length,before.total);
  }
  for (const [index,file] of before.files.entries()) {
    const fd = fs.openSync(file.path,fs.constants.O_RDONLY | fs.constants.O_NOFOLLOW);
    let png;
    try {
      const same = stat => stat.isFile() && stat.nlink === 1 && stat.size === file.size &&
        stat.dev === file.dev && stat.ino === file.ino && stat.mtimeMs === file.mtimeMs && stat.blocks === file.blocks;
      if (!same(fs.fstatSync(fd))) refuse('spool_file_changed',file.frame,index,file.size);
      const buffer = Buffer.alloc(file.size+1);
      let length = 0, read;
      while (length < buffer.length && (read = fs.readSync(fd,buffer,length,Math.min(65536,buffer.length-length),null)) > 0) length += read;
      if (length !== file.size || !same(fs.fstatSync(fd))) refuse('spool_file_changed',file.frame,index,length);
      png = buffer.subarray(0,length);
    } finally { fs.closeSync(fd); }
    records.push({...timings[index],png_bytes:png.length,png_sha256:hash(png)});
    if (SAMPLES.includes(file.frame)) samples[file.frame] = png.toString('base64');
  }
  if (JSON.stringify(inventory(directory,true)) !== JSON.stringify(before)) refuse('spool_changed');
  return {records,samples,total_spool_bytes:before.total,spool:{file_count:180,physical_bytes:before.physical,
    tmpfs_bytes:before.capacity,watch_interval_ms:WATCH_INTERVAL_MS,minimum_free_bytes:MINIMUM_FREE_BYTES}};
}

function timingProof(inputProps, sourceDirectory, ts) {
  // Execute the actual pure TS resolver and actual normalizer declaration in an
  // isolated VM; never install a require hook or evaluate fixture commands.
  const compile = (source, globals={}) => {
    const exports = {};
    vm.runInNewContext(ts.transpileModule(source, {compilerOptions:{module:ts.ModuleKind.CommonJS,
      target:ts.ScriptTarget.ES2020}}).outputText, {exports, ...globals}, {timeout:1000});
    return exports;
  };
  const claims = compile(fs.readFileSync(`${sourceDirectory}/claimReferences.ts`, 'utf8'));
  const composition = fs.readFileSync(`${sourceDirectory}/compositions/AgentSkillsVideo.tsx`, 'utf8');
  const ast = ts.createSourceFile('AgentSkillsVideo.tsx', composition, ts.ScriptTarget.Latest, true, ts.ScriptKind.TSX);
  const normalizer = ast.statements.find(node => ts.isVariableStatement(node) &&
    node.declarationList.declarations.some(declaration => declaration.name.getText(ast) === 'normalizeSections'));
  if (!normalizer || !composition.includes('const timing = resolveRenderTiming(effective, render_timing);') ||
      !composition.includes('const range = timing.sections[index];')) throw new Error('Timing wiring changed');
  const {normalizeSections} = compile(normalizer.getText(ast), claims);
  const {resolveRenderTiming} = compile(fs.readFileSync(`${sourceDirectory}/visualBeats.ts`, 'utf8'));
  const timing = resolveRenderTiming(normalizeSections(inputProps.sections), inputProps.render_timing);
  const sections = timing.sections.slice(0,2).map(({id,start_frame,end_frame}) => ({id,start_frame,end_frame,
    sampled_frames:Math.max(0, Math.min(300,end_frame)-Math.max(120,start_frame))}));
  if (JSON.stringify(sections) !== JSON.stringify([
    {id:'code',start_frame:90,end_frame:198,sampled_frames:78},
    {id:'diagram',start_frame:198,end_frame:307,sampled_frames:102}])) throw new Error('Fixture timing changed');
  return sections;
}

async function main() {
  const req = createRequire('/app/remotion/package.json'), handoff = '/benchmark-handoff';
  const same = (a,b) => {
    if (!Buffer.from(fs.readFileSync(a)).equals(Buffer.from(fs.readFileSync(b)))) throw new Error('Installed bytes differ');
  };
  for (const name of ['package.json','package-lock.json']) same(`${handoff}/remotion/${name}`, `/app/remotion/${name}`);
  for (const name of EVIDENCE) same(`${handoff}/api-evidence/${name}`, `/app/remotion/node_modules/@remotion/renderer/dist/${name}`);
  const components = {};
  for (const [label,name] of [['remotion','remotion'],['renderer','@remotion/renderer'],
    ['bundler','@remotion/bundler'],['compositor','@remotion/compositor-linux-x64-gnu']]) {
    components[label] = req(`${name}/package.json`).version;
    if (components[label] !== '4.0.424') throw new Error('Pinned package changed');
  }
  const options = captureOptions(), glibc = process.report.getReport().header.glibcVersionRuntime;
  if (process.platform !== 'linux' || process.arch !== 'x64' || typeof glibc !== 'string' ||
      !/^\d+\.\d+(?:\.\d+)?$/.test(glibc) || req('@remotion/compositor-linux-x64-gnu').dir !== options.binariesDirectory) {
    throw new Error('Pinned platform changed');
  }
  const info = JSON.parse(fs.readFileSync('/app/remotion/browser.json','utf8'));
  if (info.remotion !== '4.0.424' || info.version !== '144.0.7559.20' ||
      typeof info.path !== 'string' || !info.path.startsWith('/app/remotion/node_modules/.remotion/') ||
      info.path.split('/').includes('..') || !/^[a-f0-9]{64}$/.test(info.binarySha256) ||
      hash(fs.readFileSync(info.path)) !== info.binarySha256) throw new Error('Pinned browser changed');
  const request = JSON.parse(fs.readFileSync(`${handoff}/request.json`, 'utf8'));
  if (request.protocol !== PROTOCOL) throw new Error('Protocol changed');
  const inputProps = JSON.parse(fs.readFileSync(`${handoff}/baseline_script.json`, 'utf8'));
  const sections = timingProof(inputProps, '/app/remotion/src', req('typescript'));
  const {bundle} = req('@remotion/bundler');
  const {openBrowser,selectComposition,renderFrames,makeCancelSignal} = req('@remotion/renderer');
  const noDownload = () => { throw new Error('Browser download forbidden'); };
  const browserOptions = {browserExecutable:info.path, onBrowserDownload:noDownload, chromiumOptions:{gl:'swiftshader'}};
  const serveUrl = await bundle({entryPoint:'/app/remotion/src/index.ts', outDir:'/tmp/profile-bundle',
    publicDir:null, enableCaching:false, onProgress:() => {}});
  process.umask(0o077);
  fs.mkdirSync(OUTPUT_DIR,{mode:0o700}); // Exclusive fresh directory, never adopt/retry/delete prior files.
  const browser = await openBrowser('chrome', browserOptions);
  const capture = collector();
  let start = null, captureSeconds, captureFailure = null;
  try {
    const composition = await selectComposition({serveUrl,id:'AgentSkillsVideo',inputProps,
      puppeteerInstance:browser,...browserOptions});
    if (composition.width !== 1920 || composition.height !== 1080 || composition.fps !== 30 ||
        composition.durationInFrames < 300) throw new Error('Composition differs');
    const {cancel,cancelSignal} = makeCancelSignal();
    const watch = watchSpool(OUTPUT_DIR,cancel);
    const started = process.hrtime.bigint();
    try {
      await renderFrames({serveUrl,composition,inputProps,...options,cancelSignal,
        puppeteerInstance:browser,...browserOptions,onFrameUpdate:capture.onFrameUpdate,onStart:value => {
          if (start || value.parallelEncoding !== false) refuse('capture_start');
          start = {...resolvedStart(value,2),parallelEncoding:value.parallelEncoding};
        }});
      captureSeconds = Number(process.hrtime.bigint()-started)/1e9;
    } finally { watch.stop(); }
    if (!start) throw new Error('Missing start');
  } catch (error) { captureFailure = error; throw error; }
  finally {
    try { await browser.close({silent:true}); } catch (error) { if (!captureFailure) throw error; }
  }
  const node = {browser:info,options,start,captureSeconds,...hashSpool(OUTPUT_DIR,capture.finish()),sections,node:process.version,
    remotion:'4.0.424',components,encoderDirectory:options.binariesDirectory,bundleCacheEnabled:false,
    platform:{os:process.platform,arch:process.arch,glibc}};
  process.stdout.write(JSON.stringify(node));
}

module.exports = {PROTOCOL,SAMPLES,EVIDENCE,OUTPUT_DIR,FRAME_BYTES,SPOOL_BYTES,TMPFS_BYTES,WATCH_INTERVAL_MS,
  MINIMUM_FREE_BYTES,captureOptions,collector,inventory,watchSpool,hashSpool,timingProof,main};
if (require.main === module) main().catch(error => {
  process.stdout.write(JSON.stringify({protocol:PROTOCOL,diagnostic_status:'failed',watchguard:error.watchguard === true,
    refusal:error.refusal || {reason:'node_io_or_render_failed',frame:null,count:null,bytes:null}}));
  console.error('offline_render_profile_refused'); process.exitCode = 1;
});
