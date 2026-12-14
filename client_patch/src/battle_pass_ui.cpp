#pragma once
// Local Unity UI attached to the existing menu and match result. Objects
// follow the lifetime and visibility of those views, including Continue.
namespace ba_pass {
using ba_match_loading::Vec2;
using ba_match_loading::Color;
using ba_match_loading::setValue;
using ba_match_loading::setObject;
using ba_match_loading::add;

struct Surface {
    std::vector<std::unique_ptr<Root>> nodes;
    Root font;
    explicit Surface():font(ba::invoke(ba::find_class("TMPro","TMP_Settings"),nullptr,"get_defaultFontAsset",0)){}
    Obj box(Obj parent,Vec2 anchor,Vec2 pos,Vec2 size,Color color,bool fill=false,Obj* image=nullptr) {
        Obj go=ba_match_loading::makeObject("Warpath",nodes);
        Root rect(ba_practice_maps::rectangle(go,parent,fill?Vec2{0,0}:anchor,fill?Vec2{1,1}:anchor,
                                              {.5f,.5f},pos,size));
        Root bg(add(go,"UnityEngine.UI","Image"));
        setValue(bg.get(),"set_color",color);
        setValue(bg.get(),"set_raycastTarget",fill);
        if(image)*image=bg.get();
        return rect.get();
    }
    void text(Obj parent,const std::string& value,float x,float y,float w,float h,float pt,int alignment=513) {
        Obj go=ba_match_loading::makeObject("WarpathLabel",nodes);
        Root rect(ba_practice_maps::rectangle(go,parent,{.5f,.5f},{.5f,.5f},{.5f,.5f},{x,y},{w,h}));
        Root tmp(add(go,"TMPro","TextMeshProUGUI"));
        setObject(tmp.get(),"set_font",font.get());
        setValue(tmp.get(),"set_raycastTarget",false);
        setValue(tmp.get(),"set_alignment",alignment);
        setValue(tmp.get(),"set_fontSize",pt);
        setValue(tmp.get(),"set_enableAutoSizing",true);
        setValue(tmp.get(),"set_fontSizeMin",pt*.7f);
        setValue(tmp.get(),"set_fontSizeMax",pt);
        Root caption(ba::str(value.c_str()));setObject(tmp.get(),"set_text",caption.get());
    }
    void bar(Obj parent,float y,float width) {
        const float fraction=progress.xp==maxXP?1.f:float(progress.xp%step)/step;
        box(parent,{.5f,.5f},{0,y},{width,6},{.10f,.19f,.28f,1});
        if(fraction>0)box(parent,{.5f,.5f},{(fraction-1)*width/2,y},{fraction*width,6},{.20f,.80f,1,1});
    }
    void clear() {
        if(!nodes.empty())ba_practice_maps::destroy(nodes.front()->get());
        nodes.clear();
    }
};

static std::string meter() {
    return progress.xp==maxXP?"COMPLETE":std::to_string(progress.xp%step)+" / 5500 XP";
}
static std::string level() {return "LEVEL "+std::to_string(progress.level())+" / 20";}
static Obj button(Obj parent,Surface& surface,Color background) {
    Obj image=nullptr;
    Root rect(surface.box(parent,{},{},{},background,true,&image));
    Root go(ba::call(rect.get(),"get_gameObject"));
    Root toggle(add(go.get(),"UnityEngine.UI","Toggle"));
    setObject(toggle.get(),"set_targetGraphic",image);
    setValue(toggle.get(),"set_transition",0);
    setValue(toggle.get(),"set_isOn",false);
    return toggle.get();
}
static bool pressed(Obj toggle) {
    if(!ba_tables::boolean(ba::call(toggle,"get_isOn")))return false;
    setValue(toggle,"set_isOn",false);return true;
}
struct Menu {
    Surface badge,panel;
    std::unique_ptr<Root> opener,closer;
    int id;
    explicit Menu(int key):id(key){}
    void close() {
        panel.clear();closer.reset();
    }
    void open(Obj main) {
        Root parent(ba::call(main,"get_transform"));
        closer=std::make_unique<Root>(button(parent.get(),panel,{.005f,.02f,.04f,.94f}));
        Root bg(ba::call(closer->get(),"get_transform"));
        Root card(panel.box(bg.get(),{.5f,.5f},{},{1180,790},{.035f,.07f,.118f,1}));
        panel.box(card.get(),{.5f,.5f},{0,393},{1180,4},{1,.77f,.17f,1});
        panel.text(card.get(),"<color=#FFCC40>SEASON 1</color>    BATTLE PASS",0,335,1080,58,38);
        panel.text(card.get(),level()+"     <color=#65DCFF>"+meter()+"</color>",0,335,1080,52,25,516);
        panel.bar(card.get(),285,1080);
        panel.text(card.get(),progress.all?"All cosmetics available. Play to keep earning XP.":
            "Earn 90 XP per minute in completed matches, up to 900 XP per match.",0,245,1080,42,23);
        for(int i=0;i<tiers;++i) {
            const bool earned=i<progress.level(),next=i==progress.level();
            const float x=i<10?-275.f:275.f,y=187.f-49*(i%10);
            panel.box(card.get(),{.5f,.5f},{x,y},{530,44},next?Color{.08f,.24f,.33f,1}:Color{.055f,.115f,.18f,1});
            panel.text(card.get(),"<color=#75DFFF>"+std::to_string(i+1)+"</color>",x-227,y,48,36,22);
            panel.text(card.get(),rewards[i].label,x-20,y,357,38,22);
            std::string status=earned?"<color=#69E49B>EARNED</color>":next?"<color=#FFCE45>NEXT</color>":
                "<color=#96AEC1>"+std::to_string((i+1)*step)+" XP</color>";
            panel.text(card.get(),status,x+199,y,111,36,17,516);
        }
        panel.text(card.get(),"<color=#94B6CB>Equip rewards in Cosmetics. Click anywhere to close.</color>",0,-331,1070,44,24,514);
    }
};
static auto& menuView=*new std::unique_ptr<Menu>();
static auto& summary=*new std::unique_ptr<Surface>();
static std::string resultId;
static void menu(Obj main,ULONGLONG now) {
    static ULONGLONG proofAt=0;
    static bool captured=false,proofClosed=false;
    const int key=ba_catalog::unbox<int>(ba::call(main,"GetInstanceID"));
    if(!menuView || menuView->id!=key) {
        Root path(ba::str("LeftMenus/LeftButtons/BattlepassButton"));
        Root parent(ba::call(main,"get_transform"));void* args[]={path.get()};
        Root original(ba::call(parent.get(),"Find",1,args));
        require(original.get(),"season button missing");
        auto m=std::make_unique<Menu>(key);
        m->opener=std::make_unique<Root>(button(original.get(),m->badge,{.025f,.068f,.108f,1}));
        Root rect(ba::call(m->opener->get(),"get_transform"));
        m->badge.text(rect.get(),"<color=#FFCC44>BATTLE PASS</color>",0,11,192,24,18,514);
        m->badge.text(rect.get(),"<color=#6ADFFF>"+level()+"</color>",0,-10,192,23,16,514);
        m->badge.bar(rect.get(),-28,172);
        menuView=std::move(m);
        ba::log("Battle Pass menu: tier=%d",progress.level());
        if(!proofAt && !captured && ba_rating::proof() && ba::flag(L"-pass-proof"))proofAt=now;
    }
    auto& v=*menuView;
    if(proofAt && now>=proofAt+750 && !v.closer)ba_practice_maps::smokeClick(v.opener->get());
    if(v.closer) {
        if(proofAt && now>=proofAt+1600) {
            ba_rating::capture(L"pass");proofAt=0;captured=true;return;
        }
        if(captured && !proofClosed) {
            ba_practice_maps::smokeClick(v.closer->get());proofClosed=true;
        }
        if(pressed(v.closer->get())){v.close();ba::log("Battle Pass closed");}
    } else if(pressed(v.opener->get()))v.open(main);
}
static void result(Obj vm) {
    if(resultId==shownMatch)return;
    auto s=std::make_unique<Surface>();
    Root parent(ba::call(vm,"get_transform"));
    const int n=progress.level();
    const bool gained=(progress.xp-earnedXP)/step<n;
    const std::string title="<color=#FFCC44>BATTLE PASS</color>";
    const std::string points="<color=#69E49B>+"+std::to_string(earnedXP)+" XP</color>";
    const std::string status=gained?"<color=#69E49B>EARNED</color>":
        n==tiers?"":"<color=#68DCFF>NEXT</color>";
    const std::string item=gained?rewards[n-1].label:n==tiers?"All 20 rewards earned":rewards[n].label;
    const Color bg{.03f,.075f,.13f,.96f};
    if(shownMode==1) {
        Root card(s->box(parent.get(),{.5f,.24f},{},{800,114},bg));
        s->text(card.get(),title+"     "+level(),0,29,740,36,22);
        s->text(card.get(),points+"      "+meter(),0,29,740,34,21,516);
        s->bar(card.get(),0,740);
        s->text(card.get(),status+"     "+item,0,-28,740,38,22,514);
    } else {
        // The second row of team decks extends to just above Continue.
        Root card(s->box(parent.get(),{.5f,.29f},{},{406,184},bg));
        s->text(card.get(),title+"     "+level(),0,61,370,32,21,514);
        s->text(card.get(),points+"     "+meter(),0,27,370,31,20,514);
        s->bar(card.get(),0,350);
        s->text(card.get(),status,0,-25,350,28,17,514);
        s->text(card.get(),item,0,-55,376,34,21,514);
    }
    resultId=shownMatch;summary=std::move(s);
    ba::log("Battle Pass summary: tier=%d new=%d",n,gained);
}
static void updateUI(Obj front) {
    if(!catalog || !ba_local_menu::ready(front) || GetCurrentThreadId()!=ba_dedicated_session::unityThread)return;
    static ULONGLONG next=0;
    static bool failed=false;
    const auto now=GetTickCount64();if(failed || now<next)return;
    next=now+90;
    try {
        if(ba_dedicated_session::inMenu()) {
            if(summary){summary->clear();summary.reset();}
            if(ba_practice::active() || !ba_dedicated_session::worldIdle(ba::read<Obj>(front,0xd8)))return;
            Obj controller=ba::get<Obj>(ba::owner,"<UIMenuController>k__BackingField");
            Obj main=controller?ba::get<Obj>(controller,"_mainMenu"):nullptr;
            if(ba_rating::initialized(main))menu(main,now);
            return;
        }
        if(menuView){menuView->close();menuView->badge.clear();menuView.reset();}
        if(shownMatch.empty() || !((ba_practice::state.result && shownMatch==ba_practice::state.match) ||
            (ba_dedicated_results::delivered && shownMatch==ba_dedicated_results::matchId)))return;
        Obj controller=ba::get<Obj>(ba::owner,"<UIPostGameController>k__BackingField");
        Obj fsm=controller?ba::get<Obj>(controller,"_fsm"):nullptr;
        Obj current=fsm?ba::get<Obj>(fsm,"_currentState"):nullptr;
        if(current && current==ba::get<Obj>(controller,"_matchResultState")) {
            Obj vm=ba::get<Obj>(current,"_matchResultVM");
            if(ba_rating::initialized(vm))result(vm);
        }
    } catch(const std::exception& e){ba::log("Battle Pass UI unavailable: %s",e.what());failed=true;}
}
}
