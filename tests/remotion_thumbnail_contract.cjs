// Execute the real TS component and React escaping; no snapshot substitute.
const fs = require('node:fs');
const path = require('node:path');
const Module = require('node:module');
const assert = require('node:assert/strict');
const req = Module.createRequire(path.resolve('package.json'));
const ts = req('typescript');
const React = req('react');
const {renderToStaticMarkup} = req('react-dom/server');
const remotion = req('remotion');
const load = Module._load;
Module._load = function(id, parent, main) {
  return id === 'remotion' ? {...remotion, AbsoluteFill:({children, ...props}) => React.createElement('div', props, children)} : load.call(this,id,parent,main);
};
for (const ext of ['.ts','.tsx']) Module._extensions[ext] = (m, file) => m._compile(ts.transpileModule(fs.readFileSync(file,'utf8'),
  {compilerOptions:{module:ts.ModuleKind.CommonJS,jsx:ts.JsxEmit.React,esModuleInterop:true}}).outputText,file);
Module._extensions['.woff2'] = (m, file) => {m.exports=file;};
const {ThumbnailStill, thumbnailLines} = req(path.resolve('src/compositions/ThumbnailStill.tsx'));
const props = {title:`It's: [safe]; %`, subtitle:'<img src=x> & "quoted" \\ path'};
const html = renderToStaticMarkup(React.createElement(ThumbnailStill,props));
assert(html.includes('It&#x27;s: [safe]; %'));
assert(html.includes('&lt;img src=x&gt; &amp; &quot;quoted&quot; \\ path'));
assert(!html.includes('<img') && !html.includes('<script') && !html.includes('url('));
assert.deepEqual(thumbnailLines(props.title,16,3,true),[props.title]);
for(const text of ['', 'x'.repeat(17), 'word '.repeat(20), 'two  spaces', '\n', '\u202e', ' leading']) {
  assert.throws(()=>renderToStaticMarkup(React.createElement(ThumbnailStill,{title:text,subtitle:''})));
}
const {Root} = req(path.resolve('src/Root.tsx'));
const still = Root().props.children.find(c=>c.props.id==='ThumbnailStill');
assert(still && still.type === remotion.Still);
assert.equal(still.props.width,1280); assert.equal(still.props.height,720);
assert.equal(still.props.component,ThumbnailStill);
const {TopicThumbnailStill} = req(path.resolve('src/compositions/TopicThumbnailStill.tsx'));
const renderDemo = (subject, layout = 'demonstration') => renderToStaticMarkup(React.createElement(TopicThumbnailStill, {
  title:'LIVE VIDEO MODE', subtitle:'', layout, banner_text:'Camera privacy?',
  hero_data:{demonstration:{subject, context:'camera'},items:[{label:'Unrelated metric'}]},
}));
const demo = renderDemo('router');
assert(demo.includes('data-thumbnail-layout="demonstration"') && demo.includes('data-subject="router"'));
assert(demo.includes('CAMERA PRIVACY?') && !demo.includes('Unrelated metric'));
assert(renderDemo('files').includes('lucide-folder-open'));
const detail = renderDemo('router', 'demo_detail');
assert(detail.includes('data-thumbnail-layout="demo_detail"') && detail.includes('data-subject="router"'));
assert(detail.includes('CAMERA PRIVACY?') && !detail.includes('Unrelated metric'));
assert(renderDemo('database','demo_detail').includes('lucide-database'));
process.stdout.write(JSON.stringify({status:'pass',checks:18}));
