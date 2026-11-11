// Test-only G1a: fresh bundle/browser, installed image modules, no downloads.
const fs = require('node:fs');
const crypto = require('node:crypto');
const {createRequire} = require('node:module');
const req = createRequire('/app/remotion/package.json');
const ENCODER_DIR = '/app/remotion/node_modules/@remotion/compositor-linux-x64-gnu';
const NATIVE_FILTER = 'zscale=matrix=709:matrixin=709:range=limited';
const COLOR_FILTER = 'scale=in_range=full:out_range=tv:in_color_matrix=bt601:out_color_matrix=bt709,format=yuv420p';
const VUI_BSF = 'h264_metadata=colour_primaries=1:transfer_characteristics=1:matrix_coefficients=1:video_full_range_flag=0';
const hash = value => crypto.createHash('sha256').update(value).digest('hex');
const OPTIONS = Object.freeze({codec:'h264', crf:18, x264Preset:'medium', pixelFormat:'yuv420p', colorSpace:'bt709',
  frameRange:[120,299], scale:4/3, muted:true, timeoutInMilliseconds:60000, binariesDirectory:ENCODER_DIR});

function renderOptions(variant) {
  if (!['P2','P3','J2','J3'].includes(variant)) throw new Error('Invalid variant');
  return {...OPTIONS, frameRange:[...OPTIONS.frameRange], imageFormat:variant[0] === 'P' ? 'png' : 'jpeg',
    concurrency:Number(variant[1]), ...(variant[0] === 'J' ? {jpegQuality:92} : {})};
}

function resolvedStart(value, concurrency) {
  if (value.frameCount !== 180 || value.resolvedConcurrency !== concurrency) throw new Error('Resolved render differs');
  return {frameCount:value.frameCount, resolvedConcurrency:value.resolvedConcurrency};
}

function colorOverride() {
  const calls = [];
  let finished = false;
  const callback = ({type, args}) => {
    if (finished || !['pre-stitcher','stitcher'].includes(type) || calls.some(call => call.type === type) ||
        !Array.isArray(args) || args.length > 256 || args.some(value =>
          !(typeof value === 'string' || typeof value === 'number' && Number.isFinite(value))) ||
        JSON.stringify(args).length > 16384) throw new Error('Unexpected encoder hook');
    if (args.some(value => typeof value === 'string' && /^-(bsf|[av]bsf)/.test(value))) {
      throw new Error('Existing bitstream filter forbidden');
    }
    const option = (flag, expected) => {
      const positions = args.flatMap((value, index) => value === flag ? [index] : []);
      if (positions.length !== 1 || String(args[positions[0] + 1]) !== expected) throw new Error('Encoder option differs: ' + flag);
    };
    const codecs = args.flatMap((value, index) => value === '-c:v' ? [args[index + 1]] : []);
    if (codecs.length !== 1 || !['libx264','copy'].includes(codecs[0])) throw new Error('Unexpected encoder codec');
    const copy = codecs[0] === 'copy';
    if (copy ? type !== 'stitcher' || calls.length !== 1 || calls[0].type !== 'pre-stitcher' : calls.length !== 0) {
      throw new Error('Unexpected encoder hook order');
    }
    for (const [flag, value] of [['-colorspace:v','bt709'],['-color_primaries:v','bt709'],
        ['-color_trc:v','bt709'],['-color_range','tv']]) option(flag, value);
    const filters = args.flatMap((value, index) => typeof value === 'string' && /^-(vf|filter|lavfi)/.test(value) ? [index] : []);
    const actual = [...args];
    if (copy) {
      if (filters.length || args.some(value => ['-crf','-preset','-pix_fmt'].includes(value))) throw new Error('Filtered copy stitcher');
    } else {
      if (filters.length !== 1 || args[filters[0]] !== '-vf' || args[filters[0] + 1] !== NATIVE_FILTER) {
        throw new Error('Pinned native color filter missing or changed');
      }
      for (const [flag, value] of [['-pix_fmt','yuv420p'],['-preset','medium'],['-crf','18']]) option(flag, value);
      if (typeof actual[actual.length - 1] !== 'string' || !actual[actual.length - 1] || actual[actual.length - 1].startsWith('-')) {
        throw new Error('Missing encoder output');
      }
      actual[filters[0] + 1] = COLOR_FILTER;
      // Annotation of already-converted pixels, inside the timed encoding call.
      actual.splice(actual.length - 1, 0, '-bsf:v', VUI_BSF);
    }
    calls.push({type, args:[...actual]});
    return actual;
  };
  const finish = () => {
    if (finished || !calls.length || calls[calls.length - 1].type !== 'stitcher') throw new Error('Missing encoder hooks');
    finished = true;
    return calls;
  };
  return {callback, finish};
}

async function main() {
  const handoff = '/benchmark-handoff';
  for (const name of ['package.json','package-lock.json']) {
    if (hash(fs.readFileSync(`${handoff}/remotion/${name}`)) !== hash(fs.readFileSync(`/app/remotion/${name}`))) {
      throw new Error('Frozen dependency manifest differs from image');
    }
  }
  const components = {};
  for (const [label, name] of [['remotion','remotion'], ['renderer','@remotion/renderer'],
      ['bundler','@remotion/bundler'], ['compositor','@remotion/compositor-linux-x64-gnu']]) {
    components[label] = req(`${name}/package.json`).version;
    if (components[label] !== '4.0.424') throw new Error('Pinned renderer changed');
  }
  const glibc = process.report.getReport().header.glibcVersionRuntime;
  if (process.platform !== 'linux' || process.arch !== 'x64' || typeof glibc !== 'string' ||
      !/^\d+\.\d+(?:\.\d+)?$/.test(glibc) || req('@remotion/compositor-linux-x64-gnu').dir !== ENCODER_DIR) {
    throw new Error('Pinned linux x64 glibc compositor required');
  }
  const info = JSON.parse(fs.readFileSync('/app/remotion/browser.json','utf8'));
  if (info.remotion !== '4.0.424' || info.version !== '144.0.7559.20' ||
      typeof info.path !== 'string' || !info.path.startsWith('/app/remotion/node_modules/.remotion/') ||
      info.path.split('/').includes('..') || !/^[a-f0-9]{64}$/.test(info.binarySha256) ||
      hash(fs.readFileSync(info.path)) !== info.binarySha256) throw new Error('Pinned browser changed');
  const request = JSON.parse(fs.readFileSync(`${handoff}/request.json`,'utf8'));
  if (request.protocol !== 'render-benchmark-v3') throw new Error('Worker protocol changed');
  const inputProps = JSON.parse(fs.readFileSync(`${handoff}/baseline_script.json`,'utf8'));
  const options = renderOptions(request.variant);
  const {bundle} = req('@remotion/bundler');
  const {openBrowser, selectComposition, renderMedia} = req('@remotion/renderer');
  const noDownload = () => { throw new Error('Browser download forbidden'); };
  const browserOptions = {browserExecutable:info.path, onBrowserDownload:noDownload,
    chromiumOptions:{gl:'swiftshader'}};
  const serveUrl = await bundle({entryPoint:'/app/remotion/src/index.ts', outDir:'/tmp/benchmark-bundle',
    publicDir:null, enableCaching:false, onProgress:() => {}});
  const browser = await openBrowser('chrome', browserOptions);
  let start = null;
  const override = colorOverride();
  try {
    const composition = await selectComposition({serveUrl, id:'AgentSkillsVideo', inputProps,
      puppeteerInstance:browser, ...browserOptions});
    if (composition.width !== 1920 || composition.height !== 1080 || composition.fps !== 30 ||
        composition.durationInFrames < 300) throw new Error('Composition differs');
    const started = process.hrtime.bigint();
    await renderMedia({serveUrl, composition, inputProps, ...options, outputLocation:'/tmp/benchmark.mp4',
      puppeteerInstance:browser, ...browserOptions, ffmpegOverride:override.callback, onStart:value => {
        if (start !== null) throw new Error('Duplicate onStart');
        start = resolvedStart(value, options.concurrency);
      }});
    const renderMediaSeconds = Number(process.hrtime.bigint() - started) / 1e9;
    const encoderArgs = override.finish();
    if (!start) throw new Error('Missing onStart');
    fs.writeFileSync('/tmp/benchmark-node.json', JSON.stringify({browser:info, options, start, renderMediaSeconds,
      node:process.version, remotion:'4.0.424', components, encoderDirectory:ENCODER_DIR, bundleCacheEnabled:false, encoderArgs,
      platform:{os:process.platform, arch:process.arch, glibc}}));
  } finally { await browser.close({silent:true}); }
  process.stdout.write(fs.readFileSync('/tmp/benchmark-node.json'));
}

module.exports = {renderOptions, resolvedStart, colorOverride, main, NATIVE_FILTER, COLOR_FILTER, VUI_BSF};
if (require.main === module) main().catch(error => {
  // Private bounded worker diagnostics only: no stack, environment or public logs.
  console.error('offline_render_benchmark_refused: ' + String(error.message).slice(0, 2048)); process.exitCode = 1;
});
