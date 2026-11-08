// Only launched by the offline network-none broker with a frozen read-only handoff.
const fs = require('node:fs');
const crypto = require('node:crypto');
const {createRequire} = require('node:module');
const req = createRequire('/app/remotion/package.json');
const {bundle} = req('@remotion/bundler');
const {openBrowser, selectComposition, renderStill} = req('@remotion/renderer');
const hash = value => crypto.createHash('sha256').update(value).digest('hex');

async function main() {
  for (const name of ['package.json', 'package-lock.json']) {
    if (hash(fs.readFileSync(`/thumbnail-handoff/${name}`)) !== hash(fs.readFileSync(`/app/remotion/${name}`))) {
      throw new Error('Frozen dependency manifest differs from existing image');
    }
  }
  for (const name of ['remotion', '@remotion/renderer', '@remotion/bundler']) {
    if (req(`${name}/package.json`).version !== '4.0.424') throw new Error('Pinned renderer version changed');
  }
  const requestBytes = fs.readFileSync('/thumbnail-handoff/request.json');
  const inputProps = JSON.parse(requestBytes).props;
  const info = JSON.parse(fs.readFileSync('/app/remotion/browser.json', 'utf8'));
  if (info.remotion !== '4.0.424' || info.version !== '144.0.7559.20' ||
      !fs.existsSync(info.path) || hash(fs.readFileSync(info.path)) !== info.binarySha256) {
    throw new Error('Pinned local browser missing or changed; downloads forbidden');
  }
  const noDownload = () => { throw new Error('Browser download forbidden'); };
  const serveUrl = await bundle({entryPoint:'/app/remotion/src/thumbnail-index.tsx', outDir:'/tmp/thumbnail-bundle',
    publicDir:null, onProgress:() => {}});
  const options = {browserExecutable:info.path, onBrowserDownload:noDownload};
  const browser = await openBrowser('chrome', {...options, chromiumOptions:{gl:'swiftshader'}});
  try {
    const composition = await selectComposition({serveUrl, id:'ThumbnailStill', inputProps, puppeteerInstance:browser, ...options});
    if (composition.width !== 1280 || composition.height !== 720) throw new Error('Unexpected geometry');
    await renderStill({serveUrl, composition, inputProps, frame:0, scale:1, imageFormat:'png',
      output:'/tmp/thumbnail.png', puppeteerInstance:browser, ...options});
    const png = fs.readFileSync('/tmp/thumbnail.png');
    if (png.length > 8 * 1024 * 1024) throw new Error('PNG size limit');
    process.stdout.write(JSON.stringify({request_sha256:hash(requestBytes), browser:info, png_base64:png.toString('base64')}));
  } finally { await browser.close({silent:true}); }
}
main().catch(() => { console.error('offline_thumbnail_render_refused'); process.exitCode=1; });
