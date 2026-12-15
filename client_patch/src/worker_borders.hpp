#pragma once
// Build 37822. Attach worker frames only to the selected, relocated scene.
#include <cmath>
namespace ba_map_borders {
using ba::Obj;
using ba::call;
using ba_local::Root;
using ba_tables::require;
struct Vec { float x,y,z; };
struct Bounds { Vec center,extent; };

static std::string name(Obj o) {
    return o?ba_catalog::utf8(call(o,"get_name")):"";
}
static Vec vector(Obj t,const char* property) {
    return ba_catalog::unbox<Vec>(call(t,property));
}
static void setVector(Obj t,const char* property,Vec v) {
    void* arg[]={&v};
    call(t,property,1,arg);
}
static Obj component(Obj go,const char* method,const char* type) {
    Root reflected(ba_tables::reflectedType(type,"UnityEngine"));
    void* arg[]={reflected.get()};
    return call(go,method,1,arg);
}
static Obj sourceMesh(Obj source,const char* key,int vertices) {
    Root filter(component(source,"GetComponent","MeshFilter"));
    require(filter.get(),"resource model has no mesh filter");
    Root mesh(call(filter.get(),"get_sharedMesh"));
    require(name(mesh.get())==key && ba_catalog::unbox<int>(call(mesh.get(),"get_vertexCount"))==vertices &&
            ba_catalog::unbox<int>(call(mesh.get(),"get_subMeshCount"))==1,"unexpected resource mesh");
    return mesh.get();
}

static void verify(Obj transform,Obj renderer,Vec p,float yaw,bool hq) {
    const auto bounds=ba_catalog::unbox<Bounds>(call(renderer,"get_bounds"));
    Vec pos=vector(transform,"get_position"),scale=vector(transform,"get_lossyScale");
    const float top=bounds.center.y+bounds.extent.y;
    const float y=(yaw-(hq?89.9f:0.f))*0.01745329252f;
    const float xOffset=hq?1.527f:0.001f,zOffset=hq?0.f:40.2f;
    const float size=hq?1.645f:0.355f;
    const float x=pos.x+size*(std::cos(y)*xOffset+std::sin(y)*zOffset);
    const float z=pos.z+size*(std::cos(y)*zOffset-std::sin(y)*xOffset);
    const float error=std::hypot(x-bounds.center.x,z-bounds.center.z);
    ba::log("FRAME %s marker=(%.3f %.3f %.3f) yaw=%.3f origin=(%.3f %.3f %.3f) scale=(%.3f %.3f %.3f) center=(%.3f %.3f %.3f) top=%.3f error=%.4f",
        hq?"HQ":"expansion",p.x,p.y,p.z,yaw,pos.x,pos.y,pos.z,scale.x,scale.y,scale.z,
        bounds.center.x,bounds.center.y,bounds.center.z,top,error);
    require(error<.04f && std::abs(top-(hq?.462f:.387f))<.025f &&
            std::abs(scale.x-size)<.001f && std::abs(scale.y-size)<.001f && std::abs(scale.z-size)<.001f,
            "worker frame bounds differ from the local model");
}

struct Tracking {
    void (*created)(Obj);
    void (*disabled)(Obj);
};
static void place(Obj marker,Obj mesh,Obj material,bool hq,Tracking track) {
    Root t(call(marker,"get_transform"));
    Vec p=vector(t.get(),"get_position");
    Vec e=vector(t.get(),"get_eulerAngles");
    // The expansion frame can already be a normal local mesh. Keep it
    // and its own live material. Only replace a displaced static batch.
    if(!hq) {
        Root go(call(marker,"get_gameObject"));
        Root filter(component(go.get(),"GetComponent","MeshFilter"));
        Root current(call(filter.get(),"get_sharedMesh"));
        if(name(current.get())==name(mesh)) {
            verify(t.get(),marker,p,e.y,false);
            return;
        }
        require(name(current.get()).find("Combined Mesh")==0,"unknown expansion renderer");
    }
    Root model(ba::make("UnityEngine","GameObject"));
    if(track.created)track.created(model.get());
    Root label(ba::str(hq?"HQ worker frame":"Expansion worker frame"));
    void* rename[]={label.get()};
    call(model.get(),"set_name",1,rename);
    Root child(call(model.get(),"get_transform"));
    // Platform 17 uses four individual HQ surrounds. Project the mean
    // stock offset into the pad's own XZ axes. Do not inherit its 0.2 Y scale.
    if(hq) {
        const float yaw=e.y*0.01745329252f;
        const float c=std::cos(yaw),s=std::sin(yaw);
        setVector(child.get(),"set_position",{p.x+0.028f*c+3.646f*s,p.y-4.23f,p.z-0.028f*s+3.646f*c});
        setVector(child.get(),"set_eulerAngles",{0.f,e.y-89.9f,0.f});
        setVector(child.get(),"set_localScale",{1.645f,1.645f,1.645f});
    }
    // Keep the HQ frame outside the switchable "On" ore child.
    Root on(hq?call(t.get(),"get_parent"):nullptr);
    Root anchor(hq?call(on.get(),"get_parent"):t.get());
    bool preserveWorld=hq;
    void* attach[]={anchor.get(),&preserveWorld};
    call(child.get(),"SetParent",2,attach);
    Root filter(component(model.get(),"AddComponent","MeshFilter"));
    Root renderer(component(model.get(),"AddComponent","MeshRenderer"));
    void* geometry[]={mesh};
    call(filter.get(),"set_sharedMesh",1,geometry);
    void* surface[]={material};
    call(renderer.get(),"set_sharedMaterial",1,surface);
    verify(child.get(),renderer.get(),p,e.y,hq);
    if(!hq) {
        // The original static batch stayed at its baked world position.
        if(track.disabled)track.disabled(marker);
        bool disable=false;
        void* off[]={&disable};
        call(marker,"set_enabled",1,off);
    }
}

template<class InScene>
static bool ready(InScene inScene,Tracking track={},size_t expansionCount=2) {
    require(ba::initialThread==GetCurrentThreadId(),"worker frames need Unity thread");
    // Ask the existing game registry for local models and materials. Never
    // serialize mesh buffers, clone a combined scene mesh or edit an asset.
    static auto& mainModel=*new ba_tables::Asset("GameObject","8024bc5dc3cdfc3428abbd47791ace33");
    static auto& mainSurface=*new ba_tables::Asset("Material","4b71cb7f62194ed438740a37832c99c8");
    static auto& smallModel=*new ba_tables::Asset("GameObject","e1a8c3eddebc97a42911d7919a50e2b3");
    bool loaded=true;
    for(auto asset:{&mainModel,&mainSurface,&smallModel})
        if(!asset->ready("UnityEngine"))loaded=false;
    if(!loaded)return false;
    Root mainMesh(sourceMesh(mainModel.get(),"Env1v1_Resource_Main_LP",15209));
    Root smallMesh(sourceMesh(smallModel.get(),"Env1v1_SmallResource_LP",17876));
    require(name(mainSurface.get())=="Env1v1_Resource_Main_Mat","wrong resource material");
    Root type(ba_tables::reflectedType("MeshRenderer","UnityEngine"));
    void* arg[]={type.get()};
    Root renderers(ba::invoke(ba::find_class("UnityEngine","Resources"),nullptr,"FindObjectsOfTypeAll",1,arg));
    std::vector<Obj> hq,expansions;
    for(unsigned i=0;i<ba_catalog::length(renderers.get());++i) {
        Obj renderer=ba::read<Obj>(renderers.get(),32+i*sizeof(Obj));
        if(!renderer || !inScene(renderer))continue;
        Root go(call(renderer,"get_gameObject"));
        if(!go.get()||!ba_catalog::unbox<bool>(call(go.get(),"get_activeInHierarchy")))continue;
        auto key=name(go.get());
        if(key=="Env_Earth_ResourceOre")hq.push_back(renderer);
        if(key=="Resource_Small")expansions.push_back(renderer);
    }
    require(hq.size()==8 && expansions.size()==expansionCount,"unexpected worker frame layout");
    for(auto marker:hq)place(marker,mainMesh.get(),mainSurface.get(),true,track);
    for(auto marker:expansions) {
        Root surface(call(marker,"get_sharedMaterial"));
        require(name(surface.get()).find("Env1v1_SmallResource_Mat")==0,"wrong expansion surface");
        place(marker,smallMesh.get(),surface.get(),false,track);
    }
    return true;
}
}
