#pragma once
#include "startup_splash.hpp"

namespace ba_splash {
using ba::Obj;
using ba_local::Root;
using ba_match_loading::Vec2;
using ba_match_loading::setValue;
using ba_match_loading::setObject;
using ba_tables::require;
namespace ui=ba_practice_settings_ui;

static void destroy(Obj object) {
    if(object)try {
        void* args[]={object};
        ba::invoke(ba::find_class("UnityEngine","Object"),nullptr,"Destroy",1,args);
    } catch(...) {}
}

static void attach() {
    Root name(ba::str("/MainCanvas"));
    void* find[]={name.get()};
    Root canvas(ba::invoke(ba::find_class("UnityEngine","GameObject"),nullptr,"Find",1,find));
    require(canvas.get(),"missing startup canvas");
    Root image(ui::findChild(canvas.get(),"SplashSlide_LightspeedLogo/Image"));
    require(image.get(),"missing startup image");
    Root graphic(ui::component(image.get(),"UnityEngine.UI","Image"));
    require(graphic.get(),"missing splash graphic");
    Root sprite(ba::call(graphic.get(),"get_sprite"));
    require(sprite.get() && ui::objectName(sprite.get())=="UI_Splash_UncappedLogo","unexpected startup sprite");
    if(ui::findChild(image.get(),"ResurrectionTitle"))return;

    // Parent to the exact sprite, under its CanvasGroups. The game owns the
    // fade, aspect lock, click target and scene teardown. Never add a canvas.
    std::vector<std::unique_ptr<Root>> created;
    auto cls=ba::find_class("UnityEngine","Texture2D");
    Root tex(ba::api<Obj(*)(Obj)>("il2cpp_object_new")(cls));
    int w=width,h=height;
    void* dimensions[]={&w,&h};
    ba::invoke(cls,tex.get(),".ctor",2,dimensions);
    try {
        auto pixels=subtitle();
        Root colors(ba::api<Obj(*)(Obj,uintptr_t)>("il2cpp_array_new")(
            ba::find_class("UnityEngine","Color32"),pixels.size()));
        require(colors.get(),"missing splash pixels");
        memcpy(static_cast<unsigned char*>(colors.get())+32,pixels.data(),pixels.size()*sizeof(Pixel));
        setObject(tex.get(),"SetPixels32",colors.get());
        bool mipmaps=true,release=true;
        void* apply[]={&mipmaps,&release};
        ba::call(tex.get(),"Apply",2,apply);
        setValue(tex.get(),"set_wrapMode",1); // Clamp

        Root object(ba_match_loading::makeObject("ResurrectionTitle",created));
        setValue(object.get(),"SetActive",false);
        Root rect(ba_match_loading::add(object.get(),"UnityEngine","RectTransform"));
        ba_match_loading::parent(rect.get(),image.get());
        setValue(rect.get(),"set_anchorMin",Vec2{left/3840.f,1.f-(top+height)/2160.f});
        setValue(rect.get(),"set_anchorMax",Vec2{(left+width)/3840.f,1.f-top/2160.f});
        setValue(rect.get(),"set_sizeDelta",Vec2{0,0});
        setValue(rect.get(),"set_anchoredPosition",Vec2{0,0});
        Root label(ba_match_loading::add(object.get(),"UnityEngine.UI","RawImage"));
        setValue(label.get(),"set_raycastTarget",false);
        setObject(label.get(),"set_texture",tex.get());
        setValue(object.get(),"SetActive",true);
        ba::log("Startup splash: native slide, Resurrection subtitle, input unchanged BA_RESURRECTION_SPLASH_V1");
    } catch(...) {
        for(const auto& object:created)destroy(object->get());
        destroy(tex.get());throw;
    }
}
// Owned offline diagnostic only. Unity writes relative to the game data folder.
static void captureReady() {
    if(!(ba::flag(L"-splash-proof") && ba::flag(L"-practice-ai-smoke") && ba::flag(L"-play-offline") &&
        ba::argument(L"-local-profile=","").rfind("nativestest_",0)==0))return;
    std::string path="investigation/runtime/splash-"+std::to_string(GetCurrentProcessId())+"-ready.png";
    Root label(ba::str(path.c_str()));
    void* args[]={label.get()};
    ba::invoke(ba::find_class("UnityEngine","ScreenCapture"),nullptr,"CaptureScreenshot",1,args);
}
}

// Only the original RGameInit.Start call to FlowController.SetFlowGraph.
// Run it once on Unity's thread, with the original graph and MethodInfo.
extern "C" __declspec(dllexport) void OfflineStartupSplash(void* controller,void* graph,void* method) {
    auto module=reinterpret_cast<uintptr_t>(GetModuleHandleW(L"GameAssembly.dll"));
    reinterpret_cast<void(*)(void*,void*,void*)>(module+0x94c3f0)(controller,graph,method);
    try {
        if(ba::exportServerAssets())return;
        ba::init();
        ba_splash::attach();
    } catch(const std::exception& error) {
        ba::log("Startup subtitle unavailable: %s",error.what());
    }
}
