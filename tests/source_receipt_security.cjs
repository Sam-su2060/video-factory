// Opt-in only: invoked with the broker's exact sandbox flags. No URL validator,
// no CSP in network probes, and a real same-namespace HTTP sentinel.
const assert=require('node:assert/strict');
const fs=require('node:fs');
const http=require('node:http');
const net=require('node:net');
const dns=require('node:dns');
const {createRequire}=require('node:module');
const {openBrowser}=createRequire('/app/remotion/package.json')('@remotion/renderer');
const {configureIsolation,setSnapshot,observeIsolation}=require('./worker.cjs');
const {locateExactExcerpt}=require('./dom.cjs');
const pause=ms=>new Promise(resolve=>setTimeout(resolve,ms));
const request=JSON.parse(fs.readFileSync('/capture-handoff/request.json'));
const excerpt=request.source.excerpt;

async function main() {
  const observed=observeIsolation();
  for(const path of ['/app/receipt-write-probe','/capture-handoff/receipt-write-probe']) {
    assert.throws(()=>fs.writeFileSync(path,'must not write'),error=>['EROFS','EACCES'].includes(error.code));
  }
  const osDenied=[];
  for(const host of ['10.0.2.2','169.254.169.254','1.1.1.1','::ffff:10.0.2.2']) {
    const denied=await new Promise(resolve=>{
      const socket=net.connect({host,port:80});
      socket.setTimeout(800,()=>{socket.destroy();resolve(true);});
      socket.on('error',()=>resolve(true)); socket.on('connect',()=>{socket.destroy();resolve(false);});
    });
    assert.equal(denied,true);osDenied.push(host);
  }
  const dnsDenied=await new Promise(resolve=>{
    const timer=setTimeout(()=>resolve(true),1200);
    dns.lookup('capture-fixture.invalid',error=>{clearTimeout(timer);resolve(Boolean(error));});
  });
  assert.equal(dnsDenied,true);
  let hits=0;
  const sentinel=http.createServer((req,res)=>{hits++;res.writeHead(302,{location:'http://169.254.169.254/'});res.end();});
  await new Promise(resolve=>sentinel.listen(0,'127.0.0.1',resolve));
  const local=`http://127.0.0.1:${sentinel.address().port}`;
  await new Promise((resolve,reject)=>http.get(local+'/control',response=>{response.resume();response.on('end',resolve);}).on('error',reject));
  assert.equal(hits,1);hits=0; // Positive control: OS alone allows loopback.
  const info=JSON.parse(fs.readFileSync('/app/remotion/browser.json'));
  const browser=await openBrowser('chrome',{browserExecutable:info.path,logLevel:'error',chromiumOptions:{gl:'swiftshader'},
    onBrowserDownload:()=>{throw new Error('download forbidden');}});
  const checks=[];
  const newPage=()=>browser.newPage({context:()=>null,logLevel:'error',indent:false,pageIndex:0,onBrowserLog:()=>{},onLog:()=>{}});
  try {
    // OS network-none permits local loopback, so verify browser denial with an
    // actually reachable sentinel. A request cannot reach its private redirect.
    const networkPage=await newPage();
    const isolation=await configureIsolation(networkPage);
    const tree=(await isolation.client.send('Page.getFrameTree')).value;
    let responses=0, failures=0;
    isolation.client.on('Network.responseReceived',()=>responses++);
    isolation.client.on('Network.loadingFailed',()=>failures++);
    await isolation.client.send('Page.setDocumentContent',{frameId:tree.frameTree.frame.id,html:
      `<body><script>document.body.dataset.executed='yes'</script><img src="${local}/redirect"><img src="http://10.0.2.2/private"><img src="http://capture-fixture.invalid/asset"><link rel="stylesheet" href="${local}/style"><iframe src="${local}/frame"></iframe></body>`});
    await pause(250);
    assert.equal(await networkPage.evaluate(()=>document.body.dataset.executed||null),null);
    for(const url of [local+'/redirect','http://10.0.2.2/private','http://169.254.169.254/metadata','http://[::1]/',
      'http://capture-fixture.invalid/rebinding','https://docs.python.org/']) {
      const result=(await isolation.client.send('Page.navigate',{url})).value;
      assert.match(result.errorText||'',/BLOCKED_BY_CLIENT/);
    }
    assert.equal(hits,0); assert.equal(responses,0); assert.ok(failures>=5);
    checks.push({check:'browser_deny_all_without_url_validator_or_csp',status:'pass',sentinel_hits:hits,responses,failures,
      loopback_positive_control:true,scripts_executed:false,redirect_not_reached:true,rebinding_not_resolved:true});
    const variants=[
      ['cross_node',request.html,'matched'],
      ['changed',request.html.replace('concurrently.','sequentially.'),'excerpt_not_found'],
      ['ambiguous',request.html.replace('</main>',`<p>${excerpt}</p></main>`),'ambiguous_excerpt'],
      ['hidden',request.html.replace('<p>Tasks','<p style="display:none">Tasks'),'excerpt_not_found'],
      ['hidden_inside',request.html.replace('<strong>','<span style="display:none">not the excerpt</span><strong>'),'excerpt_contains_hidden_or_changed_text'],
      ['wall',request.html.replace('</main>','<p>Accept all cookies</p></main>'),'wall_or_challenge'],
      ['captcha',request.html.replace('</main>','<p>Verify you are human</p></main>'),'wall_or_challenge'],
      ['pii',request.html.replace('</main>','<p>person@example.invalid</p></main>'),'incidental_sensitive_text'],
      ['image',request.html.replace('</main>',`<img src="${local}/image"></main>`),'missing_image'],
      ['stylesheet',request.html.replace('</head>',`<link rel="stylesheet" href="${local}/style"></head>`),'missing_styles_or_fonts'],
      ['font',request.html.replace('</style>',`@font-face{font-family:Missing;src:url('${local}/font')} body{font-family:Missing}</style>`),'missing_styles_or_fonts'],
      ['background',request.html.replace('</style>',`body{background-image:url('${local}/background')}</style>`),'unresolved_css_resource'],
      ['redirect',request.html.replace('</head>','<meta http-equiv="refresh" content="0;url=http://10.0.2.2/"></head>'),'active_embedding_or_navigation'],
      ['script_sentinel',request.html.replace('</body>',`<script>document.body.innerHTML='changed';fetch('${local}/script')</script></body>`),'matched'],
    ];
    for(const [name,html,expected] of variants) {
      const page=await newPage();
      await configureIsolation(page);
      await page.setViewport({width:1280,height:960,deviceScaleFactor:2});
      let result;
      try {
        await setSnapshot(page,html);
        result=await page.evaluate(locateExactExcerpt,excerpt);
      } catch(error) {if(!error.captureCode) throw error;result={error:error.captureCode};}
      assert.equal(result.error||result.status,expected,name);
      checks.push({check:name,status:'pass',result:result.error||result.status});
      await page.close();
    }
    assert.equal(hits,0);
    return {status:'pass',observed,os_network_denied:osDenied,dns_denied:dnsDenied,checks,live_site_verified:false,ocr_status:'not_run'};
  } finally {await browser.close({silent:true});sentinel.close();}
}
main().then(result=>process.stdout.write(JSON.stringify(result))).catch(error=>{
  process.stderr.write(String(error.stack));process.exitCode=1;
});
