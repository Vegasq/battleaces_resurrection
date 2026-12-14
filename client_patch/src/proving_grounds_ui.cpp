#pragma once
namespace ba_rating {
namespace grounds {
namespace ui=ba_practice_settings_ui;
using ba_match_loading::setObject;
using ba_match_loading::setValue;
using ba_tables::require;
static void icon(Obj slot,uint32_t unit) {
    Obj reward=ba::get<Obj>(slot,"_rewardItemVM");
    auto prefab=ba::get<uint32_t>(reward,"_unitRewardPrefab");
    void* args[]={&prefab};ba::call(reward,"AssignPreviewUIObject",1,args);
    Obj view=ba::get<Obj>(reward,"_previewUIObject");
    require(view && ba::klass(view)==ba::find_class("Uncapped.UI","UnitVM"),"no blueprint icon");
    Root data(ba::api<Obj(*)(Obj)>("il2cpp_object_new")(ba::find_class("Uncapped.UI","UnitModel")));
    void* dataArgs[]={&unit};ba::call(data.get(),".ctor",1,dataArgs);
    setObject(view,"set_Model",data.get());
}
// The original screen only offers Back. Let a retired or paused profile
// opt in explicitly, without writing anything just for viewing rewards.
struct Start {
    ba_pass::Surface surface;
    std::unique_ptr<Root> toggle;
    explicit Start(Obj vm,bool saveFailed=false) {
        Root parent(ba::call(vm,"get_transform"));
        Root rect(surface.box(parent.get(),{0,0},{157,92},{214,46},{.15f,.68f,.91f,1}));
        Root go(ba::call(rect.get(),"get_gameObject"));
        Root image(ui::component(rect.get(),"UnityEngine.UI","Image"));
        require(image.get(),"missing start graphic");
        setValue(image.get(),"set_raycastTarget",true);
        toggle=std::make_unique<Root>(ba_match_loading::add(go.get(),"UnityEngine.UI","Toggle"));
        setObject(toggle->get(),"set_targetGraphic",image.get());
        setValue(toggle->get(),"set_isOn",false);
        surface.box(rect.get(),{.5f,.5f},{},{210,42},{.025f,.15f,.25f,1});
        const char* caption=profile.fixed?(profile.wins==graduation?"START ON AUTO":"RESUME ON AUTO"):"START SERIES";
        surface.text(rect.get(),saveFailed?"RETRY SAVE":caption,0,0,204,40,21,514);
    }
    ~Start(){try{surface.clear();}catch(...){}}
    bool pressed() {
        if(!ba_tables::boolean(ba::call(toggle->get(),"get_isOn")))return false;
        setValue(toggle->get(),"set_isOn",false);
        return true;
    }
};
static void beginSeries() {
    auto next=match(profile.player);
    next.wins=profile.wins==graduation?0:profile.wins;
    write(ba_native_settings::prepareSession(),next);
    profile=next;
    ba::log("Proving Grounds activated: rating=%d wins=%d",profile.player,profile.wins);
}
// A two-field legacy record means "no active series". It can also come
// from opting out, so it is not evidence of five victories. Offer a fresh
// preview unless this session just awarded the fifth win.
static int visibleWins() {
    return profile.wins==graduation && result.provingWins!=graduation?0:profile.wins;
}
struct View {
    int key;
    Root model,button;
    ULONGLONG badgeAt=GetTickCount64()+500;
    std::unique_ptr<Start> start;
    int wins=profile.wins;
    bool fixed=profile.fixed;
    ULONGLONG labelsAt=0;
    unsigned shown=0;
    bool opened=false;
    View(int id,Obj old,Obj control):key(id),model(seriesModel(old,visibleWins(),false)),button(control){}
    void badge() {
        if(!badgeAt || GetTickCount64()<badgeAt)return;
        badgeAt=0;
        Root label(ui::findChild(button.get(),"FTUEProgress"));
        if(!label.get())return;
        Root tmp(ui::component(label.get(),"TMPro","TextMeshProUGUI"));
        if(!tmp.get())return;
        auto value=ba_catalog::utf8(ba::call(tmp.get(),"get_text"));
        if(value.find("Progress")!=0 && value!="Start series" && value.find("Paused")!=0)return;
        std::string next=wins==graduation && visibleWins()==0?"Start series":
            std::string(fixed?"Paused  ":"Progress: ")+std::to_string(visibleWins())+" / 5";
        Root text(ba::str(next.c_str()));
        setObject(tmp.get(),"set_text",text.get());
    }
    void display(Obj vm) {
        Obj bound=ba::call(vm,"get_Model");
        if(!opened || bound!=model.get()) {
            if(bound==model.get())ba::call(vm,"RefreshViewModel");
            else setObject(vm,"set_Model",model.get());
            int index=visibleWins()==graduation?graduation-1:visibleWins();
            bool animate=false;
            void* args[]={&index,&animate};ba::call(vm,"SelectItemByLevel",2,args);
            Root slots(ba_pass::children(vm,"ProgressionRewardItemVM"));
            require(ba_catalog::length(slots.get())==graduation,"unexpected reward slots");
            for(size_t i=0;i<graduation;++i) {
                Obj slot=ba_catalog::arrayAt(slots.get(),i);
                Obj item=ba::call(slot,"get_Model");
                auto unit=blueprint(item);
                if(unit)icon(slot,unit);
            }
            if(profile.fixed || profile.wins==graduation)start=std::make_unique<Start>(vm);
            labelsAt=GetTickCount64()+450;
            opened=true;shown=0;
            ba::log("Proving Grounds opened: wins=%d inactive=%d",visibleWins(),profile.wins==graduation);
        }
        if(labelsAt && GetTickCount64()>=labelsAt) {
            rewardLabels(vm,true);
            labelsAt=0;
        }
        Obj item=ba::get<Obj>(vm,"_currentSelectedRewardItem");
        if(!item)return;
        auto level=ba::get<uint32_t>(item,"<RequiredLevel>k__BackingField");
        if(!level || level==shown)return;
        auto unit=blueprint(item);
        if(unit) {
            show(vm,"_previewItemEntitlementType","set_PreviewItemEntitlementType",2);
            Obj viewer=ba::get<Obj>(vm,"_unitPreviewVM");
            require(viewer,"missing blueprint preview");
            void* args[]={&unit};ba::call(viewer,"PreviewUnit",1,args);
        }
        ba::log("Proving Grounds selection: level=%u unit=%u",level,unit);
        if(level==graduation)labelsAt=GetTickCount64()+350;
        shown=level;
    }
};
static auto& view=*new std::unique_ptr<View>();
static void exercise(Obj button,Obj vm) {
    if(!proof() || !ba::flag(L"-grounds-proof"))return;
    static int stage=0;
    static const int rating=profile.player;
    static const int wins=profile.wins==graduation?0:profile.wins;
    const auto now=GetTickCount64();
    static ULONGLONG due=now+3300;
    if(now<due || stage>=8)return;
    due=now+1700;
    if(stage!=0 && stage!=5 && stage!=7)require(vm,"missing screen");
    if(stage==0) {
        Root click(ui::component(button,"Doozy.Runtime.UIManager.Components","UIButton"));
        require(click.get() && ui::selectable(click.get()),"inactive button");
        ba::call(click.get(),"Click");
    } else if(stage==1 || stage==3) {
        if(stage==3)require(!profile.fixed && profile.wins==wins && profile.player==rating,"series activation failed");
        capture(stage==1?L"grounds":L"groundsLast");
        due=now+400;
    } else if(stage==2) {
        if(view->start)ba_practice_maps::smokeClick(view->start->toggle->get());
        else {
            Root slots(ba_pass::children(vm,"ProgressionRewardItemVM"));
            Obj slot=ba_catalog::arrayAt(slots.get(),4);
            ba::call(slot,"OnItemSelected");
        }
    } else if(stage==4 || stage==6) {
        Root back(ui::findChild(vm,"BackButtonContainer/BackButton"));
        require(back.get(),"missing Back");
        Root click(ui::component(back.get(),"Doozy.Runtime.UIManager.Components","UIButton"));
        require(click.get(),"missing Back button");ba::call(click.get(),"Click");
    } else if(stage==5) {
        require(!vm,"Back did not close");
        ba::call(button,"OnProvingGroundsButtonClicked");
    } else {
        require(!vm,"reopened screen still active");
        auto saved=read(ba_native_settings::prepareSession());
        require(!saved.fixed && saved.wins==wins && saved.player==rating,"series state not saved");
        capture(L"return");ba::log("PG PROOF done");
    }
    ++stage;
}
static void update(Obj main) {
    prepareRewards();
    if(!rewards.get())return;
    auto id=ba_catalog::unbox<int>(ba::call(main,"GetInstanceID"));
    if(!view || view->key!=id || view->wins!=profile.wins || view->fixed!=profile.fixed ||
       !initialized(view->button.get())) {
        Root group(ui::findChild(main,"LeftMenus/LeftButtons/FTUEButtonContainer"));
        require(group.get(),"container missing");
        Root control(ui::findChild(group.get(),"FTUEButton"));
        require(control.get(),"button missing");
        Root button(ui::component(control.get(),"Uncapped.UI","ProvingGroundsButtonVM"));
        require(button.get(),"model missing");
        Obj service=ba::get<Obj>(button.get(),"_serviceManager");
        if(!service)return;
        Root go(ui::gameObject(group.get()));setValue(go.get(),"SetActive",true);
        Root btn(ui::gameObject(control.get()));setValue(btn.get(),"SetActive",true);
        Obj old=ba::get<Obj>(service,"_provingGrounds");
        auto next=std::make_unique<View>(id,old,button.get());
        setObject(button.get(),"set_Model",next->model.get());
        view=std::move(next);
        ba::log("Proving Grounds menu: wins=%d fixed=%d active=%d",visibleWins(),profile.fixed,ui::active(control.get()));
    }
    view->badge();
    Root parent(ba::call(main,"get_transform")),root(ba::call(parent.get(),"get_root"));
    Root screen(ui::findChild(root.get(),"UIMenuCanvas/FTUERewardsScreen(Clone)"));
    Obj vm=screen.get()?ui::component(screen.get(),"Uncapped.UI","ProvingGroundsScreenVM"):nullptr;
    if(!initialized(vm))vm=nullptr;
    if(vm) {
        view->display(vm);
        if(view->start && view->start->pressed()) {
            try {beginSeries();}
            catch(const std::exception& e) {
                ba::log("Proving Grounds save failed: %s",e.what());
                view->start=std::make_unique<Start>(vm,true);
                return;
            }
            view.reset();
            return;
        }
    } else {
        view->opened=false;
        view->start.reset();
    }
    exercise(view->button.get(),vm);
}
}
static void seriesMenu(Obj main) {
    static bool failed=false;
    if(!main){grounds::view.reset();return;}
    if(!failed)try{grounds::update(main);}
    catch(const std::exception& e){failed=true;ba::log("PG menu unavailable: %s",e.what());}
}
}
