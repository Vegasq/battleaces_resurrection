'use strict';
const $ = id => document.getElementById(id);
const {layouts, imports=[], reference, temple, missing, tracks, terrain} = JSON.parse($('dataset').textContent);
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
const projectSources=[...layouts,...imports];
const turtleImage=loadImage(reference), templeImage=loadImage(temple?.reference);
const materials=temple&&Uint8Array.from(atob(temple.materials),c=>c.charCodeAt(0));
let sourceImage, isTemple;
let m, W, H, base, cells, original, surface, history, future, diff, origin, drag, hover, tool, order;
let zoom, scale, offsetX, offsetY, currentPair, toastTimer, saved, beforeDrag;
// The island camera looks along -Z. Flip the display, never the stored cells.
let material=1, round=true, walking=false, problem=-1, stamp, bitmap;
const passability=terrain.map(t=>t[1]);
const labelOf=id=>terrain[id][0];
const walk=id=>passability[id]===2;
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
const tools={
    Brush:['M14 11 20 3l1 2-7 10-4-4z M10 12c-6-1-3 6-8 8 7 2 12-1 11-5', 'Drag to paint. Hold Shift to restore the original terrain.'],
    Line:['M6 18 18 6 M3 17h4v4H3z M17 3h4v4h-4z','Drag between two points to paint a straight strip.'],
    Box:['M3 5h18v14H3z','Drag from one corner to another to fill a rectangle.'],
    Fill:['M4 3l10 10 M9 4l10 10-7 7H8l-6-6z M20 17q-4 5 0 5t0-5','Click to replace a connected patch of the same terrain.'],
    Restore:['M2 14 13 3l8 8-10 10H9z M7 9l8 8 M10 21h12','Drag to bring back the starting terrain.'],
    Pick:['M4 16 14 6l4 4L8 20l-5 1z M12 4l8 8 M16 6l4-4 2 2-4 4','Click a spot on the map to use its terrain as your brush.'],
    Pan:['M3 12h18 M12 3v18 M9 6l3-3 3 3 M9 18l3 3 3-3 M6 9l-3 3 3 3 M18 9l3 3-3 3','Drag to move the map. Select a tile to start painting.']
};
function selectTool(name) {
    tool=name;
    for(const button of $('tools').children)button.setAttribute('aria-pressed',button.dataset.tool===name);
    canvas.style.cursor=tool==='Pan'?'grab':tool==='Pick'?'copy':'crosshair';
    $('toolHint').textContent=tools[tool][1];
    const disabled=!['Brush','Restore','Line'].includes(tool);
    for(const id of ['size','round','square'])$(id).disabled=disabled;
    if(active('compare')&&name!=='Pan')showOriginal(false);
}
function collection(extra){
    $('palette').classList.toggle('temple',extra);
    $('basicBrushes').setAttribute('aria-pressed',!extra);
    $('templeBrushes').setAttribute('aria-pressed',extra);
    for(const tile of $('palette').children)tile.hidden=(+tile.dataset.id>=11)!==extra;
}
function selectMaterial(id, pick=false) {
    material=id;
    collection(id>=11);
    for(const tile of $('palette').children)tile.setAttribute('aria-pressed',Number(tile.dataset.id)===id);
    $('material').textContent=labelOf(id);
    $('pass').textContent=walk(id)?'Walkable':'Blocks ground';
    $('pass').classList.toggle('blocked',!walk(id));
    selectTool(!pick&&['Line','Box','Fill'].includes(tool)?tool:'Brush');
    if([3,11,14].includes(id))$('toolHint').textContent='Paint one patch per '+(id===14?'pillar':id===3?'shrine':'temple')+'. Leave a gap between patches.';
    if(walking)setView(false);
}
function setView(value) {
    walking=value;
    $('scenery').setAttribute('aria-pressed',!value);
    $('movement').setAttribute('aria-pressed',value);
    $('legend').hidden=!value;
    $('viewHint').textContent=value?(m.practice?'Try Deck samples 3 × 3 cells at a time. The outer 20 cells stay blocked.':'Ground units can cross the green areas.'):
        'Switch to Movement to see where ground units can go.';
    texture();draw();
}
function showOriginal(value) {
    $('compare').checked=value;$('resume').hidden=!value;
    texture();draw();
}
function sizeHint(){
    const n=+$('size').value;
    $('diameter').textContent=n+(n===1?' cell':' cells');
}
function linkedHint(){
    $('linked').textContent=({1:'Only the spot under your brush changes.',2:'Each stroke repeats on the opposite side.',4:'Each stroke repeats in all four quarters.'})[order]+
        (m.practice&&order!==1?' Bases mirror across the center.':'')+
        ($('symmetry').options[2].disabled?' Four sides needs a square map.':'');
}
function fit() {
    zoom=1; scale=Math.max(.05,Math.min((canvas.clientWidth-42)/(draft?.width||W),(canvas.clientHeight-42)/(draft?.height||H)));
    offsetX=(canvas.clientWidth-W*scale)/2; offsetY=(canvas.clientHeight-H*scale)/2;
    draw();
}
function magnify(ratio,x=canvas.clientWidth/2,y=canvas.clientHeight/2) {
    const next=Math.min(40,Math.max(.35,zoom*ratio));
    ratio=next/zoom; zoom=next; scale*=ratio;
    offsetX=x+(offsetX-x)*ratio; offsetY=y+(offsetY-y)*ratio;
    draw();
}
function choose(key,value=null) {
    if(desktop)selectFile(null);
    resetTracing(value);
    const blank=$('layout').querySelector('[value=blank]');
    if(blank)blank.textContent='Blank grid';
    m=projectSources.find(item=>item.key===key); W=m.width; H=m.height;
    isTemple=m.island?.family==='temple';
    sourceImage=isTemple?templeImage:turtleImage;
    base=Uint8Array.from(atob(m.body),c=>c.charCodeAt(0)); cells=base.slice();
    original=isTemple?materials:base.map(v=>v===2?10:9);
    if(draft){
        original.fill(0);
        for(let y=draft.y;y<draft.bottom;y++)original.fill(6,y*W+draft.x,y*W+draft.right);
    }
    surface=original.slice(); history=[]; future=[]; currentPair=0; drag=hover=origin=beforeDrag=null;
    $('point').textContent='Move over the grid';
    $('toast').hidden=true;
    frame.width=W*pixels;frame.height=H*pixels;
    bitmap=raster.createImageData(frame.width,frame.height);stamp=new Int16Array(W*H).fill(-1); order=2;
    $('layout').value=key; $('symmetry').value=order;
    $('symmetry').options[2].disabled=draft?draft.width!==draft.height:W!==H;
    $('name').value=key==='blank'?'My map':isTemple?'TempleMap '+m.island.pair:
        m.island?'Turtle '+m.island.pair+(m.island.paired?' paired':' reference'):m.label+' study';
    $('title').textContent=m.label;
    $('dims').textContent=W+' × '+H+' cells · '+m.name.replace('.unity','');
    $('selection').textContent='Click a marker with Pan for its exported owner and world position.';
    $('experiment').hidden=key!=='1v1-test-grid'||W!==240||H!==240;
    $('turtle').hidden=!reference||$('experiment').hidden;
    $('refControls').hidden=key==='blank'||($('turtle').hidden&&!m.island);
    $('photo').parentElement.hidden=$('opacity').hidden=document.querySelector('label[for=opacity]').hidden=!sourceImage;
    $('photo').disabled=$('opacity').disabled=!sourceImage;
    $('referenceLabel').textContent=(isTemple?'TempleMap':'Turtle Rock')+' reference';
    $('guideLabel').textContent=(m.island?.points||reference?.points||[]).length+' landmarks';
    $('island').hidden=!m.island;
    for (const id of ['photo','guides','rotated','compare','routes']) $(id).checked=false;
    $('bases').checked=true;
    if(m.island){
        const {pair,paired}=m.island;
        $('guides').checked=false;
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
    $('notice').textContent=key==='blank'?'Fill the blank grid with grass or choose New map to set a size.':(isTemple?'TempleMap · North up · Paths, clearings and paving are open · Water, forest, walls and shrines block movement':
        m.island?'Turtle Rock · North up · Green is open ground · Dark blue blocks ground movement':
        key==='1v1-test-grid'&&tracks?'Test Grid · Native movement tested on selected routes':'Preview · World overlay uses an estimated projection')+
        (missing.length?' · Missing '+missing.join(', '):'');
    if(key==='blank'||imports.includes(m)){
        $('placement').textContent='Use Spawns to move the starting bases and worker fields.';
        $('refControls').hidden=true;
        if(key!=='blank')$('notice').textContent='Imported project · Your terrain and starting positions are preserved.';
    }
    $('playCopy').hidden=!m.practice;
    $('practiceHelp').hidden=$('baseHelp').hidden=!m.practice;
    $('resume').hidden=true;
    resetSites();
    selectTool('Brush');selectMaterial(material);
    linkedHint();sizeHint();remember();update();fit();setView(false);
}
function remember(){saved={name:$('name').value,order,reference:imageSettings(),...snapshotEdit()};}
function clean(){return !!saved&&order===saved.order&&saved.name===$('name').value&&
    imageSettings().every((v,i)=>v===saved.reference[i])&&unchanged(saved);}
function status(){
    const dirty=!clean();
    $('dirty').textContent=dirty?'Unsaved changes':draft&&!documentFile?'Ready to edit':
        sitesChanged()||surface.some((v,i)=>v!==original[i])?'Project saved':'Original layout';
    $('dirty').classList.toggle('unsaved',dirty);
}
function discard() {return clean()||confirm('Discard the unsaved changes in this project?');}
// Report a problem while editing, but still allow a work-in-progress save.
// Compilation independently checks connectivity against the source template.
function checkIsland(){
    const result=$('checkResult');
    $('route').hidden=!m.island;
    problem=-1;
    if(!m.island)return;
    const needed=new Set();
    const list=objects();
    const conflict=sitesChanged()&&placementConflict(list);
    for(const obj of list){
        for(const [x,z] of [[obj.x,obj.z],...obj.workers]){
            const id=Math.floor(H/2+2*z)*W+Math.floor(W/2+2*x);
            needed.add(id);
        }
    }
    let issue='';
    const blocked=[...needed].find(i=>cells[i]!==2);
    if(conflict){
        const [{x,z},why]=conflict;
        problem=Math.floor(H/2+2*z)*W+Math.floor(W/2+2*x);issue=why;
    }else if(blocked!==undefined){
        problem=blocked;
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
        if(needed.size){problem=needed.values().next().value;issue='No route to a base or worker';}
    }
    if(m.practice&&!issue){
        let edges=0;
        for(let i=W;i<cells.length;i++)edges+=Number(cells[i]!==cells[i-W])+Number(cells[i]!==cells[i-1]);
        if(edges>12000)issue='Too many short edges. Simplify the terrain with a larger brush.';
    }
    $('locate').hidden=problem<0;
    $('test').disabled=Boolean(issue);
    $('testHint').textContent=conflict?'Use Spawns to move or rotate the highlighted field.':issue?
        problem<0?'Simplify the layout to save for Try Deck.':(m.key==='blank'&&count2===0?'First fill the grid with grass, then add terrain.':'Reconnect bases and workers or undo your last stroke to save a playable map.'):
        draft?'Exports a playable copy. Save the project separately to keep your reference image.':
        desktop?'Saves directly to Maps. Choose it in Edit Deck above Try Deck.':
        'Save the .bamap file in Documents / Battle Aces / Maps. Find it above Try Deck in Edit Deck.';
    result.classList.toggle('invalid',Boolean(issue));
    result.textContent=issue||'Bases and workers connected';
}
function stats() {
    const entries=[['Cores',m.counts.core||0],['Expansions',m.practice?sites.length-2:m.counts.expansion||0],
        ['Worker locations',objects().reduce((n,o)=>n+o.workers.length,0)],
        ['Air / ground blockers',(m.counts.air||0)+' / '+(m.counts.ground||0)],
        ['Blocked',cells.length-count2],['Walkable',count2],['Differing pairs',diff.length]];
    $('stats').replaceChildren();
    for(const [title,val] of entries){
        const dt=document.createElement('dt'), dd=document.createElement('dd');
        dt.textContent=title; dd.textContent=val.toLocaleString('en-US'); $('stats').append(dt,dd);
    }
    $('next').disabled=!diff.length;
}
let count2=0;
function update() {
    refreshCells();diff=[]; count2=0;
    let changed=0;
    for(let i=0;i<cells.length;i++) {
        if(i<cells.length-1-i&&cells[i]!==cells[cells.length-1-i]) diff.push(i);
        if(cells[i]!==base[i]) changed++;
        if(cells[i]===2) count2++;
    }
    status();$('meadow').hidden=!!draft||m.key!=='blank'||surface.some((v,i)=>v!==original[i]);
    $('tracks').hidden=!(tracks&&m.key==='1v1-test-grid'&&changed===240&&
        cells.every((v,i)=>{
            const k=Math.max(i,cells.length-1-i), [x,y]=axis(k);
            return v===((x>=126&&x<136&&y>=150&&y<162)?0:base[i]);
        }));
    $('undo').disabled=!history.length; $('redo').disabled=!future.length;
    linkedHint();
    checkIsland(); stats(); refreshSites(); texture(); draw();
}
// The installed preview and native reader use the same 3-cell blocks.
// Keep raw material edges in the project, including edits near the guard.
function movementAt(grid,i){
    if(m.practice){
        const x=i%W,y=Math.floor(i/W);
        if(x<20||x>=428||y<20||y>=428)return 0;
        i=(Math.floor((y-2)/3)*3+3)*W+Math.floor((x-2)/3)*3+3;
    }
    return passability[grid[i]];
}
function refreshCells(){
    for(let i=0;i<cells.length;i++)cells[i]=movementAt(surface,i);
}
function texture(){
    const grid=active('compare')?original:surface;
    const diffMode=active('diff'),data=new Uint32Array(bitmap.data.buffer);
    let left=W,top=H,right=-1,bottom=-1;
    for(let i=0;i<grid.length;i++){
        let id=grid[i];
        if(walking||diffMode){
            const open=movementAt(grid,i);
            if(walking)id=open?100:101;
            if(diffMode&&open!==movementAt(grid,grid.length-1-i))id=102;
        }
        if(stamp[i]===id)continue;
        stamp[i]=id;
        const x=i%W,y=Math.floor(i/W),tile=patterns[id];
        left=Math.min(x,left);right=Math.max(x,right);top=Math.min(y,top);bottom=Math.max(y,bottom);
        const solid=id===100?0xffb0cc61:id===101?0xff68503d:0xff8956ff;
        for(let j=0;j<pixels;j++) {
            const at=(y*pixels+j)*frame.width+x*pixels, source=((y*pixels+j)%tileSide)*tileSide+(x*pixels)%tileSide;
            for(let k=0;k<pixels;k++)data[at+k]=tile?tile[source+k]:solid;
        }
    }
    if(right>=0)raster.putImageData(bitmap,0,0,left*pixels,top*pixels,(right-left+1)*pixels,(bottom-top+1)*pixels);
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
    ctx.imageSmoothingEnabled=scale<pixels;ctx.imageSmoothingQuality='medium';
    ctx.drawImage(frame,0,0,W*scale,H*scale);
    ctx.restore();
    if(draft)drawDraft();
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
    const placing=editingSites&&!active('compare');
    if(placing)drawSites();
    else for (const o of objects(active('compare'))) {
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
    if(m.practice&&walking&&!draft){
        ctx.strokeStyle='#ffcd8280';ctx.setLineDash([5,5]);
        ctx.strokeRect(20*scale,20*scale,(W-40)*scale,(H-40)*scale);ctx.setLineDash([]);
    }
    if(problem>=0&&!active('compare')&&m.practice){
        const [u,v]=axis(problem);
        ctx.beginPath();ctx.arc((u+.5)*scale,(v+.5)*scale,Math.max(17,scale*2),0,Math.PI*2);
        ctx.strokeStyle='#281518';ctx.lineWidth=5;ctx.stroke();
        ctx.strokeStyle='#ff645e';ctx.lineWidth=3;ctx.stroke();
    }
    if(placing){ctx.restore();return;}
    if(hover){
        const [x,y]=hover,i=index(x,y),grid=active('compare')?original:surface;
        const size=['Brush','Restore','Line'].includes(tool)?+$('size').value:1;
        const markers=['Pan','Pick'].includes(tool)||active('compare')?[[x,y]]:points(x,y);
        ctx.save();ctx.beginPath();ctx.rect(0,0,W*scale,H*scale);ctx.clip();
        markers.forEach(([u,v],n)=>{
            const rect=tool==='Box'&&drag?.mode==='Box', line=tool==='Line'&&drag?.mode==='Line';
            const d=Math.max(3,scale*size),cx=(u+.5)*scale,cy=(v+.5)*scale;
            ctx.beginPath();
            if(rect||line){
                const [a,b]=points(...origin)[n];
                if(rect)ctx.rect(Math.min(a,u)*scale,Math.min(b,v)*scale,(1+Math.abs(a-u))*scale,(1+Math.abs(b-v))*scale);
                else{
                    ctx.lineCap=round?'round':'square';ctx.moveTo((a+.5)*scale,(b+.5)*scale);ctx.lineTo(cx,cy);
                    ctx.lineWidth=d;ctx.strokeStyle='#fff3ac88';ctx.stroke();return;
                }
            }else if(round&&size>1)ctx.arc(cx,cy,d/2,0,2*Math.PI);
            else ctx.rect(cx-d/2,cy-d/2,d,d);
            ctx.lineWidth=3;ctx.strokeStyle='#081725c0';ctx.stroke();
            ctx.lineWidth=1.5;ctx.strokeStyle=n?'#ffd44f':'white';ctx.stroke();
            ctx.fillStyle=n?'#ffce512f':'#ffffff32';ctx.fill();
        });
        ctx.restore();
        $('point').textContent=draft&&!within(draft,x,y)?'Outside playable area':
            labelOf(grid[i])+'  ·  '+(movementAt(grid,i)?'Walkable':'Blocked')+'  ·  '+
            (draft?(x-draft.x)+', '+(y-draft.y):column(x)+', '+y);
    }else $('point').textContent=tool+'  ·  '+(tool==='Restore'?'Original terrain':labelOf(material))+'  ·  '+(draft?.width||W)+' × '+(draft?.height||H);
    ctx.restore();
}
function inspect(x,y) {
    const i=index(x,y);
    const nearby=objects(active('compare')).map(o=>[o,Math.hypot(...center(o.x,o.z).map((n,j)=>n-[x+.5,y+.5][j]))])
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

// A stroke records the actual cells it touched. Switching symmetry later
// never changes earlier strokes, including on asymmetric starting maps.
function paint(x,y,value) {
    if(x<1||y<1||x>=W-1||y>=H-1)return;
    for(const [px,py] of points(x,y)){
        if(draft){paintDraft(px,py,value);continue;}
        const i=index(px,py);
        surface[i]=value===null?original[i]:value;
    }
}
function paintBrush(x,y){
    const r=(Number($('size').value)-1)/2;
    for(let v=-r;v<=r;v++)for(let u=-r;u<=r;u++)
        if(!round||u*u+v*v<=(r+.25)**2)paint(x+u,y+v,drag.value);
}
function segment(a,b,fn) {
    const dx=b[0]-a[0],dy=b[1]-a[1],n=Math.max(1,Math.abs(dx),Math.abs(dy));
    for(let i=0;i<=n;i++)fn(Math.round(a[0]+i*dx/n),Math.round(a[1]+i*dy/n));
}
function fill(x,y,value) {
    const visited=new Uint8Array(cells.length), snapshot=surface.slice();
    const stack=[index(x,y)], old=snapshot[stack[0]];
    if(old===value)return;
    while(stack.length){
        const i=stack.pop();
        if(visited[i]||snapshot[i]!==old)continue;
        visited[i]=1;
        const [u,v]=axis(i);
        if(u===0||v===0||u===W-1||v===H-1)continue;
        if(draft&&!within(draft,u,v))continue;
        paint(u,v,value);
        stack.push(i-1,i+1,i-W,i+W);
    }
}
function record(){
    if(!unchanged(beforeDrag)){
        history.push(beforeDrag);future=[];
        if(history.length>60)history.shift();
    }
    beforeDrag=null;update();
}
function step(from,to){
    if(!from.length||drag)return;
    if(active('compare'))showOriginal(false);
    to.push(snapshotEdit());
    const edit=from.pop();surface=edit.grid;sites=edit.sites;adding=null;
    selectedSite=edit.selectedSite;
    if(draft)draft.reserve=edit.reserve;
    update();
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
    const [mx,my,x,y]=pointer(e), mode=e.button||active('compare')?'Pan':editingSites?'Site':tool;
    if(mode==='Site'&&inBounds(x,y)){
        canvas.setPointerCapture(e.pointerId);hover=[x,y];beginSite(x,y);return;
    }
    if(mode!=='Pan'&&!inBounds(x,y))return;
    if(!editingSites&&(mode==='Pick'||e.altKey)&&inBounds(x,y)&&!e.button){
        selectMaterial((active('compare')?original:surface)[index(x,y)],true);draw();return;
    }
    canvas.setPointerCapture(e.pointerId);hover=inBounds(x,y)?[x,y]:null;
    drag={mode,mx,my,x,y,value:e.shiftKey||mode==='Restore'?null:material};
    origin=[x,y];
    if(mode==='Pan'){
        if(inBounds(x,y))inspect(x,y);
    }else{
        beforeDrag=snapshotEdit();
        if(mode==='Brush'||mode==='Restore')paintBrush(x,y);
        if(mode==='Fill')fill(x,y,drag.value);
        texture();draw();
    }
};
canvas.onpointermove=e=>{
    const [mx,my,x,y]=pointer(e);hover=inBounds(x,y)?[x,y]:null;
    if(drag){
        if(drag.mode==='Site'){moveSite(x,y);scheduleDraw();return;}
        if(drag.mode==='Pan'){offsetX+=mx-drag.mx;offsetY+=my-drag.my;}
        else if(hover&&(drag.mode==='Brush'||drag.mode==='Restore')){
            segment([drag.x,drag.y],hover,paintBrush);
        }
        Object.assign(drag,{mx,my});
        if(hover)Object.assign(drag,{x,y});
    }
    scheduleDraw();
};
let redrawPending=false;
function scheduleDraw(){
    if(redrawPending)return;
    redrawPending=true;
    requestAnimationFrame(()=>{redrawPending=false;if(drag&&drag.mode!=='Pan'&&drag.mode!=='Site')texture();draw();});
}
canvas.onpointerup=e=>{
    if(!drag)return;
    const [,,x,y]=pointer(e),end=inBounds(x,y)?[x,y]:[drag.x,drag.y];
    if(drag.mode==='Site')moveSite(x,y);
    if(drag.mode==='Line')segment(origin,end,paintBrush);
    if(drag.mode==='Box'){
        for(let j=Math.min(origin[1],end[1]);j<=Math.max(origin[1],end[1]);j++)
            for(let i=Math.min(origin[0],end[0]);i<=Math.max(origin[0],end[0]);i++)paint(i,j,drag.value);
    }
    if(beforeDrag)record();
    drag=null;origin=null;draw();
};
canvas.onpointercancel=()=>{if(drag?.mode==='Site')return cancelSite();if(beforeDrag)record();drag=origin=hover=null;draw();};
canvas.onpointerleave=()=>{if(!drag){hover=null;draw();}};
function projectName(){
    const name=$('name').value.trim();
    if(!name||[...name].length>64||/[\p{Cc}\p{Cs}]/u.test(name))throw Error('Enter a project name with 1–64 characters.');
    return name;
}
function project(){
    const name=projectName();
    if(draft)return draftProject(name);
    // Store one representative for linked edits where possible. With mixed
    // symmetry store individual changes, retaining the current brush setting.
    let linked=order;
    if(order!==1)for(let i=0;i<surface.length;i++){
        if(surface[i]===original[i])continue;
        const members=points(...axis(i)).map(p=>index(...p));
        const key=Math.min(...members);
        if(surface[key]===original[key]||members.some(k=>surface[k]!==surface[i])){linked=1;break;}
    }
    const runs=[];
    for(let i=0;i<surface.length;i++){
        const v=surface[i];
        if(v===original[i])continue;
        if(linked!==1){
            const key=Math.min(...points(...axis(i)).map(p=>index(...p)));
            if(key!==i)continue;
        }
        const last=runs.at(-1);
        if(last&&last[0]+last[1]===i&&last[2]===v&&i%W!==0)last[1]++;
        else runs.push([i,1,v]);
    }
    const data={version:2,name,fingerprint:m.fingerprint,width:W,height:H,order:linked,brushOrder:order,runs};
    if(sitesChanged()){data.version=3;data.sites=copySites();}
    return data;
}
function filename(name) {
    const safe=name.replace(/[<>:"/\\|?*]/g,'-').replace(/[. ]+$/,'');
    return /^(con|prn|aux|nul|com\d|lpt\d)(\.|$)/i.test(safe)?'Map '+safe:safe||'My map';
}
function download(data,file) {
    const a=document.createElement('a');a.href=URL.createObjectURL(data);a.download=file;a.click();
    setTimeout(()=>URL.revokeObjectURL(a.href),30000);
}
function save(){
    try{
        const obj=project(),data=new Blob([JSON.stringify(obj)],{type:'application/json'});
        if(data.size>2097152)throw Error('Project exceeds 2 MiB.');
        download(data,filename(obj.name)+'.json');
        remember();status();notify('Project downloaded. Open the JSON file here to edit it again.');
    }catch(error){notify(error.message);}
}
function practiceBytes(){
    const placed=sitesChanged();
    const magic=new TextEncoder().encode(placed?'BAMAP002':'BAMAP001');
    const extra=placed?encodeSites():new Uint8Array();
    const raw=new Uint8Array(10+surface.length+extra.length);
    raw.set(magic);raw.set([m.practice,order],8);raw.set(surface,10);raw.set(extra,10+surface.length);
    return raw;
}
async function saveForPractice(){
    if(!m.practice||$('test').disabled||drag)return;
    try{
        const name=projectName(), file=filename(name)+'.bamap', snapshot=snapshotEdit(), symmetry=order;
        const data=new Blob([practiceBytes()],{type:'application/octet-stream'});
        let message='Move '+file+' from Downloads to Documents / Battle Aces / Maps.';
        if(window.showSaveFilePicker){
            const opts={id:'battle-aces-maps',startIn:'documents',suggestedName:file,
                types:[{description:'Battle Aces map',accept:{'application/octet-stream':['.bamap']}}]};
            const handle=await window.showSaveFilePicker(opts);
            if(!handle.name.toLowerCase().endsWith('.bamap'))throw Error('Keep the .bamap extension so Try Deck can find this map.');
            const stream=await handle.createWritable();
            await stream.write(data);await stream.close();
            message='Saved '+handle.name+'. Try Deck looks in Documents / Battle Aces / Maps.';
        }else download(data,file);
        if(!draft&&order===symmetry&&unchanged(snapshot)&&name===$('name').value) {
            remember();status();
        }
        notify(message);
    }catch(error){if(error.name!=='AbortError')notify(error.message);}
}
function openPractice(raw,file){
    const target=projectSources.find(o=>o.practice===raw[8]);
    const end=10+448*448, placed=raw[7]===50;
    const positions=placed?decodeSites(raw.subarray(end)):initialSites();
    if(!target||(!placed&&raw.length!==end)||![1,2,4].includes(raw[9])||raw.subarray(10,end).some(v=>v>=terrain.length))
        throw Error('This map needs a matching version of the launcher and a valid terrain grid.');
    if(!discard())return;
    choose(target.key);
    order=raw[9];$('symmetry').value=order;$('name').value=file.name.replace(/\.bamap$/i,'').slice(0,64);
    surface=raw.slice(10,end);sites=positions;
    for(let i=0;i<surface.length;i++){
        if(i<W||i>=surface.length-W||i%W===0||i%W===W-1)surface[i]=original[i];
    }
    remember();update();notify('Practice map opened');return true;
}
async function open(file) {
    if(!file)return;
    try {
        if(file.size>2097152)throw Error('Project exceeds 2 MiB.');
        const bytes=new Uint8Array(await file.arrayBuffer());
        if(['BAMAP001','BAMAP002'].includes(new TextDecoder().decode(bytes.subarray(0,8))))return openPractice(bytes,file);
        const raw=new TextDecoder('utf-8',{fatal:true}).decode(bytes);
        const p=JSON.parse(raw);
        // A project contains one flat object and arrays of integers. Check
        // duplicate fields before trusting JSON.parse's last-key-wins result.
        const structure=raw.replace(/"(?:[^"\\]|\\.)*"/g,'""');
        if(p?.version===4)return await openDraft(p,structure);
        const placed=p?.version===3, modern=placed||p?.version===2;
        const fields=(modern?'brushOrder,':'')+'fingerprint,height,name,order,runs,'+(placed?'sites,':'')+'version,width';
        if((structure.match(/""\s*:/g)||[]).length!==(placed?9:modern?8:7) || /[.eE]/.test(structure))
            throw Error('Expected unique project fields and integer coordinates.');
        const target=projectSources.find(o=>o.fingerprint===p.fingerprint);
        if(!target)throw Error('No matching template. Check the source build.');
        if(Object.keys(p).sort().join(',')!==fields||(!modern&&p.version!==1)||
            (modern&&(![1,2,4].includes(p.brushOrder)||(p.brushOrder===4&&p.width!==p.height)||![1,p.brushOrder].includes(p.order)))||
            p.width!==target.width||p.height!==target.height||![1,2,4].includes(p.order)||
            (p.order===4&&p.width!==p.height)||!Array.isArray(p.runs)||
            typeof p.name!=='string'||p.name!==p.name.trim()||p.name.length<1||[...p.name].length>64||
            /[\p{Cc}\p{Cs}]/u.test(p.name))throw Error('Invalid project header.');
        if(placed){
            if(!target.practice)throw Error('This layout has no editable starting positions.');
            validateSites(p.sites);
        }
        const w=p.width,h=p.height,n=w*h;
        let end=0;
        for(const run of p.runs){
            if(!Array.isArray(run)||run.length!==3||!run.every(Number.isSafeInteger))throw Error('Invalid edit.');
            const [i,len,v]=run;
            if(i<end||len<=0||i+len>n||i%w+len>w||(modern?v<0||v>=terrain.length:![0,2].includes(v)))throw Error('Invalid run bounds.');
            end=i+len;
            for(let k=i;k<end;k++){
                const x=k%w,y=Math.floor(k/w);
                if(!x||!y||x===w-1||y===h-1||(p.order>1&&k>n-1-k)||
                   (p.order===4&&k>Math.min(x*w+w-1-y,(h-1-x)*w+y)))throw Error('Invalid linked edit.');
            }
        }
        if(!discard())return;
        choose(target.key);if(placed)sites=p.sites;order=p.order;$('symmetry').value=order;$('name').value=p.name;
        // The old blank grid had no camera flip. Preserve its screen positions.
        for(const [i,len,v] of p.runs)for(let k=i;k<i+len;k++){
            const [x,y]=axis(k);
            paint(!modern&&target.key==='blank'?k%W:x,y,modern?v:v?10:9);
        }
        order=modern?p.brushOrder:p.order;$('symmetry').value=order;
        remember();update();notify('Project opened');return true;
    }catch(error){notify(error.message);}
}
if(layouts.length===1){
    $('layout').hidden=true;
    document.querySelector('label[for=layout]').hidden=true;
}
for(const layout of layouts){
    const island=layout.island;
    const label=island?.family==='turtle'?layout.label.replace('Turtle Rock','Turtle'):layout.label;
    $('layout').add(new Option(label,layout.key));
}
for(const [name,[path,tip]] of Object.entries(tools)){
    const button=document.createElement('button');
    button.dataset.tool=name;button.title=tip;
    button.innerHTML='<svg viewBox="0 0 24 24" aria-hidden="true"><path d="'+path+'"/></svg>'+name;
    button.onclick=()=>{selectTool(name);draw();};$('tools').append(button);
}
$('basicBrushes').onclick=()=>{selectMaterial(1);draw();};
$('templeBrushes').onclick=()=>{selectMaterial(11);draw();};
for(const [key,id] of paletteOrder.entries()){
    const tile=document.createElement('button'),sample=document.createElement('canvas'),name=document.createElement('span');
    sample.width=192;sample.height=110;sample.setAttribute('aria-hidden','true');
    artwork(sample,id,true);
    name.textContent=labelOf(id);tile.dataset.id=id;tile.setAttribute('aria-label',labelOf(id));tile.append(sample,name);
    tile.classList.toggle('walk',walk(id));
    tile.title=(key<9?(key+1)+' · ':'')+labelOf(id)+' · '+(walk(id)?'Walkable':'Blocks ground movement');
    if(key<9)tile.setAttribute('aria-keyshortcuts',String(key+1));
    tile.onclick=()=>{selectMaterial(id);draw();};$('palette').append(tile);
}
$('size').oninput=sizeHint;
for(const key of ['round','square'])$(key).onclick=()=>{
    round=key==='round';
    $('round').setAttribute('aria-pressed',round);$('square').setAttribute('aria-pressed',!round);
};
$('scenery').onclick=()=>setView(false);
$('movement').onclick=()=>setView(true);
$('resume').onclick=()=>showOriginal(false);
$('help').onclick=()=>$('guide').showModal();
$('name').oninput=status;
$('test').onclick=saveForPractice;
$('meadow').onclick=()=>{
    showOriginal(false);beforeDrag=snapshotEdit();
    for(let y=20;y<H-20;y++)surface.fill(6,y*W+20,y*W+W-20);
    record();
};
$('locate').onclick=()=>{
    if(problem<0)return;
    const [x,y]=axis(problem);
    showOriginal(false);setView(true);
    $('bases').checked=$('workers').checked=true;
    magnify(4/zoom);offsetX=canvas.clientWidth/2-(x+.5)*scale;offsetY=canvas.clientHeight/2-(y+.5)*scale;
    hover=[x,y];draw();notify($('testHint').textContent);
};
for(const [id,text] of Object.entries(layerNames)){
    const label=document.createElement('label'), box=document.createElement('input');
    box.type='checkbox';box.id=id;box.checked=!['diff','workers'].includes(id);
    box.onchange=()=>{texture();draw();};label.className='check';label.append(box,text);
    $(['bases','workers'].includes(id)?'primaryLayers':'layers').append(label);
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
$('symmetry').onchange=()=>{
    order=+$('symmetry').value;
    linkedHint();status();refreshSites();draw();
};
$('redo').onclick=()=>step(future,history);
$('undo').onclick=()=>step(history,future);
$('zoom').onclick=$('fit').onclick=fit;
$('plus').onclick=()=>magnify(1.4); $('minus').onclick=()=>magnify(1/1.4);
$('compare').onchange=()=>showOriginal(active('compare'));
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
    choose('1v1-test-grid');beforeDrag=snapshotEdit();
    for(let y=150;y<162;y++)for(let x=126;x<136;x++)paint(x,y,9);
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
if(!desktop)window.addEventListener('beforeunload',e=>{if(!clean()){e.preventDefault();e.returnValue='';}});
window.addEventListener('keydown',e=>{
    if($('halfDialog').open||$('newDialog').open)return;
    if(editingSites&&e.key==='Escape'&&!$('guide').open&&!e.repeat){cancelSite();return;}
    if($('guide').open||drag)return;
    if((e.ctrlKey||e.metaKey)&&e.key.toLowerCase()==='n'&&!$('newMap').hidden){e.preventDefault();$('newMap').click();return;}
    if((e.ctrlKey||e.metaKey)&&e.key.toLowerCase()==='s'){
        e.preventDefault();
        if(desktop)nativeSave(e.shiftKey?'as':'save');else save();
        return;
    }
    if(desktop&&e.ctrlKey&&e.key.toLowerCase()==='o'){e.preventDefault();nativeOpen();return;}
    if($('name')===e.target)return;
    if(editingSites&&!e.altKey&&!e.ctrlKey&&!e.metaKey&&e.key.toLowerCase()==='r')$('rightTurn').click();
    if(!editingSites&&(e.key==='['||e.key===']')){
        $('size').value=Number($('size').value)+(e.key==='['?-2:2);sizeHint();draw();
    }
    if(!e.altKey&&!e.ctrlKey&&!e.metaKey&&/^[1-9]$/.test(e.key)&&e.target.tagName!=='SELECT'){
        if(editingSites)setStep('terrain');
        selectMaterial(paletteOrder[Number(e.key)-1]);draw();
    }
    if(e.ctrlKey&&e.key==='z'){e.preventDefault();$('undo').click();}
    else if(e.ctrlKey&&e.key==='y'){e.preventDefault();$('redo').click();}
    else if(e.key==='f'&&!e.ctrlKey)fit();
});
bindSites();bindRotation();bindDesktop();bindDraft();
if(layouts.length===1&&layouts[0].practice===3){
    // Give the launcher a playable canvas with the usual New map defaults.
    setupDraft(emptyDraft(408,408),'My map');
    remember();status();
}else choose(layouts.find(o=>o.key==='temple-ac')?.key||layouts.find(o=>o.key==='turtle-ac')?.key||layouts[0].key);
new ResizeObserver(fit).observe($('viewport'));
