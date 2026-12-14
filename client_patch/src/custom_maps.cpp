#pragma once
#include "worker_borders.hpp"
#include "practice_scenery.hpp"
#include <compressapi.h>
#pragma comment(lib, "cabinet.lib")

// The server owns network simulation data. Only the local Try Deck builder
// installs the bundled starts and cells. Never modify a network bootstrap.
namespace ba_practice_map_markers {
static void repair(ba::Obj, ba::Obj);
}
namespace ba_custom_maps {
using ba::call;
using ba::find_class;
using ba::get;
using ba::invoke;
using ba::Obj;
using ba_local::Root;
using ba_match_loading::require;
namespace ui = ba_practice_maps;
namespace wire = ba_community_wire;
namespace native = ba_community_native;
struct V {
    float x, y, z;
};
constexpr size_t gridSize = 16 + 448 * 448, poses = 4 + gridSize, chart = poses + 4 * 12,
                 geometry = chart + 448 * 448 * 4;
struct Packed {
    const unsigned char *data = nullptr;
    size_t size = 0;
};
static Packed resource(unsigned id, unsigned base = 200) {
    if (id != 1 && id != 2)
        return {};
    auto module = GetModuleHandleW(L"BattleAcesOffline.dll");
    if (!module)
        return {};
    auto info = FindResourceW(module, MAKEINTRESOURCEW(base + id), MAKEINTRESOURCEW(10));
    if (!info)
        return {};
    auto size = SizeofResource(module, info);
    if (!size || size > 5 * 1024 * 1024)
        return {};
    return {static_cast<const unsigned char *>(LockResource(LoadResource(module, info))), size};
}
static std::vector<uint32_t> points(unsigned id) {
    auto raw = resource(id, 220);
    if (!raw.data || raw.size != 100 * sizeof(uint32_t)) return {};
    std::vector<uint32_t> result(100);
    memcpy(result.data(), raw.data, raw.size);
    return result;
}
static std::vector<unsigned char> siteModels(unsigned id) {
    auto model=resource(id,230);
    if (!model.data || model.size>32768)return {};
    return {model.data,model.data+model.size};
}
static bool available() {
#ifdef BA_CUSTOM_MAPS
    return resource(1).data && resource(2).data && resource(1, 210).data && resource(2, 210).data &&
           resource(1, 220).data && resource(2, 220).data;
#else
    return false;
#endif
}
// Unity may reuse the Test Grid scene without calling Map.Init again.
struct CachedGrid {
    std::unique_ptr<Root> map, metadata;
    bool live() const { return map && ui::alive(map->get()) && ui::alive(metadata->get()); }
};
static auto &cached = *new CachedGrid;
struct Pose {
    std::unique_ptr<Root> transform;
    V position, rotation;
};
struct Scene {
    unsigned id = 0;
    std::string match;
    ba_lan::Bytes pack;
    int handle = 0;
    bool practice = false, built = false, done = false, captured = false;
    std::vector<Pose> markers;
    std::vector<ba_sites::Site> sites;
    std::vector<std::unique_ptr<Root>> disabled;
    float width = 0, depth = 0;
    std::vector<std::pair<std::unique_ptr<Root>, V>> fog;
    std::unique_ptr<Root> map, metadata;
    std::unique_ptr<Root> hoverImage, hoverOriginal;
    std::vector<std::unique_ptr<Root>> objects, original;
    ULONGLONG deadline = 0, hoverRetry = 0;
};
static auto &scene = *new Scene;
static constexpr const char *properties[] = {"_cellData", "MinimapBGImage", "MinimapImage", "PathfindTexture"};
static void retain(Obj item) {
    scene.objects.emplace_back(std::make_unique<Root>(item));
}
static void disabled(Obj renderer) {
    if (ba_catalog::unbox<bool>(call(renderer, "get_enabled")))
        scene.disabled.emplace_back(std::make_unique<Root>(renderer));
}
static void clear() {
    if (scene.map && ui::alive(scene.map->get())) {
        ba::log("Custom map releasing cached scene: handle=%d", scene.handle);
        for (auto &item : scene.markers)
            if (ui::alive(item.transform->get())) {
                ui::setValue(item.transform->get(), "set_position", item.position);
                ui::setValue(item.transform->get(), "set_eulerAngles", item.rotation);
            }
        for (auto &root : scene.disabled)
            if (ui::alive(root->get()))
                ui::setValue(root->get(), "set_enabled", true);
        ba::set<float>(scene.map->get(), "_mapWidth", scene.width);
        ba::set<float>(scene.map->get(), "_mapDepth", scene.depth);
        for (auto &param : scene.fog)
            ba::set<V>(param.first->get(), "RenderSizes", param.second);
    }
    if (scene.hoverImage && scene.hoverOriginal && ui::alive(scene.hoverImage->get())) {
        void *args[] = {scene.hoverOriginal->get()};
        call(scene.hoverImage->get(), "set_texture", 1, args);
    }
    // Scene GameObjects are children of the map. Textures, meshes and
    // materials have independent lifetimes, and metadata can be cached.
    if (scene.metadata && ui::alive(scene.metadata->get()))
        for (size_t i = 0; i < scene.original.size(); ++i)
            ba::set<Obj>(scene.metadata->get(), properties[i], scene.original[i]->get());
    for (auto &root : scene.objects)
        if (ui::alive(root->get())) {
            void *args[] = {root->get()};
            invoke(find_class("UnityEngine", "Object"), nullptr, "Destroy", 1, args);
        }
    scene = Scene{};
}
static ba_lan::Bytes unpack(unsigned id) {
    const Packed compressed = resource(id);
    require(compressed.data, "custom map resources missing");
    ba_lan::Bytes pack(id == 1 ? 12223656u : 7021444u);
    DECOMPRESSOR_HANDLE handle = nullptr;
    require(CreateDecompressor(COMPRESS_ALGORITHM_LZMS, nullptr, &handle), "custom map decoder unavailable");
    SIZE_T size = 0;
    const auto ok = Decompress(handle, const_cast<unsigned char *>(compressed.data), compressed.size, pack.data(),
                               pack.size(), &size);
    CloseDecompressor(handle);
    require(ok && size == pack.size(), "custom scenery archive invalid");
    return pack;
}
static void mount(Obj data, unsigned id, ba_lan::Bytes pack, const std::string &match, bool practice, const ba_terrain::Map *local=nullptr) {
    require(!match.empty(), "missing custom match ID");
    Obj map = get<Obj>(get<Obj>(data, "gameConfig_"), "map_");
    uint32_t crc = 0;
    memcpy(&crc, pack.data(), 4);
    const int count=local && !local->placement.sites.empty()?static_cast<int>(local->placement.sites.size()):4;
    require(map && ba_catalog::utf8(get<Obj>(map, "assetRuntimeKey_")) == "1cdc39bf0e977474c91d5f7389bd1fbf" &&
                get<uint32_t>(map, "checkSum_") == crc && ba_local::count(get<Obj>(data, "initialActions_")) == count,
            "custom map identity mismatch");
    Root bytes(call(get<Obj>(map, "cellData_"), "ToByteArray"));
    const auto cells = ba_lan::arrayBytes(bytes.get());
    require(cells.size() == gridSize && !memcmp(cells.data(), pack.data() + 4, gridSize),
            "custom terrain differs from server");
    clear();
    scene.id = id;
    scene.pack = std::move(pack);
    scene.match = match;
    scene.practice = practice;
    if (local)scene.sites=local->placement.sites;
    ba::log("Custom map verified: id=%u match=%s crc=%08x", id, scene.match.c_str(), crc);
}
static void prepare(Obj data, unsigned id) {
    mount(data, id, unpack(id), ba_lan::dedicatedMatchId, false);
}
static void preparePractice(Obj data, unsigned id, const ba_terrain::Map *local = nullptr) {
    auto &state = ba_practice::state;
    require(available() && state.mode == 4 && state.phase == ba_practice::Phase::Building &&
            get<int>(get<Obj>(data, "gameConfig_"), "gameMode_") == 4, "expected a local Try Deck build");
    const auto raw = resource(id, 210);
    require(raw.data && raw.size <= 32768, "missing practice starts");
    const bool placed=local && !local->placement.sites.empty();
    Root actions(ba_lan::parse("GameData", placed ? local->placement.actions :
                               ba_lan::Bytes(raw.data, raw.data + raw.size)));
    auto pack = unpack(id);
    if (local) {
        auto grid = pack.data() + 4;
        memcpy(grid + 16, local->cells.data(), ba_terrain::area);
        const auto checksum = ba_terrain::checksum(grid, gridSize);
        memcpy(pack.data(), &checksum, 4);
        for (size_t i=0;i<ba_terrain::area;++i) {
            const auto rgb = ba_terrain::colors[local->materials[i]];
            for (int j=0;j<3;++j)
                pack[chart+4*i+j] = static_cast<unsigned char>(rgb >> (16-j*8));
            pack[chart+4*i+3] = 255;
        }
        ba_terrain::geometry(pack, geometry, local->materials, local->placement.required);
        ba::log("Try Deck local terrain loaded: layout=%u crc=%08x", id, checksum);
    }
    // Clone the stock map so the next Test Grid match retains its own data.
    Obj config = get<Obj>(data, "gameConfig_");
    Root map(call(get<Obj>(config, "map_"), "Clone"));
    Root grid(ba_lan::byteString({pack.data() + 4, pack.data() + 4 + gridSize}));
    uint32_t crc = 0;
    memcpy(&crc, pack.data(), 4);
    ba::set<Obj>(map.get(), "cellData_", grid.get());
    ba::set<uint32_t>(map.get(), "checkSum_", crc);
    ba::set<Obj>(config, "map_", map.get());
    ba::set<Obj>(data, "initialActions_", get<Obj>(actions.get(), "initialActions_"));
    mount(data, id, std::move(pack), state.match, true,local);
}
static bool currentMatch() {
    return scene.match == (scene.practice ? ba_practice::state.match : ba_community_match::activeMatch);
}
static bool belongs(Obj component) {
    Root go(call(component, "get_gameObject")), location(call(go.get(), "get_scene"));
    return get<int>(location.get(), "m_Handle") == scene.handle;
}
static V pose(int index) {
    require(index >= 0 && index < 4, "invalid custom marker");
    V value;
    memcpy(&value, scene.pack.data() + poses + index * 12, 12);
    return value;
}
static bool beginScene(Obj map, Obj metadata) {
    if (available() && (!cached.live() || cached.map->get() != map || cached.metadata->get() != metadata))
        cached = {std::make_unique<Root>(map), std::make_unique<Root>(metadata)};
    if (!scene.id || !currentMatch())
        return false;
    if (scene.map && scene.map->get() == map)
        return false;
    require(!scene.map && ba_match_loading::unityThread(), "duplicate custom map scene");
    Root go(call(map, "get_gameObject")), location(call(go.get(), "get_scene"));
    scene.handle = get<int>(location.get(), "m_Handle");
    require(scene.handle != 0, "missing custom map scene");
    scene.map = std::make_unique<Root>(map);
    scene.metadata = std::make_unique<Root>(metadata);
    for (auto field : properties)
        scene.original.emplace_back(std::make_unique<Root>(get<Obj>(metadata, field)));
    scene.deadline = GetTickCount64() + 30000;
    scene.width = get<float>(map, "_mapWidth");
    scene.depth = get<float>(map, "_mapDepth");
    ba::set<float>(map, "_mapWidth", 224.f);
    ba::set<float>(map, "_mapDepth", 224.f);
    Obj volume = get<Obj>(map, "FogOfWarVolume");
    for (const char *name : {"Parameters", "ParametersPresetHigh", "ParametersPresetLow"}) {
        Obj parameters = get<Obj>(volume, name);
        if (!parameters)
            continue;
        V size = get<V>(parameters, "RenderSizes");
        require(size.x == 128.f || size.x == 232.f, "unexpected fog dimensions");
        scene.fog.emplace_back(std::make_unique<Root>(parameters), size);
        size.x = size.z = 232.f;
        ba::set<V>(parameters, "RenderSizes", size);
    }
    const auto *grid = scene.pack.data() + 4;
    Root bytes(ba_lan::byteArray({grid, grid + gridSize}));
    ba::set<Obj>(metadata, "_cellData", bytes.get());
    const auto texture = [](int side, const unsigned char *rgba) {
        Obj type = find_class("UnityEngine", "Texture2D");
        Root tex(ba::api<Obj (*)(Obj)>("il2cpp_object_new")(type));
        void *build[] = {&side, &side};
        invoke(type, tex.get(), ".ctor", 2, build);
        retain(tex.get());
        Root pixels(ba::api<Obj (*)(Obj, uintptr_t)>("il2cpp_array_new")(find_class("UnityEngine", "Color32"),
                                                                         side * side));
        memcpy((unsigned char *)pixels.get() + 32, rgba, side * side * 4);
        void *args[] = {pixels.get()};
        call(tex.get(), "SetPixels32", 1, args);
        call(tex.get(), "Apply");
        return tex.get();
    };
    Obj image = texture(448, scene.pack.data() + chart);
    for (auto field : {"MinimapBGImage", "MinimapImage"})
        ba::set<Obj>(metadata, field, image);
    // PathfindTexture excludes the outer 20-cell guard on every edge.
    ba_lan::Bytes mask(408 * 408 * 4, 255);
    for (int j = 0; j < 408; j++)
        for (int i = 0; i < 408; i++)
            if (!grid[16 + (20 + j) * 448 + i + 20])
                memset(&mask[(j * 408 + i) * 4], 0, 3);
    ba::set<Obj>(metadata, "PathfindTexture", texture(408, mask.data()));
    return true;
}
static void moveMarker(Obj fund, int army, bool core, unsigned order=0) {
    Root tr(call(fund, "get_transform"));
    V p = ba_catalog::unbox<V>(call(tr.get(), "get_position"));
    V a = ba_catalog::unbox<V>(call(tr.get(), "get_eulerAngles"));
    scene.markers.push_back({std::make_unique<Root>(tr.get()), p, a});
    const unsigned source=army+(core?0:2);
    V info = pose(source);
    for (const auto &site:scene.sites) {
        if(site.source==source && site.order==order) {
            info.x=site.x;info.y=site.z;info.z+=90.f*site.turn;
            ba::log("Try Deck site owner=%d core=%d order=%u X=%.2f Z=%.2f turn=%u",army,core,order,info.x,info.y,site.turn);
            break;
        }
    }
    p.x = info.x;
    p.z = info.y;
    void *args[] = {&p};
    call(tr.get(), "set_position", 1, args);
    {
        a.y += info.z;
        void *values[] = {&a};
        call(tr.get(), "set_eulerAngles", 1, values);
    }
}

static Obj all(const char *type) {
    Root t(ba_tables::reflectedType(type, "UnityEngine"));
    void *arg[] = {t.get()};
    return invoke(find_class("UnityEngine", "Resources"), nullptr, "FindObjectsOfTypeAll", 1, arg);
}

static Obj component(Obj go, const char *key) {
    Root t(ba_tables::reflectedType(key, "UnityEngine"));
    void *args[] = {t.get()};
    return call(go, "AddComponent", 1, args);
}
struct Color {
    float r, g, b, a;
};
static void property(Obj mat, const char *key, float value) {
    Root prop(ba::str(key));
    void *args[] = {prop.get(), &value};
    call(mat, "SetFloat", 2, args);
}
static void setColor(Obj mat, const char *key, Color color) {
    Root prop(ba::str(key));
    void *args[] = {prop.get(), &color};
    call(mat, "SetColor", 2, args);
}
static void placeMesh(Obj shader, const int *rgb, int n, const unsigned char *p) {
    Root go(ba::make("UnityEngine", "GameObject")), tag(ba::str("Custom terrain"));
    retain(go.get());
    void *rename[] = {tag.get()};
    call(go.get(), "set_name", 1, rename);
    Root parent(call(scene.map->get(), "get_transform")), child(call(go.get(), "get_transform"));
    bool world = true;
    void *attach[] = {parent.get(), &world};
    call(child.get(), "SetParent", 2, attach);
    Root filter(component(go.get(), "MeshFilter")), renderer(component(go.get(), "MeshRenderer"));
    Root mesh(ba::make("UnityEngine", "Mesh"));
    retain(mesh.get());
    auto array = ba::api<Obj (*)(Obj, uintptr_t)>("il2cpp_array_new");
    Root vertices(array(find_class("UnityEngine", "Vector3"), n)), indices(array(find_class("System", "Int32"), n));
    auto xyz = reinterpret_cast<float *>((char *)vertices.get() + 32);
    for (int axis = 0; axis < 3; ++axis) {
        int value = 0;
        for (int i = 0; i < n; ++i) {
            value = static_cast<int16_t>(value + (p[i] | (p[i + n] << 8)));
            xyz[3 * i + axis] = float(value) / 64.f;
        }
        p += 2 * n;
    }
    for (int i = 0; i < n; ++i)
        ((int *)((char *)indices.get() + 32))[i] = i;
    void *av[] = {vertices.get()};
    void *ai[] = {indices.get()};
    call(mesh.get(), "set_vertices", 1, av);
    call(mesh.get(), "set_triangles", 1, ai);
    call(mesh.get(), "RecalculateNormals");
    call(mesh.get(), "RecalculateBounds");
    void *am[] = {mesh.get()};
    call(filter.get(), "set_sharedMesh", 1, am);
    Obj mk = find_class("UnityEngine", "Material");
    Root mat(ba::api<Obj (*)(Obj)>("il2cpp_object_new")(mk));
    void *build[] = {shader};
    invoke(mk, mat.get(), ".ctor", 1, build);
    retain(mat.get());
    Color shade{float(pow(rgb[0] / 255., 2.2)), float(pow(rgb[1] / 255., 2.2)), float(pow(rgb[2] / 255., 2.2)),
                1.f};
    setColor(mat.get(), "_BaseColor", shade);
    property(mat.get(), "_Metallic", 0.02f);
    property(mat.get(), "_Smoothness", .17f);
    void *args[] = {mat.get()};
    call(renderer.get(), "set_sharedMaterial", 1, args);
}

struct Bounds {
    V c, e;
};

static size_t expansionCount() {
    return scene.sites.empty()?2:scene.sites.size()-2;
}
static void repairOre() {
    Root ms(all("MeshRenderer"));
    std::vector<Obj> ores;
    auto distance = [](V a, V b) { return hypot(a.x - b.x, a.z - b.z); };
    Obj ref = nullptr;
    int extra = 0;
    for (unsigned i = 0; i < ba_catalog::length(ms.get()); ++i) {
        auto m = ba::read<Obj>(ms.get(), 32 + i * 8);
        if (!m || !belongs(m))
            continue;
        Root go(call(m, "get_gameObject"));
        if (!go.get() || !ba_catalog::unbox<bool>(call(go.get(), "get_activeInHierarchy")))
            continue;
        auto key = ba_catalog::utf8(call(go.get(), "get_name"));
        if (key != "Env_Earth_ResourceOre" && key != "Env_Earth_ResourceOre_Small")
            continue;
        Root tr(call(m, "get_transform"));
        V p = ba_catalog::unbox<V>(call(tr.get(), "get_position"));
        Bounds b = ba_catalog::unbox<Bounds>(call(m, "get_bounds"));
        if (key == "Env_Earth_ResourceOre_Small") {
            if (distance(b.c, p) < .2)
                ++extra;
            continue;
        }
        ores.push_back(m);
        if (distance(b.c, p) < .2)
            ref = m;
    }
    if (!ref || ores.size() != 8)
        throw std::runtime_error("HQ marker set");
    Root go0(call(ref, "get_gameObject")), filterType(ba_tables::reflectedType("MeshFilter", "UnityEngine"));
    void *arg[] = {filterType.get()};
    Root srcFilter(call(go0.get(), "GetComponent", 1, arg));
    if (!srcFilter.get())
        throw std::runtime_error("no original ore filter");
    Root mesh(call(srcFilter.get(), "get_sharedMesh"));
    auto mb = ba_catalog::unbox<Bounds>(call(mesh.get(), "get_bounds"));
    if (hypot(mb.c.x, mb.c.z) > 1)
        throw std::runtime_error("no local-space ore geometry");
    int aligned = 0;
    for (auto m : ores) {
        Root tr(call(m, "get_transform"));
        V p = ba_catalog::unbox<V>(call(tr.get(), "get_position"));
        Bounds b = ba_catalog::unbox<Bounds>(call(m, "get_bounds"));
        double before = distance(b.c, p);
        if (before > .2) {
            Root go(ba::make("UnityEngine", "GameObject")), name(ba::str("HQ Ore Platform"));
            retain(go.get());
            void *rename[] = {name.get()};
            call(go.get(), "set_name", 1, rename);
            Root child(call(go.get(), "get_transform"));
            bool keep = false;
            void *attach[] = {tr.get(), &keep};
            call(child.get(), "SetParent", 2, attach);
            Root filter(component(go.get(), "MeshFilter")), renderer(component(go.get(), "MeshRenderer")),
                mat(call(m, "get_sharedMaterial"));
            void *av[] = {mesh.get()};
            call(filter.get(), "set_sharedMesh", 1, av);
            void *am[] = {mat.get()};
            call(renderer.get(), "set_sharedMaterial", 1, am);
            b = ba_catalog::unbox<Bounds>(call(renderer.get(), "get_bounds"));
            if (distance(b.c, p) > .2)
                throw std::runtime_error("dynamic ore bounds mismatch");
            disabled(m);
            bool off = false;
            void *disable[] = {&off};
            call(m, "set_enabled", 1, disable);
        }
        if (distance(b.c, p) < .2)
            ++aligned;
    }
    require(aligned == 8 && extra == int(4*expansionCount()), "worker platform alignment");
}

static void scenery() {
    Root shname(ba::str("HDRP/Lit"));
    void *sa[] = {shname.get()};
    Root shader(invoke(find_class("UnityEngine", "Shader"), nullptr, "Find", 1, sa));
    if (!shader.get())
        throw std::runtime_error("lit shader unavailable");
    const auto &shapes = scene.pack;
    size_t i = geometry;
    int count = 0;
    while (i + 16 <= shapes.size()) {
        int rgba[4];
        memcpy(rgba, shapes.data() + i, 16);
        int n = rgba[3];
        i += 16;
        if (n < 3 || n > 65530 || n % 3 || i + n * 6 > shapes.size())
            throw std::runtime_error("mesh out of range");
        placeMesh(shader.get(), rgba, n, shapes.data() + i);
        i += n * 6;
        count += 1;
    }
    require(i == shapes.size() && count, "trailing custom geometry");
    repairOre();
    Root ms(all("MeshRenderer"));
    for (unsigned index = 0; index < ba_catalog::length(ms.get()); ++index) {
        auto m = ba::read<Obj>(ms.get(), 32 + index * 8);
        if (!m || !belongs(m))
            continue;
        Root go(call(m, "get_gameObject"));
        if (!go.get() || !ba_catalog::unbox<bool>(call(go.get(), "get_activeInHierarchy")))
            continue;
        const auto key = ba_catalog::utf8(call(go.get(), "get_name"));
        if (key == "ScaleMarker20m_v01" || key.find("Capsule") == 0 || key.find("Cube") == 0 ||
            key.find("basicTech_") == 0) {
            disabled(m);
            bool no = false;
            void *o[] = {&no};
            call(m, "set_enabled", 1, o);
        }
    }
}

static auto &picker = *new std::unique_ptr<ui::View>();
static std::string lobbyId;
static int displayed = -1;
static bool waiting = false;
static void dismiss() {
    if (picker)
        ui::destroy(picker->object.get());
    picker.reset();
    lobbyId.clear();
    displayed = -1;
    waiting = false;
}
static void menu() {
    const auto &lobby = native::authority;
    if (!ba_community::online || !lobby.maps || lobby.phase != wire::Open || native::installedLobby != lobby.id ||
        ba_dedicated_session::joined || !ba_dedicated_session::inMenu()) {
        if (picker)
            dismiss();
        return;
    }
    Root screen(ba_community_roster::mainScreen());
    if (picker && (!ui::alive(picker->object.get()) || screen.get() != picker->button.get() || lobby.id != lobbyId))
        dismiss();
    if (!screen.get() || !ba_practice_settings_ui::active(screen.get()))
        return;
    const bool host = lobby.host == ba_community::welcome.profile;
    if (!picker) {
        static constexpr const char *names[] = {"Platform 17", "TempleMap", "Turtle Rock"};
        picker = ui::create(screen.get(), names, lobby.mapId);
        lobbyId = lobby.id;
    }
    const auto dropdown = picker->dropdown.get();
    const bool pending = std::any_of(ba_community::pending.begin(), ba_community::pending.end(),
                                     [](const auto &item) { return item.second.kind == wire::SetMap; });
    if (pending)
        return;
    if (waiting || displayed != lobby.mapId) {
        displayed = lobby.mapId;
        waiting = false;
        ui::setValue(dropdown, "SetValueWithoutNotify", displayed);
        ba::log("Custom lobby map: id=%d host=%d revision=%llu", displayed, host, lobby.revision);
    }
    const bool editable = host && ba_community_match::operations.empty() && native::requests.empty();
    ui::setValue(dropdown, "set_interactable", editable);
    if (!editable)
        return;
    const int choice = ba_practice_settings_ui::integer(call(dropdown, "get_value"));
    if (choice != displayed) {
        require(choice >= 0 && choice < 3, "invalid map selection");
        ba_community::send(wire::setMap(ba_community::nextRequest(), lobby, static_cast<unsigned char>(choice)));
        waiting = true;
        ui::setValue(dropdown, "set_interactable", false);
    }
}
static void diagnostic(const wchar_t *kind, unsigned id) {
    const auto path = ba_export::moduleDirectory() + L"investigation\\runtime\\custom-map-" +
                      std::to_wstring(GetCurrentProcessId()) + L"-" + kind + L"-" + std::to_wstring(id) + L".png";
    ba_local_menu::captureDiagnostic(path);
}
// MinimapRenderer.SetupMap refreshes its background and foreground, but
// the hover GameObject has a separate RawImage serialized with Test Grid.
static void bindHoverChart() {
    Root type(ba_tables::reflectedType("MinimapRenderer"));
    void *arg[] = {type.get()};
    Root list(invoke(find_class("UnityEngine", "Resources"), nullptr, "FindObjectsOfTypeAll", 1, arg));
    for (unsigned i = 0; i < ba_catalog::length(list.get()); ++i) {
        auto renderer = ba::read<Obj>(list.get(), 32 + i * 8);
        if (!renderer || !ba_practice_settings_ui::active(renderer))
            continue;
        Root overlay(get<Obj>(renderer, "_hoverOverlay"));
        Root imageType(ba_tables::reflectedType("RawImage", "UnityEngine.UI"));
        void *args[] = {imageType.get()};
        Root image(call(overlay.get(), "GetComponent", 1, args));
        if (!image.get())
            continue;
        Root chart(get<Obj>(scene.metadata->get(), "MinimapImage"));
        scene.hoverImage = std::make_unique<Root>(image.get());
        scene.hoverOriginal = std::make_unique<Root>(call(image.get(), "get_texture"));
        void *texture[] = {chart.get()};
        call(image.get(), "set_texture", 1, texture);
        require(call(image.get(), "get_texture") == chart.get(), "custom hover chart did not bind");
        ba::log("Custom minimap hover chart verified: id=%u", scene.id);
        return;
    }
}
static void update() {
    if (!ba_match_loading::unityThread())
        return;
    try {
        if (scene.id) {
            if (!currentMatch() || (scene.map && !ui::alive(scene.map->get())))
                clear();
            else if (!scene.map && cached.live() && !scene.done) {
                ba::log("Custom map reusing loaded Test Grid");
                ba_practice_map_markers::repair(cached.map->get(), cached.metadata->get());
            } else if (scene.map && !scene.done && ba_practice_settings_ui::active(scene.map->get())) {
                if (!scene.built) {
                    scenery();
                    scene.built = true;
                }
                if (ba_map_borders::ready(belongs, {retain, disabled}, expansionCount())) {
                    scene.done = true;
                    ba::log("Custom scene ready: id=%u scene=%d", scene.id, scene.handle);
                } else
                    require(GetTickCount64() < scene.deadline, "resource model load timed out");
            }
            if (scene.done && !scene.hoverImage && scene.metadata && GetTickCount64() < scene.deadline &&
                GetTickCount64() >= scene.hoverRetry) {
                scene.hoverRetry = GetTickCount64() + 500;
                bindHoverChart();
            }
            if (scene.done && !scene.captured &&
                ((scene.practice && ba::flag(L"-practice-ai-smoke") && ba_local::lastSubmittedFrame >= 140) ||
                 (!scene.practice && ba_lan::running && ba_lan::nextFrame >= 140 && ba::flag(L"-custom-map-smoke")))) {
                scene.captured = true;
                if (scene.hoverImage && ba::flag(L"-custom-map-hover-smoke")) {
                    Root go(call(scene.hoverImage->get(),"get_gameObject"));
                    ui::setValue(go.get(), "SetActive", true);
                    require(call(scene.hoverImage->get(), "get_texture") ==
                            get<Obj>(scene.metadata->get(), "MinimapImage"), "wrong minimap on hover");
                    ba::log("Custom minimap hover smoke: active=%d",
                        ba_practice_settings_ui::active(scene.hoverImage->get()));
                }
                diagnostic(L"play", scene.id);
            }
        }
        if (!ba_practice::active())
            menu();
    } catch (const std::exception &error) {
        scene.done = true;
        ba::log("Custom map presentation failed: %s", error.what());
    }
}

static void practiceUpdate(bool retiring) {
    if (!scene.practice)
        return;
    if (retiring)
        clear();
    else
        update();
}
// Opt-in two-seat diagnostic. Exercise the actual TMP raycast and wait for
// authoritative readback before invoking the native Start handler.
static bool smoke(unsigned round) {
    if (!picker || waiting || round > 1)
        return false;
    const int target = static_cast<int>(round) + 1;
    if (displayed == target && native::authority.mapId == target)
        return true;
    Obj dropdown = picker->dropdown.get();
    if (!ba::get<Obj>(dropdown, "m_AlphaTweenRunner"))
        return false;
    static ULONGLONG next = 0;
    if (GetTickCount64() < next)
        return false;
    next = GetTickCount64() + 500;
    if (!ba_match_loading::boolean(call(dropdown, "get_IsExpanded"))) {
        ui::smokeClick(dropdown);
    } else {
        diagnostic(L"picker", target);
        Root items(get<Obj>(dropdown, "m_Items"));
        require(ba_local::count(items.get()) == 3, "custom map option count");
        Root item(ba_bootstrap::item(items.get(), target));
        ui::smokeClick(get<Obj>(item.get(), "m_Toggle"));
    }
    return false;
}
} // namespace ba_custom_maps
