// Remotion 4.0.424 pins this browser. Refuse an accidental package/browser drift.
const fs = require('fs');
const path = require('path');
const remotion = path.resolve(__dirname, '../remotion');
process.chdir(remotion);
const { TESTED_VERSION } = require(path.join(remotion, 'node_modules/@remotion/renderer/dist/browser/get-chrome-download-url.js'));
if (TESTED_VERSION !== '144.0.7559.20') throw new Error(`Unqualified browser ${TESTED_VERSION}`);
const { ensureBrowser } = require(path.join(remotion, 'node_modules/@remotion/renderer'));
ensureBrowser({logLevel: 'info'}).then((status) => {
  if (!status.path || !fs.existsSync(status.path)) throw new Error('Pinned browser is unavailable');
  const binarySha256 = require('crypto').createHash('sha256').update(fs.readFileSync(status.path)).digest('hex');
  fs.writeFileSync(path.join(remotion, 'browser.json'), JSON.stringify({remotion: '4.0.424', version: TESTED_VERSION, path: status.path, binarySha256}) + '\n');
}).catch((err) => { console.error(err); process.exit(1); });
