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
            Root easy(ui::optionData("2 vs AI - Easy")),normal(ui::optionData("2 vs AI - Normal")),hard(ui::optionData("2 vs AI - Hard"));
            control=std::make_unique<Root>(item.get());firstExtra=std::make_unique<Root>(easy.get());
            for(Obj extra:{easy.get(),normal.get(),hard.get()})ba_local::addItem(options.get(),extra);
            revision=0;
            ba::log("Custom native GameModeDropdown: 1v1, 2v2, co-op Easy/Normal/Hard");
        }else if(count!=5 || !control || control->get()!=item.get() || !firstExtra ||
                 ui::item(options.get(),2)!=firstExtra->get())return;
        const int expected=lobby.mode==5?2+lobby.difficulties[0]-17:lobby.mode-1;
        if(lobby.members.size()>2) {
            select(item.get(),expected);
            for(int i=4;i>=2;--i){void* args[]={&i};ba::call(options.get(),"RemoveAt",1,args);}
            reset();return;
        }
        if(pending)return;
        if(revision!=lobby.revision){select(item.get(),expected);revision=lobby.revision;return;}
        const int current=ba::get<int>(item.get(),"m_Value");
        if(current==shown || current<0 || current>=5 || !ba_community_match::operations.empty())return;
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
                    (level==17?"Easy":level==18?"Normal":"Hard");
                if(text.find(expected)!=std::string::npos)mask|=1<<bot;
            }
        }
    }
    ba::log("CUSTOM TEAMS SMOKE guest mode=%d selector=%s visibleBotMask=%d",lobby.mode,
        dropdown.get()?"disabled":"hidden",mask);
    return lobby.mode!=5 || mask==3;
}
static bool smokeSelect(int index){
    if(!control || pending || !revision || !ui::active(control->get()))return false;
    void* args[]={&index};ba::call(control->get(),"set_value",1,args);
    ba::log("CUSTOM TEAMS SMOKE original GameModeDropdown set_value index=%d",index);
    return true;
}
}
