'use strict';
// The installed window serves exactly one embedded document. A standalone
// HTML export keeps its normal browser file picker and download behavior.
const desktop=location.origin==='https://map-editor.invalid'&&window.chrome?.webview;
let documentFile=null, pendingRequest=null;
if(desktop)desktop.addEventListener('message',event=>{
    if(!pendingRequest)return;
    const {resolve,reject}=pendingRequest;
    pendingRequest=null;
    document.body.inert=false;
    if(event.data.error)reject(Error(event.data.error));
    else resolve(event.data.result);
});
function requestFile(operation,name='',content='',id=documentFile?.id||''){
    if(pendingRequest)throw Error('Finish the current file operation first.');
    return new Promise((resolve,reject)=>{
        pendingRequest={resolve,reject};
        document.body.inert=true;
        try{desktop.postMessage(JSON.stringify({operation,id,name,content}));}
        catch(error){pendingRequest=null;document.body.inert=false;reject(error);}
    });
}
function selectFile(result){
    documentFile=result?{id:result.id,name:result.name}:null;
    $('documentFile').textContent=result?result.name:'New map';
    $('documentFile').title=result?result.name:'Use Save As to create a project';
    document.title=(result?result.name+' · ':'')+'Battle Aces Map Editor';
}
async function nativeOpen(){
    if(drag||pendingRequest)return;
    try{
        const result=await requestFile('open');
        if(!result)return;
        const bytes=Uint8Array.from(atob(result.content),c=>c.charCodeAt(0));
        if(await open(new File([bytes],result.name)))selectFile(await requestFile('adopt','','',result.id));
    }catch(error){notify(error.message);}
}
async function nativeSave(operation){
    if(drag||pendingRequest)return;
    try{
        const map=operation==='practice'||operation==='save'&&documentFile?.name.toLowerCase().endsWith('.bamap');
        if(map&&(!m.practice||$('test').disabled))
            throw Error('Resolve the marked problem first, or use Save As to keep an unfinished JSON project.');
        const name=projectName(),bytes=map?practiceBytes():new TextEncoder().encode(JSON.stringify(project()));
        if(bytes.length>2097152)throw Error('Project exceeds 2 MiB.');
        let raw='';
        for(let i=0;i<bytes.length;i+=16384)raw+=String.fromCharCode(...bytes.subarray(i,i+16384));
        const result=await requestFile(operation,filename(name),btoa(raw));
        if(!result)return;
        // A playable copy cannot store the reference and alternate material.
        if(result.id&&!(draft&&map)){selectFile(result);remember();status();}
        notify(operation==='practice'?'Saved '+result.name+' in Maps. Choose it above Try Deck.':'Saved '+result.name);
    }catch(error){notify(error.message);}
}
function bindDesktop(){
    if(!desktop)return;
    document.body.classList.add('desktop');
    $('open').textContent='Open';$('open').title='Open a map or project (Ctrl+O)';
    $('save').textContent='Save';$('save').title='Save the current file (Ctrl+S)';
    $('saveAs').hidden=$('mapsFolder').hidden=$('documentFile').hidden=false;
    $('open').onclick=nativeOpen;
    $('save').onclick=()=>nativeSave('save');
    $('saveAs').onclick=()=>nativeSave('as');
    $('mapsFolder').onclick=async()=>{try{await requestFile('folder');}catch(error){notify(error.message);}};
    $('test').onclick=()=>nativeSave('practice');
    $('saveHelp').textContent='Save updates your open file. Save As creates a JSON project, even with unfinished terrain.';
    $('practiceHelp').textContent='Save for Try Deck writes a playable .bamap directly to your Maps folder. In Edit Deck, select Local / your map above Try Deck.';
}
