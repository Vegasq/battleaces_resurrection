#pragma once
// The shipped developer scenes reuse marker indices. Bind their existing
// placements to the corresponding army/order before the native Map.Init.
namespace ba_practice_map_markers {
using ba::Obj;
using ba_local::Root;
using ba_match_loading::require;

struct Placement { Obj fund;int army;int order;bool headquarters; };

static int scene(Obj component) {
    Root object(ba_practice_settings_ui::gameObject(component));
    Root location(ba::call(object.get(),"get_scene"));
    return ba::get<int>(location.get(),"m_Handle");
}

static Obj objects(const char* name) {
    Root type(ba_match_loading::reflected("Uncapped",name));
    void* args[]={type.get()};
    return ba::invoke(ba::find_class("UnityEngine","Resources"),nullptr,"FindObjectsOfTypeAll",1,args);
}

static Placement placement(Obj fund,bool grid) {
    Root transform(ba::call(fund,"get_transform"));
    Root parent(ba::call(transform.get(),"get_parent"));
    const auto name=ba_practice_settings_ui::objectName(transform.get());
    const auto group=ba_practice_settings_ui::objectName(parent.get());
    const auto originalArmy=ba::get<int>(fund,"_armyPosition");
    const auto originalOrder=ba::get<int>(fund,"_expansionOrder");
    const auto headquarters=ba::get<bool>(fund,"_isHQ");
    int army=0,order=0;
    if(grid) {
        require(group=="1v1_SpawnWorkerBuildingPlacement","unknown Test Grid base group");
        if(headquarters) {
            require(name=="HQ_MapPlacement_1v1" && (originalArmy==0 || originalArmy==1),"unknown Test Grid core");
            army=originalArmy;
        } else {
            require((name=="Expansion_MapPlacement_0_1" || name=="Expansion_MapPlacement_1_1") &&
                    (originalArmy==0 || originalArmy==1),"unknown Test Grid expansion");
            army=name=="Expansion_MapPlacement_1_1"?1:0;
        }
        require(originalOrder==0,"unexpected Test Grid expansion order");
    } else {
        Root teamRoot(ba::call(parent.get(),"get_parent"));
        const auto team=ba_practice_settings_ui::objectName(teamRoot.get());
        require(team=="Team 0" || team=="Team 1","unknown Desert team group");
        const int alliance=team.back()-'0';
        int oldArmy=0;
        if(headquarters) {
            require(group=="HQSocketPatform_2v2" && (name=="HQ_MapPlacement_0" || name=="HQ_MapPlacement_2"),
                "unknown Desert core");
            oldArmy=name.back()-'0';
            army=oldArmy+alliance;
        } else {
            const auto prefix="ExpansionSocketPlatform_2v2_"+std::to_string(alliance)+"_";
            require(group.size()==prefix.size()+1 && group.compare(0,prefix.size(),prefix)==0 &&
                group.back()>='1' && group.back()<='4',"unknown Desert expansion group");
            require(name=="Expansion_MapPlacement_2v2" || name=="Expansion_MapPlacement_2v2 (1)","unknown Desert expansion");
            army=alliance+(name=="Expansion_MapPlacement_2v2 (1)"?2:0);
            order=group.back()-'1';
        }
        require((originalArmy==oldArmy && originalOrder==0) || (originalArmy==army && originalOrder==order),
            "unexpected Desert marker binding");
    }
    return {fund,army,order,headquarters};
}

static void repair(Obj map,Obj metadata) {
    if(!metadata)return;
    const auto name=ba_catalog::utf8(ba::get<Obj>(metadata,"_mapDataFileName"));
    const bool grid=name=="RGamePlane.unity";
    if(!grid && name!="RGamePlaneLarge.unity")return;
    require(ba_match_loading::unityThread(),"alternate map markers require Unity thread");
    const bool custom=grid && ba_custom_maps::beginScene(map,metadata);
    const int mapScene=scene(map);
    require(mapScene!=0,"alternate map scene has no handle");
    Root funds(objects("MapBaseFund"));
    const auto count=ba_practice_settings_ui::arrayCount(funds.get(),512);
    std::vector<Placement> changes;
    std::array<std::array<bool,5>,4> seen{};
    for(size_t i=0;i<count;++i) {
        Obj fund=ba_practice_settings_ui::arrayItem(funds.get(),i);
        if(!fund || !ba::read<Obj>(fund,0x10) || scene(fund)!=mapScene)continue;
        const auto marker=placement(fund,grid);
        auto& assigned=seen[marker.army][marker.headquarters?0:marker.order+1];
        require(!assigned,"duplicate alternate map base marker");
        assigned=true;
        changes.push_back(marker);
    }
    require(changes.size()==(grid?4:20),"alternate map base marker count differs from shipped scene");
    if(custom) {
        // Build each new expansion from the same army's live Test Grid
        // marker before moving any of them. The parent carries the ore pads.
        for(const auto& site:ba_custom_maps::scene.sites) {
            if(!site.order)continue;
            const auto original=std::find_if(changes.begin(),changes.end(),[&](const Placement& p){
                return !p.headquarters && p.army==int(site.owner) && p.order==0;
            });
            require(original!=changes.end(),"missing source expansion marker");
            Root tr(ba::call(original->fund,"get_transform")),parent(ba::call(tr.get(),"get_parent"));
            bool world=false;
            void* args[]={original->fund,parent.get(),&world};
            Root copy(ba::invoke(ba::find_class("UnityEngine","Object"),nullptr,"Internal_CloneSingleWithParent",3,args));
            require(copy.get() && scene(copy.get())==mapScene,"local expansion marker could not be created");
            Root object(ba::call(copy.get(),"get_gameObject"));
            ba_custom_maps::retain(object.get());
            changes.push_back({copy.get(),int(site.owner),int(site.order),false});
        }
    }
    for(const auto& marker:changes) {
        if(custom)ba_custom_maps::moveMarker(marker.fund,marker.army,marker.headquarters,marker.order);
        ba::set<int>(marker.fund,"_armyPosition",marker.army);
        ba::set<int>(marker.fund,"_expansionOrder",marker.order);
    }
    ba::log("Practice map scene markers verified: map=%s funds=%zu",name.c_str(),changes.size());
}
}

extern "C" __declspec(dllexport) void OfflineInitSelectedMap(ba::Obj map,ba::Obj metadata,ba::Obj method) {
    try {ba_practice_map_markers::repair(map,metadata);}
    catch(const std::exception& error){ba::log("Practice map scene marker repair failed: %s",error.what());}
    ba::native<void(*)(ba::Obj,ba::Obj,ba::Obj)>(0x3db9540)(map,metadata,method);
}
