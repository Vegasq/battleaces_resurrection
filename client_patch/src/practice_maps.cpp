#pragma once

namespace ba_practice_maps {
using ba::Obj;
using ba_local::Root;
using ba_practice::need;
using ba_practice::require;

struct DeveloperMap {
    const char* asset;
    const char* guid;
    const char* startsHash;
    std::vector<uint32_t> owners;
    int expansionsPerArmy;
};

static const DeveloperMap& developerMap(Map map) {
    static const DeveloperMap grid{
        "RGamePlane","1cdc39bf0e977474c91d5f7389bd1fbf",
        "6012c7a9cd7f2586256683f85fd89306ae03e8636c0dd23b7fda08dcf498b216",
        {0,1,0,1},1
    };
    static const DeveloperMap desert{
        "RGamePlaneLarge","f58e07fe290084e43ad66401861045ef",
        "ec1c27c930e178f671a264f84ca096358dd9c3d471ced1628b9b340a2b9d4032",
        {0,2,0,2,0,2,0,2,0,2, 1,3,1,3,1,3,1,3,1,3, 0,0,0,0,0,1,1,1,1,1},4
    };
    return map==Map::Desert?desert:grid;
}

static Obj installedScene(Obj controller,const DeveloperMap& map) {
    Obj contract=ba::find_class("Uncapped.UI","IGameSettingController");
    Obj getter=ba::api<Obj(*)(Obj,const char*,int)>("il2cpp_class_get_method_from_name")(contract,"get_DevFlowGameTypes",0);
    need(getter,"developer scene list accessor missing");
    Obj accessor=ba::api<Obj(*)(Obj,Obj)>("il2cpp_object_get_virtual_method")(controller,getter);
    Root dev(ba_local::invokeMethod(need(accessor,"developer scene list accessor unresolved"),controller,nullptr));
    Root scenes(need(ba::get<Obj>(dev.get(),"Scenes"),"developer scene list unavailable"));
    const bool array=ba::api<int(*)(Obj)>("il2cpp_class_get_rank")(ba::klass(scenes.get()))==1;
    const auto count=array?ba_practice_settings_ui::arrayCount(scenes.get(),32):
        static_cast<size_t>(ba_local::count(scenes.get()));
    require(count<=32,"developer scene list capacity");
    Obj selected=nullptr;
    for(size_t i=0;i<count;++i) {
        Root entry(array?ba_practice_settings_ui::arrayItem(scenes.get(),i):
            ba_bootstrap::item(scenes.get(),static_cast<int>(i)));
        if(!entry.get() || ba_practice_settings_ui::objectName(entry.get())!=map.asset)continue;
        Root address(ba::get<Obj>(entry.get(),"SceneAddress"));
        require(!selected && ba_catalog::utf8(ba::get<Obj>(address.get(),"m_AssetGUID"))==map.guid,
            "practice scene identity mismatch");
        selected=entry.get();
    }
    return need(selected,"practice scene not installed");
}

static Obj configure(Obj source,Obj controller,Map map) {
    if(map==Map::Standard)return source;
    static auto& configs=*new std::array<std::unique_ptr<Root>,2>();
    auto& config=configs[map==Map::Desert?1:0];
    if(!config) {
        const int mode=ba::get<int>(source,"GameMode");
        require(mode==4,"alternate practice scene requested outside Try Deck");
        Root scene(installedScene(controller,developerMap(map)));
        Obj type=ba::api<Obj(*)(Obj)>("il2cpp_class_get_type")(ba::klass(source));
        Root reflectedType(ba::api<Obj(*)(Obj)>("il2cpp_type_get_object")(type));
        void* args[]={reflectedType.get()};
        auto owned=std::make_unique<Root>(ba::invoke(ba::find_class("UnityEngine","ScriptableObject"),nullptr,"CreateInstance",1,args));
        need(owned->get(),"alternate practice config unavailable");
        ba::set<int>(owned->get(),"GameMode",mode);
        ba::set<Obj>(owned->get(),"GameDataProvider",ba::get<Obj>(source,"GameDataProvider"));
        ba::set<Obj>(owned->get(),"PrimaryGameScene",scene.get());
        config=std::move(owned);
    }
    return config->get();
}

static void repairStarts(Obj data,Obj config,Map map) {
    if(map==Map::Standard)return;
    const auto& layout=developerMap(map);
    Root scene(ba::get<Obj>(config,"map_"));
    require(ba_catalog::utf8(ba::get<Obj>(scene.get(),"assetRuntimeKey_"))==layout.guid,
        "practice builder changed the selected scene");
    Root actions(ba::get<Obj>(data,"initialActions_"));
    require(static_cast<size_t>(ba_local::count(actions.get()))==layout.owners.size(),"practice map start count mismatch");

    // The developer maps contain duplicate default owners. Verify the exact
    // shipped actions before applying the audited placements to this match.
    Root proof(ba::make("GamePb","GameData"));
    ba::set<Obj>(proof.get(),"initialActions_",actions.get());
    void* encodeArgs[]={proof.get()};
    Root encoded(ba::invoke(ba::find_class("Google.Protobuf","MessageExtensions"),nullptr,"ToByteArray",1,encodeArgs));
    require(ba_export::hash(ba_export::arrayBytes(encoded.get(),64*1024))==layout.startsHash,
        "practice map starting positions differ from the shipped scene");

    if(map==Map::Local) {
        const auto &local=localMap();
        ba_custom_maps::preparePractice(data,local.layout,&local);
        return;
    }
    if(map==Map::Temple || map==Map::Turtle) {
        ba_custom_maps::preparePractice(data,map==Map::Temple?1u:2u);
        return;
    }
    std::array<int,4> orders{};
    for(size_t i=0;i<layout.owners.size();++i) {
        Root action(ba_bootstrap::item(actions.get(),static_cast<int>(i)));
        Root spawn(ba::call(action.get(),"get_CreateEntity"));
        const auto owner=layout.owners[i];
        ba::set<uint32_t>(need(spawn.get(),"practice starting entity missing"),"armyId_",owner);
        if(ba::get<uint32_t>(spawn.get(),"entityType_")!=19)continue; // Dormant expansion.
        Root setups(ba::get<Obj>(spawn.get(),"unitSetupData_"));
        Obj expansion=nullptr;
        const int count=ba_local::count(setups.get());
        for(int j=0;j<count;++j) {
            Root setup(ba_bootstrap::item(setups.get(),j));
            Obj component=ba::call(setup.get(),"get_Expansion");
            if(!component)continue;
            require(!expansion,"practice duplicate expansion setup");
            expansion=component;
        }
        ba::set<int>(need(expansion,"practice expansion setup missing"),"order_",orders[owner]++);
    }
    for(size_t army=0;army<ba_practice::participants();++army)
        require(orders[army]==layout.expansionsPerArmy,"practice expansion count mismatch");
    ba::log("Try Deck starting positions verified: map=%s actions=%zu",name(map),layout.owners.size());
}
}
