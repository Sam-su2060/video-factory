// Run inside the existing isolated development image, network disabled by caller.
const fs = require('node:fs');
const path = require('node:path');
const {createRequire} = require('node:module');
const req = createRequire('/app/remotion/package.json');
const {bundle} = req('@remotion/bundler');
const {openBrowser, selectComposition, renderStill, renderMedia} = req('@remotion/renderer');

async function main() {
  const out = '/qualification-output';
  const cases = JSON.parse(fs.readFileSync(path.join(out, 'cases.json'), 'utf8'));
  const browserInfo = JSON.parse(fs.readFileSync('/app/remotion/browser.json', 'utf8'));
  if (!fs.existsSync(browserInfo.path)) throw new Error('No local browser; downloading is forbidden');
  const noDownload = () => { throw new Error('Browser download is forbidden'); };
  const serveUrl = await bundle({entryPoint:'/app/remotion/src/index.ts', outDir:path.join(out,'bundle')});
  const browser = await openBrowser('chrome', {browserExecutable:browserInfo.path,
    chromiumOptions:{gl:'swiftshader'}, onBrowserDownload:noDownload});
  const started=Date.now();
  try {
    for (const item of cases) {
      const composition=await selectComposition({serveUrl,id:'AgentSkillsVideo',inputProps:item.props,
        puppeteerInstance:browser, browserExecutable:browserInfo.path, onBrowserDownload:noDownload});
      await renderStill({serveUrl,composition,inputProps:item.props,frame:item.frame,
        output:path.join(out,`${item.name}.png`),scale:4/3,imageFormat:'png',puppeteerInstance:browser,
        browserExecutable:browserInfo.path,onBrowserDownload:noDownload});
      if(item.name==='code' || item.render_motion) await renderMedia({serveUrl,composition,inputProps:item.props,
        outputLocation:path.join(out,'motion.mp4'),codec:'h264',frameRange:item.motion_frame_range || [0,179],scale:4/3,
        imageFormat:'png',concurrency:item.motion_concurrency ?? 2,timeoutInMilliseconds:item.motion_timeout_ms ?? 30000,
        puppeteerInstance:browser,browserExecutable:browserInfo.path,onBrowserDownload:noDownload});
    }
  } finally { await browser.close({silent:true}); }
  fs.writeFileSync(path.join(out,'browser-report.json'),JSON.stringify({browser:browserInfo,
    render_seconds:(Date.now()-started)/1000,network:'none',fixture:'synthetic visual evidence, no speech/model/rights qualification'},null,2));
}
main().catch(error=>{console.error(error);process.exitCode=1;});
