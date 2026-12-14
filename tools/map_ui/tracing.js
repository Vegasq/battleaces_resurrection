'use strict';
// A draft is centered inside the game's fixed grid. Its edges line up with
// 3-cell movement blocks, even when mirrored. The inactive material in each
// cell lets a designer close and reopen a route without losing its paint.
let draft=null, pathMode=false, pathOpen=false;
const validSide=n=>Number.isInteger(n)&&n>=192&&n<=408&&n%6===0;
function bounds(width,height){
    const x=(448-width)/2,y=(448-height)/2;
    return {width,height,x,y,right:x+width,bottom:y+height};
}
const practiceBounds=bounds(408,408);
function within(b,x,y){return x>=b.x&&x<b.right&&y>=b.y&&y<b.bottom;}
function startSites(b){
    const x=224+Math.round(b.width*.21), y=223-Math.round(b.height*.21);
    return [[0,0,x,y],[1,0,447-x,447-y],[0,0,447-x,y],[1,0,x,447-y]];
}
function blockCenter(v){return Math.floor((v-2)/3)*3+3;}
function setBlock(i,open){
    if(walk(surface[i])===open)return;
    if(draft)[surface[i],draft.reserve[i]]=[draft.reserve[i],surface[i]];
    else surface[i]=open?6:0;
}
function paintMovement(x,y,open){
    if(!within(draft||practiceBounds,x,y))return;
    const a=blockCenter(x),b=blockCenter(y);
    if(open===null)open=walk(original[index(a,b)]);
    for(let v=b-1;v<=b+1;v++)for(let u=a-1;u<=a+1;u++)setBlock(index(u,v),open);
}
function paintDraft(x,y,value,locked){
    if(!within(draft,x,y))return;
    const a=blockCenter(x),b=blockCenter(y),open=walk(surface[index(a,b)]);
    if(value===null)value=open?6:0;
    if(locked&&walk(value)!==open){if(drag)drag.skipped=true;return;}
    // Match the path footprint right up to the edge, even for small strokes.
    for(let v=b-1;v<=b+1;v++)for(let u=a-1;u<=a+1;u++){
        const i=index(u,v);
        setBlock(i,walk(value));
        surface[i]=value;
    }
}
function terrainHint(){
    $('tileHint').textContent=!draft?'Choose a tile, then drag on the map.':active('lockPaths')?
        'Paint only matching ground. Change passability in Paths.':'Terrain brushes also change movement.';
}
function pathChoice(open){
    pathOpen=open;
    $('passable').setAttribute('aria-pressed',open);
    $('impassable').setAttribute('aria-pressed',!open);
    selectTool(['Line','Box','Fill'].includes(tool)?tool:'Brush');
    if(!walking)setView(true);
    draw();
}
function setStep(step){
    if(drag)return;
    pathMode=step==='paths';
    $('pathMode').setAttribute('aria-pressed',pathMode);
    $('pathBrush').hidden=!pathMode;$('tileBrush').hidden=pathMode;
    $('paint').scrollTop=0;
    setSiteMode(step==='spawns');
    if(step==='spawns'){setView(false);return;}
    if(active('compare'))showOriginal(false);
    selectTool('Brush');
    if(pathMode)pathChoice(pathOpen);
    else setView(false);
    draw();
}
function resetTracing(value){
    draft=value;pathMode=false;pathOpen=false;
    $('pathMode').setAttribute('aria-pressed',false);
    $('pathBrush').hidden=true;$('tileBrush').hidden=false;
    $('tracing').hidden=!draft;
    $('pathNote').textContent=draft?'Start with blocked areas. Switch to Terrain to dress each side of the boundary.':
        'Opening blocked ground paints grass. Blocking open ground paints water.';
    $('lockOption').hidden=!draft;
    $('lockPaths').checked=true;
    terrainHint();
    if(!draft)return;
    $('mapSize').textContent=draft.width+' × '+draft.height;
    $('stretch').checked=draft.stretch;
    $('alpha').value=draft.alpha;
    $('showTrace').checked=draft.visible;
    $('project').scrollTop=0;
    syncImage();
}
function syncImage(){
    $('imageOptions').hidden=$('removeImage').hidden=!draft.image;
    $('replaceImage').textContent=draft.image?'Change image':'Add image';
    $('alphaValue').textContent=$('alpha').value+'%';
    draft.alpha=+$('alpha').value;
    draft.visible=active('showTrace');
    draft.stretch=active('stretch');
}
function imageSettings(){
    return draft?[draft.image,draft.visible,draft.alpha,draft.stretch]:[];
}
function drawReference(c,img,x,y,w,h,stretch,alpha){
    c.save();c.globalAlpha=alpha/100;c.imageSmoothingEnabled=true;
    const ratio=Math.min(w/img.width,h/img.height);
    const dx=stretch?w:img.width*ratio,dy=stretch?h:img.height*ratio;
    c.drawImage(img,x+(w-dx)/2,y+(h-dy)/2,dx,dy);c.restore();
}
function drawDraft(){
    const {x,y,width:w,height:h,image,visible,stretch,alpha}=draft;
    ctx.beginPath();ctx.rect(0,0,W*scale,H*scale);ctx.rect(x*scale,y*scale,w*scale,h*scale);
    ctx.fillStyle='#081320e0';ctx.fill('evenodd');
    if(image&&visible)drawReference(ctx,image,x*scale,y*scale,w*scale,h*scale,stretch,alpha);
    ctx.lineWidth=1.5;ctx.strokeStyle='#97dcec';ctx.strokeRect(x*scale,y*scale,w*scale,h*scale);
}
function setupDraft(value,name,loaded){
    choose('blank',value);
    $('name').value=name;
    order=loaded?.order||1;$('symmetry').value=order;
    sites=loaded?.sites||startSites(draft);
    if(loaded)surface=loaded.grid;
    $('bases').checked=$('workers').checked=false;
    $('title').textContent='New map';
    $('dims').textContent=draft.width+' × '+draft.height+' playable cells';
    $('notice').textContent='The dark margin stays blocked in Try Deck.';
    $('island').hidden=true;
    $('layout').selectedOptions[0].textContent='Custom · '+draft.width+' × '+draft.height;
    selectMaterial(6);setStep('paths');
    if(loaded)remember();else saved=null;
    update();fit();
}
function encodeGrid(grid){
    let s='';
    for(let i=0;i<grid.length;i+=16384)s+=String.fromCharCode(...grid.subarray(i,i+16384));
    return btoa(s);
}
function draftProject(name){
    return {version:4,name,fingerprint:m.fingerprint,width:draft.width,height:draft.height,order,
        grid:encodeGrid(surface),reserve:encodeGrid(draft.reserve),sites:copySites(),
        image:draft.image?.src||'',alpha:draft.alpha,visible:draft.visible,stretch:draft.stretch};
}
function decodeGrid(raw){
    if(typeof raw!=='string'||raw.length!==267608)throw Error('Invalid terrain layer.');
    const grid=Uint8Array.from(atob(raw),c=>c.charCodeAt(0));
    if(grid.length!==448*448||grid.some(k=>k>=terrain.length))throw Error('Unknown terrain in project.');
    return grid;
}
async function decodeImage(url){
    const image=new Image();
    image.src=url;
    await image.decode();
    if(!image.width||!image.height||image.width>1536||image.height>1536)throw Error('Invalid reference size.');
    return image;
}
async function openDraft(p,structure){
    const template=layouts.find(o=>o.key==='blank'&&o.practice===3);
    const fields='alpha,fingerprint,grid,height,image,name,order,reserve,sites,stretch,version,visible,width';
    if(!template||p.fingerprint!==template.fingerprint||Object.keys(p).sort().join(',')!==fields||
        (structure.match(/""\s*:/g)||[]).length!==13||/\d[.eE]/.test(structure)||
        !validSide(p.width)||!validSide(p.height)||![1,2,4].includes(p.order)||(p.order===4&&p.width!==p.height)||
        !Number.isInteger(p.alpha)||p.alpha<0||p.alpha>100||typeof p.visible!=='boolean'||typeof p.stretch!=='boolean'||
        typeof p.image!=='string'||typeof p.name!=='string'||!p.name||p.name.trim()!==p.name||
        [...p.name].length>64||/[\p{Cc}\p{Cs}]/u.test(p.name))throw Error('Invalid layered map project.');
    const area=bounds(p.width,p.height),grid=decodeGrid(p.grid),reserve=decodeGrid(p.reserve);
    validateSites(p.sites);
    if(p.sites.some(([,,x,y])=>!within(area,x,y)))throw Error('A spawn is outside the map.');
    for(let i=0;i<grid.length;i++){
        const x=i%448,y=Math.floor(i/448);
        if(!within(area,x,y)){
            if(grid[i]!==0||reserve[i]!==6)throw Error('Invalid boundary.');
        }else if(walk(grid[i])===walk(reserve[i])||walk(grid[i])!==walk(grid[blockCenter(y)*448+blockCenter(x)]))
            throw Error('Invalid movement block.');
    }
    if(p.image&&!/^data:image\/webp;base64,UklGR[A-Za-z0-9+/]+=*$/.test(p.image))throw Error('Invalid reference image.');
    const image=p.image?await decodeImage(p.image):null;
    if(!discard())return;
    setupDraft({...area,reserve,image,visible:p.visible,alpha:p.alpha,stretch:p.stretch},p.name,{...p,grid});
    notify('Project opened');return true;
}
// Rasterize once to keep projects self-contained and within the desktop's
// 2 MiB document limit. The source path never enters the map or the project.
async function imageFromFile(file){
    if(!['image/jpeg','image/png','image/webp'].includes(file.type)||file.size>24*1024*1024)
        throw Error('Choose a PNG, JPEG or WebP up to 24 MiB.');
    const src=await createImageBitmap(file).catch(()=>{throw Error('Could not read that image. Try another file.');});
    try{
        const c=document.createElement('canvas'),ctx=c.getContext('2d');
        const ratio=Math.min(1,1536/Math.max(src.width,src.height));
        for(const factor of [1,.75,.5,.35]){
            c.width=Math.max(1,Math.round(src.width*ratio*factor));
            c.height=Math.max(1,Math.round(src.height*ratio*factor));
            ctx.imageSmoothingQuality='high';ctx.drawImage(src,0,0,c.width,c.height);
            const url=c.toDataURL('image/webp',.92);
            if(url.startsWith('data:image/webp;')&&url.length<=1400000)return await decodeImage(url);
        }
        throw Error('Try a smaller image.');
    }finally{src.close();}
}
function bindDraft(){
    if(!layouts.some(o=>o.key==='blank'&&o.practice===3))return;
    $('newMap').hidden=$('traceHelp').hidden=false;
    $('pathMode').onclick=()=>setStep('paths');
    $('lockPaths').onchange=terrainHint;
    $('passable').onclick=()=>pathChoice(true);
    $('impassable').onclick=()=>pathChoice(false);
    const dialog=$('newDialog'),file=$('imageFile'),preset=$('preset'),w=$('mapWidth'),h=$('mapHeight');
    const preview=$('preview').getContext('2d');
    let img=null,seq=0;
    function render(){
        $('previewActions').hidden=$('stretchOption').hidden=!img;
        $('imagePrompt').hidden=!!img;preset.querySelector('[value=image]').disabled=!img;
        preview.clearRect(0,0,480,480);
        if(!img)return;
        const r=464/Math.max(+w.value||1,+h.value||1),a=w.value*r,b=h.value*r;
        preview.fillStyle='#315248';preview.fillRect(240-a/2,240-b/2,a,b);
        drawReference(preview,img,240-a/2,240-b/2,a,b,active('newStretch'),100);
    }
    function resize(){
        const match=n=>Math.max(192,6*Math.round(68*n/Math.max(img.width,img.height)));
        if(preset.value==='image'&&img){w.value=match(img.width);h.value=match(img.height);}
        else if(+preset.value)w.value=h.value=preset.value;
        render();
    }
    $('newMap').onclick=()=>{
        if(drag)return;
        $('newForm').reset();img=null;$('createMap').disabled=false;
        $('imageError').textContent='';$('newName').setCustomValidity('');
        resize();dialog.showModal();$('newName').select();
    };
    $('cancelNew').onclick=()=>dialog.close();
    dialog.onclose=()=>{seq++;img=null;preview.clearRect(0,0,480,480);};
    $('clearImage').onclick=()=>{
        seq++;img=null;$('imageError').textContent='';$('createMap').disabled=false;
        if(preset.value==='image')preset.value='custom';
        render();
    };
    $('newName').oninput=()=>$('newName').setCustomValidity('');
    w.oninput=h.oninput=()=>{preset.value='custom';render();};
    preset.onchange=resize;$('newStretch').onchange=render;
    $('pickImage').onclick=$('changeImage').onclick=$('replaceImage').onclick=()=>file.click();
    file.onchange=async()=>{
        const f=file.files[0];file.value='';
        if(!f)return;
        const ticket=++seq,creating=dialog.open,target=draft;
        if(creating){$('createMap').disabled=true;$('imageError').textContent='';}
        try{
            const next=await imageFromFile(f);
            if(ticket!==seq)return;
            if(creating){
                img=next;
                if($('newName').value==='My map')$('newName').value=f.name.replace(/\.[^.]+$/,'').slice(0,64);
                if(preset.value==='408'||preset.value==='image')preset.value='image';
                resize();
            }else if(target&&target===draft){
                draft.image=next;$('showTrace').checked=true;
                if(!$('alpha').valueAsNumber)$('alpha').value=50;
                syncImage();status();draw();
            }
        }catch(e){
            if(ticket!==seq)return;
            if(creating)$('imageError').textContent=e.message;else notify(e.message);
        }finally{if(ticket===seq&&creating)$('createMap').disabled=false;}
    };
    $('newForm').onsubmit=e=>{
        e.preventDefault();
        const name=$('newName').value.trim();
        if(!name||/[\p{Cc}\p{Cs}]/u.test(name)){
            $('newName').setCustomValidity('Enter a map name.');$('newName').reportValidity();return;
        }
        if(!validSide(+w.value)||!validSide(+h.value)||!discard())return;
        const b=bounds(+w.value,+h.value),reserve=new Uint8Array(448*448).fill(6);
        for(let y=b.y;y<b.bottom;y++)reserve.fill(0,y*448+b.x,y*448+b.right);
        setupDraft({...b,reserve,image:img,visible:true,alpha:50,stretch:active('newStretch')},name);
        dialog.close();
    };
    for(const id of ['alpha','showTrace','stretch'])$(id).oninput=()=>{syncImage();status();draw();};
    $('removeImage').onclick=()=>{draft.image=null;syncImage();status();draw();};
}
