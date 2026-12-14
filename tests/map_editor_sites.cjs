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
for(const filename of ['placement.js','rotation.js'])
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
