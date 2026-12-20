#pragma once
// FriendsListScreen in build 37822. Keep the original pager, pooled rows
// and actions. Its Steam-backed model source must stay untouched.
namespace ba_party_friends {
using ba::Obj;using ba_local::Root;
namespace ui=ba_practice_settings_ui;
namespace native=ba_community_native;
namespace roster=ba_community_roster;
namespace wire=ba_community_wire;
using wire::require;
static Obj screen(){
    Root flow(ba::get<Obj>(ba::owner,"_menuFlowController"));if(!flow.get())return nullptr;
    Root graph(ba::get<Obj>(flow.get(),"_flowGraph"));if(!graph.get())return nullptr;
    Root node(ba::get<Obj>(graph.get(),"ActiveNode"));
    if(!ui::exact(node.get(),"Uncapped.UI","ShowUIObjectNode"))return nullptr;
    Root views(ba::get<Obj>(node.get(),"_uiObject"));if(!views.get())return nullptr;
    for(size_t i=0;i<ui::arrayCount(views.get(),32);++i){
        Obj view=ui::arrayItem(views.get(),i);
        if(ui::exact(view,"Uncapped.UI","UIFriendsListMainScreen") && roster::initialized(view) && ui::active(view))return view;
    }
    return nullptr;
}
static auto& owned=*new std::vector<std::unique_ptr<roster::Row>>();
static uint64_t revision=0;
static void forget(){
    // Pool release can happen before the next menu tick. Detach only our
    // own non-observed handle, never a later binding of a recycled row.
    for(const auto& item:owned){
        Obj row=item->row.get();
        if(!ba::read<bool>(row,0x50) && ba::read<Obj>(row,0x48)==item->model.get())
            ba::set<Obj>(row,"_model",nullptr);
    }
    owned.clear();revision=0;
}
static void releasePage(){
    if(owned.empty())return;
    Root view(screen());
    if(view.get()){
        Root pager(ba::get<Obj>(view.get(),"_pagerVM"));
        if(roster::initialized(pager.get())){
            Root items(ba::call(pager.get(),"get_CurrentPageVMs"));
            if(items.get() && ba_local::count(items.get())==int(owned.size())){
                for(int i=0;i<int(owned.size());++i)
                    if(ui::item(items.get(),i)!=owned[i]->row.get())return;
                ba::call(pager.get(),"ClearCurrentPage");
                ba::log("Community Friends rows released before menu teardown");
            }
        }
    }
    forget();
}
static void update(Obj front){
    static ULONGLONG due=0;
    const auto now=GetTickCount64();if(now<due)return;due=now+150;
    try{
        Root view(screen());
        if(!view.get() || ba::get<Obj>(view.get(),"_frontServerIntegration")!=front){
            forget();return;
        }
        Root pager(ba::get<Obj>(view.get(),"_pagerVM"));
        if(!roster::initialized(pager.get()))return;
        Root items(ba::call(pager.get(),"get_CurrentPageVMs"));
        if(!items.get())return;
        const int count=ba_local::count(items.get());
        if(count && count!=int(owned.size()))return;
        for(int i=0;i<count;++i)if(ui::item(items.get(),i)!=owned[i]->row.get() ||
           ba::read<Obj>(owned[i]->row.get(),0x48)!=owned[i]->model.get())return;
        const int capacity=ui::integer(ba::call(pager.get(),"get_PageCapacity"));
        std::vector<const wire::Player*> players;
        if(ba_community::online && native::installed && ba_lan::customCoopAvailable)
            for(const auto& player:native::directory.players)
                if(player.profile!=ba_community::welcome.profile)players.push_back(&player);
        int pages=capacity>0?(std::max)(1,(int(players.size())+capacity-1)/capacity):1;
        int page=std::clamp(ui::integer(ba::call(pager.get(),"get_CurrentPage")),1,pages);
        if(ui::integer(ba::call(pager.get(),"get_PageCount"))!=pages){void* args[]={&pages};ba::call(pager.get(),"set_PageCount",1,args);}
        if(ui::integer(ba::call(pager.get(),"get_CurrentPage"))!=page){void* args[]={&page};ba::call(pager.get(),"set_CurrentPage",1,args);}
        const int first=(page-1)*capacity;
        const int size=capacity>0?(std::min)(capacity,int(players.size())-first):int(players.size());
        const bool enabled=ba_community_invites::teamsAvailable() && native::authority.phase==wire::None && !ba::get<Obj>(front,"_party") &&
            ba_client::deckReady() && !ba_public::active() && ba_community_invites::operations.empty();
        if(count==size && revision==native::directory.revision && (!count || owned.front()->profile==players[first]->profile)){
            bool unchanged=true;
            for(int i=0;i<count;++i)if(ba::read<bool>(owned[i]->row.get(),0x98)!=
                (enabled && players[first+i]->invitable && !ba_community_invites::pending(players[first+i]->profile)))unchanged=false;
            if(unchanged)return;
        }
        if(count)ba::call(pager.get(),"ClearCurrentPage");
        forget();
        if(!size)return;
        Root pool(ba::get<Obj>(view.get(),"_pool")),parent(ba::get<Obj>(view.get(),"_itemContainer"));
        require(ui::exact(pool.get(),"Uncapped.UI","UIPoolManager") && parent.get(),"Friends pool missing");
        Root type(ui::reflectedType("Uncapped.UI","FriendVM"));
        Root rowPool(ba::native<Obj(*)(Obj,Obj,Obj)>(0x3d5d030)(pool.get(),type.get(),nullptr));
        require(rowPool.get()!=nullptr,"Friends row pool missing");
        for(int i=0;i<size;++i){
            const auto& player=*players[first+i];
            Root model(roster::modelFor(player));
            Root row(ba::native<Obj(*)(Obj,Obj,Obj,Obj)>(0x3d5cf30)(pool.get(),rowPool.get(),parent.get(),nullptr));
            require(ui::exact(row.get(),"Uncapped.UI","FriendVM") && roster::initialized(row.get()) &&
                ba::get<Obj>(row.get(),"_frontServerIntegration")==front,"Friends row ownership");
            ba_local::addItem(items.get(),row.get());
            owned.push_back(std::make_unique<roster::Row>(player.profile,row.get(),model.get(),row.get()));
            roster::present(row.get(),&player);
            // OnInviteTo2v2/AI takes its game-server branch when InGame.
            // Supply only its handle source. Do not subscribe to Steam refresh.
            ba::set<Obj>(row.get(),"_model",model.get());
            const bool invite=enabled && player.invitable && !ba_community_invites::pending(player.profile);
            roster::property(row.get(),0x3d00cb0,true);
            roster::property(row.get(),0x3d012f0,invite);
            roster::property(row.get(),0x3d01390,invite);
            ba::native<void(*)(Obj,Obj)>(0x3d699d0)(row.get(),nullptr);
        }
        revision=native::directory.revision;
        ba::log("Community Friends page=%d pages=%d capacity=%d rows=%d enabled=%d",page,pages,capacity,size,enabled);
    }catch(const std::exception& error){ba::log("Community Friends unavailable: %s",error.what());due=now+3000;}
}
}
