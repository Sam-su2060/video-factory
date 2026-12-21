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
  // Remotion's <Img> reads the composition config (4.0.550+); outside a composition render it as a plain <img>, as remotion_d1b_contract.cjs does.
  return id === 'remotion' ? {...remotion, AbsoluteFill:({children, ...props}) => React.createElement('div', props, children),
    Img: props => React.createElement('img', props)} : load.call(this,id,parent,main);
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
// Picture thumbnails: the headline keeps its column and the running time keeps its corner.
const {fitHeadline} = req(path.resolve('src/thumbnails/PictureThumbnail.tsx'));
assert.deepEqual(fitHeadline('STOP AT 80%?', 660, 460, 176).lines, ['STOP', 'AT 80%?']);
for (const text of ['WHO APPROVED THIS?', 'A', 'CONTENDER INDEPENDENTLY TESTED', 'THE 80% TRAP']) {
  const {lines, size} = fitHeadline(text, 660, 460, 176);
  assert.equal(lines.join(' '), text);
  assert(Math.max(...lines.map(l => l.length)) * .6 * size <= 660 && lines.length * 1.02 * size <= 460);
}
const picture = layout => renderToStaticMarkup(React.createElement(TopicThumbnailStill, {title:'STOP AT 80%?', subtitle:'', layout,
  background_image:'generated/x/bg.png', art_style:{name:'cobalt', scrim:'#0a2fb0', accent:'red;}'}, frame_color:'theme',
  left_label:'WI-FI 6E', right_label:'WI-FI 7'}));
for (const layout of ['ai_hybrid', 'bold_banner', 'split_vs']) {
  assert(picture(layout).includes('data-topic-thumbnail="picture-v1"') && picture(layout).includes(`data-thumbnail-layout="${layout}"`));
  assert(!picture(layout).includes('red;}') && !picture(layout).includes('data-thumbnail-frame'));
}
assert(picture('split_vs').includes('WI-FI 6E') && picture('split_vs').includes('>VS<'));
// Icons shown side by side differ, and a label without its own picture gets none.
const {distinctSymbols, narrationSymbol} = req(path.resolve('src/narrationSymbols.ts'));
const shown = distinctSymbols(['Voltage ceiling', 'Constant voltage', 'Current tapers']);
assert(shown.every(Boolean) && new Set(shown).size === 3);
const paired = distinctSymbols(['Charge limit setting', 'Keep charging']);
assert(paired.every(Boolean) && paired[1] === narrationSymbol('charging') && paired[0] !== paired[1]);
assert.equal(distinctSymbols(['Router', 'Another router'])[1], undefined);
assert.equal(narrationSymbol('Quixotic'), undefined);
// A panel waiting for its first spoken entry shows the things being named, when they are named.
const {leadIn} = req(path.resolve('src/scenes/LeadIn.tsx'));
const {spokenObjects, thingSymbol} = req(path.resolve('src/narrationSymbols.ts'));
const talk = "Your video call freezes, but a faster router might not help. Compare them.";
const talkBeats = [{anchor_id:'a', section_id:'s', start_frame:100, end_frame:230, word_start_index:0, word_end_index:12}];
const lead = leadIn(talk, talkBeats, 100, 200);
assert.deepEqual(lead.objects.map(o => [o.word, o.frame]), [['video', 0], ['router', 80]].map(([w, f]) => [w, w === 'router' ? lead.objects[1].frame : f]));
assert(lead.objects[1].frame > 60 && lead.objects[1].frame < 100 && lead.sentence.startsWith('Your'));
assert.equal(leadIn(talk, talkBeats, 100, 40), undefined);
assert.equal(leadIn('It depends on several qualities and then some more words here.', talkBeats, 100, 200), undefined);
assert.deepEqual(spokenObjects('the amount of room you have'.split(' ')), []);
assert.equal(thingSymbol('Current router'), thingSymbol('Router swap'));
// Concept scenes in one video each get a different frame; a continued scene keeps its frame.
const {conceptShapes} = req(path.resolve('src/scenes/NarratedConcept.tsx'));
const plain = (id, points) => ({id, text: 'x', visual_hint: 'concept', key_points: points, beats: []});
const shapes = conceptShapes([plain('a', ['One', 'Two']), {id: 'b', text: 'x', visual_hint: 'table', table_rows: [['a']]},
  plain('c', ['Three', 'Four']), plain('d', ['Five', 'Six']), plain('e', ['Five', 'Seven']), plain('f', ['Eight', 'Nine'])]);
assert.equal(new Set([shapes[0], shapes[2], shapes[3], shapes[5]]).size, 4);
assert.equal(shapes[4], shapes[3]);
assert.equal(narrationSymbol('Another code underneath'), undefined);
assert.equal(narrationSymbol('Source code review'), narrationSymbol('API'));
