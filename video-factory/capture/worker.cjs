// Pinned Remotion 4.0.424 CDP adapter, running only inside a disposable worker.
const fs=require('node:fs');
const crypto=require('node:crypto');
const {createRequire}=require('node:module');
const req=createRequire('/app/remotion/package.json');
const {openBrowser}=req('@remotion/renderer');
const {locateExactExcerpt}=require('./dom.cjs');
const POLICY='offline-deny-all-v1';
const sha=value=>crypto.createHash('sha256').update(value).digest('hex');
const canonical=value=>Array.isArray(value)?value.map(canonical):value && typeof value==='object'?
  Object.fromEntries(Object.keys(value).sort().map(key=>[key,canonical(value[key])])):value;
// Python's state.digest uses ASCII JSON escaping and sorted keys.
const digest=value=>sha(JSON.stringify(canonical(value)).replace(/[\u007f-\uffff]/g,char=>'\\u'+char.charCodeAt(0).toString(16).padStart(4,'0')));
const pause=ms=>new Promise(resolve=>setTimeout(resolve,ms));
const CSP="default-src 'none'; script-src 'none'; style-src 'unsafe-inline'; img-src 'none'; font-src 'none'; object-src 'none'; base-uri 'none'; form-action 'none'; frame-src 'none'; worker-src 'none'; connect-src 'none'";
let requestDigest=null, stage='initial';
const at=value=>{stage=value;process.stderr.write(`capture_stage_${value}\n`);};

async function configureIsolation(page) {
  const client=page._client(); // Isolated, version-pinned CDP API; adapter breaks fail closed.
  let blocked=0;
  client.on('Fetch.requestPaused', event=>{
    blocked++;
    client.send('Fetch.failRequest',{requestId:event.requestId,errorReason:'BlockedByClient'}).catch(()=>{});
  });
  await client.send('Network.enable');
  await client.send('Network.setBypassServiceWorker',{bypass:true});
  await client.send('Network.setBlockedURLs',{urls:['*']});
  await client.send('Fetch.enable',{patterns:[{urlPattern:'*',requestStage:'Request'}]});
  await client.send('Emulation.setScriptExecutionDisabled',{value:true});
  await client.send('Page.setDownloadBehavior',{behavior:'deny'});
  return {client,blocked:()=>blocked};
}

async function setSnapshot(page, html) {
  // Refuse navigation/embeds before insertion: a meta refresh can destroy the
  // inspection context even when its destination is blocked by network policy.
  const active=await page.evaluate(value=>Boolean(new DOMParser().parseFromString(value,'text/html')
    .querySelector('iframe,object,embed,base,form,input[type="password"],meta[http-equiv="refresh" i]')),html);
  if(active) {const error=new Error('active_embedding_or_navigation');error.captureCode=error.message;throw error;}
  const client=page._client();
  const tree=(await client.send('Page.getFrameTree')).value;
  await client.send('Page.setDocumentContent',{frameId:tree.frameTree.frame.id,
    html:`<!doctype html><meta http-equiv="Content-Security-Policy" content="${CSP}">${html}`});
  for(let i=0;i<60;i++) {
    if(await page.evaluate(()=>Boolean(document.body) && document.fonts.status==='loaded')) return;
    await pause(50);
  }
  throw new Error('dom_or_fonts_deadline');
}

function observeIsolation() {
  const forbidden=Object.keys(process.env).some(key=>/API_KEY|ACCESS_TOKEN|BRIDGE_TOKEN|CLIENT_SECRET|REFRESH_TOKEN|AWS_|GOOGLE_APPLICATION_CREDENTIALS|^(?:HTTP|HTTPS|ALL)_PROXY$/i.test(key) && process.env[key]);
  const mounts=fs.readFileSync('/proc/self/mountinfo','utf8').split('\n').map(line=>line.split(' '));
  const readOnly=target=>mounts.some(parts=>parts[4]===target && parts[5].split(',').includes('ro'));
  const uidMap=fs.readFileSync('/proc/self/uid_map','utf8').trim().split('\n').map(line=>line.trim().split(/\s+/).map(Number));
  const rootless=uidMap.some(([inside,outside,count])=>inside===0 && outside!==0 && count===1);
  const capEff=fs.readFileSync('/proc/self/status','utf8').match(/^CapEff:\s*([0-9a-f]+)/m)?.[1];
  const networkNone=Object.keys(require('node:os').networkInterfaces()).every(name=>name==='lo');
  if(process.getuid()===0 || forbidden || !readOnly('/') || !readOnly('/capture-handoff') || !rootless || !networkNone || !/^0+$/.test(capEff||'')) throw new Error('unsafe_worker_environment');
  return {uid:process.getuid(),rootfs_read_only:true,rootless_uid_map:true,capabilities_dropped:true,network_none_observed:true,
    credential_environment_present:false,handoff_read_only:true,host_writable_mounts:0};
}

async function main() {
  const raw=fs.readFileSync('/capture-handoff/request.json');
  if(raw.length>600*1024) throw new Error('request_size_limit');
  const request=JSON.parse(raw);
  const {request_digest,...input}=request;
  requestDigest=request_digest;
  at('request');
  const fail=error=>({status:'blocked',error,request_digest,network_policy:POLICY});
  if(request_digest!==digest(input) || sha(request.html)!==request.source.html_sha256 || request.viewport.width!==1280 || request.viewport.height!==960 || request.viewport.device_scale_factor!==2) return fail('request_binding_mismatch');
  const observed=observeIsolation();
  fs.mkdirSync('/tmp/capture-home',{recursive:true});
  const browserInfo=JSON.parse(fs.readFileSync('/app/remotion/browser.json','utf8'));
  if(browserInfo.remotion!=='4.0.424' || !fs.existsSync(browserInfo.path)) return fail('unsupported_local_browser');
  at('browser');
  const browser=await openBrowser('chrome',{browserExecutable:browserInfo.path,logLevel:'error',
    chromiumOptions:{gl:'swiftshader'},onBrowserDownload:()=>{throw new Error('browser_download_forbidden');}});
  try {
    const page=await browser.newPage({context:()=>null,logLevel:'error',indent:false,pageIndex:0,onBrowserLog:()=>{},onLog:()=>{}});
    at('isolation');
    const isolation=await configureIsolation(page);
    await page.setViewport({width:1280,height:960,deviceScaleFactor:2});
    at('document');
    await setSnapshot(page,request.html);
    at('match');
    const layout=await page.evaluate(locateExactExcerpt,request.source.excerpt);
    if(layout.status!=='matched') return fail(layout.error);
    const second=await page.evaluate(locateExactExcerpt,request.source.excerpt);
    if(JSON.stringify(layout)!==JSON.stringify(second)) return fail('unstable_excerpt_geometry');
    at('screenshot');
    const captured=(await isolation.client.send('Page.captureScreenshot',{format:'png',fromSurface:true,
      captureBeyondViewport:false,clip:{...layout.crop_css,scale:1}})).value;
    const png=Buffer.from(captured.data,'base64');
    if(png.length>8*1024*1024) return fail('png_size_limit');
    const {match_text,status,...geometry}=layout;
    return {status:'captured',request_digest,network_policy:POLICY,png_base64:png.toString('base64'),
      png:{sha256:sha(png),width:png.readUInt32BE(16),height:png.readUInt32BE(20),size_bytes:png.length},
      layout:{...geometry,match_sha256:sha(match_text)},browser:browserInfo,
      isolation:{...observed,page_scripts_disabled:true,
        blocked_requests:isolation.blocked(),observed_document_url:page.url(),cosmetic_cleanup:[],
        browser_sandbox:'renderer_default_inside_rootless_container',host_writable_mounts:0}};
  } catch(error) {if(error.captureCode) return fail(error.captureCode);error.captureStage=stage;throw error;}
  finally {at('close');await browser.close({silent:true});}
}

if(require.main===module) main().then(result=>process.stdout.write(JSON.stringify(result))).catch(error=>{
  process.stdout.write(JSON.stringify({status:'blocked',error:'capture_worker_error_'+(error.captureStage||stage),request_digest:requestDigest,network_policy:POLICY}));process.exitCode=2;
});
module.exports={configureIsolation,setSnapshot,observeIsolation};
