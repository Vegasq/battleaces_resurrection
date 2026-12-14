'use strict';
const $ = id => document.getElementById(id);
const {layouts, reference, temple, missing, tracks} = JSON.parse($('dataset').textContent);
const canvas = $('map'), ctx = canvas.getContext('2d');
const layerNames = {bases:'Cores & expansions', workers:'Worker locations', ground:'Ground blockers',
    air:'Air blockers', diff:'Half-turn differences', grid:'Cell grid at 600%+'};
const frame = document.createElement('canvas'), raster = frame.getContext('2d');
function loadImage(source) {
    if(!source)return null;
    const img=new Image();
    img.onload=draw;
    img.src='data:image/jpeg;base64,'+source.image;
    return img;
}
const turtleImage=loadImage(reference), templeImage=loadImage(temple?.reference);
const materials=temple&&Uint8Array.from(atob(temple.materials),c=>c.charCodeAt(0));
let sourceImage, isTemple;
let m, W, H, base, cells, edits, history, future, diff, origin, drag, hover, tool, order;
let zoom, scale, offsetX, offsetY, currentPair, toastTimer, saved, beforeDrag;
// The island camera looks along -Z. Flip the display, never the stored cells.
const center = (x,z) => [W/2 + (m.island?-2:2)*x, H/2 + 2*z];
const column = x => m.island ? W-1-x : x;
const axis = i => [column(i%W), Math.floor(i/W)];
const index = (x,y) => column(x) + y*W;
function guide(x,y) {
    if(!m.island)return [.5+x*(W-1)/446,.5+y*(H-1)/446];
    const {pivot,pixelsToCells:s}=m.island;
    return [W/2+(x-pivot[0])*s,H/2+(y-pivot[1])*s];
}
const inBounds = (x,y) => x>=0 && y>=0 && x<W && y<H;
const active = id => $(id).checked;
const points = (x,y) => {
    const items = [[x,y]];
    if(order!==1) items.push([W-1-x,H-1-y]);
    if(order===4) items.push([W-1-y,x],[y,H-1-x]);
    return items;
};
function notify(text) {
    $('toast').textContent=text; $('toast').hidden=false;
    clearTimeout(toastTimer);
    toastTimer=setTimeout(()=>$('toast').hidden=true,3500);
}
function selectTool(name) {
    tool=name;
    document.querySelectorAll('#tools button').forEach(b=>{
        b.classList.toggle('active',b.textContent===name);
        b.setAttribute('aria-pressed',b.textContent===name);
    });
    canvas.style.cursor=tool==='Pan'?'grab':'crosshair';
}
function fit() {
    zoom=1; scale=Math.max(.05,Math.min((canvas.clientWidth-42)/W,(canvas.clientHeight-42)/H));
    offsetX=(canvas.clientWidth-W*scale)/2; offsetY=(canvas.clientHeight-H*scale)/2;
    draw();
}
function magnify(ratio,x=canvas.clientWidth/2,y=canvas.clientHeight/2) {
    const next=Math.min(40,Math.max(.35,zoom*ratio));
    ratio=next/zoom; zoom=next; scale*=ratio;
    offsetX=x+(offsetX-x)*ratio; offsetY=y+(offsetY-y)*ratio;
    draw();
}
function choose(key) {
    m=layouts.find(item=>item.key===key); W=m.width; H=m.height;
    isTemple=m.island?.family==='temple';
    sourceImage=isTemple?templeImage:turtleImage;
    base=Uint8Array.from(atob(m.body),c=>c.charCodeAt(0)); cells=base.slice();
    edits=new Map(); history=[]; future=[]; currentPair=0; drag=hover=origin=beforeDrag=null;
    $('point').textContent='Move over the grid';
    $('toast').hidden=true;
    frame.width=W; frame.height=H; order=2;
    $('layout').value=key; $('symmetry').value=order;
    $('symmetry').options[2].disabled=W!==H;
    $('name').value=isTemple?'TempleMap '+m.island.pair:
        m.island?'Turtle '+m.island.pair+(m.island.paired?' paired':' reference'):m.label+' study';
    $('title').textContent=m.label;
    $('dims').textContent=W+' × '+H+' cells · '+m.name.replace('.unity','');
    $('selection').textContent='Click a marker with Pan for its exported owner and world position.';
    $('experiment').hidden=key!=='1v1-test-grid'||W!==240||H!==240;
    $('turtle').hidden=!reference||$('experiment').hidden;
    $('refControls').hidden=$('turtle').hidden&&!m.island;
    $('photo').disabled=$('opacity').disabled=!sourceImage;
    $('referenceLabel').textContent=(isTemple?'TempleMap':'Turtle Rock')+' reference';
    $('guideLabel').textContent=(m.island?.points||reference?.points||[]).length+' landmarks';
    $('island').hidden=!m.island;
    for (const id of ['photo','guides','rotated','compare','routes']) $(id).checked=false;
    $('bases').checked=true;
    if(m.island){
        const {pair,paired}=m.island;
        $('guides').checked=true;
        const has=(role,even)=>layouts.some(item=>item.key===islandKey(role,even));
        $('swap').hidden=!has(reversePair(pair),paired);
        $('otherPair').hidden=!has(oppositePair(pair),paired);
        $('swap').parentElement.hidden=$('swap').hidden&&$('otherPair').hidden;
        $('variant').hidden=isTemple||!has(pair,!paired);
        $('variant').textContent=paired?'Use reference positions':'Try paired positions';
        $('placement').textContent='Player 1 · '+pair[0]+'       Player 2 · '+pair[1]+'\n'+
            (isTemple?'One expansion per side. Five shrines block ground movement.':
                paired?'Half-turn starts and expansions, wider east and west lanes.':'Positions measured from the reference image.')+
            (sourceImage?'':'\nSource image unavailable. Landmark guides are included.');
        $('selection').textContent='Large circles mark active cores. Outlined diamonds show reserve starts. Small rings mark expansions.';
    }
    $('info').textContent=m.name+'\nScene '+m.scene+'\nOriginal CRC32 '+m.checksum.toString(16).padStart(8,'0')+
        '\nLayout SHA-256\n'+m.fingerprint+'\nSource SHA-256\n'+m.source;
    $('notice').textContent=(isTemple?'TempleMap · North up · Paths, clearings and paving are open · Water, forest, walls and shrines block movement':
        m.island?'Turtle Rock · North up · Green is open ground · Dark blue blocks ground movement':
        key==='1v1-test-grid'&&tracks?'Test Grid · Native movement tested on selected routes':'Preview · World overlay uses an estimated projection')+
        (missing.length?' · Missing '+missing.join(', '):'');
    selectTool('Pan'); saved=signature(); update(); fit();
}
function signature() {return JSON.stringify([m.key,order,$('name').value,Array.from(edits)]);}
function clean() {return signature()===saved;}
function discard() {return clean()||confirm('Discard the unsaved changes in this project?');}
// Report a problem while editing, but still allow a work-in-progress save.
// Compilation independently checks connectivity against the source template.
function checkIsland(){
    const result=$('checkResult');
    result.hidden=!m.island;
    if(!m.island)return;
    const needed=new Set();
    for(const obj of m.objects){
        for(const [x,z] of [[obj.x,obj.z],...obj.workers]){
            const id=Math.floor(H/2+2*z)*W+Math.floor(W/2+2*x);
            needed.add(id);
        }
    }
    let issue='';
    if([...needed].some(i=>cells[i]!==2)){
        issue='Blocked base or worker point';
    }else{
        const todo=[needed.values().next().value],seen=new Uint8Array(cells.length);
        seen[todo[0]]=1;
        for(let head=0;head<todo.length&&needed.size;head++){
            const i=todo[head];
            needed.delete(i);
            for(const j of [i-W,i+W,i-1,i+1]){
                if(cells[j]!==2||seen[j]||(Math.abs(j-i)===1&&Math.floor(i/W)!==Math.floor(j/W)))continue;
                seen[j]=1;todo.push(j);
            }
        }
        if(needed.size)issue='Disconnected base or worker point';
    }
    result.classList.toggle('invalid',Boolean(issue));
    result.textContent=issue?issue+' · Fix before compiling.':'Base and worker cells connected';
}
function stats() {
    const entries=[['Cores',m.counts.core||0],['Expansions',m.counts.expansion||0],
        ['Worker locations',m.objects.reduce((n,o)=>n+o.workers.length,0)],
        ['Air / ground blockers',(m.counts.air||0)+' / '+(m.counts.ground||0)],
        ['Cell 0',cells.length-count2],['Cell 2',count2],['Differing pairs',diff.length]];
    $('stats').replaceChildren();
    for(const [title,val] of entries){
        const dt=document.createElement('dt'), dd=document.createElement('dd');
        dt.textContent=title; dd.textContent=val.toLocaleString('en-US'); $('stats').append(dt,dd);
    }
    $('next').disabled=!diff.length;
}
let count2=0;
function update() {
    diff=[]; count2=0;
    let changed=0;
    for(let i=0;i<cells.length;i++) {
        if(i<cells.length-1-i&&cells[i]!==cells[cells.length-1-i]) diff.push(i);
        if(cells[i]!==base[i]) changed++;
        if(cells[i]===2) count2++;
    }
    $('dirty').textContent=changed.toLocaleString()+' changed';
    $('tracks').hidden=!(tracks&&m.key==='1v1-test-grid'&&changed===240&&
        cells.every((v,i)=>{
            const k=Math.max(i,cells.length-1-i), [x,y]=axis(k);
            return v===((x>=126&&x<136&&y>=150&&y<162)?0:base[i]);
        }));
    $('undo').disabled=!history.length; $('redo').disabled=!future.length;
    $('symmetry').disabled=edits.size>0;
    checkIsland(); stats(); texture(); draw();
}
function texture() {
    const original=active('compare'), body=original?base:cells, image=raster.createImageData(W,H);
    for(let i=0;i<body.length;i++){
        const changed=body[i]!==base[i], highlight=active('diff')&&body[i]!==body[body.length-1-i];
        const color=highlight?[255,86,137]:changed?(body[i]?[83,221,205]:[186,85,51]):
            isTemple?temple.colors[materials[i]]:body[i]?(m.island?[37,106,84]:[49,97,126]):[16,35,52];
        const k=i*4; image.data[k]=color[0]; image.data[k+1]=color[1]; image.data[k+2]=color[2]; image.data[k+3]=255;
    }
    raster.putImageData(image,0,0);
}
function dot(x,y,r,color,label='',ring=false) {
    ctx.beginPath();ctx.arc(x,y,r,0,2*Math.PI);
    ctx.fillStyle=ring?'#081720':color;ctx.fill();ctx.lineWidth=ring?2:1.4;ctx.strokeStyle=ring?color:'#07121e';ctx.stroke();
    if(label){ctx.textAlign='center';ctx.textBaseline='middle';ctx.font='bold 11px Segoe UI, sans-serif';ctx.fillStyle=ring?color:'#061018';ctx.fillText(label,x,y);}
}
function draw() {
    if(!m)return;
    const ratio=window.devicePixelRatio||1;
    const cw=canvas.clientWidth,ch=canvas.clientHeight;
    if(canvas.width!==Math.round(cw*ratio)||canvas.height!==Math.round(ch*ratio)){
        canvas.width=Math.round(cw*ratio); canvas.height=Math.round(ch*ratio);
    }
    $('zoom').textContent=Math.round(zoom*100)+'%';
    ctx.setTransform(ratio,0,0,ratio,0,0);ctx.clearRect(0,0,cw,ch);ctx.imageSmoothingEnabled=false;
    ctx.save();ctx.translate(offsetX,offsetY);
    ctx.save();
    if(m.island){ctx.translate(W*scale,0);ctx.scale(-1,1);}
    ctx.drawImage(frame,0,0,W*scale,H*scale);
    ctx.restore();
    if(active('photo')&&sourceImage?.naturalWidth){
        ctx.globalAlpha=Number($('opacity').value)/100;ctx.imageSmoothingEnabled=true;
        if(m.island){
            const [left,top]=guide(-.5,-.5),side=sourceImage.naturalWidth*m.island.pixelsToCells*scale;
            ctx.drawImage(sourceImage,left*scale,top*scale,side,side);
        }else ctx.drawImage(sourceImage,0,0,W*scale,H*scale);
        ctx.globalAlpha=1;
    }
    if(active('grid')&&zoom>=6){
        ctx.beginPath();ctx.strokeStyle='#a8dbf332';ctx.lineWidth=.8;
        for(let x=1;x<W;x++){ctx.moveTo(x*scale,0);ctx.lineTo(x*scale,H*scale);}
        for(let y=1;y<H;y++){ctx.moveTo(0,y*scale);ctx.lineTo(W*scale,y*scale);}
        ctx.stroke();
    }
    ctx.lineWidth=1;ctx.strokeStyle='#57819e';ctx.strokeRect(0,0,W*scale,H*scale);
    if(!$('tracks').hidden&&active('routes')){
        for(const [key,color] of [['stock_control','#72f3ac'],['stock_travel','#f8fcff'],['patch_travel','#ffcf43']]){
            if(active('compare')&&key==='patch_travel')continue;
            ctx.strokeStyle=color;ctx.lineWidth=2.3;
            ctx.setLineDash(key==='stock_travel'?[6,5]:[]);
            for(const run of tracks[key]){
                ctx.beginPath();
                for(const [,x,z] of run){
                    const [u,v]=center(x,z);ctx.lineTo(u*scale,v*scale);
                }
                ctx.stroke();
            }
        }
        ctx.setLineDash([]);
    }
    for (const o of m.objects) {
        const [x,y]=center(o.x,o.z).map(c=>c*scale);
        const color=['#6fe4ff','#ff8d7c','#90ec9c','#ffc964'][o.owner%4];
        if(active('workers')) for(const p of o.workers) {
            const [wx,wy]=center(...p).map(c=>c*scale);
            dot(wx,wy,Math.min(4,Math.max(1.5,scale*.48)),color);
        }
        if(o.kind==='core'&&active('bases'))dot(x,y,11,color,m.island?m.island.pair[o.owner]:String(o.owner+1));
        if(o.kind==='expansion'&&active('bases'))dot(x,y,6,color,'',true);
        if((o.kind==='ground'||o.kind==='air')&&active(o.kind))
            dot(x,y,8,o.kind==='ground'?'#ffe372':'#ca97ff',o.kind==='ground'?'G':'A');
    }
    const pointsOnMap=m.island?.points||reference?.points;
    const startColors=isTemple?['#65ffff','#dd88ff','#ff7d6a','#7caaff']:['#ff7d6a','#7caaff','#65ffff','#dd88ff'];
    const landmarkStart=isTemple?16:14;
    if(active('guides')&&pointsOnMap) pointsOnMap.forEach(([name,x,y],i)=>{
        const color=startColors[i]||(i>=landmarkStart?'#f5f4ec':'#ffda5b');
        const [u,v]=guide(x,y).map(n=>n*scale);
        if(m.island){
            const letter='ABCD'[i<4?i:i-10];
            if(active('bases')&&(i<4||(i>=10&&i<14))&&m.island.pair.includes(letter)){
                if(m.island.paired){
                    ctx.strokeStyle='#fff7b7';ctx.lineWidth=1;ctx.beginPath();
                    ctx.arc(u,v,i<4?15:9,0,Math.PI*2);ctx.stroke();
                }
                return;
            }
            if(i<4){
                ctx.save();ctx.translate(u,v);ctx.rotate(Math.PI/4);ctx.lineWidth=2;
                ctx.strokeStyle=color;ctx.strokeRect(-9,-9,18,18);ctx.restore();
                ctx.textAlign='center';ctx.textBaseline='middle';ctx.fillStyle='#fff';ctx.fillText(letter,u,v);
            }else dot(u,v,i>=landmarkStart?5:3,color,'',i<landmarkStart);
        }else dot(u,v,i<4?11:6,color,i<4?name[0]:'');
    });
    if(active('rotated')&&pointsOnMap){
        const [cx,cy]=m.island?.pivot||[228.5,229.5];
        for(const [,x,y] of pointsOnMap.slice(0,4)){
            const [u,v]=guide(2*cx-x,2*cy-y).map(n=>n*scale);
            ctx.strokeStyle='#fff';ctx.lineWidth=2;ctx.beginPath();ctx.arc(u,v,14,0,2*Math.PI);ctx.stroke();
        }
    }
    if(hover){
        const [x,y]=hover;
        ctx.strokeStyle='#fff3ac';ctx.lineWidth=1.8;
        const r=tool==='Brush'||tool==='Restore'?+($('size').value-1)/2:0;
        for(const [px,py] of points(x,y))ctx.strokeRect((px-r)*scale,(py-r)*scale,(1+2*r)*scale,(1+2*r)*scale);
        if(drag&&drag.mode==='Rectangle'&&origin) {
            ctx.strokeRect(Math.min(origin[0],x)*scale,Math.min(origin[1],y)*scale,
                (Math.abs(origin[0]-x)+1)*scale,(Math.abs(origin[1]-y)+1)*scale);
        }
        const i=index(x,y);
        $('point').textContent='X '+column(x)+'   Y '+y+'   ·   Cell '+(active('compare')?base[i]:cells[i])+'   ↔   '+(active('compare')?base:cells)[cells.length-1-i];
    }
    ctx.restore();
}
function inspect(x,y) {
    const i=index(x,y);
    const nearby=m.objects.map(o=>[o,Math.hypot(...center(o.x,o.z).map((n,j)=>n-[x+.5,y+.5][j]))])
        .sort((a,b)=>a[1]-b[1])[0];
    let note='Cell '+column(x)+', '+y+'  ·  '+cells[i]+'\nHalf turn '+(W-1-column(x))+', '+(H-1-y)+'  ·  '+cells[cells.length-1-i];
    if(nearby&&nearby[1]*scale<15){
        const o=nearby[0];
        note+='\n'+o.kind.toUpperCase()+' · Army '+(o.owner+1)+'\nWorld X '+o.x.toFixed(2)+' / Z '+o.z.toFixed(2);
        if(o.order!=null)note+='\nExpansion order '+o.order;
        if(o.workers.length)note+='\n'+o.workers.length+' worker points';
    }
    $('selection').textContent=note;
}

// Store one canonical source cell for every linked orbit. Erasing restores
// each partner's own original value, including any original asymmetry.
function paint(x,y,value) {
    if(x<1||y<1||x>=W-1||y>=H-1)return;
    const members=points(x,y).map(([px,py])=>index(px,py)), key=Math.min(...members);
    if(value===null||members.every(i=>base[i]===value))edits.delete(key);
    else edits.set(key,value);
    for(const i of members)cells[i]=value===null?base[i]:value;
}
function paintBrush(x,y) {
    const r=(Number($('size').value)-1)/2;
    for(let j=y-r;j<=y+r;j++)for(let i=x-r;i<=x+r;i++)paint(i,j,drag.value);
}
function segment(a,b,fn) {
    const dx=b[0]-a[0],dy=b[1]-a[1],n=Math.max(1,Math.abs(dx),Math.abs(dy));
    for(let i=0;i<=n;i++)fn(Math.round(a[0]+i*dx/n),Math.round(a[1]+i*dy/n));
}
function fill(x,y,value) {
    const visited=new Uint8Array(cells.length), snapshot=cells.slice();
    const stack=[index(x,y)], old=snapshot[stack[0]];
    if(old===value)return;
    while(stack.length){
        const i=stack.pop();
        if(visited[i]||snapshot[i]!==old)continue;
        visited[i]=1;
        const [u,v]=axis(i);
        if(u===0||v===0||u===W-1||v===H-1)continue;
        paint(u,v,value);
        stack.push(i-1,i+1,i-W,i+W);
    }
}
function record() {
    const change=[];
    for(const [k,v] of beforeDrag)if(edits.get(k)!==v)change.push([k,v,edits.get(k)]);
    for(const [k,v] of edits)if(!beforeDrag.has(k))change.push([k,undefined,v]);
    if(change.length){
        history.push(change);future=[];
        if(history.length>60)history.shift();
    }
    beforeDrag=null;update();
}
function step(from,to,direction) {
    if(!from.length||drag)return;
    const change=from.pop();
    for(const row of change)paint(...axis(row[0]),row[direction]??null);
    to.push(change);update();
}
function pointer(event) {
    const rect=canvas.getBoundingClientRect();
    const x=event.clientX-rect.left, y=event.clientY-rect.top;
    return [x,y,Math.floor((x-offsetX)/scale),Math.floor((y-offsetY)/scale)];
}
canvas.oncontextmenu=e=>e.preventDefault();
canvas.onwheel=e=>{
    e.preventDefault();const [x,y]=pointer(e);magnify(e.deltaY<0?1.2:1/1.2,x,y);
};
canvas.onpointerdown=e=>{
    if(drag)return;
    const [mx,my,x,y]=pointer(e), mode=e.button||active('compare')?'Pan':tool;
    if(mode!=='Pan'&&!inBounds(x,y))return;
    canvas.setPointerCapture(e.pointerId);
    drag={mode,mx,my,x,y,value:e.shiftKey||mode==='Restore'?null:+$('value').value};
    origin=[x,y];
    if(mode==='Pan'){
        if(inBounds(x,y))inspect(x,y);
    }else{
        beforeDrag=new Map(edits);
        if(mode==='Brush'||mode==='Restore')paintBrush(x,y);
        if(mode==='Fill')fill(x,y,drag.value);
        texture();draw();
    }
};
canvas.onpointermove=e=>{
    const [mx,my,x,y]=pointer(e);hover=inBounds(x,y)?[x,y]:null;
    if(drag){
        if(drag.mode==='Pan'){offsetX+=mx-drag.mx;offsetY+=my-drag.my;}
        else if(hover&&(drag.mode==='Brush'||drag.mode==='Restore')){
            segment([drag.x,drag.y],hover,paintBrush);texture();
        }
        Object.assign(drag,{mx,my});
        if(hover)Object.assign(drag,{x,y});
    }
    draw();
};
canvas.onpointerup=e=>{
    if(!drag)return;
    const [,,x,y]=pointer(e),end=inBounds(x,y)?[x,y]:[drag.x,drag.y];
    if(drag.mode==='Line')segment(origin,end,(a,b)=>paint(a,b,drag.value));
    if(drag.mode==='Rectangle'){
        for(let j=Math.min(origin[1],end[1]);j<=Math.max(origin[1],end[1]);j++)
            for(let i=Math.min(origin[0],end[0]);i<=Math.max(origin[0],end[0]);i++)paint(i,j,drag.value);
    }
    if(beforeDrag)record();
    drag=null;origin=null;draw();
};
canvas.onpointercancel=()=>{if(beforeDrag)record();drag=origin=hover=null;draw();};
canvas.onpointerleave=()=>{if(!drag){hover=null;draw();}};
function project() {
    const name=$('name').value.trim();
    if(!name||[...name].length>64||/[\p{Cc}\p{Cs}]/u.test(name))throw Error('Enter a project name with 1–64 characters.');
    const runs=[];
    for(const [i,v] of Array.from(edits).sort((a,b)=>a[0]-b[0])){
        const last=runs.at(-1);
        if(last&&last[0]+last[1]===i&&last[2]===v&&i%W!==0)last[1]++;
        else runs.push([i,1,v]);
    }
    return {version:1,name,fingerprint:m.fingerprint,width:W,height:H,order,runs};
}
function save() {
    try{
        const obj=project(),data=new Blob([JSON.stringify(obj)],{type:'application/json'});
        if(data.size>2097152)throw Error('Project exceeds 2 MiB.');
        const a=document.createElement('a');a.href=URL.createObjectURL(data);
        a.download=obj.name.replace(/[^a-zA-Z0-9_-]+/g,'-')+'.json';a.click();
        setTimeout(()=>URL.revokeObjectURL(a.href),30000);
        saved=signature();notify('Project downloaded. Your templates are unchanged.');
    }catch(error){notify(error.message);}
}
async function open(file) {
    if(!file)return;
    try {
        if(file.size>2097152)throw Error('Project exceeds 2 MiB.');
        const raw=new TextDecoder('utf-8',{fatal:true}).decode(await file.arrayBuffer());
        const p=JSON.parse(raw);
        // A project contains one flat object and arrays of integers. Check
        // duplicate fields before trusting JSON.parse's last-key-wins result.
        const structure=raw.replace(/"(?:[^"\\]|\\.)*"/g,'""');
        if((structure.match(/""\s*:/g)||[]).length!==7 || /[.eE]/.test(structure))
            throw Error('Expected seven unique project fields and integer coordinates.');
        const target=layouts.find(o=>o.fingerprint===p.fingerprint);
        if(!target)throw Error('No matching template. Check the source build.');
        if(Object.keys(p).sort().join(',')!=='fingerprint,height,name,order,runs,version,width'||p.version!==1||
            p.width!==target.width||p.height!==target.height||![1,2,4].includes(p.order)||
            (p.order===4&&p.width!==p.height)||!Array.isArray(p.runs)||
            typeof p.name!=='string'||p.name!==p.name.trim()||p.name.length<1||[...p.name].length>64||
            /[\p{Cc}\p{Cs}]/u.test(p.name))throw Error('Invalid project header.');
        const w=p.width,h=p.height,n=w*h;
        let end=0;
        for(const run of p.runs){
            if(!Array.isArray(run)||run.length!==3||!run.every(Number.isSafeInteger))throw Error('Invalid edit.');
            const [i,len,v]=run;
            if(i<end||len<=0||i+len>n||i%w+len>w||![0,2].includes(v))throw Error('Invalid run bounds.');
            end=i+len;
            for(let k=i;k<end;k++){
                const x=k%w,y=Math.floor(k/w);
                if(!x||!y||x===w-1||y===h-1||(p.order>1&&k>n-1-k)||
                   (p.order===4&&k>Math.min(x*w+w-1-y,(h-1-x)*w+y)))throw Error('Invalid linked edit.');
            }
        }
        if(!discard())return;
        choose(target.key);order=p.order;$('symmetry').value=order;$('name').value=p.name;
        for(const [i,len,v] of p.runs)for(let k=i;k<i+len;k++)paint(...axis(k),v);
        update();saved=signature();notify('Project opened');
    }catch(error){notify(error.message);}
}
for(const layout of layouts){
    const island=layout.island;
    const label=island?.family==='turtle'?layout.label.replace('Turtle Rock','Turtle'):layout.label;
    $('layout').add(new Option(label,layout.key));
}
for(const name of ['Pan','Brush','Restore','Line','Rectangle','Fill']){
    const b=document.createElement('button');b.textContent=name;b.onclick=()=>selectTool(name);$('tools').append(b);
}
for(const [id,text] of Object.entries(layerNames)){
    const label=document.createElement('label'), box=document.createElement('input');
    box.type='checkbox';box.id=id;box.checked=!['diff','workers'].includes(id);
    box.onchange=()=>{texture();draw();};label.append(box,text);$('layers').append(label);
}
$('layout').onchange=e=>{if(discard())choose(e.target.value);else e.target.value=m.key;};
function reversePair(pair){return [...pair].reverse().join('');}
function oppositePair(pair){return ({AC:'BD',CA:'DB',BD:'AC',DB:'CA'})[pair];}
function islandKey(pair,paired){return m.island.family+(paired?'-even-':'-')+pair.toLowerCase();}
function switchIsland(pair,paired){
    const key=islandKey(pair,paired);
    if(layouts.some(item=>item.key===key)&&discard())choose(key);
}
$('swap').onclick=()=>switchIsland(reversePair(m.island.pair),m.island.paired);
$('otherPair').onclick=()=>switchIsland(oppositePair(m.island.pair),m.island.paired);
$('variant').onclick=()=>switchIsland(m.island.pair,!m.island.paired);
$('symmetry').onchange=()=>{if(edits.size)return;order=+$('symmetry').value;history=[];future=[];update();};
$('redo').onclick=()=>step(future,history,2);
$('undo').onclick=()=>step(history,future,1);
$('zoom').onclick=$('fit').onclick=fit;
$('plus').onclick=()=>magnify(1.4); $('minus').onclick=()=>magnify(1/1.4);
$('compare').onchange=()=>{texture();draw();};
$('next').onclick=()=>{
    if(!diff.length)return;
    $('diff').checked=true;texture();
    const [x,y]=axis(diff[currentPair++%diff.length]);
    magnify(8/zoom);offsetX=canvas.clientWidth/2-(x+.5)*scale;offsetY=canvas.clientHeight/2-(y+.5)*scale;
    hover=[x,y];inspect(x,y);draw();
};
$('save').onclick=save;
$('open').onclick=()=>$('file').click();
$('file').onchange=e=>{open(e.target.files[0]);e.target.value='';};
for(const key of ['photo','guides','rotated','opacity','routes'])$(key).oninput=draw;
$('sample').onclick=()=>{
    if(!discard())return;
    choose('1v1-test-grid');beforeDrag=new Map(edits);
    for(let y=150;y<162;y++)for(let x=126;x<136;x++)paint(x,y,0);
    $('routes').checked=Boolean(tracks);
    $('name').value='Test Grid paired obstacles';record();
    notify('Two 10 × 12 obstacles. Undo to return to the original.');
};
$('turtle').onclick=()=>{
    $('routes').checked=false;
    $('photo').checked=$('guides').checked=true;
    $('bases').checked=$('workers').checked=false;fit();
    $('selection').textContent='Turtle Rock (Battle Aces)\nA pairs with C, B with D. Rotate the start guides to see the projected positions as white rings. The reference leaves terrain unchanged.';
};
window.addEventListener('beforeunload',e=>{if(!clean()){e.preventDefault();e.returnValue='';}});
window.addEventListener('keydown',e=>{
    if(['INPUT','SELECT'].includes(e.target.tagName))return;
    if(e.ctrlKey&&e.key==='z'){e.preventDefault();$('undo').click();}
    else if(e.ctrlKey&&e.key==='y'){e.preventDefault();$('redo').click();}
    else if(e.ctrlKey&&e.key==='s'){e.preventDefault();save();}
    else if(e.key==='f')fit();
});
choose(layouts.find(o=>o.key==='temple-ac')?.key||layouts.find(o=>o.key==='turtle-ac')?.key||layouts[0].key);
new ResizeObserver(fit).observe($('viewport'));
