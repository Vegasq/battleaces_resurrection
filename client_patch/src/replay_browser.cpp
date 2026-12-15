#pragma once
// The retail Debug/ReplayUI prefab lacks its Load controller. Reuse the
// menu's own Doozy buttons, the profile replay directory and original loader.
namespace ba_library {
using ba::Obj;
using ba_local::Root;
using ba_native_settings::require;
using ba_ace::Click;
using ba_ace::visible;
using ba_match_loading::Vec2;
using ba_match_loading::setObject;
using ba_match_loading::setValue;
namespace ui=ba_practice_settings_ui;
namespace reader=ba_native_replay_reader;
constexpr int pageSize=5;
struct Recording {
    std::wstring leaf;
    FILETIME saved;
    std::string label;
    bool valid=false;
    void preview() {
        try {
            auto info=reader::decode(leaf,nullptr,true);
            require(info.failure.empty() && info.identity && info.limits && info.disposed==3 && !info.cleanupErrors,
                    "incomplete or unsupported recording");
            SYSTEMTIME utc{},date{};
            require(FileTimeToSystemTime(&saved,&utc) && SystemTimeToTzSpecificLocalTime(nullptr,&utc,&date),"replay time");
            char stamp[96];
            const int seconds=info.frames/20;
            sprintf_s(stamp,"%04u-%02u-%02u     %02u:%02u       /       %s       /       %d:%02d",
                date.wYear,date.wMonth,date.wDay,date.wHour,date.wMinute,info.mode.c_str(),seconds/60,seconds%60);
            label=info.teams[0]+"   vs   "+info.teams[1]+"\n<color=#80CDEF>"+stamp+"</color>";
            valid=true;
        } catch(const std::exception&) {
            label="Recording incomplete or incompatible";
        }
    }
};
static std::vector<Recording> recordings() {
    auto& dir=ba_native_storage::destination(ba_native_storage::Kind::Replays).directory;
    std::vector<Recording> files;
    reader::Find search;WIN32_FIND_DATAW data{};
    search.handle=FindFirstFileW((dir.apiPath()+L"\\*.rep").c_str(),&data);
    if(search.handle==INVALID_HANDLE_VALUE) {
        require(GetLastError()==ERROR_FILE_NOT_FOUND,"cannot open replay folder");return files;
    }
    do {
        if(data.dwFileAttributes&(FILE_ATTRIBUTE_DIRECTORY|FILE_ATTRIBUTE_REPARSE_POINT))continue;
        const std::wstring name=data.cFileName;
        if(name.size()<5 || _wcsicmp(name.c_str()+name.size()-4,L".rep"))continue;
        files.push_back({name,data.ftLastWriteTime,{}});
    }while(FindNextFileW(search.handle,&data));
    require(GetLastError()==ERROR_NO_MORE_FILES,"cannot read replay folder");
    std::sort(files.begin(),files.end(),[](const Recording& a,const Recording& b) {
        const int order=CompareFileTime(&a.saved,&b.saved);
        return order?order>0:a.leaf<b.leaf;
    });
    return files;
}
struct Action {
    Root rect;
    Click signal;
    static Obj copy(Obj original,Obj parent,const char* name) {
        Root found(ui::findChild(parent,name));
        if(found.get())return found.get();
        bool world=false;void* args[]={original,parent,&world};
        Root tr(ba::invoke(ba::find_class("UnityEngine","Object"),nullptr,"Internal_CloneSingleWithParent",3,args));
        require(tr.get(),"menu button copy");
        Root key(ba::str(name));setObject(tr.get(),"set_name",key.get());
        visible(tr.get(),false);
        return tr.get();
    }
    static Obj connect(Obj tr) {
        Root b(ui::component(tr,"Doozy.Runtime.UIManager.Components","UIButton"));
        require(b.get(),"replay button missing");
        // A clone also inherits MainMenu/CosmeticScreen. Give only the
        // copy the stock unbound ID before reconnecting its click behaviour.
        Root source(ba::get<Obj>(b.get(),"Id"));
        require(source.get(),"missing menu button ID");
        Root id(ba::call(source.get(),"MemberwiseClone")),none(ba::str("None"));
        ba::set<Obj>(id.get(),"Category",none.get());
        ba::set<Obj>(id.get(),"Name",none.get());
        ba::set<Obj>(b.get(),"Id",id.get());
        ba_ace::connectAudio(tr,b.get());
        setValue(b.get(),"set_interactable",true);
        return b.get();
    }
    Action(Obj original,Obj parent,const char* name,const std::string& label,float x=0,float y=0,float width=0,float height=52):
        rect(copy(original,parent,name)),signal(connect(rect.get())) {
        if(width) {
            setValue(rect.get(),"set_anchorMin",Vec2{.5f,.5f});
            setValue(rect.get(),"set_anchorMax",Vec2{.5f,.5f});
            setValue(rect.get(),"set_anchoredPosition",Vec2{x,y});
            setValue(rect.get(),"set_sizeDelta",Vec2{width,height});
        }
        set(label);
        visible(rect.get(),true);
    }
    void set(const std::string& label,bool enabled=true) {
        ba_ace::text(rect.get(),"ButtonName",label);
        setValue(signal.control.get(),"set_interactable",enabled);
    }
    bool hit(){return signal.pressed();}
    void tap(){ba_ace::tap(signal.control.get());}
};
enum class Page { Closed,Replays,Developer };
struct Menu {
    int key;
    Root original,group,play;
    Action browse;
    std::unique_ptr<Action> dev,back,previous,next,pick;
    std::array<std::unique_ptr<Action>,pageSize> rows,watch;
    std::vector<std::unique_ptr<Root>> created;
    std::unique_ptr<Root> panel,title;
    std::array<std::unique_ptr<Root>,4> details;
    std::vector<Recording> files;
    int first=0,rendered=0;
    Page page=Page::Closed;
    int sample=0;
    ULONGLONG since=0;
    Menu(Obj main,int id):key(id),original(ba_ace::child(main,"LeftMenus/LeftButtons/CosmeticsButton")),
        group(ba_ace::child(main,"LeftMenus/LeftButtons")),play(ba_ace::child(main,"PlayContent")),
        browse(original.get(),group.get(),"ResurrectionReplays","REPLAYS") {
        if(ba_ace::developerMenu)dev=std::make_unique<Action>(original.get(),group.get(),"ResurrectionDeveloper","DEVELOPER");
        ba::log("Replay browser ready: developer=%d",int(bool(dev)));
    }
    void build() {
        Root main(ba::call(play.get(),"get_parent"));
        Root go(ba_match_loading::makeObject("ResurrectionReplayBrowser",created));
        setValue(go.get(),"SetActive",false);
        Root tr(ba_practice_maps::rectangle(go.get(),main.get(),{.5f,.5f},{.5f,.5f},{.5f,.5f},{0,0},{1100,620}));
        Root source(ba_ace::child(original.get(),"ButtonName"));
        Root label(ui::component(source.get(),"TMPro","TextMeshProUGUI"));
        Root font(ba::call(label.get(),"get_font"));
        Root heading(ba_match_loading::makeObject("Heading",created));
        title=std::make_unique<Root>(ba_practice_maps::label(heading.get(),tr.get(),font.get(),514,{-50,-565},{0,276}));
        setValue(title->get(),"set_fontSizeMax",31.f);
        if(dev)for(int i=0;i<int(details.size());++i) {
            Root line(ba_match_loading::makeObject("ClientInfo",created));
            details[i]=std::make_unique<Root>(ba_practice_maps::label(line.get(),tr.get(),font.get(),
                514,{-80,-538},{0,166.f-i*102.f}));
            setValue(details[i]->get(),"set_fontSizeMax",26.f);
        }
        auto add=[&](const char* name,const char* value,float x,float width) {
            return std::make_unique<Action>(original.get(),tr.get(),name,value,x,-250.f,width);
        };
        back=add("Back","BACK",-411,218);
        previous=add("Previous","PREVIOUS",-158,218);
        next=add("Next","NEXT",95,218);
        pick=add("Load","LOAD REPLAY FILE",379,282);
        for(int i=0;i<pageSize;i++) {
            const float y=178.f-84.f*i;
            rows[i]=std::make_unique<Action>(original.get(),tr.get(),("Match"+std::to_string(i)).c_str(),"",-97.f,y,846.f,76.f);
            watch[i]=std::make_unique<Action>(original.get(),tr.get(),("Watch"+std::to_string(i)).c_str(),"WATCH",434.f,y,172.f,76.f);
        }
        panel=std::make_unique<Root>(go.get());
    }
    void info(int index,const std::string& heading,const std::string& value) {
        Root line(ba::str(("<color=#80CDEF><size=18>"+heading+"</size></color>\n"+value).c_str()));
        setObject(details[index]->get(),"set_text",line.get());
    }
    void display(int offset) {
        rendered=0;first=offset;
        const bool library=page==Page::Replays;
        const auto count=int(files.size());
        const std::string caption=!library?"DEVELOPER   /   CLIENT INFORMATION":
            count?"REPLAYS       "+std::to_string(1+first/pageSize)+" / "+std::to_string((count+pageSize-1)/pageSize):
            "REPLAYS   /   NO SAVED MATCHES";
        Root str(ba::str(caption.c_str()));setObject(title->get(),"set_text",str.get());
        visible(previous->rect.get(),library);visible(next->rect.get(),library);
        previous->set("PREVIOUS",first>0);next->set("NEXT",first+pageSize<count);
        for(auto& line:details)if(line)visible(line->get(),!library);
        for(int i=0;i<pageSize;i++) {
            const bool show=library && first+i<count;
            visible(rows[i]->rect.get(),show);
            visible(watch[i]->rect.get(),false);
            if(show)rows[i]->set("...",false);
        }
        if(!library) {
            info(0,"CLIENT",ba_settings_connection::buildLabel()+"     /     GAME BUILD 37822");
            info(1,"LOCAL PROFILE",ba_native_settings::session->profile()+"     /     "+std::to_string(count)+" REPLAYS");
            info(3,"PERFORMANCE","Measuring...");
            since=0;
        }
    }
    void close() {
        if(page==Page::Closed)return;
        if(panel && ba_practice_maps::alive(panel->get()))setValue(panel->get(),"SetActive",false);
        if(ba_practice_maps::alive(play.get()))visible(play.get(),true);
        page=Page::Closed;
    }
    void show(Page selected) {
        if(page==selected){close();return;}
        if(page==Page::Closed && !ui::active(play.get()))return;
        if(!panel)build();
        files=recordings();
        page=selected;
        display(0);
        visible(play.get(),false);
        setValue(panel->get(),"SetActive",true);
        ba::log("Replay browser opened: developer=%d files=%zu",int(page==Page::Developer),files.size());
    }
    void update(Obj front,ULONGLONG now) {
        if(browse.hit()){show(Page::Replays);return;}
        if(dev && dev->hit()){show(Page::Developer);return;}
        if(page==Page::Closed)return;
        if(back->hit()){close();return;}
        if(pick->hit()) {
            if(ba_replay_entry::request(front,L""))close();
            return;
        }
        if(page==Page::Developer) {
            if(!since || now-since>=750) {
                int frame=ba_match_loading::frame();
                if(since && frame>sample) {
                    char timing[120];
                    const double ms=double(now-since)/double(frame-sample);
                    sprintf_s(timing,"%.0f FPS     /     %.2f ms PER FRAME",1000/ms,ms);
                    info(3,"PERFORMANCE",timing);
                }
                since=now;sample=frame;
                info(2,"CONNECTION",ba_settings_connection::statusLine());
            }
            return;
        }
        if(previous->hit() && first>0){display(first-pageSize);return;}
        if(next->hit() && first+pageSize<int(files.size())){display(first+pageSize);return;}
        for(int i=0;i<rendered;i++) {
            bool playRow=rows[i]->hit(),playButton=watch[i]->hit();
            if(!playRow && !playButton)continue;
            auto& item=files[first+i];
            if(item.valid && ba_replay_entry::request(front,ba_native_storage::replay->directory.apiPath()+L"\\"+item.leaf))close();
            return;
        }
        // Decode at most one visible recording per menu poll. Never load a
        // simulation or enumerate the whole library's contents on startup.
        if(rendered<pageSize && first+rendered<int(files.size())) {
            auto& item=files[first+rendered];
            if(item.label.empty())item.preview();
            rows[rendered]->set(item.label,item.valid);
            visible(watch[rendered]->rect.get(),true);
            watch[rendered]->set("WATCH",item.valid);
            ++rendered;
        }
    }
    ~Menu() {
        try {
            close();
            if(panel)ba_practice_maps::destroy(panel->get());
        }catch(...){}
    }
};
static auto& view=*new std::unique_ptr<Menu>();
static void leave(){view.reset();}
// Muted, isolated test profiles only. Exercise the same Doozy events as
// physical clicks and the game's own Leave callback, never advance a world.
static void exercise() {
    if(!ba_rating::proof() || !ba::flag(L"-noaudio") || !ba::flag(L"-native-quit-gate-smoke"))return;
    static unsigned step=0,played=0;
    const auto now=GetTickCount64();
    static auto due=now+3200;
    if(now<due || step>=11)return;
    try {
        if(step==7 || step==8) {
            if(!ba_client::replayWorld())return;
            Root replay(ba::get<Obj>(ba::owner,"<Replay>k__BackingField"));
            Root sim(ba::get<Obj>(replay.get(),"_simulation"));
            if(!ba::read<uint64_t>(sim.get(),0x1a8) || ba::read<int>(sim.get(),0xac)<120)return;
            if(step==7){ba_rating::capture(played?L"second":L"watch");step++;due=now+800;return;}
            Root type(ui::reflectedType("Uncapped","ConcedeFlowUIController"));void* args[]={type.get()};
            Root values(ba::invoke(ba::find_class("UnityEngine","Resources"),nullptr,"FindObjectsOfTypeAll",1,args));
            for(size_t i=0;i<ui::arrayCount(values.get(),64);++i) {
                Obj c=ui::arrayItem(values.get(),i);
                if(ba::get<Obj>(c,"_simulation")!=sim.get() || !ui::active(c))continue;
                ba::call(c,"ReplayEndGame");++played;step++;due=now+2400;return;
            }
            return;
        }
        if(!view || ba_client::replayWorld())return;
        due=now+1250;
        switch(step) {
            case 0: if(view->dev)view->dev->tap();break;
            case 1: if(view->dev){require(view->page==Page::Developer,"developer menu");ba_rating::capture(L"developer");}break;
            case 2: view->browse.tap();break;
            case 3: require(view->page==Page::Replays && view->rendered==pageSize,"first page");ba_rating::capture(L"library");break;
            case 4: view->next->tap();break;
            case 5: require(view->first==pageSize,"next page");ba_rating::capture(L"next");view->previous->tap();break;
            case 6: require(!view->first && view->files[0].valid,"selected replay");view->watch[0]->tap();break;
            case 9: view->browse.tap();break;
            case 10:
                require(view->page==Page::Replays,"reopen");
                if(played==1) {view->rows[1]->tap();step=7;return;}
                view->back->tap();ba::log("Replay browser proof done");break;
        }
        ba::log("Replay browser proof step=%u",step++);
    }catch(const std::exception& e){ba::log("Replay browser proof failed: %s",e.what());step=11;}
}
static void menu(Obj front,Obj main,ULONGLONG now) {
    static ULONGLONG retry=0;
    if(now<retry)return;
    try {
        if(!ui::active(main) || ba_client::worldOwner!=ba_client::Owner::None ||
           ba_public::active() || ba::get<int>(front,"_matchmakingStatus")==5) {
            if(view)view->close();
            return;
        }
        const int key=ba_pass::menuView->key;
        if(!view || view->key!=key || !ba_practice_maps::alive(view->browse.rect.get())) {
            leave();view=std::make_unique<Menu>(main,key);
        }
        view->update(front,now);
    }catch(const std::exception& e) {
        ba::log("Replay browser unavailable: %s",e.what());leave();retry=now+4000;
    }
}
}
