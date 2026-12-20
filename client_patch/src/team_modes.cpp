#pragma once
// The shipped custom screen offers 1v1 and 2v2. Preserve both original
// entries, including localization and their native mode-change listener.
// TMPDropdownEnumBindReceiver.OnValueChanged ignores indices outside its
// enum list. The extra rows stay local to this live GameModeDropdown.
namespace ba_team_modes {
using ba::Obj;using ba_local::Root;
namespace ui=ba_practice_settings_ui;
namespace wire=ba_community_wire;
namespace native=ba_community_native;
static auto& control=*new std::unique_ptr<Root>();
static auto& firstExtra=*new std::unique_ptr<Root>();
static uint64_t revision=0;
static int shown=-1;
static uint32_t pending=0;
static void reset(){
    control.reset();firstExtra.reset();shown=-1;revision=0;pending=0;
}
static void acknowledged(const wire::Ack& ack){
    if(pending!=ack.request)return;
    pending=0;revision=0;
    ba::log("Custom opponents response: accepted=%d",ack.success);
}
static Obj find(Obj main){
    Root gameObject(ui::gameObject(main)),type(ui::reflectedType("TMPro","TMP_Dropdown"));
    Root components(ba::native<Obj(*)(Obj,Obj,bool,Obj)>(0x5089c40)(gameObject.get(),type.get(),true,nullptr));
    if(!components.get() || ba::api<uintptr_t(*)(Obj)>("il2cpp_array_length")(components.get())!=1)return nullptr;
    Obj item=ui::arrayItem(components.get(),0);
    if(!item || ui::objectName(item)!="GameModeDropdown" || !ui::active(item))return nullptr;
    return item;
}
// The original two-choice popup clips the bottom of the expanded list.
// Size its inactive template from the actual Toggle. TMP shrinks the live
// popup to its content when the lobby goes back to two choices.
static void fitTeamRows(Obj dropdown){
    Root panel(ba::call(dropdown,"get_template"));
    wire::require(panel.get(),"Custom GameModeDropdown template");
    Root type(ui::reflectedType("UnityEngine.UI","Toggle"));
    bool inactive=true;void* find[]={type.get(),&inactive};
    Root toggle(ba::call(panel.get(),"GetComponentInChildren",2,find));
    wire::require(toggle.get(),"Custom GameModeDropdown template row");
    Root row(ba::call(toggle.get(),"get_transform"));
    using Rect=ba_practice_maps::Rect;
    const float height=ba_catalog::unbox<Rect>(ba::call(row.get(),"get_rect")).height;
    const float current=ba_catalog::unbox<Rect>(ba::call(panel.get(),"get_rect")).height;
    wire::require(height>0 && height<512 && current>0,"Custom dropdown dimensions");
    int vertical=1;float needed=height*6; // five rows plus viewport padding
    if(current<needed){
        void* args[]={&vertical,&needed};ba::call(panel.get(),"SetSizeWithCurrentAnchors",2,args);
        ba::log("Custom GameModeDropdown fitted: prior=%.1f row=%.1f template=%.1f",current,height,needed);
    }
}
static void select(Obj item,int index){
    void* args[]={&index};ba::call(item,"SetValueWithoutNotify",1,args);ba::call(item,"RefreshShownValue");
    shown=index;
}
static void update(){
    if(!ba::unified())return;
    const auto& lobby=native::authority;
    if(lobby.mode==wire::Party || !ba_lan::customCoopAvailable || !ba_community::online || lobby.phase!=wire::Open ||
       native::installedLobby!=lobby.id || lobby.host!=ba_community::welcome.profile ||
       !ba_dedicated_session::inMenu()){
        if(control)reset();
        return;
    }
    static ULONGLONG due=0;
    const auto now=GetTickCount64();if(now<due)return;due=now+80;
    try{
        Root main(ba_community_roster::mainScreen());if(!main.get())return;
        Root item(find(main.get()));if(!item.get())return;
        Root options(ba::call(item.get(),"get_options"));
        const int count=ba_local::count(options.get());
        if(count==2 && lobby.members.size()<=2) {
            Root receiver(ui::component(item.get(),"Uncapped.UI","TMPDropdownEnumBindReceiver"));
            if(!receiver.get())return;
            Root values(ba::get<Obj>(receiver.get(),"_dropdownEnumValues"));
            if(ba_local::count(values.get())!=2 || ui::integer(ui::item(values.get(),0))!=1 ||
               ui::integer(ui::item(values.get(),1))!=2)return;
            fitTeamRows(item.get());
            std::vector<std::unique_ptr<Root>> extras;
            for(int id=17;id<=29;++id) {
                auto label=std::string("2 vs AI - ")+wire::difficultyLabel(id);
                extras.push_back(std::make_unique<Root>(ui::optionData(label.c_str())));
            }
            control=std::make_unique<Root>(item.get());firstExtra=std::make_unique<Root>(extras[0]->get());
            for(auto& extra:extras)ba_local::addItem(options.get(),extra->get());
            revision=0;
            ba::log("Custom native GameModeDropdown: 1v1, 2v2, co-op Easy/Normal/Hard");
        }else if(count!=wire::teamOptionCount || !control || control->get()!=item.get() || !firstExtra ||
                 ui::item(options.get(),2)!=firstExtra->get())return;
        const int expected=lobby.mode==5?2+lobby.difficulties[0]-17:lobby.mode-1;
        if(lobby.members.size()>2) {
            select(item.get(),expected);
            for(int i=wire::teamOptionCount-1;i>=2;--i){void* args[]={&i};ba::call(options.get(),"RemoveAt",1,args);}
            reset();return;
        }
        if(pending)return;
        if(revision!=lobby.revision){select(item.get(),expected);revision=lobby.revision;return;}
        const int current=ba::get<int>(item.get(),"m_Value");
        if(current==shown || current<0 || current>=wire::teamOptionCount || !ba_community_match::operations.empty())return;
        if(current<2 && !(lobby.mode==5 && current==1))return; // native 1v1/2v2 listener
        Root allowed(ba::call(item.get(),"IsInteractable"));
        if(!*ba::api<bool*(*)(Obj)>("il2cpp_object_unbox")(allowed.get())){select(item.get(),expected);return;}
        auto request=wire::teamEdit(ba_community::nextRequest(),lobby,wire::SetMode,current==1?2:5);
        if(current>=2)request.payload.push_back(static_cast<unsigned char>(current+15));
        pending=ba_community::send(std::move(request));shown=current;
        ba::log("Custom opponents selection: index=%d",current);
    }catch(const std::exception& error){
        ba::log("Custom opponents unavailable: %s",error.what());due=now+3000;
    }
}
// Inspect active controls on the guest's own screen. No clicks or state
// changes. A hidden selector is as valid as a disabled one for a guest.
static bool smokeGuest(){
    Root main(ba_community_roster::mainScreen());if(!main.get())return false;
    Root dropdown(find(main.get()));
    if(dropdown.get()){
        Root allowed(ba::call(dropdown.get(),"IsInteractable"));
        wire::require(!*ba::api<bool*(*)(Obj)>("il2cpp_object_unbox")(allowed.get()),
            "Custom guest has an interactive mode selector");
    }
    const auto& lobby=native::authority;
    int mask=0;
    if(lobby.mode==5){
        Root object(ui::gameObject(main.get())),type(ui::reflectedType("TMPro","TMP_Text"));
        Root labels(ba::native<Obj(*)(Obj,Obj,bool,Obj)>(0x5089c40)(object.get(),type.get(),false,nullptr));
        if(!labels.get())return false;
        for(size_t i=0;i<ui::arrayCount(labels.get(),1024);++i){
            Obj label=ui::arrayItem(labels.get(),i);
            if(!label || !ui::active(label))continue;
            Root value(ba::call(label,"get_text"));if(!value.get())continue;
            auto text=ba_catalog::utf8(value.get());
            for(int bot=0;bot<2;++bot){
                const int level=lobby.difficulties[bot];
                const std::string expected=std::string("AI ")+std::to_string(bot+1)+" - "+
                    ba_community_wire::difficultyLabel(level);
                if(text.find(expected)!=std::string::npos)mask|=1<<bot;
            }
        }
    }
    ba::log("CUSTOM TEAMS SMOKE guest mode=%d selector=%s visibleBotMask=%d",lobby.mode,
        dropdown.get()?"disabled":"hidden",mask);
    return lobby.mode!=5 || mask==3;
}
// Route a diagnostic drag from the visible row through Unity's actual
// hit hierarchy. The game's overlap test must select the destination.
static void smokeSwap(Obj main,int from,int to){
    using namespace ba_practice_maps;
    constexpr auto ns="UnityEngine.EventSystems";
    Root go(ui::gameObject(main)),memberType(ui::reflectedType("Uncapped.UI","LobbyMemberVM"));
    Root rows(ba::native<Obj(*)(Obj,Obj,bool,Obj)>(0x5089c40)(go.get(),memberType.get(),false,nullptr));
    Obj source=nullptr,destination=nullptr;
    for(size_t i=0;i<ui::arrayCount(rows.get(),64);++i){
        Obj row=ui::arrayItem(rows.get(),i);
        if(ba::get<int>(row,"_lobbyRole")!=1 || ba::get<bool>(row,"_isEmpty"))continue;
        const int seat=ba::get<int>(row,"_roleSlot");
        if(seat==from)source=row;
        if(seat==to)destination=row;
    }
    wire::require(source && destination,"Custom drag missing occupied seats");
    Root drag(ba::call(source,"get_DraggableVM")),target(ba::call(destination,"get_DropTargetVM"));
    wire::require(drag.get() && target.get() && ui::active(drag.get()) && ui::active(target.get()) &&
        ba::get<bool>(drag.get(),"_canDrag"),"Custom drag source or target unavailable");
    const auto center=[](Obj row){
        Root type(ui::reflectedType("UnityEngine.UI","Graphic"));
        bool inactive=false;void* find[]={type.get(),&inactive};
        Root graphic(ba::call(row,"GetComponentInChildren",2,find));
        wire::require(graphic.get(),"Custom row graphic missing");
        return screenPoint(row,.5f,.5f,graphic.get());
    };
    const auto start=center(source),end=center(destination);
    Root system(ba::invoke(ba::find_class(ns,"EventSystem"),nullptr,"get_current",0));
    wire::require(system.get(),"Custom drag event system missing");
    Root pointer(newPointer(system.get(),start));
    Root hit(pointerHit(system.get(),pointer.get()));
    Root current(ba::get<Obj>(hit.get(),"m_GameObject"));
    Root handlerType(ba_tables::reflectedType("IDragHandler",ns));
    void* find[]={handlerType.get()};
    Root receiver(ba::call(current.get(),"GetComponentInParent",1,find));
    wire::require(receiver.get()==drag.get(),"Custom drag hit intercepted");
    void* ray[]={ba::api<void*(*)(Obj)>("il2cpp_object_unbox")(hit.get())};
    ba::call(pointer.get(),"set_pointerPressRaycast",1,ray);
    setValue(pointer.get(),"set_pressPosition",start);
    Root object(ui::gameObject(drag.get()));
    setObject(pointer.get(),"set_pointerDrag",object.get());
    const auto dispatch=[&](const char* getter){
        Root action(ba::invoke(ba::find_class(ns,"ExecuteEvents"),nullptr,getter,0));
        void* args[]={drag.get(),pointer.get()};
        ba::call(action.get(),"Invoke",2,args);
    };
    dispatch("get_beginDragHandler");
    wire::require(ba::get<bool>(drag.get(),"_isDragging"),"Custom drag did not begin");
    setValue(pointer.get(),"set_dragging",true);
    setValue(pointer.get(),"set_position",end);
    setValue(pointer.get(),"set_delta",Vec2{end.x-start.x,end.y-start.y});
    dispatch("get_dragHandler");
    Root controller(ba::get<Obj>(main,"_dragAndDrop"));
    const bool overlap=ba::get<Obj>(controller.get(),"_overlappingDropTarget")==target.get();
    dispatch("get_endDragHandler");
    wire::require(overlap && !ba::get<bool>(drag.get(),"_isDragging"),"Custom drag failed to land on target");
    ba::log("CUSTOM TEAMS SMOKE pointer swap from=%d to=%d hit=1 overlap=1",from,to);
}
static bool smokeSelect(int index){
    if(!control || pending || !revision || !ui::active(control->get()))return false;
    static ULONGLONG settle=0;
    static bool scrolled=false;
    if(GetTickCount64()<settle)return false;
    Root dropdown(control->get());
    if(!ba_match_loading::boolean(ba::call(dropdown.get(),"IsInteractable")))return false;
    if(!ba_match_loading::boolean(ba::call(dropdown.get(),"get_IsExpanded"))){
        ba_practice_maps::smokeClick(dropdown.get(),true,nullptr,nullptr,true);
        wire::require(ba_match_loading::boolean(ba::call(dropdown.get(),"get_IsExpanded")),
            "Custom host pointer failed to open GameModeDropdown");
        scrolled=false;settle=GetTickCount64()+350;
        return false;
    }
    Root items(ba::get<Obj>(dropdown.get(),"m_Items"));
    wire::require(items.get() && ba_local::count(items.get())==wire::teamOptionCount && index>=0 && index<wire::teamOptionCount,
        "Custom game mode dropdown rows");
    Root row(ba_bootstrap::item(items.get(),index));
    Root toggle(ba::get<Obj>(row.get(),"m_Toggle"));
    wire::require(toggle.get() && ui::active(toggle.get()) &&
        ba_match_loading::boolean(ba::call(toggle.get(),"IsInteractable")),"Custom game mode row disabled");
    if(!scrolled) {
        Root type(ui::reflectedType("UnityEngine.UI","ScrollRect"));
        void* find[]={type.get()};
        Root scroll(ba::call(toggle.get(),"GetComponentInParent",1,find));
        wire::require(scroll.get(),"Custom dropdown missing scroll view");
        float fraction=1.f-static_cast<float>(index)/(wire::teamOptionCount-1);
        void* args[]={&fraction};
        ba::call(scroll.get(),"set_verticalNormalizedPosition",1,args);
        scrolled=true;settle=GetTickCount64()+200;return false;
    }
    ba_practice_maps::smokeClick(toggle.get(),true,nullptr,nullptr,true);
    wire::require(ba::get<int>(dropdown.get(),"m_Value")==index,"Custom pointer selected wrong game mode");
    ba::log("CUSTOM TEAMS SMOKE original GameModeDropdown pointer index=%d",index);
    return true;
}
}
