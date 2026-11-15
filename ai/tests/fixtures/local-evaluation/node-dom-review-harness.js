/** Native-like DOM/event control over the generated actual inline script; no browser claim. */
'use strict';
const fs=require('node:fs'),vm=require('node:vm'),assert=require('node:assert/strict');
const html=fs.readFileSync(process.argv[2],'utf8'),identityConflict=process.argv[3]==='identity-conflict',conflict=identityConflict||process.argv[3]==='conflict';
class Element{
 constructor(tag){this.tagName=tag.toLowerCase();this.children=[];this.attributes={};this.handlers={};this._text='';this._value=null;this.checked=false;this.disabled=false;this.selected=false;}
 append(...items){for(const item of items){item.parent=this;this.children.push(item);}}
 appendChild(item){this.append(item);return item;}
 replaceChildren(...items){this.children=[];this._text='';this._value=null;this.append(...items);}
 set textContent(value){this.children=[];this._text=String(value);}
 get textContent(){return this._text+this.children.map(x=>x.textContent).join('');}
 setAttribute(key,value){this.attributes[key]=String(value);}
 getAttribute(key){return this.attributes[key]??null;}
 set className(value){this.attributes.class=String(value);}
 get className(){return this.attributes.class||'';}
 get options(){return this.children.filter(x=>x.tagName==='option');}
 set value(value){this._value=String(value);if(this.tagName==='select')for(const option of this.options)option.selected=option.value===this._value;}
 get value(){if(this.tagName==='select'){const explicit=this.options.find(x=>x.value===this._value);return (explicit||this.options.find(x=>x.selected)||this.options[0])?.value??'';}return this._value??this.textContent;}
 set selectedIndex(index){this.value=this.options[index]?.value??'';}
 get selectedIndex(){return this.options.findIndex(x=>x.value===this.value);}
 addEventListener(type,handler){(this.handlers[type]??=[]).push(handler);}
 emit(type){for(const handler of this.handlers[type]||[])handler({type,target:this,preventDefault(){},stopPropagation(){}});}
 click(){this.emit('click');}
}
const ids=new Map();
for(const match of html.matchAll(/<([a-zA-Z][\w-]*)\b([^>]*\bid="([^"]+)"[^>]*)>/g)){const node=new Element(match[1]);node.attributes.id=match[3];node.checked=/\bchecked\b/.test(match[2]);node.disabled=/\bdisabled\b/.test(match[2]);ids.set(match[3],node);}
for(const match of html.matchAll(/<select\b[^>]*\bid="([^"]+)"[^>]*>([\s\S]*?)<\/select>/g)){const node=ids.get(match[1]);for(const option of match[2].matchAll(/<option\b([^>]*)>([\s\S]*?)<\/option>/g)){const entry=new Element('option');entry.textContent=option[2].replace(/<[^>]*>/g,'');const val=option[1].match(/value="([^"]*)"/);if(val)entry.value=val[1];entry.selected=/\bselected\b/.test(option[1]);node.append(entry);}}
const scripts=[...html.matchAll(/<script\b([^>]*)>([\s\S]*?)<\/script>/g)];assert.equal(scripts.length,2);
const data=scripts.find(s=>/application\/json/.test(s[1])),code=scripts.find(s=>!/application\/json/.test(s[1]));ids.get('evidence-data').textContent=data[2];
const network=[];
const document={getElementById(id){assert.ok(ids.has(id),'Template/script ID mismatch: '+id);return ids.get(id);},createElement:tag=>new Element(tag),createElementNS:(_ns,tag)=>new Element(tag)};
const context=vm.createContext({document,console:{log(){},error(){}},fetch(...args){network.push(args);throw Error('Unexpected fetch');},XMLHttpRequest:class{constructor(){network.push('xhr');throw Error('Unexpected XMLHttpRequest');}},WebSocket:class{constructor(){network.push('ws');throw Error('Unexpected WebSocket');}}});
vm.runInContext(code[2],context,{timeout:5000});
const $=id=>ids.get(id),walk=node=>[node,...node.children.flatMap(walk)],nodes=(tag)=>walk($('review-panels')).filter(x=>x.tagName===tag),change=(id,value)=>{$(id).value=value;$(id).emit('change');},check=(id,value)=>{$(id).checked=value;$(id).emit('change');};
assert.equal($('case-select').options.length,3);assert.match($('case-summary').textContent,/paired-cedar/);assert.match($('case-summary').textContent,/truth unavailable/);
check('arm-C',false);check('arm-oracle',false);change('review-mode','overlay');
if(conflict){assert.match($('frame-notice').textContent,/Overlay unavailable/);assert.equal(nodes('svg').length,2);change('coordinate-frame','source');assert.equal(nodes('svg').length,identityConflict?2:1);assert.match($('frame-notice').textContent,/source frame/);}
else{
 assert.equal(nodes('svg').length,1);assert.match($('review-panels').textContent,/Overlay.*A \+ B/);
 check('show-processed',false);check('show-candidates',false);change('class-filter','room');const roomCount=nodes('polygon').length;assert.equal(roomCount,4);
 change('class-filter','wall');assert.equal(nodes('polygon').length,2);check('show-objects',false);assert.equal(nodes('polygon').length,0);
 check('show-objects',true);check('show-processed',true);check('show-candidates',true);change('class-filter','all');change('coordinate-frame','source');
 assert.equal(nodes('svg')[0].getAttribute('viewBox'),'0 0 480 320');assert.match($('review-panels').textContent,/EXIF-oriented source pixels/);
 assert.ok(nodes('polygon').some(n=>n.getAttribute('points')?.startsWith('24,24 232,24')),'Source inverse transform must double authored room coordinates');
 assert.equal($('candidate-select').disabled,false);$('focus-candidate').click();assert.notEqual(nodes('svg')[0].getAttribute('viewBox'),'0 0 480 320');$('fit-view').click();assert.equal(nodes('svg')[0].getAttribute('viewBox'),'0 0 480 320');
 check('arm-A',false);assert.ok(!nodes('polygon').some(n=>n.getAttribute('points')?.startsWith('24,24 232,24')),'Hiding A must remove its authored outline');
}
$('case-select').selectedIndex=1;$('case-select').emit('change');assert.match($('case-summary').textContent,/blocked-unscaled.*blocked/);assert.equal($('coordinate-frame').options[1].disabled,true);assert.match($('frame-notice').textContent,/not been guessed|unavailable/);
$('case-select').selectedIndex=2;$('case-select').emit('change');check('arm-A',false);check('arm-B',false);check('arm-oracle',true);assert.match($('review-panels').textContent,/Scale unknown/);assert.match($('review-panels').textContent,/conversion-failed/);assert.equal($('coordinate-frame').options[1].disabled,true);assert.equal($('candidate-select').disabled,true);assert.equal($('focus-candidate').disabled,true);
change('coordinate-frame','source');assert.equal($('coordinate-frame').value,'prepared');
assert.equal(context.INDEPENDENT_INJECTED,undefined);assert.equal(network.length,0);
console.log(JSON.stringify({kind:'Node DOM/event execution of actual inline JS',realBrowser:false,conflictFallback:conflict,identityConflict,caseCount:3,sourceTransformChecked:!conflict,networkRequests:0,scriptInjectionExecuted:false}));
