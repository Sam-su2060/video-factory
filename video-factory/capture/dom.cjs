// Serialized as a constant trusted function via CDP. Excerpts are arguments,
// never JavaScript source. No page scripts, DOM rewriting or wall bypass.
function locateExactExcerpt(excerpt) {
  const normalize = value => value.replace(/[ \t\r\n\f\v\u00a0]+/g, ' ').trim();
  const body = document.body;
  const fail = error => ({status:'blocked',error});
  if (!body) return fail('empty_document');
  const visible = body.innerText || '';
  if (/verify you are human|captcha|accept all cookies|cookie consent|access denied|sign in to continue|subscribe to continue/i.test(visible)) return fail('wall_or_challenge');
  if (/[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}|\b(?:sk-|ghp_)[A-Za-z0-9_-]{20,}/.test(visible)) return fail('incidental_sensitive_text');
  if (document.querySelector('iframe,object,embed,base,form,input[type="password"],meta[http-equiv="refresh" i]')) return fail('active_embedding_or_navigation');
  if (Array.from(document.querySelectorAll('link[rel="stylesheet"]')).some(link=>!link.sheet)) return fail('missing_styles_or_fonts');
  if (Array.from(document.fonts).some(font=>font.status!=='loaded')) return fail('missing_styles_or_fonts');
  // Offline capture must not silently substitute failed CSS resources, including
  // backgrounds/imports that do not appear in document.images/document.fonts.
  try {
    if (Array.from(document.styleSheets).some(sheet=>Array.from(sheet.cssRules).some(rule=>/url\s*\(|@import\b/i.test(rule.cssText)))) return fail('unresolved_css_resource');
  } catch {return fail('missing_styles_or_fonts');}
  if (Array.from(document.images).some(image=>!image.complete || !image.naturalWidth)) return fail('missing_image');
  if (document.getAnimations().some(animation=>animation.playState==='running')) return fail('dynamic_layout');
  const root = document.querySelector('main') || body;
  const walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT | NodeFilter.SHOW_ELEMENT);
  let text='', positions=[], previousBlock=null, lastText=null, count=0;
  const isVisible = element => {
    for(let e=element;e;e=e.parentElement) {
      const style=getComputedStyle(e);
      if(style.display==='none' || style.visibility!=='visible' || Number(style.opacity)<.95 || style.contentVisibility==='hidden') return false;
    }
    return element.getClientRects().length>0;
  };
  const blockFor = element => {
    for(let e=element;e && e!==root;e=e.parentElement) {
      if(['block','list-item','table-cell','table-row','flex','grid'].includes(getComputedStyle(e).display)) return e;
    }
    return root;
  };
  const space = position => {
    if(text && !text.endsWith(' ')) {text+=' ';positions.push(position);}
  };
  let node;
  while((node=walker.nextNode())) {
    if(++count>20000 || text.length>100000) return fail('dom_size_limit');
    if(node.nodeType===Node.ELEMENT_NODE) {
      if(node.tagName==='BR' && lastText) space({node:lastText,offset:Math.max(0,lastText.data.length-1)});
      continue;
    }
    const parent=node.parentElement;
    if(!parent || parent.closest('script,style,noscript,template') || !isVisible(parent)) continue;
    const block=blockFor(parent);
    if(previousBlock && previousBlock!==block) space({node,offset:0});
    previousBlock=block; lastText=node;
    for(let i=0;i<node.data.length;i++) {
      if(/[ \t\r\n\f\v\u00a0]/.test(node.data[i])) space({node,offset:i});
      else {text+=node.data[i];positions.push({node,offset:i});}
    }
  }
  const needle=normalize(excerpt);
  const start=text.indexOf(needle);
  if(start<0) return fail('excerpt_not_found');
  if(text.indexOf(needle,start+1)>=0) return fail('ambiguous_excerpt');
  const first=positions[start], last=positions[start+needle.length-1];
  const range=document.createRange();
  range.setStart(first.node,first.offset); range.setEnd(last.node,last.offset+1);
  if(normalize(range.toString())!==needle) return fail('excerpt_contains_hidden_or_changed_text');
  first.node.parentElement.scrollIntoView({block:'center',inline:'nearest',behavior:'instant'});
  const bounds=range.getBoundingClientRect();
  const width=window.innerWidth, height=window.innerHeight;
  if(bounds.width<=0 || bounds.height<=0 || bounds.left<0 || bounds.top<0 || bounds.right>width || bounds.bottom>height) return fail('excerpt_outside_viewport');
  const crop={x:Math.floor(Math.max(0,bounds.left-24)+scrollX),y:Math.floor(Math.max(0,bounds.top-24)+scrollY),
    width:Math.ceil(Math.min(width,bounds.right+24)-Math.max(0,bounds.left-24)),
    height:Math.ceil(Math.min(height,bounds.bottom+24)-Math.max(0,bounds.top-24))};
  const rects=[];
  for(const rect of range.getClientRects()) {
    if(rect.width<=0 || rect.height<=0) continue;
    const element=document.elementFromPoint(rect.left+rect.width/2,rect.top+rect.height/2);
    if(!element || !range.intersectsNode(element)) return fail('excerpt_occluded');
    const value={x:(rect.left+scrollX-crop.x)*2,y:(rect.top+scrollY-crop.y)*2,width:rect.width*2,height:rect.height*2};
    if(!rects.some(r=>Object.keys(value).every(key=>Math.abs(r[key]-value[key])<.1))) rects.push(value);
  }
  if(!rects.length || rects.length>64) return fail('excerpt_too_fragmented');
  return {status:'matched',match_text:needle,match_count:1,crop_css:crop,rects_pixels:rects,
    scroll_offset:{x:scrollX,y:scrollY},root_selector:root===body?'body':'main'};
}
module.exports={locateExactExcerpt};
