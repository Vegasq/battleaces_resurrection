'use strict';
// Pick the source in screen coordinates. In storage a half turn reverses
// both axes, independent of the camera, zoom, pan and brush symmetry.
function sourceHalf(side,x,y){
    switch(side){
        case 'top':return y<H/2;
        case 'bottom':return y>=H/2;
        case 'left':return x<W/2;
        case 'right':return x>=W/2;
    }
}
function rotatedSites(side){
    const kept=[[],[]];
    objects().forEach((o,i)=>{
        if(sourceHalf(side,...center(o.x,o.z)))kept[Number(i>=2)].push(sites[i]);
    });
    if(kept[0].length!==1||!kept[1].length||kept[1].length>4)
        throw Error('Keep one spawn and one to four expansions, or uncheck Include bases and workers.');
    const result=[];
    for(const record of kept.flat()){
        // The two armies already face opposite ways. Keep their relative turn.
        // (1,1) mirrors the other template’s exact, off-grid coordinates.
        const [owner,turn,x,y]=record;
        const other=[1-owner,turn,x<2?1-x:W-1-x,y<2?1-y:H-1-y];
        result.push(...(owner?[other,record.slice()]:[record.slice(),other]));
    }
    return validateSites(result);
}
function halfCopy(side,include){
    const grid=surface.slice(),reserve=draft?.reserve.slice();
    for(let y=1;y<H-1;y++)for(let x=1;x<W-1;x++){
        if(!sourceHalf(side,x+.5,y+.5))continue;
        const i=index(x,y);grid[grid.length-1-i]=surface[i];
        if(reserve)reserve[grid.length-1-i]=draft.reserve[i];
    }
    return {grid,sites:include?rotatedSites(side):copySites(),reserve};
}
function bindRotation(){
    const modal=$('halfDialog'),preview=$('halfPreview'),buttons=[...$('directions').children];
    let side='top',pending=null;
    function render(){
        for(const button of buttons)button.setAttribute('aria-pressed',side===button.dataset.side);
        let message='';
        try{pending=halfCopy(side,active('copySites'));}
        catch(e){message=e.message;pending=null;}
        const {grid,sites:records}=pending||halfCopy(side,false);
        const list=m.practice?records.map(siteObject):m.objects;
        const conflict=m.practice&&placementConflict(list);
        if(!message&&conflict)message=conflict[1]+'. Adjust placement before saving for Try Deck.';
        preview.width=W;preview.height=H;
        const c=preview.getContext('2d'),img=c.createImageData(W,H),data=new Uint32Array(img.data.buffer);
        for(let y=0;y<H;y++)for(let x=0;x<W;x++){
            const id=grid[index(x,y)];
            data[y*W+x]=patterns[id][(y*pixels%tileSide)*tileSide+x*pixels%tileSide];
        }
        c.putImageData(img,0,0);
        for(const o of list){
            if(!['core','expansion'].includes(o.kind))continue;
            c.fillStyle=teamColors[o.owner]||'#fff';
            for(const p of o.workers){
                const [x,y]=center(...p);c.fillRect(x-1,y-1,2,2);
            }
            c.beginPath();c.arc(...center(o.x,o.z),o.kind==='core'?8:5,0,Math.PI*2);
            c.fill();c.lineWidth=2;c.strokeStyle='#0b1825';c.stroke();
        }
        const w=['top','bottom'].includes(side)?W:W/2,h=w===W?H/2:H;
        c.strokeStyle='#ffd44f';c.lineWidth=4;
        c.strokeRect((side==='right'?w:0)+2,(side==='bottom'?h:0)+2,w-4,h-4);
        const target={left:'right',right:'left',top:'bottom',bottom:'top'}[side];
        $('halfSummary').textContent=message||'Keep the '+side+' half in yellow. Replace the '+target+' half. '+
            (active('copySites')?'Each player gets '+(records.length/2-1)+(records.length===4?' expansion.':' expansions.'):'Bases stay in place.');
        $('halfSummary').classList.toggle('invalid',Boolean(message));
        $('applyHalf').disabled=!pending;
    }
    $('copyHalf').onclick=()=>{
        if(drag)return;
        $('copySitesLabel').hidden=!m.practice;
        // Include the complete layout by default when the top half contains
        // a playable set of bases. Terrain-only copying is always available.
        $('copySites').checked=Boolean(m.practice);
        if(m.practice){
            try{rotatedSites('top');}catch{$('copySites').checked=false;}
        }
        side='top';render();modal.showModal();
    };
    for(const button of buttons)button.onclick=()=>{side=button.dataset.side;render();};
    $('copySites').onchange=render;
    $('closeHalf').onclick=()=>modal.close();
    $('applyHalf').onclick=()=>{
        if(!pending)return;
        modal.close();showOriginal(false);adding=null;beforeDrag=snapshotEdit();
        surface=pending.grid;sites=pending.sites;if(draft)draft.reserve=pending.reserve;pending=null;
        record();notify('Rotation applied. Undo restores the previous layout.');
    };
}
