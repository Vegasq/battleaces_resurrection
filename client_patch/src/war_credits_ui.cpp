#pragma once
// Shipped currency display, Deck / Collection price controls and unit dialog.
// Only the local profile participates. No Steam inventory or checkout calls.
namespace ba_credits {
using ba::Obj;
using ba_local::Root;
using ba_tables::require;
using ba_ace::child;
using ba_ace::button;
using ba_ace::visible;
using ba_ace::text;
using ba_match_loading::setValue;
using ba_practice_maps::alive;
namespace ui=ba_practice_settings_ui;
namespace wallet=ba_contracts;

static void show(Obj source,const char* path,bool value) {
    Root item(child(source,path)),go(ba::call(item.get(),"get_gameObject"));
    if(ba_tables::boolean(ba::call(go.get(),"get_activeSelf"))!=value)
        setValue(go.get(),"SetActive",value);
}
static void balance(Obj source,bool picker=false) {
    Root group(child(source,"GameCurrencyContainer"));
    if(picker) {
        // Leave the original faction emblem clear in the preview header.
        using ba_match_loading::Vec2;
        setValue(group.get(),"set_anchorMin",Vec2{.392f,1});
        setValue(group.get(),"set_anchorMax",Vec2{.392f,1});
    }
    show(group.get(),"HCContainer",false);
    show(group.get(),"Divider",false);
    show(group.get(),"SCInfoContainer",true);
    visible(group.get(),true);
    text(group.get(),"SCInfoContainer/SCContainer/SCText",std::to_string(wallet::current.balance));
}
// Verify the serialized Doozy event on this individual prefab before
// exposing it. The dialog normally dispatches two purchase callbacks.
static Obj localOnly(Obj b,bool confirm) {
    require(b,"missing blueprint button");
    Root event(ba::call(b,"get_onLeftClickEvent"));
    Root group(ba::get<Obj>(event.get(),"m_PersistentCalls")),calls(ba::get<Obj>(group.get(),"m_Calls"));
    const int count=confirm?2:1;
    require(ba_local::count(calls.get())==count,"unexpected blueprint actions");
    for(int i=0;i<count;++i) {
        Root entry(ui::item(calls.get(),i));
        const auto name=ba_catalog::utf8(ba::get<Obj>(entry.get(),"m_MethodName"));
        require(name==(confirm?"FinalizePurchase":"StartSCPurchase"),"unexpected purchase listener");
    }
    for(int i=0;i<count;++i)ba::set<int>(ui::item(calls.get(),i),"m_CallState",0);
    ba::call(event.get(),"DirtyPersistentCalls");
    return b;
}
static constexpr auto controls="SelectedEntitlementBottomButtons";
static constexpr auto priceButton="PurchaseSCContainer/PurchaseSCButton";
static constexpr auto panel="GameObject/Dialog/DialogMain/Vertical";
static constexpr auto actions="GameObject/Dialog/DialogMain/Vertical/Buttons";
static constexpr auto errorTag="Content/UnlockErrorContainer/ErrorTagSC";
struct Offer {
    Root screen,group;
    bool collection;
    ba_ace::Click buy;
    int index=-1;
    Offer(Obj owner,bool library):screen(owner),group(child(owner,controls)),collection(library),
        buy(localOnly(button(group.get(),priceButton),false)) {}
    uint32_t unit() const {
        if(!collection)return ba_catalog::unbox<uint32_t>(ba::call(screen.get(),"CurrentSelectedUnitType"));
        Root model(ba::call(screen.get(),"get_Model"));
        return model.get()?ba_catalog::unbox<uint32_t>(ba::call(model.get(),"get_Unit")):0;
    }
    // The original picker uses Equip even when reselecting this slot's unit.
    // A unit from a different slot still needs the original Swap control.
    bool hidEquip=false;
    void syncEquip() {
        Root row(ba::get<Obj>(screen.get(),"_selectedUnitItem"));
        if(!ui::exact(row.get(),"Uncapped.UI","SelectDeckUnitItemVM"))return;
        const bool same=ba::get<bool>(row.get(),"_isSelectedDeckSlotUnit");
        if(same) {
            show(group.get(),"EquipButton",false);
            hidEquip=true;
        } else if(hidEquip) {
            Root source(ui::component(group.get(),"Uncapped","EntitlementUnlockSourceVM"));
            if(source.get())show(group.get(),"EquipButton",ba::get<bool>(source.get(),"_isUnlocked"));
            hidEquip=false;
        }
    }
    void refresh() {
        auto id=wallet::units[index].id;
        Root views(ba_pass::children(screen.get(),"UnitVM"));
        for(size_t i=0;i<ba_catalog::length(views.get());++i) {
            Obj view=ba_catalog::arrayAt(views.get(),i);
            if(ba_rating::initialized(view) && ba::get<uint32_t>(view,"_unitType")==id)
                ba::call(view,"UpdateSubscription");
        }
        ba::call(screen.get(),collection?"RefreshViewModel":"UpdateSelectedUnit");
    }
};
struct Confirmation {
    Root dialog;
    int index;
    ba_ace::Click accept;
    std::unique_ptr<Root> error,original;
    Confirmation(Obj vm,int selection):dialog(vm),index(selection),
        accept(localOnly(button(child(vm,actions),priceButton),true)) {
        const auto& row=wallet::units[index];
        Root preview(ba::get<Obj>(vm,"_unitPreviewVM"));
        uint32_t id=row.id;void* args[]={&id};ba::call(preview.get(),"PreviewUnit",1,args);
        Root buttons(child(vm,actions)),container(child(vm,panel));
        const bool enough=wallet::current.balance>=row.price;
        show(buttons.get(),"PurchaseHCContainer",false);
        show(buttons.get(),"PurchaseSCContainer/OwnedContainer",false);
        show(buttons.get(),"PurchaseSCContainer",true);
        show(accept.control.get(),"UnitPriceContainer",true);
        text(accept.control.get(),"UnitPriceContainer/PriceText",std::to_string(row.price));
        show(container.get(),"Content/UnlockErrorContainer",true);
        show(container.get(),errorTag,!enough);
        setValue(accept.control.get(),"set_interactable",enough);
        show(vm,"GameObject/Dialog/HCContainer",true);
        text(vm,"GameObject/Dialog/HCContainer/HCContainer/SC/SCText",std::to_string(wallet::current.balance));
        ba::log("War Credits dialog: unit=%u affordable=%d",row.id,enough);
    }
    bool purchase() {
        try {return wallet::purchase(index);}
        catch(const std::exception& e) {
            ba::log("War Credits purchase not saved: %s",e.what());
            Root container(child(dialog.get(),panel));
            show(container.get(),errorTag,true);
            if(!original) {
                Root tag(child(container.get(),errorTag));
                error=std::make_unique<Root>(ui::component(child(tag.get(),"ErrorTextSC"),"TMPro","TextMeshProUGUI"));
                require(error->get(),"missing blueprint error label");
                original=std::make_unique<Root>(ba::call(error->get(),"get_text"));
            }
            Root message(ba::str("Save failed. No credits spent."));
            ba_match_loading::setObject(error->get(),"set_text",message.get());
            return false;
        }
    }
    ~Confirmation() {
        // The native dialog is pooled. Restore its localized balance warning.
        if(original)try {
            if(alive(error->get()))ba_match_loading::setObject(error->get(),"set_text",original->get());
        }catch(...){}
    }
    static void close(Obj vm) {
        Root back(ui::component(vm,"Uncapped.UI","UINavigationBack"));
        require(back.get(),"missing dialog navigation");
        ba::call(back.get(),"Back");
    }
};
static auto& offer=*new std::unique_ptr<Offer>();
static auto& prompt=*new std::unique_ptr<Confirmation>();
static int lastBalance=-1,generation=0;
static void leave() {
    prompt.reset();offer.reset();lastBalance=-1;
}
static void open(int index) {
    Root controller(ba::get<Obj>(ba::owner,"<UIMenuController>k__BackingField"));
    Root pool(ba::get<Obj>(controller.get(),"_pool")),link(ba::make("Uncapped.UI","ShowUIObject"));
    require(pool.get(),"unit dialog pool missing");
    ba::set<int>(link.get(),"_prefabKey",88);
    void* args[]={pool.get()};Root vm(ba::call(link.get(),"Show",1,args));
    require(vm.get() && ui::exact(vm.get(),"Uncapped.UI","PurchaseUnitVM"),"unit dialog unavailable");
    try {prompt=std::make_unique<Confirmation>(vm.get(),index);}
    catch(...) {Confirmation::close(vm.get());throw;}
}
static void refreshDeckWarnings(Obj root) {
    // Ownership can change without Deck.Changed or a feature flag change.
    // Ask the original validators about the selected deck. Do not signal a
    // deck edit (which would persist it) or alter imported/preview decks.
    Obj owner=ba_dedicated_deck::account();
    if(!owner)return;
    Root current(ba_dedicated_deck::selected(owner));
    Root rows(ba_pass::children(root,"ValidateDeckVM"));
    for(size_t i=0;i<ba_catalog::length(rows.get());++i) {
        Obj view=ba_catalog::arrayAt(rows.get(),i);
        if(!ba_rating::initialized(view))continue;
        Root model(ba::call(view,"get_Model"));
        if(!model.get())continue;
        if(ba::call(model.get(),"get_Deck")!=current.get()) {
            // ValidateSelectedDeckVM captures the deck once in Initialize.
            // The local temporary selection may replace that original object.
            if(!ui::component(view,"Uncapped.UI","ValidateSelectedDeckVM"))continue;
            Obj cls=ba::find_class("Uncapped.UI","ValidateDeckModel");
            Root replacement(ba::api<Obj(*)(Obj)>("il2cpp_object_new")(cls));
            void* args[]={current.get()};
            ba::invoke(cls,replacement.get(),".ctor",1,args);
            ba_match_loading::setObject(view,"set_Model",replacement.get());
            if(ba_rating::proof())ba::log("DECKCHECK rebound=%s",ui::objectName(view).c_str());
        } else ba::call(view,"RefreshViewModel");
    }
}
static void run(Obj main,Obj root) {
    const int key=ba_pass::menuView->key;
    if(key!=generation){leave();generation=key;}
    if(!wallet::ready)return;
    if(lastBalance!=wallet::current.balance) {
        balance(main);
        Root collection(button(main,"RightMenus/RightContainer/ButtonsList/CollectionButton"));
        if(collection.get()) {
            visible(collection.get(),true);
            setValue(collection.get(),"set_interactable",true);
        }
        lastBalance=wallet::current.balance;
    }
    Root deck(ba_pass::childVM(root,"SelectDeckUnitVM"));
    Root info(deck.get()?nullptr:ba_pass::childVM(root,"UICollectionUnitInfoScreen"));
    Obj owner=deck.get()?deck.get():info.get();
    if(prompt && (!alive(prompt->dialog.get()) || !ui::active(prompt->dialog.get()) ||
                  !ba_rating::initialized(prompt->dialog.get())))prompt.reset();
    if(offer && offer->screen.get()!=owner) {
        if(prompt)Confirmation::close(prompt->dialog.get());
        leave();
    }
    if(!owner || !ba_rating::initialized(owner))return;
    if(!offer) {
        offer=std::make_unique<Offer>(owner,info.get()!=nullptr);
        balance(owner,deck.get()!=nullptr);
    }
    auto& o=*offer;
    const int selected=wallet::unitIndex(o.unit());
    bool clicked=o.buy.pressed();
    if(prompt) {
        const int index=prompt->index;
        if(index!=selected || wallet::current.owns(index)) {
            Confirmation::close(prompt->dialog.get());prompt.reset();
        } else if(prompt->accept.pressed()) {
            if(!prompt->purchase())return;
            ba_dedicated_deck::refreshRoster();
            Confirmation::close(prompt->dialog.get());prompt.reset();
            balance(owner,!o.collection);
            o.refresh();
            refreshDeckWarnings(root);
        } else return;
    }
    const bool sale=selected>=0 && !wallet::current.owns(selected);
    const bool changed=o.index!=selected;
    o.index=selected;
    if(!o.collection && selected>=0) {
        // Only override the offline inventory for purchasable blueprints.
        // Leave the Proving Grounds, starter and rotation bindings alone.
        Root source(ui::component(o.group.get(),"Uncapped","EntitlementUnlockSourceVM"));
        require(source.get(),"missing blueprint binding");
        ba_rating::show(source.get(),"_isUnlocked","set_IsUnlocked",!sale);
    }
    if(!o.collection)o.syncEquip();
    if(sale) {
        show(o.group.get(),"GoToUnlockContainer",false);
        show(o.group.get(),"PurchaseHCContainer",false);
        show(o.group.get(),"PurchaseSCContainer",true);
        if(!ui::selectable(o.buy.control.get()))setValue(o.buy.control.get(),"set_interactable",true);
        if(changed)text(o.buy.control.get(),"BundlePriceContainer/PriceText",std::to_string(wallet::units[selected].price));
        if(!changed && clicked && ui::active(o.buy.control.get()))open(selected);
    } else show(o.group.get(),"PurchaseSCContainer",false);
}
static void exercise(Obj main,Obj root,ULONGLONG now);
static void menu(Obj main,Obj root,ULONGLONG now) {
    static ULONGLONG retry=0;
    try {
        if(now>=retry) {
            // Run after the native picker has finished its slot and ability
            // edits. A single click can trigger several saves in one frame.
            static uint32_t observedChanges=0;
            if(generation!=ba_pass::menuView->key || observedChanges!=ba_dedicated_deck::savedChanges) {
                if(generation==ba_pass::menuView->key && offer && !offer->collection)
                    ba_dedicated_deck::commitPickerSelection();
                refreshDeckWarnings(root);
                observedChanges=ba_dedicated_deck::savedChanges;
            }
            run(main,root);
        }
    }catch(const std::exception& e){
        ba::log("War Credits view unavailable: %s",e.what());retry=now+1800;
    }
    if(ba_rating::proof() && ba::flag(L"-credit-proof"))exercise(main,root,now);
}
#include "war_credits_proof.cpp"
}
