'use strict';
// Records use grid coordinates in game order. (0,0) preserves the exact
// fractional position of a template object, including after rotation.
let sites=[], editingSites=false, selectedSite=0, adding=null;
const initialSites=()=>[0,1,0,1].map(owner=>[owner,0,0,0]);
const copySites=()=>sites.map(record=>record.slice());
const sitesChanged=()=>m.practice&&JSON.stringify(sites)!==JSON.stringify(initialSites());
const snapshotEdit=()=>({grid:surface.slice(),sites:copySites(),selectedSite,reserve:draft?.reserve.slice()});
const unchanged=edit=>JSON.stringify(edit.sites)===JSON.stringify(sites)&&surface.every((v,i)=>edit.grid[i]===v)&&
    (!draft||draft.reserve.every((v,i)=>edit.reserve[i]===v));
const teamColors=['#6fe4ff','#ff8d7c'];
const fieldCount=player=>sites.slice(2).filter(([owner])=>owner===player).length;

// Opposing models already face each other. Their relative turns must match.
// Exchange the two sentinels for exact, off-grid template positions.
function oppositeSite([owner,turn,x,y]){
    return [1-owner,turn,x<2?1-x:W-1-x,y<2?1-y:H-1-y];
}
function partnerFor(i){
    if(order===1)return -1;
    if(i<4)return i^1;
    // Added fields can be interleaved or unbalanced. Preserve existing
    // mirrored pairs first, then pair the remaining ones in expansion order.
    const pairs=new Map(),left=[],right=[];
    for(let j=4;j<sites.length;j++)(sites[j][0]?right:left).push(j);
    function link(a,b){pairs.set(a,b);pairs.set(b,a);}
    for(const a of left){
        const [,,x,y]=oppositeSite(sites[a]);
        const k=right.findIndex(b=>sites[b][2]===x&&sites[b][3]===y);
        if(k>=0)link(a,right.splice(k,1)[0]);
    }
    for(const a of left)if(!pairs.has(a)&&right.length)link(a,right.shift());
    // A site without an opposite has room on the smaller team. Create it
    // only on an actual edit, never on selection or a cancelled drag.
    return pairs.get(i)??sites.length;
}
function rotateSelected(delta){
    const partner=partnerFor(selectedSite);
    const record=sites[selectedSite];
    record[1]=(record[1]+delta+4)%4;
    if(partner===sites.length)sites.push(oppositeSite(record));
    else if(partner>=0)sites[partner][1]=record[1];
}

function validateSites(records) {
    const counts=[0,0], interior=n=>n>=20&&n<428;
    if(!Array.isArray(records)||records.length<4||records.length>10||records.some((r,i)=>{
        if(!Array.isArray(r)||r.length!==4||!r.every(Number.isSafeInteger))return true;
        const [owner,turn,x,y]=r;
        return owner<0||owner>1||turn<0||turn>3||(i<4&&owner!==i%2)||
            (i>=2&&++counts[owner]>4)||!(x===y&&(x===0||x===1)||interior(x)&&interior(y));
    }))throw Error('Invalid starting positions or worker fields.');
    return records;
}
function encodeSites(){
    return Uint8Array.of(sites.length,...sites.flatMap(([o,t,x,y])=>[o,t,x&255,x>>8,y&255,y>>8]));
}
function decodeSites(bytes) {
    if(bytes.length!==1+6*bytes[0])throw Error('Incomplete placement data.');
    return validateSites(Array.from({length:bytes[0]},(_,i)=>{
        const k=1+i*6;
        return [bytes[k],bytes[k+1],bytes[k+2]+256*bytes[k+3],bytes[k+4]+256*bytes[k+5]];
    }));
}
function siteObject([owner,turn,gx,gy],i) {
    const key=(i<2?0:2)+owner,src=m.objects[key],opposite=m.objects[key^1];
    const x=gx===0?src.x:gx===1?-opposite.x:(gx-223.5)/2;
    const z=gy===0?src.z:gy===1?-opposite.z:(gy-223.5)/2;
    const workers=src.workers.map(([wx,wz])=>{
        let dx=wx-src.x, dz=wz-src.z;
        for(let q=0;q<turn;q++)[dx,dz]=[dz,-dx];
        return [x+dx,z+dz];
    });
    return {...src,x,z,workers,order:i<2?null:sites.slice(2,i).filter(r=>r[0]===owner).length};
}
function objects(compare=false){return draft&&compare?startSites(draft).map(siteObject):m.practice&&!compare?sites.map(siteObject):m.objects;}
const anchors=o=>[[o.x,o.z],...o.workers];
const siteLabel=(o,i)=>'P'+(o.owner+1)+(i<2?' spawn':' expansion '+(o.order+1));
function placementConflict(list){
    const prev=[];
    for(const o of list){
        const group=anchors(o);
        for(const [j,[x,z]] of group.entries()){
            if(!within(draft||practiceBounds,224+2*x,224+2*z))return [o,'Worker field extends outside the playable area'];
            for(const [a,b,k] of prev){
                const min=j?(k?4:9):(k?9:16);
                if((x-a)**2+(z-b)**2<min*min)return [o,'Bases or worker fields too close together'];
            }
        }
        group.forEach(([x,z],k)=>prev.push([x,z,k]));
    }
}
function resetSites(){
    selectedSite=0;adding=null;sites=m.practice?initialSites():[];
    $('modeBar').hidden=!m.practice;
    setSiteMode(false);
}
function setSiteMode(enabled){
    editingSites=enabled;adding=null;
    $('baseMode').setAttribute('aria-pressed',enabled);
    $('terrainMode').setAttribute('aria-pressed',!enabled);
    $('terrainPanel').hidden=$('tools').hidden=enabled;
    $('basePanel').hidden=$('baseTools').hidden=!enabled;
    $('primaryLayers').hidden=enabled;
    if(enabled){
        showOriginal(false);
        $('paint').scrollTop=0;
        refreshSites();draw();
    }else if(tool)selectTool(tool);
}
function refreshSites(){
    if(!editingSites)return;
    const list=objects();
    if(selectedSite>=list.length)selectedSite=0;
    const paired=order!==1,partner=partnerFor(selectedSite);
    $('pairSites').checked=paired;
    $('mirrorHint').textContent=(!paired?'Move, rotate or add one base at a time.':
        partner===sites.length?'Moving or rotating this field creates its missing partner.':
        'Moves, turns and new bases mirror for both players.')+
        (order===4?' Four-way terrain uses two opposing bases.':' Shared with terrain symmetry.');
    $('siteList').replaceChildren();
    list.forEach((o,i)=>{
        const b=document.createElement('button'),count=document.createElement('small');
        b.textContent=siteLabel(o,i);count.textContent=o.workers.length+' workers';b.append(count);
        b.style.setProperty('--player',teamColors[o.owner]);
        b.setAttribute('aria-pressed',i===selectedSite&&adding===null);
        if(i===partner&&adding===null){b.classList.add('partner');count.textContent='Linked';}
        b.onclick=()=>{
            adding=null;selectedSite=i;
            showOriginal(false);refreshSites();
            const [x,y]=center(o.x,o.z);
            if(zoom>1){offsetX=canvas.clientWidth/2-x*scale;offsetY=canvas.clientHeight/2-y*scale;}
            draw();
        };
        $('siteList').append(b);
    });
    $('siteName').textContent=siteLabel(list[selectedSite],selectedSite);
    $('siteTurn').textContent=sites[selectedSite][1]*90+'°';
    $('removeSite').hidden=selectedSite<4;
    $('cancelSite').hidden=adding===null;
    for(const player of [0,1]){
        $('add'+player).disabled=fieldCount(player)>=4||paired&&fieldCount(1-player)>=4;
        $('add'+player).setAttribute('aria-pressed',player===adding);
    }
    for(const id of ['leftTurn','rightTurn','removeSite','clearSite'])$(id).disabled=adding!==null;
    $('baseHint').textContent=adding===null?'Drag a base or worker · R to rotate · Right-drag to pan':
        paired?'Click to place two opposite expansions':'Click to place a field for Player '+(adding+1);
    canvas.style.cursor=adding===null?'grab':'crosshair';
}
function siteHit(x,y){
    let result=-1,best=Infinity;
    objects().forEach((o,i)=>anchors(o).forEach(([u,v],k)=>{
        const [a,b]=center(u,v), dist=Math.hypot(a-x-.5,b-y-.5)*scale;
        if(dist<best&&dist<=Math.max(k?6:15,scale*(k?3:8))){best=dist;result=i;}
    }));
    return result;
}
function additions(x,y){
    const record=[adding,0,column(x),y];
    return order===1?[record]:[record,oppositeSite(record)];
}
function drawSites(){
    const list=objects(), preview=adding!==null&&hover?additions(...hover):[];
    for(const record of preview)list.push(siteObject(record,list.length));
    const conflict=placementConflict(list);
    const partner=adding!==null?-1:drag?.mode==='Site'?drag.partner:partnerFor(selectedSite);
    list.forEach((o,i)=>{
        const ghost=i>=sites.length,selected=i===selectedSite&&adding===null;
        const [x,y]=center(o.x,o.z).map(c=>c*scale);
        const color=teamColors[o.owner];
        ctx.save();
        if(ghost)ctx.globalAlpha=.8;
        if(selected||i===partner||ghost||conflict?.[0]===o){
            ctx.strokeStyle=conflict&&(ghost||conflict[0]===o)?'#ff574c':'#ffd44f';
            if(i===partner)ctx.setLineDash([6,4]);
            ctx.lineWidth=2.5;ctx.beginPath();ctx.arc(x,y,Math.max(15,8*scale),0,2*Math.PI);ctx.stroke();
            ctx.setLineDash([]);
        }
        for(const pair of o.workers){
            const [u,v]=center(...pair).map(c=>c*scale);
            dot(u,v,Math.min(6,Math.max(2,scale)),color);
        }
        dot(x,y,i<2?11:9,color,String(o.owner+1),i>=2);
        ctx.restore();
    });
    $('point').textContent=conflict?conflict[1]:adding!==null?'Click to place · Esc to cancel':
        siteLabel(list[selectedSite],selectedSite)+(list[partner]?' ↔ '+siteLabel(list[partner],partner):'')+
        ' · '+list[selectedSite].workers.length+' workers';
}
function beginSite(x,y){
    if(adding!==null){
        const extra=additions(x,y);
        if(extra.some(([, ,gx,gy])=>!within(draft||practiceBounds,gx,gy)))return notify('Place the base inside the playable area.');
        beforeDrag=snapshotEdit();
        selectedSite=sites.length;sites.push(...extra);adding=null;
        record();return;
    }
    const i=siteHit(x,y);
    if(i<0)return notify('Drag a numbered circle or worker. Use + Player to add an expansion.');
    selectedSite=i;beforeDrag=snapshotEdit();
    const {x:u,z:v}=objects()[i];
    drag={mode:'Site',x,y,partner:partnerFor(i),gx:Math.floor(W/2+2*u),gy:Math.floor(H/2+2*v)};
    refreshSites();canvas.style.cursor='grabbing';draw();
}
function moveSite(x,y){
    const b=draft||practiceBounds;
    sites=beforeDrag.sites.map(r=>r.slice());
    if(x===drag.x&&y===drag.y)return;
    const gx=Math.max(b.x,Math.min(b.right-1,drag.gx+drag.x-x));
    const gy=Math.max(b.y,Math.min(b.bottom-1,drag.gy+y-drag.y));
    const [owner,turn]=sites[selectedSite];
    sites[selectedSite]=[owner,turn,gx,gy];
    if(drag.partner>=0)sites[drag.partner]=oppositeSite(sites[selectedSite]);
}
function cancelSite(){
    if(drag?.mode==='Site'){sites=beforeDrag.sites;drag=beforeDrag=null;}
    adding=null;refreshSites();draw();
}
function editSite(action){
    if(drag||adding!==null)return;
    showOriginal(false);beforeDrag=snapshotEdit();action();record();
}
function bindSites(){
    $('baseMode').onclick=()=>setStep('spawns');
    $('terrainMode').onclick=()=>setStep('terrain');
    $('leftTurn').onclick=()=>editSite(()=>rotateSelected(-1));
    $('rightTurn').onclick=()=>editSite(()=>rotateSelected(1));
    $('cancelSite').onclick=cancelSite;
    $('pairSites').onchange=()=>{
        const enabled=active('pairSites');
        cancelSite();
        $('symmetry').value=enabled?'2':'1';
        $('symmetry').onchange();
    };
    $('removeSite').onclick=()=>editSite(()=>{sites.splice(selectedSite,1);selectedSite=0;});
    $('clearSite').onclick=()=>editSite(()=>{
        for(const [j,[x,z]] of anchors(objects()[selectedSite]).entries()){
            const a=Math.floor(W/2+2*x),b=Math.floor(H/2+2*z),r=j?5:10;
            for(let y=b-r;y<=b+r;y++)for(let u=a-r;u<=a+r;u++){
                const i=y*W+u;
                if(!within(draft||practiceBounds,u,y))continue;
                if(walk(surface[i]))continue;
                if(draft)paintDraft(column(u),y,6);
                else surface[i]=6;
            }
        }
    });
    for(const player of [0,1])$('add'+player).onclick=()=>{
        showOriginal(false);adding=adding===player?null:player;refreshSites();draw();
    };
}
