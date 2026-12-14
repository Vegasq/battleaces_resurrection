// Run the same pure placement and copy operations as the offline page.
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const assert = require('node:assert/strict');
const W=448,H=448;
const site=(x,z,owner,kind)=>({x,z,owner,kind,workers:[[x+3*(owner?-1:1),z]]});
const m={practice:1,objects:[
    site(42.1,-60,0,'core'),site(-41.5,54,1,'core'),
    site(18.25,-30,0,'expansion'),site(-17.7,25,1,'expansion')
]};
const surface=Uint8Array.from({length:W*H},(_,i)=>(i*13+Math.floor(i/W))%11);
const ui=vm.createContext({
    W,H,m,surface,index:(x,y)=>W-1-x+W*y,center:(x,z)=>[W/2-2*x,H/2+2*z]
});
for(const filename of ['tracing.js','placement.js','rotation.js'])
    vm.runInContext(fs.readFileSync(path.join(__dirname,'../tools/map_ui',filename),'utf8'),ui);
vm.runInContext('sites=initialSites();sites[0][1]=1',ui);
for(const side of ['top','bottom','left','right']){
    const map=ui.halfCopy(side,true);
    for(let y=1;y<H-1;y++)for(let x=1;x<W-1;x++){
        const i=ui.index(x,y);
        const source={top:y<224,bottom:y>=224,left:x<224,right:x>=224}[side];
        assert.equal(map.grid[i],surface[source?i:surface.length-1-i]);
    }
    const moved=map.sites.map(ui.siteObject);
    assert.equal(ui.placementConflict(moved),undefined);
    for(let i=0;i<4;i+=2){
        const a=moved[i],b=moved[i+1];
        assert.equal(a.x,-b.x);
        assert.equal(a.z,-b.z);
        assert.equal(a.workers[0][0],-b.workers[0][0]);
        assert.equal(a.workers[0][1],-b.workers[0][1]);
    }
    assert.deepEqual(ui.halfCopy(side,false).sites,vm.runInContext('copySites()',ui));
}
vm.runInContext('sites.push([0,2,352,130],[1,3,95,317])',ui);
const encoded=ui.encodeSites();
assert.deepEqual(ui.decodeSites(encoded),vm.runInContext('copySites()',ui));
assert.throws(()=>ui.decodeSites(encoded.subarray(0,encoded.length-1)));
for(const [i,v] of [[0,7],[1,1],[2,4],[3,19],[25,2],[30,7]]){
    const bad=encoded.slice();bad[i]=v;
    assert.throws(()=>ui.decodeSites(bad));
}
vm.runInContext('sites[1]=[1,0,300,70]',ui);
assert.throws(()=>ui.halfCopy('top',true));
assert.equal(ui.halfCopy('top',false).sites.length,6);

// A linked drag starts from the original pair every time. Clicking or
// dragging back to the starting cell preserves asymmetric templates.
const run=source=>vm.runInContext(source,ui);
Object.assign(ui,{order:2,column:x=>W-1-x});
run('sites=initialSites(); selectedSite=1; beforeDrag=snapshotEdit(); drag={x:140,y:90,gx:307,gy:331,partner:partnerFor(1)}');
ui.moveSite(157,85);
assert.equal(run('JSON.stringify(sites.slice(0,2))'),'[[0,0,157,121],[1,0,290,326]]');
ui.moveSite(140,90);
assert(run('unchanged(beforeDrag)'));
ui.rotateSelected(-1);
assert.equal(run('JSON.stringify(sites.slice(0,2))'),'[[0,3,0,0],[1,3,0,0]]');
run('selectedSite=2;beforeDrag=snapshotEdit();drag={x:80,y:80,gx:350,gy:132,partner:partnerFor(2)}');
ui.moveSite(-200,800);
assert.equal(run('JSON.stringify(sites.slice(2))'),'[[0,0,427,427],[1,0,20,20]]');
ui.order=1;
run('adding=1;sites.push(...additions(128,115))');
assert.equal(ui.partnerFor(4),-1);
assert.equal(run('sites.length'),5);
ui.order=4;
run('adding=0;sites.push(...additions(81,213));selectedSite=5');
assert.equal(run('sites.length'),7);
assert.equal(ui.partnerFor(5),6);
assert.equal(ui.partnerFor(6),5);
ui.rotateSelected(1);
assert.equal(run('JSON.stringify(sites.slice(5))'),'[[0,1,366,213],[1,1,81,234]]');
assert.equal(ui.partnerFor(4),7);
run('selectedSite=4');
ui.rotateSelected(1);
assert.equal(ui.partnerFor(7),4);
assert.equal(run('sites.length'),8);
assert.equal(run('snapshotEdit().selectedSite'),4);
ui.order=1;ui.rotateSelected(1);
assert.equal(run('sites[7][1]'),1);
assert.equal(run('sites[4][1]'),2);
assert.doesNotThrow(()=>ui.decodeSites(ui.encodeSites()));

// Every supported rectangle is centered on complete movement blocks.
for(let w=192;w<=408;w+=6)for(let h=192;h<=408;h+=6){
    const b=ui.bounds(w,h);
    assert.equal(ui.blockCenter(b.x),b.x+1);
    assert.equal(ui.blockCenter(b.bottom-1),b.bottom-2);
    assert.equal(b.x+b.right,448);
    assert.equal(b.y+b.bottom,448);
    const records=ui.validateSites(ui.startSites(b));
    for(const [,,x,y] of records)assert(ui.within(b,x,y));
}
Object.assign(ui,{atob,btoa,order:2,terrain:Array(23),walk:id=>[4,5,6,7,10,16,20].includes(id),
    layouts:[{key:'blank',practice:3,fingerprint:'study'}],discard:()=>true,notify:()=>{}});
const b=ui.bounds(240,324);
const reserve=new Uint8Array(W*H).fill(6);
surface.fill(0);
for(let y=b.y;y<b.bottom;y++){
    surface.fill(6,y*W+b.x,y*W+b.right);
    reserve.fill(0,y*W+b.x,y*W+b.right);
}
ui.data={...b,reserve,visible:true,alpha:50,stretch:false};
vm.runInContext("draft=data;sites=startSites(draft);m.fingerprint='study'",ui);
const i=ui.index(145,128);
ui.original=surface.slice();
ui.paintDraft(145,128,0);
assert.equal(surface[i],0);
assert.equal(reserve[i],6);
ui.paintDraft(145,128,null);
assert.equal(surface[i],6);
ui.paintDraft(145,128,16);
ui.paintDraft(145,128,11);
assert.equal(surface[i],11);
assert.equal(reserve[i],16);
assert.equal(surface.filter(v=>v===11).length,9);
ui.paintDraft(145,128,16);
assert.equal(surface[i],16);
ui.paintDraft(145,128,12);
assert.equal(surface[i],12);
assert.equal(reserve[i],16);
ui.paintDraft(b.x-1,128,16);
assert.equal(surface[ui.index(b.x-1,128)],0);
const mirrored=ui.halfCopy('top',true);
assert.equal(mirrored.grid[W*H-1-i],12);
assert.equal(mirrored.reserve[W*H-1-i],16);
const p=ui.draftProject('Testing');
const restore=data=>ui.openDraft(data,JSON.stringify(data).replace(/"(?:[^"\\]|\\.)*"/g,'""'));
ui.setupDraft=(draft,name,loaded)=>{
    assert.equal(name,p.name);
    assert.equal(loaded.grid[i],12);
    assert.equal(draft.reserve[i],16);
};
(async()=>{
    assert(await restore(p));
    for(const bad of [{width:245},{height:900},{order:4},{image:'https://invalid/'},{alpha:-1},
        {grid:'abc'},{reserve:p.grid},{sites:vm.runInContext('initialSites()',ui)},{unknown:1}]){
        await assert.rejects(restore({...p,...bad}));
    }
})().catch(e=>{console.error(e);process.exitCode=1;});
