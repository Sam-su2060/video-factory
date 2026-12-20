// Execute real TS/React implementations with explicit frame/font stubs. This is
// structural/density verification, not a browser/font/phone-readability approval.
const fs = require('node:fs');
const path = require('node:path');
const Module = require('node:module');
const assert = require('node:assert/strict');
const localRequire = Module.createRequire(path.resolve('package.json'));
const ts = localRequire('typescript');
const React = localRequire('react');
const {renderToStaticMarkup} = localRequire('react-dom/server');
const realRemotion = localRequire('remotion');
let frame = 60;
const Div = ({children, ...props}) => React.createElement('div', props, children);
const remotion = {...realRemotion, useCurrentFrame: () => frame,
  useVideoConfig: () => ({fps:30, width:1920, height:1080, durationInFrames:1000}),
  AbsoluteFill: Div, Sequence: Div, Img: props => React.createElement('img', props), staticFile: value => value};
const originalLoad = Module._load;
Module._load = function(id, parent, main) {
  return id === 'remotion' ? remotion : originalLoad.call(this, id, parent, main);
};
for (const ext of ['.ts', '.tsx']) Module._extensions[ext] = (m, filename) => {
  m._compile(ts.transpileModule(fs.readFileSync(filename, 'utf8'), {compilerOptions: {
    module:ts.ModuleKind.CommonJS, jsx:ts.JsxEmit.React, esModuleInterop:true,
  }}).outputText, filename);
};
Module._extensions['.woff2'] = (m, filename) => { m.exports = filename; };
const source = name => localRequire(path.resolve('src', name));
const tokens = source('theme/tokens.ts');
const beats = source('visualBeats.ts');
const composition = source('compositions/AgentSkillsVideo.tsx');
const data = JSON.parse(fs.readFileSync(0, 'utf8'));
const theme = {bg1:'#0a0f1a',bg2:'#141e30',accent:'#60a5fa'};
const render = (Component, props) => renderToStaticMarkup(React.createElement(Component, props));
const names = [];

if (data.check === 'tokens') {
  assert.equal(tokens.FONT_SIZE_BODY,36); assert.equal(tokens.FONT_SIZE_SECONDARY,28);
  assert(tokens.PRIMARY_VISUAL.width / 1920 >= .8 && tokens.PRIMARY_VISUAL.width / 1920 <= .9);
  assert.equal(tokens.validateTextDensity('Readable short text',1400,36,2).status,'pass');
  assert.equal(tokens.validateTextDensity('x'.repeat(2000),300,36,2).status,'fail');
  assert.throws(()=>tokens.requireTextDensity('dense '.repeat(500),300,36,2));
  assert.throws(()=>tokens.validateTextDensity('too small',1400,20,2));
  const text=Array.from({length:24},(_,i)=>i===4?'':`line_${i+1}: --keep_exact=true`).join('\n');
  const window=tokens.lineWindow(text,20);
  assert(window.start>12); assert(window.start<=20 && window.end>20);
  assert.equal(window.lines.join('\n'),text.split('\n').slice(window.start,window.end).join('\n'));
  const camera=source('components/CameraFrame.tsx');
  for(let f=-1;f<200;f++) {
    const c=camera.cameraAtFrame({mode:'pan-focus',start_scale:1,end_scale:1.22,focus_box:{x:0,y:0,width:.1,height:.1}},f,150);
    assert(c.scale>=1 && c.scale<=1.04);
    assert(Math.abs(c.x)+tokens.PRIMARY_VISUAL.width*c.scale/2 <= tokens.SAFE_FRAME.width/2+.001);
    assert(Math.abs(c.y)+tokens.PRIMARY_VISUAL.height*c.scale/2 <= tokens.SAFE_FRAME.height/2+.001);
  }
  const b0={mode:'pan-focus',start_scale:1,end_scale:1.18,focus_box:{x:.08,y:.15,width:.84,height:.32}};
  const b1={mode:'push-in',start_scale:1,end_scale:1.18,focus_box:{x:.08,y:.55,width:.84,height:.32}};
  const b2={mode:'steady',start_scale:1,end_scale:1,focus_box:{x:.1,y:.16,width:.8,height:.68}};
  const b0End=camera.cameraAtFrame(b0,149,150);
  const b1Start=camera.cameraAtFrame(b1,0,150,b0);
  assert(Math.abs(b1Start.scale-b0End.scale)<=1e-9);
  assert(Math.abs(b1Start.x-b0End.x)<=1e-9 && Math.abs(b1Start.y-b0End.y)<=1e-9);
  const b1End=camera.cameraAtFrame(b1,149,150,b0);
  const b2Start=camera.cameraAtFrame(b2,0,150,b1);
  assert(Math.abs(b2Start.scale-b1End.scale)<=1e-9);
  assert(Math.abs(b2Start.y-b1End.y)<=1e-9);
  names.push('font floors','density refusal','exact source window','bounded camera','continuous beat camera');
}

if (data.check === 'timing') {
  const root=source('Root.tsx');
  const entry=root.Root().props.children.find(c=>c.props.id==='AgentSkillsVideo');
  const props={sections:data.sections,render_timing:data.timing,claim_catalog:[],visual_evidence:[]};
  assert.equal(entry.props.calculateMetadata({props}).durationInFrames,data.timing.total_duration_frames);
  const element=composition.AgentSkillsVideo(props);
  const sequences=element.props.children.flat(Infinity).filter(c=>c?.type===remotion.Sequence);
  for(const interval of data.timing.sections) assert(sequences.some(c=>c.props.from===interval.start_frame && c.props.durationInFrames===interval.end_frame-interval.start_frame));
  const track=[{start_frame:90,end_frame:290,scene:'metric-card',focal_target:{focus_index:0}}];
  const cues=[{frame:104,word_index:1,index:0,field:'focus_index'},{frame:189,word_index:8,index:1,field:'focus_index'}];
  const focus=beats.narratedFocus(track,cues);
  assert.equal(beats.activeVisualBeat(focus,103).focal_target.focus_index,undefined);
  assert.equal(beats.activeVisualBeat(focus,188).focal_target.focus_index,0);
  assert.equal(beats.activeVisualBeat(focus,189).focal_target.focus_index,1);
  assert.equal(beats.computeProgressiveReveal(focus,90,'focus_index',2).firstFrameByIndex.get(1),99);
  assert.equal(track.length,1);
  assert.equal(beats.narratedFocus(track,undefined),track);
  assert.throws(()=>beats.narratedFocus(track,[cues[0],{...cues[1],frame:295}]));
  const damaged=JSON.parse(JSON.stringify(data.timing)); damaged.sections[0].end_frame++;
  assert.throws(()=>beats.resolveRenderTiming(data.sections,damaged));
  names.push('actual Root metadata','absolute section sequences','cold-open/stinger frame parity');
}

if(data.check === 'topology') {
  const base={id:'s1',text:'Requests reach the state store.',section_title:'Request topology',visual_hint:'diagram',duration_seconds:10,audio_path:'',visual_icon:'server'};
  assert.equal(composition.buildDiagramPlan(base).nodes.length,0);
  const explicit={...base,diagram_nodes:[{id:'proxy',label:'API Gateway'},{id:'store',label:'State Store'}]};
  assert.equal(composition.buildDiagramPlan(explicit).nodes.length,0); // No invented edges.
  explicit.diagram_edges=[{from:'proxy',to:'store',label:'request'}];
  assert.deepEqual(composition.buildDiagramPlan(explicit).nodes.map(n=>n.label),['API Gateway','State Store']);
  assert.equal(composition.buildDiagramPlan({...explicit,diagram_edges:[{from:'proxy',to:'missing'}]}).nodes.length,0);
  assert.equal(composition.buildDiagramPlan({...explicit,diagram_nodes:[{id:'proxy',label:'Node A'},{id:'store',label:'State Store'}]}).nodes.length,0);
  assert.equal(composition.buildDiagramPlan({...explicit,diagram_nodes:[{id:'proxy',label:'API Gateway'},{id:' proxy ',label:'State Store'}]}).nodes.length,0);
  assert.equal(composition.buildDiagramPlan({...explicit,section_title:'Career roadmap learning path'}).nodes.length,0);
  const html=render(composition.SectionVisual,{section:base,theme,topic:'Topology',sectionStartFrame:90,evidence:[]});
  assert(html.includes('No vetted topology')); assert(!html.includes('Diagram board'));
  names.push('no synthesized topology','no invented edges','placeholder refusal','explicit diagnostic fallback');
}

if(data.check === 'cards') {
  const evidence=data.evidence[0]; beats.validateVisualEvidence(data.evidence,data.catalog);
  assert.throws(()=>beats.validateVisualEvidence(data.evidence,[]));
  const quote=source('scenes/QuoteCard.tsx');
  const html=render(quote.QuoteCard,{evidence,quote:evidence.excerpt,accent:theme.accent});
  assert(html.includes('excerpt matched')); assert(html.includes('rights review required'));
  assert.throws(()=>render(quote.QuoteCard,{evidence,quote:'Invented quotation',accent:theme.accent}));
  const stat=source('scenes/KineticStat.tsx');
  for(const f of [0,5,300]) {
    frame=f;
    assert(render(stat.KineticStat,{evidence,value:evidence.stat_values[0],label:'Lease timeout',accent:theme.accent}).includes('5 seconds'));
  }
  assert.throws(()=>render(stat.KineticStat,{evidence,value:'99 percent',label:'Invented gain',accent:theme.accent}));
  const logos=source('scenes/LogoRow.tsx');
  const badge={name:'Fixture technology',asset_kind:'text_badge',trademark_notice:'Review pending.',attribution:'Text badge only.'};
  const logoHtml=render(logos.LogoRow,{items:[badge],accent:theme.accent});
  assert(logoHtml.includes('Review pending.')); assert(!logoHtml.includes('<img'));
  assert.throws(()=>render(logos.LogoRow,{items:[{name:'No obligations'}],accent:theme.accent}));
  names.push('exact sourced quote','claim-linked fixed numeric value','unknown evidence refused','explicit wordmark obligations');
}

if(data.check === 'focus') {
  const claim=data.catalog[0].claim_id;
  const mk=(start,end,line)=>({anchor_id:`b${line}`,section_id:'s1',start_frame:start,end_frame:end,claim_ids:[claim],
    scene:'code-line-focus',focal_target:{source_field:'code',start_line:line,end_line:line},
    camera_motion:{mode:'push-in',start_scale:1,end_scale:1.18,focus_box:{x:.08,y:line===1?.15:.55,width:.84,height:.32}}});
  const anchors=[mk(90,240,1),mk(240,407,17)];
  const section={id:'s1',text:'Exact source.',claim_ids:[claim],content_kind:'illustrative',section_title:'Inspect the lease',visual_hint:'code',visual_icon:'terminal',
    duration_seconds:10,audio_path:'',code:Array.from({length:20},(_,i)=>`const v_${i+1} = "--keep_exact";`).join('\n'),key_points:['Exact source'],beats:anchors};
  beats.validateVisualBeats(anchors,section,{start_frame:90,end_frame:407});
  assert.equal(beats.activeVisualBeat(anchors,239).anchor_id,'b1');
  assert.equal(beats.activeVisualBeat(anchors,240).anchor_id,'b17');
  assert.equal(beats.activeVisualBeat(anchors,407),undefined);
  assert.throws(()=>beats.validateVisualBeats([{...anchors[0],claim_ids:['unknown']},anchors[1]],section,{start_frame:90,end_frame:407}));
  assert.throws(()=>beats.validateVisualBeats([{...anchors[0],focal_target:{start_line:NaN}},anchors[1]],section,{start_frame:90,end_frame:407}));
  const parseCam=html=>{const m=html.match(/transform:translate\(([-0-9.e]+)px, ?([-0-9.e]+)px\) scale\(([-0-9.e]+)\)/); assert(m); return m.slice(1).map(Number);};
  frame=149; const endCam=parseCam(render(composition.SectionVisual,{section,theme,topic:'Lease',sectionStartFrame:90,evidence:data.evidence}));
  frame=150; const nextCam=parseCam(render(composition.SectionVisual,{section,theme,topic:'Lease',sectionStartFrame:90,evidence:data.evidence}));
  assert(Math.abs(endCam[2]-1.04)<1e-6 && Math.abs(nextCam[2]-endCam[2])<1e-6);
  assert(Math.abs(nextCam[1]-endCam[1])<1e-6);
  frame=160;
  const html=render(composition.SectionVisual,{section,theme,topic:'Lease',sectionStartFrame:90,evidence:data.evidence});
  assert(html.includes('v_17')); assert(html.includes('--keep_exact')); assert(html.includes('data-progressive-focus="active"'));
  assert(html.includes('font-size:36px')); assert(html.includes('Illustrative example')); assert(html.includes('exact source, focus window'));
  section.beats=[{...mk(90,407,1),scene:'kinetic-stat',focal_target:{claim_id:claim,stat_value:'5 seconds'}}];
  frame=50;
  const missing=render(composition.SectionVisual,{section,theme,topic:'Lease',sectionStartFrame:90,evidence:[]});
  assert(missing.includes('Evidence unavailable')); assert(!missing.includes('5 seconds'));
  section.visual_hint='comparison'; section.code=undefined;
  section.comparison_items=[{label:'Inspect',value:'Read'},{label:'Review',value:'Hold'}];
  section.beats=[{...mk(90,407,1),scene:'compare-row',focal_target:{focus_index:99}}];
  assert.throws(()=>render(composition.SectionVisual,{section,theme,topic:'Lease',sectionStartFrame:90,evidence:data.evidence}));
  names.push('exclusive frame beat selection','actual progressive code window','no partial typing','missing-evidence preview only');
}
if(data.check === 'receipts') {
  const item=data.receipts[0], evidence=data.evidence[0];
  const target={claim_id:item.claim_id,source_id:item.source_id,evidence_id:item.evidence_id};
  assert.equal(beats.findPreviewReceipt(data.receipts,target,evidence),item);
  for(const changes of [{image_path:'https://example.com/arbitrary.png'},{image_path:'generated/../secret.png'},
    {preview_only:false},{ocr_status:'pass'},{source_id:'src_'+'a'.repeat(24)},
    {rects_pixels:[{x:99999,y:0,width:10,height:10}]}]) {
    assert.equal(beats.findPreviewReceipt([{...item,...changes}],target,evidence),undefined);
  }
  const section={id:'s1',text:evidence.excerpt,claim_ids:[item.claim_id],content_kind:'factual',section_title:'Inspect the source',
    visual_hint:'concept',visual_icon:'file',duration_seconds:6,audio_path:'',beats:[{anchor_id:'b1',section_id:'s1',
    start_frame:0,end_frame:180,scene:'evidence-shot',claim_ids:[item.claim_id],focal_target:target,
    camera_motion:{mode:'push-in',start_scale:1,end_scale:1.04}}]};
  const props={section,theme,topic:'Tasks',sectionStartFrame:0,evidence:data.evidence,receipts:data.receipts};
  const html=render(composition.SectionVisual,props);
  assert(html.includes('data-scene="evidence-shot"')); assert(html.includes('data-evidence-pixel-space'));
  assert(html.includes('data-evidence-highlight')); assert(html.includes('OCR not run')); assert(html.includes('Synthetic offline fixture'));
  const fallback=render(composition.SectionVisual,{...props,receipts:[]});
  assert(fallback.includes('data-scene="quote-card"')); assert(!fallback.includes('<img'));
  const missing=render(composition.SectionVisual,{...props,evidence:[]});
  assert(missing.includes('Evidence unavailable')); assert(!missing.includes('<img'));
  const scene=source('scenes/EvidenceShot.tsx');
  assert.equal(scene.evidenceShotLayout({...item,rects_pixels:[{x:0,y:0,width:10,height:2}]}),undefined);
  names.push('strict local receipt paths/linkage','shared image/highlight pixel transform','native matched quote fallback','explicit offline/OCR/rights status');
}
if(data.check === 'explainer') {
  const shorts = source('compositions/ShortsVideo.tsx');
  const {conceptContinuity} = source('scenes/NarratedConcept.tsx');
  const {canShowCountGrid} = source('scenes/CountContrast.tsx');
  const {portraitFlow} = source('scenes/PortraitFlow.tsx');
  const cueSeries = field => [105,130,160].map((at,index)=>({field,index,frame:at,word_index:index*4}));
  const base = {id:'network', section_title:'First ==visit==', text:'Browser server cache', visual_hint:'concept',
    visual_icon:'globe', key_points:['Browser','Server','Cache'], narration_cues:cueSeries('key_point_index'),
    beats:[{anchor_id:'one',section_id:'network',start_frame:100,end_frame:200,scene:'concept-focus',focal_target:{key_point_index:0}}]};
  const revisit = {...base,key_points:['Browser','Cache','Server']};
  const continuity = conceptContinuity([base,revisit])[1];
  assert.deepEqual(continuity.slots,['browser','server','cache']);
  assert.equal(continuity.held,1);
  const added = {...base,key_points:['Cache','Proxy','Server'],layout_variant:'spotlight-grid',layout_automatic:true};
  const removed = {...base,key_points:['Server','Cache'],narration_cues:cueSeries('key_point_index').slice(0,2)};
  const extended = {...base,key_points:['Disk','Cache','Server','Proxy']};
  const sequence = conceptContinuity([base,added,removed,extended]);
  assert.deepEqual(sequence[1].slots,['proxy','server','cache']);
  assert.deepEqual(sequence[2].slots,['','server','cache']);
  assert.deepEqual(sequence[3].slots,['disk','server','cache','proxy']);
  assert(!conceptContinuity([base,{...added,layout_automatic:false}])[1]);
  assert(!conceptContinuity([base,{...base,key_points:['New','Names']}])[1]);
  assert(!conceptContinuity([base,{...revisit,code:'echo hi'}])[1]);
  assert(!conceptContinuity([base,{...revisit,key_points:['Browser','Server','Server']}])[1]);
  const graph = {...base,visual_hint:'diagram',diagram_nodes:base.key_points.map((label,i)=>({label,id:String(i)})),
    diagram_edges:[{from:'0',to:'1',label:'request'},{from:'1',to:'2',label:'store'}],
    narration_cues:cueSeries('node_index')};
  assert.equal(portraitFlow(graph).length,3);
  assert(!portraitFlow({...graph,diagram_edges:[{from:'0',to:'1'},{from:'0',to:'2'}]}));
  assert(!portraitFlow({...graph,diagram_edges:[{from:'0',to:'1'},{from:'1',to:'0'}]}));
  const stat = {before_value:'24',after_value:'1',before_label:'Page views',after_label:'Downloads',kicker:'Save the copy'};
  assert(canShowCountGrid(stat));
  for(const v of ['24%','24 ms','11.2','1000','0']) assert(!canShowCountGrid({...stat,before_value:v}));
  const count = {...base,stat_contrast:stat,narration_cues:cueSeries('focus_index').slice(0,2)};
  for(const Component of [composition.SectionVisual,shorts.ShortsSectionVisual]) {
    const at = (section,local,extra={}) => {
      frame=local;
      return render(Component,{section,theme,topic:'Networks',sectionStartFrame:100,evidence:[],...extra});
    };
    const revealed = html => (html.match(/data-revealed="true"/g)||[]).length;
    for (const designSystem of ['systems_blueprint','benchmark_lab','incident_dossier','editorial_magazine','clean_keynote']) {
      for (const section of [base,graph]) {
        const header = at(section,30,{designSystem,sectionIndex:2,totalSections:8,presenter:'TechHub'});
        assert(!/03\s*\/\s*08/.test(header), 'Unexpected section counter for '+designSystem);
        assert(header.includes('First'));
        if (Component === shorts.ShortsSectionVisual) assert(header.includes('TechHub'));
      }
    }
    assert.equal(revealed(at(base,4)),0);
    assert.equal(revealed(at(base,5)),1);
    const directed = {...base,narration_cues:cueSeries('key_point_index')};
    directed.narration_cues[0].action = {kind:'inspect',frame:114,word_index:1};
    assert(!at(directed,13).includes('data-gesture'));
    assert(at(directed,14).includes('data-gesture="inspect"'));
    assert.equal(at(directed,20),at(directed,20));
    assert(!at(directed,30).includes('data-gesture'));
    assert(!at(base,29).includes('Server'));
    assert.equal(revealed(at(base,30)),2);
    assert.equal(revealed(at(base,60)),3);
    const held = at(revisit,1,{continuity});
    assert(held.includes('data-continuity="held"'));
    assert.equal(revealed(held),3);
    assert(held.indexOf('Server') < held.indexOf('Cache'));
    const cut = at(added,0,{continuity:sequence[1]});
    assert.equal(revealed(cut),2);
    assert(cut.includes('Cache') && cut.includes('Server') && !cut.includes('Proxy'));
    assert(!at(added,29,{continuity:sequence[1]}).includes('Proxy'));
    assert(at(added,30,{continuity:sequence[1]}).includes('Proxy'));
    assert(!at(removed,0,{continuity:sequence[2]}).includes('data-slot="0"'));
    assert(at(graph,29).includes('data-node-id="1" data-focused="false" data-revealed="false"'));
    assert(at(graph,30).includes('data-node-id="1" data-focused="true" data-revealed="true"'));
    if (Component === shorts.ShortsSectionVisual) {
      const network = {...graph, diagram_edges:[
        {from:'0',to:'1',label:'send'}, {from:'1',to:'0',label:'return'}, {from:'0',to:'2',label:'lookup'},
      ]};
      assert(!at(network,29).includes('data-link-to'));
      const turn = at(network,30);
      assert(turn.includes('data-scene="portrait-network"'));
      assert(turn.includes('data-node-id="1" data-focused="true" data-revealed="true"'));
      assert(turn.includes('data-link-from="0" data-link-to="1"'));
      assert(turn.includes('data-link-from="1" data-link-to="0"'));
      // A later step shows its name, dimmed. Its link and highlight wait for the voice.
      assert(!turn.includes('lookup') && !turn.includes('data-link-to="2"'));
      assert(turn.includes('data-node-id="2" data-focused="false" data-revealed="false"') && turn.includes('Cache'));
      const branch = at(network,60);
      assert(branch.includes('data-link-from="0" data-link-to="2"') && branch.includes('lookup'));
      assert(!branch.includes('data-link-from="1" data-link-to="2"'));
    }
    const before = at(count,29), after = at(count,30);
    assert(!before.includes('Downloads') && !before.includes('Save the copy'));
    assert.equal((before.match(/data-count-active="true"/g)||[]).length,24);
    assert.equal((after.match(/data-count-active="true"/g)||[]).length,1);
    assert(after.includes('Downloads') && after.includes('Save the copy'));
    assert.equal(after,at(count,30));
    const comparison = {...base,visual_hint:'comparison',comparison_items:base.key_points.map(label=>({label,value:label})),
      narration_cues:cueSeries('focus_index')};
    assert.equal(revealed(at(comparison,29).split('data-insight-index')[0]),1);
  }
  names.push('spoken reveal boundaries in both formats','held objects across reorder','faithful directed flow','whole-count grid');
}

if(data.check === 'b1_b2') {
  const chainSection = {
    id: 'diag_1',
    text: 'Ingress routes work through queue workers into state.',
    section_title: 'Worker Dispatch Topology',
    visual_hint: 'diagram',
    visual_icon: 'layers',
    duration_seconds: 12,
    audio_path: '',
    diagram_asset_path: 'generated/job_90/diagrams/section_1.svg',
    diagram_nodes: [
      {id: 'ing', label: 'Ingress Proxy', tone: 'control'},
      {id: 'q', label: 'Queue Worker', tone: 'infra'},
      {id: 'db', label: 'State Store', tone: 'workload'},
    ],
    diagram_edges: [
      {from: 'ing', to: 'q', label: 'enqueue'},
      {from: 'q', to: 'db', label: 'commit'},
    ],
    beats: [
      {anchor_id: 'b1', section_id: 'diag_1', start_frame: 0, end_frame: 180, claim_ids: [],
        scene: 'diagram-reveal-node', focal_target: {active_node_id: 'q', revealed_node_ids: ['ing', 'q']},
        camera_motion: {mode: 'push-in', start_scale: 1, end_scale: 1.02}},
    ],
  };
  const plan = composition.buildDiagramPlan(chainSection);
  assert.equal(plan.nodes.length, 3);
  assert(plan.nodes[0].x < plan.nodes[1].x && plan.nodes[1].x < plan.nodes[2].x);
  frame = 30;
  const animatedHtml = render(composition.SectionVisual, {section: chainSection, theme, topic: 'Topology', sectionStartFrame: 0, evidence: []});
  assert(animatedHtml.includes('Diagram board'));
  assert(!animatedHtml.includes('<img'));
  assert(animatedHtml.includes('Focus'));
  const staticHtml = render(composition.SectionVisual, {section: {...chainSection, diagram_mode: 'static_asset'}, theme, topic: 'Topology', sectionStartFrame: 0, evidence: []});
  assert(staticHtml.includes('<img'));

  const textLines = Array.from({length: 24}, (_, i) => i >= 22 ? '}' : `  item_${i}: "value",`).join('\n');
  const endWindow = tokens.lineWindow(textLines, 23);
  assert.equal(endWindow.start, 16);
  assert.equal(endWindow.end, 24);
  assert.equal(endWindow.lines.length, 8);

  const hclSec = {id: 'code_1', text: 'Configure subnet CIDR.', section_title: 'Subnet Resource', visual_hint: 'code', visual_icon: 'code',
    duration_seconds: 10, audio_path: '', key_points: ['Stable viewport', 'High contrast'],
    code: 'resource "aws_subnet" "private" {\n  vpc_id = aws_vpc.main.id\n  cidr_block = "10.0.1.0/24"\n}'};
  const codeHtml = render(composition.SectionVisual, {section: hclSec, theme, topic: 'Infra', sectionStartFrame: 0, evidence: []});
  assert(codeHtml.includes('HCL'));
  assert(codeHtml.includes('min-height:590px'));

  const cBase = {id: 'c1', text: 'Compare retry posture.', section_title: 'Retry Strategy', visual_hint: 'concept', visual_icon: 'shield',
    duration_seconds: 9, audio_path: '', key_points: ['First bound', 'Second guard', 'Third check']};
  const layouts = [0, 1, 2].map(idx => render(composition.SectionVisual, {section: cBase, theme, topic: 'Retries', sectionStartFrame: 0, sectionIndex: idx, evidence: []}));
  assert(layouts[0].includes('data-concept-layout="split-signals"'));
  assert(layouts[1].includes('data-concept-layout="spotlight-grid"'));
  assert(layouts[2].includes('data-concept-layout="step-timeline"'));
  const overrideTheme = composition.getTheme('Any Topic', 'emerald-ops');
  assert.equal(overrideTheme.accent, '#34d399');
  assert.deepEqual(composition.getTheme('Any Topic', 'auto'), composition.getTheme('Any Topic'));
  const fullHtml = render(composition.AgentSkillsVideo, {
    title: 'Custom Brand Test',
    subtitle: 'Sub',
    presenter: 'Cloud Ops Lab',
    theme_palette: 'rose-pulse',
    sections: [cBase],
  });
  assert(fullHtml.includes('Cloud Ops Lab'));
  names.push('layered left-to-right topology', 'beat-animated diagram routing over static drawio', 'eof code window framing', 'multi-layout concept alternation', 'explicit theme_palette and presenter branding');
}
console.log(JSON.stringify({checks:names}));
