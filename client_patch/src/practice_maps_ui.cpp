#pragma once
#include "practice_map_library.hpp"

namespace ba_practice_maps {
using ba::Obj;
using ba_local::Root;
using ba_match_loading::Color;
using ba_match_loading::Vec2;
using ba_match_loading::setObject;
using ba_match_loading::setValue;

static constexpr const char* mapNames[]={"Platform 17","Test Grid","Desert"};
static constexpr int firstLocal=static_cast<int>(Map::Local);
static_assert(firstLocal==sizeof(mapNames)/sizeof(*mapNames),"stock map rows must match the menu");
// A native TMP popup has a fixed height. Page local projects instead of
// putting unreachable rows beyond the top of the window.
static auto& options=*new std::vector<std::string>();
static auto& slots=*new std::vector<size_t>();
static auto& selectedFile=*new std::wstring();
static constexpr float fieldHeight=44.f,optionHeight=42.f,popupGap=3.f;
static unsigned page=0;
static int row=0;
static const char* name(Map map) {
    return map==Map::Local?"Local map":mapNames[static_cast<size_t>(map)];
}
static const ba_terrain::Map& localMap() {
    for(const auto& item:ba_library::maps)
        if(item.file==selectedFile && item.map.layout)return item.map;
    throw std::runtime_error("local map unavailable");
}
static void entries() {
    options.assign(mapNames,mapNames+firstLocal);
    slots.clear();
    if(!ba_custom_maps::available())return;
    std::vector<size_t> valid;
    for(size_t i=0;i<ba_library::maps.size();++i)
        if(ba_library::maps[i].map.layout)valid.push_back(i);
    const size_t pages=(valid.size()+2)/3;
    if(page>=pages)page=0;
    if(row>=firstLocal)row=0;
    for(size_t i=3*page;i<valid.size() && slots.size()<3;++i) {
        const auto& item=ba_library::maps[valid[i]];
        if(item.file==selectedFile)row=static_cast<int>(options.size());
        slots.push_back(valid[i]);
        options.push_back("Local / "+item.name);
    }
    if(pages>1)options.push_back("More maps  "+std::to_string(page+1)+" / "+std::to_string(pages));
}
struct View {
    Root button, object, dropdown;
    std::unique_ptr<Root> overlay, popup;
    ULONGLONG nextLayout=0;
    View(Obj owner,Obj container,Obj control):button(owner),object(container),dropdown(control){}
};
static auto& view=*new std::unique_ptr<View>();

static bool failed = false;

static bool alive(Obj object) {
    return object && ba::read<Obj>(object,0x10);
}

static void destroy(Obj object) {
    if(!alive(object))return;
    setValue(object,"SetActive",false);
    void* args[]={object};
    ba::invoke(ba::find_class("UnityEngine","Object"),nullptr,"Destroy",1,args);
}

static Obj rectangle(Obj object,Obj parent,Vec2 anchorMin,Vec2 anchorMax,Vec2 pivot,
                     Vec2 position,Vec2 size) {
    Root rect(ba_match_loading::add(object,"UnityEngine","RectTransform"));
    ba_match_loading::parent(rect.get(),parent);
    Root parentObject(ba::call(parent,"get_gameObject"));
    setValue(object,"set_layer",ba_practice_settings_ui::integer(ba::call(parentObject.get(),"get_layer")));
    setValue(rect.get(),"set_anchorMin",anchorMin);
    setValue(rect.get(),"set_anchorMax",anchorMax);
    setValue(rect.get(),"set_pivot",pivot);
    setValue(rect.get(),"set_anchoredPosition",position);
    setValue(rect.get(),"set_sizeDelta",size);
    return rect.get();
}

static Obj label(Obj object,Obj parent,Obj font,int alignment,Vec2 size,Vec2 position) {
    rectangle(object,parent,{0,0},{1,1},{.5f,.5f},position,size);
    Root text(ba_match_loading::add(object,"TMPro","TextMeshProUGUI"));
    setObject(text.get(),"set_font",font);
    setValue(text.get(),"set_alignment",alignment);
    setValue(text.get(),"set_fontSize",23.0f);
    setValue(text.get(),"set_enableAutoSizing",true);
    setValue(text.get(),"set_fontSizeMin",16.0f);
    setValue(text.get(),"set_fontSizeMax",23.0f);
    setValue(text.get(),"set_raycastTarget",false);
    setValue(text.get(),"set_color",Color{.88f,.94f,.98f,1});
    return text.get();
}

static std::unique_ptr<View> create(Obj button) {
    using ba_match_loading::add;
    using ba_match_loading::makeObject;
    using ba_match_loading::require;
    Root font(ba::invoke(ba::find_class("TMPro","TMP_Settings"),nullptr,"get_defaultFontAsset",0));
    require(alive(font.get()),"map dropdown font unavailable");
    std::vector<std::unique_ptr<Root>> objects;
    try {
        Root object(makeObject("BattleAcesResurrectionPracticeMap",objects));
        setValue(object.get(),"SetActive",false);
        Root parent(ba::call(button,"get_transform"));
        Root rect(
            rectangle(object.get(),parent.get(),{0,1},{1,1},{.5f,0},{0,8},{0,fieldHeight}));
        Root background(add(object.get(),"UnityEngine.UI","Image"));
        setValue(background.get(),"set_color",Color{.09f,.18f,.24f,1});
        Root dropdown(add(object.get(),"TMPro","TMP_Dropdown"));
        setObject(dropdown.get(),"set_targetGraphic",background.get());

        Root captionObject(makeObject("SelectedMap",objects));
        Root caption(label(captionObject.get(),rect.get(),font.get(),513,{-45,0},{-8,0}));
        setObject(dropdown.get(),"set_captionText",caption.get());
        Root arrowObject(makeObject("DropdownArrow",objects));
        rectangle(arrowObject.get(),rect.get(),{1,0},{1,1},{1,.5f},{-7,0},{20,0});
        Root arrow(add(arrowObject.get(),"TMPro","TextMeshProUGUI")),arrowText(ba::str("v"));
        setObject(arrow.get(),"set_font",font.get());
        setObject(arrow.get(),"set_text",arrowText.get());
        setValue(arrow.get(),"set_alignment",514);
        setValue(arrow.get(),"set_fontSize",18.0f);
        setValue(arrow.get(),"set_raycastTarget",false);

        Root templateObject(makeObject("MapOptions",objects));
        setValue(templateObject.get(),"SetActive",false);
        const size_t count=options.size();
        const float listHeight=optionHeight*static_cast<float>(count);
        Root list(
            rectangle(templateObject.get(),rect.get(),{0,1},{1,1},{.5f,0},{0,popupGap},{0,listHeight}));
        // TMP animates a copy of this template on a nested canvas. Register
        // its graphics with their own raycaster for the duration of the popup.
        add(templateObject.get(),"UnityEngine","Canvas");
        add(templateObject.get(),"UnityEngine.UI","GraphicRaycaster");
        Root listBackground(add(templateObject.get(),"UnityEngine.UI","Image"));
        setValue(listBackground.get(),"set_color",Color{.05f,.09f,.13f,1});
        Root contentObject(makeObject("Content",objects));
        Root content(rectangle(contentObject.get(),list.get(),{0,1},{1,1},{.5f,1},{0,0},{0,listHeight}));
        Root itemObject(makeObject("MapOption",objects));
        Root item(rectangle(itemObject.get(),content.get(),{0,1},{1,1},{.5f,1},{0,0},{0,optionHeight}));
        Root itemBackground(add(itemObject.get(),"UnityEngine.UI","Image"));
        setValue(itemBackground.get(),"set_color",Color{.15f,.24f,.30f,1});
        Root toggle(add(itemObject.get(),"UnityEngine.UI","Toggle"));
        setObject(toggle.get(),"set_targetGraphic",itemBackground.get());
        Root itemObjectLabel(makeObject("MapName",objects));
        Root itemLabel(label(itemObjectLabel.get(),item.get(),font.get(),513,{-24,0},{0,0}));
        setObject(dropdown.get(),"set_template",list.get());
        setObject(dropdown.get(),"set_itemText",itemLabel.get());

        Root items(ba::call(dropdown.get(),"get_options"));
        Obj nested=nullptr,iter=nullptr;
        const auto next=ba::api<Obj(*)(Obj,Obj*)>("il2cpp_class_get_nested_types");
        const auto className=ba::api<const char*(*)(Obj)>("il2cpp_class_get_name");
        while(Obj candidate=next(ba::klass(dropdown.get()),&iter)) {
            if(!strcmp(className(candidate),"OptionData")){nested=candidate;break;}
        }
        require(nested,"native map dropdown option class missing");
        for(size_t i=0;i<count;++i) {
            const char* name=options[i].c_str();
            Root option(ba::api<Obj(*)(Obj)>("il2cpp_object_new")(nested)),text(ba::str(name));
            ba::invoke(nested,option.get(),".ctor",0);
            setObject(option.get(),"set_text",text.get());
            setObject(items.get(),"Add",option.get());
        }
        setValue(dropdown.get(),"SetValueWithoutNotify",row);
        ba::call(dropdown.get(),"RefreshShownValue");
        setValue(object.get(),"SetActive",true);
        ba::log("Try Deck map dropdown installed: rows=%zu", options.size());
        return std::make_unique<View>(button,object.get(),dropdown.get());
    } catch(...) {
        for(auto it=objects.rbegin();it!=objects.rend();++it)destroy((*it)->get());
        throw;
    }
}

static bool liveView() {
    return view && alive(view->object.get()) && alive(view->button.get()) &&
        ba_practice_settings_ui::active(view->button.get());
}

static int readRow() {
    Root boxed(ba::call(view->dropdown.get(),"get_value"));
    return ba_practice_settings_ui::integer(boxed.get());
}
static bool nextPage(int value) {
    return value>=firstLocal && static_cast<size_t>(value-firstLocal)>=slots.size();
}
static Map readChoice() {
    const int value=readRow();
    if(value<0 || nextPage(value))return Map::Standard;
    row=value;
    if(value<firstLocal) {
        selectedFile.clear();
        return static_cast<Map>(value);
    }
    selectedFile=ba_library::maps[slots[value-firstLocal]].file;
    return Map::Local;
}
static Map selected() {
    if(failed || !liveView())return Map::Standard;
    Root button(ba_practice::editDeckButton());
    return button.get()==view->button.get()?readChoice():Map::Standard;
}

struct Rect { float x,y,width,height; };
struct Vec3 { float x,y,z; };
static Vec2 screenPoint(Obj control,float x,float y,Obj face=nullptr) {
    const auto unbox=ba::api<void*(*)(Obj)>("il2cpp_object_unbox");
    // Warpath tiles leave targetGraphic unset and raycast the image on
    // the button itself. Never try calling a managed method on null.
    Obj target=face?face:ba::call(control,"get_targetGraphic");
    Root graphic(target?target:ba_practice_settings_ui::component(control,"UnityEngine.UI","Graphic"));
    ba_match_loading::require(graphic.get(),"button graphic missing");
    Root transform(ba::call(graphic.get(),"get_rectTransform"));
    Root bounds(ba::call(transform.get(),"get_rect"));
    const auto rect=*static_cast<Rect*>(unbox(bounds.get()));
    Vec3 local{rect.x+rect.width*x,rect.y+rect.height*y,0};
    void* transformArgs[]={&local};
    Root world(ba::call(transform.get(),"TransformPoint",1,transformArgs));
    Root canvas(ba::call(graphic.get(),"get_canvas"));
    Root rootCanvas(ba::call(canvas.get(),"get_rootCanvas"));
    const bool cameraSpace=ba_practice_settings_ui::integer(ba::call(rootCanvas.get(),"get_renderMode"))!=0;
    Root camera(cameraSpace?ba::call(rootCanvas.get(),"get_worldCamera"):nullptr);
    void* projectArgs[]={camera.get(),unbox(world.get())};
    Root screen(ba::invoke(ba::find_class("UnityEngine","RectTransformUtility"),nullptr,"WorldToScreenPoint",2,projectArgs));
    return *static_cast<Vec2*>(unbox(screen.get()));
}

static void releasePopup() {
    if(view && view->overlay){
        destroy(view->overlay->get());
        view->overlay.reset();
        view->popup.reset();
        view->nextLayout=0;
    }
}

// The menu canvas is in world space, behind the deck's 3D unit previews.
// Float just TMP's live list on a screen overlay. Its toggles, raycaster,
// selection, dismiss blocker and fade remain owned by the dropdown.
static void positionPopup(Obj popup) {
    using ba_match_loading::add;
    const auto now=GetTickCount64();
    if(view->popup && view->popup->get()==popup && now<view->nextLayout)return;
    const auto low=screenPoint(view->dropdown.get(),0,0);
    const auto high=screenPoint(view->dropdown.get(),1,1);
    if(high.x<=low.x || high.y<=low.y)return;
    if(!view->overlay || !alive(view->overlay->get()) || view->popup->get()!=popup) {
        releasePopup();
        std::vector<std::unique_ptr<Root>> created;
        Root go(ba_match_loading::makeObject("BattleAcesTryDeckMapOverlay",created));
        view->overlay=std::make_unique<Root>(go.get());
        view->popup=std::make_unique<Root>(popup);
        Root parent(add(go.get(),"UnityEngine","RectTransform"));
        Root canvas(add(go.get(),"UnityEngine","Canvas"));
        setValue(canvas.get(),"set_renderMode",0);
        setValue(canvas.get(),"set_sortingOrder",30000);
        Root list(ba::call(popup,"get_transform"));
        ba_match_loading::parent(list.get(),parent.get());
        setValue(list.get(),"set_anchorMin",Vec2{0,0});
        setValue(list.get(),"set_anchorMax",Vec2{0,0});
        setValue(list.get(),"set_pivot",Vec2{.5f,0});
    }
    // Match the live button's pixel size even during a menu transition or
    // resolution change. Keep all rows inside the top of short viewports.
    auto screen=ba::find_class("UnityEngine","Screen");
    const float width=static_cast<float>(ba_practice_settings_ui::integer(ba::invoke(screen,nullptr,"get_width",0)));
    const float height=static_cast<float>(ba_practice_settings_ui::integer(ba::invoke(screen,nullptr,"get_height",0)));
    const float fieldScale=(high.y-low.y)/fieldHeight;
    const float y=high.y+popupGap*fieldScale;
    const float listHeight=optionHeight*static_cast<float>(options.size());
    const float scale=(std::min)(fieldScale,(height-y-4.f)/listHeight);
    if(scale<=0 || width<=8)return;
    const float w=(std::min)(high.x-low.x,width-8.f);
    const float x=(std::max)(w/2+4.f,(std::min)((low.x+high.x)/2,width-w/2-4.f));
    Root list(ba::call(popup,"get_transform"));
    setValue(list.get(),"set_localScale",Vec3{scale,scale,1.f});
    setValue(list.get(),"set_sizeDelta",Vec2{w/scale,listHeight});
    setValue(list.get(),"set_anchoredPosition",Vec2{x,y});
    view->nextLayout=now+50;
}

static void update() {
    if(failed || !ba_match_loading::unityThread())return;
    try {
        if(!ba_dedicated_session::inMenu()){releasePopup();return;}
        if(view && alive(view->dropdown.get())) {
            Obj popup=ba::get<Obj>(view->dropdown.get(),"m_Dropdown");
            if(alive(popup) && liveView()){positionPopup(popup);return;}
        }
        releasePopup();
        static ULONGLONG retryAt=0,scanAt=0;
        const auto now=GetTickCount64();
        if(now<retryAt)return;
        retryAt=now+250;
        bool redraw=false;
        if(liveView()) {
            if(nextPage(readRow())) {
                ++page;row=0;selectedFile.clear();redraw=true;
            } else readChoice();
        }
        Root button(ba_practice::editDeckButton());
        if(button.get() && ba_custom_maps::available() && (!liveView() || now>=scanAt)) {
            scanAt=now+1500;
            if(ba_library::refresh()) {
                if(row>=firstLocal)row=0;
                page=0;redraw=true;
            }
        }
        if(!redraw && liveView() && view->button.get()==button.get())return;
        if(view){destroy(view->object.get());view.reset();}
        if(button.get()){entries();view=create(button.get());}
    } catch(const std::exception& error) {
        failed=true;
        ba::log("Try Deck map dropdown unavailable: %s",error.what());
        if(view){try{releasePopup();destroy(view->object.get());}catch(...){}view.reset();}
    }
}

static Obj newPointer(Obj system,Vec2 point) {
    constexpr auto ns="UnityEngine.EventSystems";
    const auto newObject=ba::api<Obj(*)(Obj)>("il2cpp_object_new");
    const auto pointerClass=ba::find_class(ns,"PointerEventData");
    Root pointer(newObject(pointerClass));
    void* pointerArgs[]={system};
    ba::invoke(pointerClass,pointer.get(),".ctor",1,pointerArgs);
    setValue(pointer.get(),"set_position",point);
    setValue(pointer.get(),"set_button",0);
    return pointer.get();
}
static Obj pointerHit(Obj system,Obj pointer) {
    using ba_match_loading::require;
    const auto eventClass=ba::find_class("UnityEngine.EventSystems","EventSystem");
    const auto newObject=ba::api<Obj(*)(Obj)>("il2cpp_object_new");
    const auto raycast=ba::api<Obj(*)(Obj,const char*,int)>("il2cpp_class_get_method_from_name")(eventClass,"RaycastAll",2);
    require(raycast,"map dropdown raycast unavailable");
    const auto listType=ba::api<Obj(*)(Obj,uint32_t)>("il2cpp_method_get_param")(raycast,1);
    const auto listClass=ba::api<Obj(*)(Obj)>("il2cpp_class_from_type")(listType);
    Root hits(newObject(listClass));
    ba::invoke(listClass,hits.get(),".ctor",0);
    void* raycastArgs[]={pointer,hits.get()};
    ba::call(system,"RaycastAll",2,raycastArgs);

    require(ba_local::count(hits.get())>0,"pointer missed all graphics");
    return ba_bootstrap::item(hits.get(),0);
}

static void smokeClick(Obj control,bool activate=true,Obj clickTrigger=nullptr,Obj face=nullptr,bool bubble=false) {
    using ba_match_loading::require;
    const auto point=screenPoint(control,.5f,.5f,face);

    constexpr auto ns="UnityEngine.EventSystems";
    const auto eventClass=ba::find_class(ns,"EventSystem");
    Root eventSystem(ba::invoke(eventClass,nullptr,"get_current",0));
    require(alive(eventSystem.get()),"map dropdown event system unavailable");
    Root pointer(newPointer(eventSystem.get(),point));
    Root hit(pointerHit(eventSystem.get(),pointer.get()));
    Root expected(ba::call(control,"get_gameObject"));
    Root target(ba::get<Obj>(hit.get(),"m_GameObject"));
    ba::log("MAP SELECTION SMOKE pointer at (%.1f,%.1f) reached %s",point.x,point.y,
        ba_practice_settings_ui::objectName(target.get()).c_str());
    if(bubble && target.get()!=expected.get()){
        // TMP labels and checkmark graphics can be the top raycast hit.
        // Resolve the closest input handlers up the actual hit hierarchy.
        for(const char* name:{"IPointerDownHandler","IPointerClickHandler"}){
            Root type(ba_tables::reflectedType(name,ns));
            void* find[]={type.get()};
            Obj current=target.get(),receiver=nullptr;
            for(int depth=0;current && depth<16;++depth){
                Root parts(ba::call(current,"GetComponents",1,find));
                if(parts.get() && ba_catalog::length(parts.get())){receiver=current;break;}
                Root transform(ba::call(current,"get_transform"));
                Root parent(ba::call(transform.get(),"get_parent"));
                current=parent.get()?ba::call(parent.get(),"get_gameObject"):nullptr;
            }
            require(receiver==expected.get(),"Custom dropdown pointer intercepted by another control");
        }
    }else if((clickTrigger || face) && target.get()!=expected.get()) {
        namespace ui=ba_practice_settings_ui;
        require(face || ui::objectName(target.get())=="TooltipHitBox","unexpected Warpath hit");
        Root graphic(ba::call(target.get(),"get_transform"));
        Root tile(ba::call(expected.get(),"get_transform"));
        void* parent[]={tile.get()};
        require(ba_tables::boolean(ba::call(graphic.get(),"IsChildOf",1,parent)),"hit outside Warpath tile");
    } else require(target.get()==expected.get(),"control does not receive pointer hit");
    if(!activate)return;
    if(face) {
        // Profile controls also handle input through components independent
        // of the Doozy click trigger, including the game's sound handler.
        const auto dispatch=[&](const char* type,const char* getter) {
            Root iface(ba_tables::reflectedType(type,ns));
            void* find[]={iface.get()};
            Root parts(ba::call(expected.get(),"GetComponents",1,find));
            Root handler(ba::invoke(ba::find_class(ns,"ExecuteEvents"),nullptr,getter,0));
            require(parts.get() && handler.get(),"profile pointer handler missing");
            int invoked=0;
            bool audio=false;
            for(size_t i=0;i<ba_catalog::length(parts.get());++i) {
                Obj part=ba_catalog::arrayAt(parts.get(),i);
                if(!ba_tables::boolean(ba::call(part,"get_isActiveAndEnabled")))continue;
                void* args[]={part,pointer.get()};
                ba::call(handler.get(),"Invoke",2,args);
                if(ba::klass(part)==ba::find_class("Uncapped.UI","UIButtonAudioComponent"))audio=true;
                ++invoked;
            }
            if(!strcmp(type,"IPointerClickHandler")) {
                const auto name=ba_practice_settings_ui::objectName(control);
                ba::log("Profile click: %s handlers=%d audio=%d",name.c_str(),invoked,audio);
                require(invoked && (name.rfind("ResurrectionAce",0)!=0 || audio),"missing profile click handler");
            }
        };
        dispatch("IPointerEnterHandler","get_pointerEnterHandler");
        dispatch("IPointerDownHandler","get_pointerDownHandler");
        dispatch("IPointerUpHandler","get_pointerUpHandler");
        dispatch("IPointerClickHandler","get_pointerClickHandler");
        dispatch("IPointerExitHandler","get_pointerExitHandler");
        return;
    }
    setObject(control,"OnPointerDown",pointer.get());
    setObject(control,"OnPointerUp",pointer.get());
    setObject(control,"OnPointerClick",pointer.get());
    if(clickTrigger)setObject(clickTrigger,"OnPointerClick",pointer.get());
}

static void capturePicker(const wchar_t* stage) {
    const auto file=ba_export::moduleDirectory()+L"investigation\\runtime\\custom-map-"+
        std::to_wstring(GetCurrentProcessId())+L"-deck-"+stage+L".png";
    ba_local_menu::captureDiagnostic(file);
}

static bool smokeSelect(Map map) {
    ba_match_loading::require(!failed,"native map dropdown unavailable for smoke test");
    if(liveView()) {
        Obj dropdown=view->dropdown.get();
        // Native TMP initializes its fade runner in Start, after the first
        // active frame of this dynamically added control.
        if(!ba::get<Obj>(dropdown,"m_AlphaTweenRunner"))return false;
        Root expanded(ba::call(dropdown,"get_IsExpanded"));
        static ULONGLONG settle=0;
        static unsigned phase=0;
        const bool proof=phase<2 && ba::flag(L"-practice-map-popup-proof");
        if(proof && !settle)settle=GetTickCount64()+1800;
        if(GetTickCount64()<settle)return false;
        if(!ba_match_loading::boolean(expanded.get())) {
            if(proof) {
                ba_match_loading::require(!view->overlay,"stale map overlay after dismiss");
                capturePicker(phase?L"dismissed":L"closed");
            }
            smokeClick(dropdown);
            Root nowExpanded(ba::call(dropdown,"get_IsExpanded"));
            ba_match_loading::require(ba_match_loading::boolean(nowExpanded.get()),"map dropdown did not open");
            settle=GetTickCount64()+(proof?1100:180);
            // The popup first participates in raycasts after its canvas renders.
            return false;
        }
        Root items(ba::get<Obj>(dropdown,"m_Items"));
        ba_match_loading::require(ba_local::count(items.get())==static_cast<int>(options.size()),
            "native map dropdown option count");
        if(proof) {
            capturePicker(phase?L"reopened":L"open");
            Root first(ba_bootstrap::item(items.get(),0));
            Root toggle(ba::get<Obj>(first.get(),"m_Toggle"));
            Root graphic(ba::call(toggle.get(),"get_targetGraphic"));
            Root canvas(ba::call(graphic.get(),"get_canvas")),root(ba::call(canvas.get(),"get_rootCanvas"));
            Root go(ba::call(root.get(),"get_gameObject"));
            ba_match_loading::require(view->overlay && go.get()==view->overlay->get() &&
                ba_practice_settings_ui::integer(ba::call(root.get(),"get_renderMode"))==0,
                "Try Deck map list is not on the screen overlay");
            for(size_t i=0;i<options.size();++i) {
                Root entry(ba_bootstrap::item(items.get(),static_cast<int>(i)));
                smokeClick(ba::get<Obj>(entry.get(),"m_Toggle"),false);
            }
            ba::log("TRY DECK picker overlay verified: pass=%u rows=%zu",phase+1,options.size());
            if(++phase==1) {
                ba::call(dropdown,"Hide");
                settle=GetTickCount64()+500;
                return false;
            }
        }
        Root item(ba_bootstrap::item(items.get(),static_cast<int>(map)));
        Root toggle(ba::get<Obj>(item.get(),"m_Toggle"));
        smokeClick(toggle.get());
        ba_match_loading::require(selected()==map,"map dropdown selected the wrong option");
        ba::log("TRY DECK MAP SMOKE native dropdown selected: map=%s",name(map));
        return true;
    }
    return false;
}
}
