#pragma once
// Observe the actual selector and the original menu validator independently.
static void inspectDeckWarnings(Obj root,int stage) {
    namespace deck=ba_dedicated_deck;
    Obj owner=deck::require(deck::account(),"missing account");
    Root current(deck::selected(owner)),data(deck::staticData(owner));
    Obj units=ba::get<Obj>(current.get(),"_units");
    const bool collection=ba::flag(L"-credit-collection");
    const bool empty=!collection && stage>=4 && stage<=8;
    const bool equipped=!collection && (stage>=9 || ba::flag(L"-deck-warning-restart"));
    const auto unit=ba::read<uint32_t>(units,0x20);
    const bool usable=deck::usable(current.get(),data.get(),owner);
    bool custom=false,warning=false,error=false;
    Root rows(ba_pass::children(root,"ValidateDeckVM"));
    for(size_t i=0;i<ba_catalog::length(rows.get());++i) {
        Obj item=ba_catalog::arrayAt(rows.get(),i);
        const auto name=ui::objectName(item);
        if(name=="InvalidDeck")warning=true;
        else if(name=="ErrorTag")error=true;
        else if(name=="CustomGameButton")custom=true;
        else continue;
        if(ba_tables::boolean(ba::call(item,"get_IsDeckValid"))!=usable)
            throw std::runtime_error("stale deck validator: "+name);
    }
    bool icon=false;
    Root nodes(ba_pass::children(root,"Transform","UnityEngine"));
    for(size_t i=0;i<ba_catalog::length(nodes.get());++i) {
        if(ui::objectName(ba_catalog::arrayAt(nodes.get(),i))=="WarningIcon"){icon=true;break;}
    }
    ba::log("DECKCHECK stage=%d first=%u usable=%d warning=%d error=%d icon=%d",stage,unit,usable,warning,error,icon);
    require(custom && warning==empty && error==empty && icon==empty,"wrong deck warning visibility");
    require(usable!=empty && (collection || unit==(empty?0u:equipped?2u:1u)),"unexpected selection after deck action");
}
static void exercise(Obj main,Obj root,ULONGLONG now) {
    static int stage=0;
    static int openingBalance=0;
    static ULONGLONG due=now+3000;
    if(now<due || stage<0)return;
    due=now+1450;
    try {
        ba::log("CREDITS PROOF step=%d balance=%d selected=%d",stage,wallet::current.balance,offer?offer->index:-2);
        if(ba::flag(L"-deck-warning-proof")) {
            inspectDeckWarnings(root,stage);
            if(ba::flag(L"-deck-warning-restart")) {
                require(wallet::current.owns(0),"missing Wasp after restart");
                ba::log("CREDITS PROOF done");stage=-1;return;
            }
        }
        auto choose=[&](uint32_t id) {
            Root rows(ba_pass::children(root,"SelectDeckUnitItemVM"));
            for(size_t i=0;i<ba_catalog::length(rows.get());++i) {
                Obj item=ba_catalog::arrayAt(rows.get(),i);
                Obj vm=ba::get<Obj>(item,"_unitViewModel");
                if(vm && ba::get<uint32_t>(vm,"_unitType")==id){ba::call(item,"OnSelect");return;}
            }
            throw std::runtime_error("missing picker row");
        };
        if(ba::flag(L"-deck-warning-proof") && !ba::flag(L"-credit-collection") && stage>=3) {
            switch(stage) {
            case 3:
                require(offer && offer->unit()==1,"expected Gunbot in slot zero");
                ba::call(offer->screen.get(),"OnRemoveButton");break;
            case 4:
            case 5:
                if(!offer) {
                    Root slots(ba_pass::children(root,"UnitDeckSlotVM"));
                    require(ba_catalog::length(slots.get())>=8,"missing deck slots after removal");
                    ba::call(ba_catalog::arrayAt(slots.get(),0),"OnSelectSlot");
                } else choose(2);
                break;
            case 6:
                require(offer && offer->index==0,"wrong Wasp");
                ba_ace::tap(offer->buy.control.get());break;
            case 7:require(prompt!=nullptr,"no purchase prompt");ba_ace::tap(prompt->accept.control.get());break;
            case 8:
                require(offer && wallet::current.owns(0),"purchase failed");
                ba::call(offer->screen.get(),"OnConfirmButton");break;
            case 9:if(offer)ba::call(offer->screen.get(),"Back");break;
            case 10:{
                Root edit(ba_pass::childVM(root,"EditDeckVM"));
                require(edit.get(),"missing editor");
                ba_ace::tap(button(edit.get(),"BackButtonContainer/BackButton"));break;}
            default:ba::log("CREDITS PROOF done");stage=-1;return;
            }
            ++stage;return;
        }
        if(ba::flag(L"-credit-equip-proof") && stage>=3) {
            require(offer && !offer->collection,"missing deck picker");
            Obj screen=offer->screen.get();
            Root item(ba::get<Obj>(screen,"_selectedUnitItem"));
            require(ui::exact(item.get(),"Uncapped.UI","SelectDeckUnitItemVM"),"missing selected row");
            const bool same=ba::get<bool>(item.get(),"_isSelectedDeckSlotUnit");
            const bool used=ba::get<bool>(item.get(),"_isDeckEquipped");
            const bool equip=ui::active(child(offer->group.get(),"EquipButton"));
            const bool remove=ui::active(child(offer->group.get(),"RemoveButton"));
            const int action=ba::get<int>(screen,"_currentEquipState");
            ba::log("DECK CHECK unit=%u same=%d used=%d equip=%d remove=%d action=%d",offer->unit(),same,used,equip,remove,action);
            if(stage==3 || stage==6) {
                require(offer->unit()==1 && same && used && !equip && remove,"equipped actions differ");
                ba_rating::capture(stage==3?L"equipped":L"reselected");
                if(stage==6){ba::log("CREDITS PROOF done");stage=-1;return;}
                choose(2);
            } else if(stage==4) {
                require(offer->unit()==2 && !same && !used && equip && action==0,"replacement Equip missing");
                ba_rating::capture(L"replacement");choose(6);
            } else {
                require(offer->unit()==6 && !same && used && equip && action==1,"other slot Swap missing");
                ba_rating::capture(L"swap");choose(1);
            }
            ++stage;return;
        }
        switch(stage) {
        case 0:
            openingBalance=wallet::current.balance;
            ba_rating::capture(L"wallet");
            if(ba::flag(L"-credit-collection"))stage=16;
            break;
        case 1:{
            Root link(ba::make("Uncapped.UI","UILink"));ba::set<int>(link.get(),"PrefabKey",3);
            Root flow(ba_practice::editorFlow());require(flow.get(),"missing editor flow");
            ba::native<void(*)(Obj,Obj,Obj)>(0x3d52440)(flow.get(),link.get(),nullptr);
            break;}
        case 2:{
            Root slots(ba_pass::children(root,"UnitDeckSlotVM"));
            require(ba_catalog::length(slots.get())>=8,"missing deck slots");
            ba::call(ba_catalog::arrayAt(slots.get(),0),"OnSelectSlot");break;}
        case 3:ba_rating::capture(L"deck");choose(34);break;
        case 4:
            require(offer && offer->unit()==34 && !ui::active(offer->buy.control.get()),"series reward for sale");
            ba_rating::capture(L"series");choose(2);break;
        case 5:ba_rating::capture(L"wasp");break;
        case 6:require(offer && offer->index==0,"wrong Wasp");ba_ace::tap(offer->buy.control.get());break;
        case 7:ba_rating::capture(L"short");break;
        case 8:require(prompt!=nullptr,"dialog not shown");ba_ace::tap(button(child(prompt->dialog.get(),actions),"CancelButton"));break;
        case 9:require(!prompt && wallet::current.balance==300,"cancel failed");choose(1);break;
        case 10:ba_rating::capture(L"gunbot");break;
        case 11:require(offer && offer->index==1,"wrong Gunbot");ba_ace::tap(offer->buy.control.get());break;
        case 12:ba_rating::capture(L"confirm");break;
        case 13:require(prompt!=nullptr,"confirm not shown");ba_ace::tap(prompt->accept.control.get());break;
        case 14:require(!prompt,"open after purchase");ba_rating::capture(L"bought");break;
        case 15:require(offer!=nullptr,"lost offer");ba::call(offer->screen.get(),"Back");break;
        case 16:{Root edit(ba_pass::childVM(root,"EditDeckVM"));require(edit.get(),"missing deck");ba_ace::tap(button(edit.get(),"BackButtonContainer/BackButton"));break;}
        case 17:{
            Root b(button(main,"RightMenus/RightContainer/ButtonsList/CollectionButton"));
            require(b.get(),"missing collection");
            ba::log("CREDITS PROOF collection active=%d selectable=%d",ui::active(b.get()),ui::selectable(b.get()));
            Root face(ui::component(child(b.get(),"Background"),"UnityEngine.UI","Graphic"));
            require(face.get(),"missing Collection graphic");
            ba_practice_maps::smokeClick(b.get(),true,nullptr,face.get());break;}
        case 18:ba_rating::capture(L"collection");break;
        case 19:{
            Root rows(ba_pass::children(root,"CollectionUnitItemVM","Uncapped"));
            for(size_t i=0;i<ba_catalog::length(rows.get());++i) {
                Obj item=ba_catalog::arrayAt(rows.get(),i);
                Obj vm=ba::get<Obj>(item,"_unitViewModel");
                if(vm && ba::get<uint32_t>(vm,"_unitType")==2){ba::call(item,"OnUnitClicked");break;}
            }
            break;}
        case 20:ba_rating::capture(L"collection-offer");break;
        case 21:require(offer && offer->collection && offer->index==0,"Collection missing Wasp");
            ba_ace::tap(offer->buy.control.get());break;
        case 22:
            require(prompt!=nullptr,"missing Collection dialog");
            if(!ba::flag(L"-credit-buy-wasp")){ba_rating::capture(L"collection-short");stage=25;break;}
            ba_rating::capture(L"collection-confirm");ba_ace::tap(prompt->accept.control.get());break;
        case 23:require(!prompt && wallet::current.owns(0),"missing Wasp purchase");
            ba_rating::capture(L"collection-bought");break;
        case 24:require(offer!=nullptr,"missing Collection view");
            ba_ace::tap(button(offer->screen.get(),"BackButtonContainer/BackButton"));break;
        case 25:{
            ba_rating::capture(L"collection-return");
            Root rows(ba_pass::children(root,"CollectionUnitItemVM","Uncapped"));
            bool unlocked=false;
            for(size_t i=0;i<ba_catalog::length(rows.get());++i) {
                Obj item=ba_catalog::arrayAt(rows.get(),i);
                Obj vm=ba::get<Obj>(item,"_unitViewModel");
                if(vm && ba::get<uint32_t>(vm,"_unitType")==2)
                    unlocked=ba::get<bool>(item,"_unitOwned") && !ba::get<bool>(vm,"_isLocked");
            }
            require(unlocked,"purchased blueprint still locked in Collection");break;}
        default:
            if(ba::flag(L"-credit-topup-proof"))
                require(wallet::current.owns(0) && wallet::current.balance==openingBalance-wallet::units[0].price,
                        "funded Collection purchase mismatch");
            else require(wallet::current.owns(1) && wallet::current.balance==0,"purchase mismatch");
            ba::log("CREDITS PROOF done");stage=-1;return;
        }
        ++stage;
    }catch(const std::exception& e){ba::log("CREDITS PROOF failed: %s",e.what());stage=-1;}
}
