'use strict';
// Shared procedural artwork for the paint swatches and map. All coordinates
// are in the source grid so the pattern stays put when panning and zooming.
const paletteOrder=[1,6,7,0,8,4,5,2,3];
const ground=['#175687','#80a548','#475066','#a96423','#b67c49','#9b9c90','#80a548','#deb66a','#515b6d','#233a50','#43765a'];
function artwork(canvas,id,preview) {
    const c=canvas.getContext('2d'), w=canvas.width, h=canvas.height;
    let seed=42687+id;
    const rand=()=>((seed=Math.imul(seed,1664525)+1013904223>>>0)/4294967296);
    function poly(color,...pts) {
        c.fillStyle=color;c.beginPath();
        for(let i=0;i<pts.length;i+=2)c.lineTo(pts[i],pts[i+1]);
        c.closePath();c.fill();
    }
    function oval(color,x,y,a,b) {
        c.fillStyle=color;c.beginPath();c.ellipse(x,y,a,b,0,0,Math.PI*2);c.fill();
    }
    const box=(color,x,y,a,b)=>{c.fillStyle=color;c.fillRect(x,y,a,b);};
    function pine(x,y,r) {
        oval('#365528a0',x+2,y,r*.58,r*.19);
        box('#593e29',x-r*.07,y-r*.45,r*.14,r*.49);
        for(let i=0;i<3;i++){
            const b=y-r*(.17+i*.26), a=r*(.52-i*.09);
            poly(['#0f503d','#187252','#2e9360'][i],x,b-r*.62,x-a,b,x,b+r*.09,x+a,b);
            poly(['#27754f','#43975b','#7abe66'][i],x,b-r*.62,x-a,b,x-a*.23,b-r*.08,x,b+r*.09);
        }
    }
    function rock(x,y,r){
        oval('#303b4e',x,y,r*.74,r*.16);
        poly('#626d80',x-r*.66,y-r*.31,x-r*.35,y-r*.79,x+r*.17,y-r,x+r*.58,y-r*.49,x+r*.73,y,x,y+r*.08,x-r*.49,y);
        poly('#919dab',x-r*.66,y-r*.31,x-r*.35,y-r*.79,x+r*.17,y-r,x+r*.05,y-r*.4);
        poly('#b2bec1',x-r*.35,y-r*.79,x+r*.17,y-r,x+r*.58,y-r*.49,x+r*.06,y-r*.39);
        poly('#404e68',x+r*.05,y-r*.4,x+r*.58,y-r*.49,x+r*.73,y,x,y+r*.08);
    }
    function shrine(x,y,r){
        c.save();c.translate(x,y);c.scale(r,r);
        poly('#7e461a',0,-1,-1,0,0,1,1,0);
        poly('#ffe18b',0,-1,-1,0,0,.35,1,0);
        poly('#f5a52f',0,-.8,-.8,0,0,.8,.8,0);
        poly('#fff1aa',0,-.65,-.5,.03,0,.36,.5,.03);
        poly('#c67828',0,-.65,0,.37,.5,.03);
        c.restore();
    }
    box(ground[id],0,0,w,h);
    if(preview){
        const g=c.createLinearGradient(0,0,0,h);
        g.addColorStop(0,['#64d4eb','#7fcad3','#697384','#523435','#83b353','#bcc0bc','#b1d655','#fcd295','#71aac6'][id]);
        g.addColorStop(1,ground[id]);c.fillStyle=g;c.fillRect(0,0,w,h);
    }
    if(id===5||id===2){
        const s=preview?36:16;
        for(let y=0;y<=h;y+=s)for(let x=-s;x<w;x+=2*s){
            const u=x+((y/s)%2)*s;
            box(id===5?'#686f69':'#252e40',u,y,s*2,s);
            box(id===5?'#c1c0ae':'#747e8e',u+1,y+1,s*2-2,s-3);
            box(id===5?rand()<.5?'#a4a697':'#979d94':rand()<.5?'#515d6d':'#455164',u+2,y+3,s*2-3,s-5);
        }
    }
    if((id===0||id===7)){
        const s=id===0?10:24;
        for(let y=-s;y<h+s;y+=s){
            const phase=rand()*6,b=preview?s*.6:s*.24;
            c.beginPath();
            for(let x=0;x<=w;x++)c.lineTo(x,y+b*Math.sin(phase+x*2*Math.PI/w*(preview?1:2)));
            c.lineTo(w,y+s);c.lineTo(0,y+s);c.closePath();
            c.fillStyle=id===7?(rand()<.5?'#d9a859':'#e9bf74'):(preview?'#218cc0':'#195881');c.fill();
            c.strokeStyle=id===7?'#ffd88b':'#589abe';c.lineWidth=preview?3:1;c.stroke();
        }
    }
    if(preview&&id===4){
        poly('#c68b54',0,h,63,52,121,24,96,0,133,0,156,24,107,52,176,h);
        poly('#e2a766',22,h,80,54,135,24,104,0,128,0,149,24,100,54,145,h);
    }
    if(preview&&[1,6,8].includes(id)){
        poly(id!==8?'#94bb48':'#447f72',0,37,53,16,101,41,161,6,192,23,192,60,0,60);
        poly(id!==8?'#6ca13a':'#2d694f',0,35,72,58,192,32,192,110,0,110);
    }
    for(let i=0;i<(preview?230:1450);i++){
        const x=rand()*w,y=rand()*h;
        if(id===6 || id===1 || id===10){
            const a=rand()*(preview?17:6)+1;
            if(preview&&y<46)continue;
            poly(rand()<.5?'#dbf58b88':'#3a702799',x,y,x-a*.5,y-a,x,y-a*.48,x+a*.21,y-a*1.2,x+a*.25,y);
        }else{
            oval(rand()<.5?'#efffdd26':'#161a3729',x,y,rand()*(id===0?8:3)+.5,rand()+.35);
        }
    }
    if(preview){
        if(id===1)for(const [x,y,r] of [[10,87,47],[51,96,62],[147,94,63],[186,93,47],[96,109,79]])pine(x,y,r);
        if(id===8)for(const [x,y,r] of [[94,92,80],[44,103,42],[145,105,53]])rock(x,y,r);
        if(id===3)shrine(96,55,55);
        if(id===6)for(let i=0;i<13;i++)oval('#ffec9b',rand()*w,55+rand()*42,2,2);
    }else if([1,8,3].includes(id)){
        const shape=id===1?pine:id===8?rock:shrine;
        const d=id===3?48:24;
        for(let y=0;y<h;y+=d)for(let x=0;x<w;x+=d) {
            const u=x+d*rand(),v=y+d*rand(),r=d*(.6+.55*rand());
            for(const dx of [-w,0,w])for(const dy of [-h,0,h])
                if(u+dx>-r&&u+dx<w+r&&v+dy>-r&&v+dy<h+2*r)shape(u+dx,v+dy,id===3?r*.36:r);
        }
    }
}
const tileSide=192, pixels=4;
const patterns=ground.map((_,id)=>{
    const art=document.createElement('canvas');art.width=art.height=tileSide;artwork(art,id,false);
    return new Uint32Array(art.getContext('2d').getImageData(0,0,tileSide,tileSide).data.buffer);
});
