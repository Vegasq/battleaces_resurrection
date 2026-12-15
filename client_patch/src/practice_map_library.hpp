#pragma once
#include "practice_terrain.hpp"
#include <shlobj.h>
#pragma comment(lib,"shell32.lib")

namespace ba_library {
struct Entry {
    std::wstring file;
    uint64_t modified;
    std::string name;
    ba_terrain::Map map;
};
static auto &maps = *new std::vector<Entry>();
static bool refresh() {
    wchar_t docs[MAX_PATH]{};
    if (FAILED(SHGetFolderPathW(nullptr, CSIDL_PERSONAL, nullptr, SHGFP_TYPE_CURRENT, docs))) return false;
    const auto folder = std::wstring(docs) + L"\\Battle Aces\\Maps\\";
    WIN32_FIND_DATAW info{};
    HANDLE search = FindFirstFileW((folder + L"*.bamap").c_str(), &info);
    std::vector<Entry> next;
    if (search != INVALID_HANDLE_VALUE) {
        do {
            if (info.dwFileAttributes & (FILE_ATTRIBUTE_DIRECTORY | FILE_ATTRIBUTE_REPARSE_POINT) ||
                info.nFileSizeHigh || !ba_terrain::supportedSize(info.nFileSizeLow)) continue;
            std::wstring file(info.cFileName);
            if (file.size() <= 6 || file.size() > 134 || _wcsicmp(file.c_str()+file.size()-6,L".bamap")) continue;
            const auto &time = info.ftLastWriteTime;
            next.push_back({file, (uint64_t(time.dwHighDateTime)<<32) | time.dwLowDateTime});
        } while (FindNextFileW(search, &info));
        FindClose(search);
    }
    std::sort(next.begin(),next.end(),[](const Entry& a, const Entry& b){
        return a.modified == b.modified ? a.file < b.file : a.modified > b.modified;
    });
    if (next.size() > 32) next.resize(32);
    const auto same=[](const Entry& a,const Entry& b){return a.file==b.file && a.modified==b.modified;};
    static bool retry=false;
    if (!retry && std::equal(next.begin(),next.end(),maps.begin(),maps.end(),same)) return false;
    retry=false;
    for (auto &item : next) {
        char name[512]{};
        if (!WideCharToMultiByte(CP_UTF8, WC_ERR_INVALID_CHARS, item.file.c_str(),
            static_cast<int>(item.file.size()-6),name,sizeof(name)-1,nullptr,nullptr)) continue;
        item.name = name;
        const auto path = folder + item.file;
        HANDLE input = CreateFileW(path.c_str(), GENERIC_READ, FILE_SHARE_READ, nullptr, OPEN_EXISTING,
                                   FILE_FLAG_OPEN_REPARSE_POINT, nullptr);
        if (input == INVALID_HANDLE_VALUE) { retry = true; continue; }
        ba_terrain::Bytes data(ba_terrain::maxFileSize+1);
        DWORD count = 0;
        const auto ok = ReadFile(input, data.data(), static_cast<DWORD>(data.size()), &count, nullptr);
        CloseHandle(input);
        if (!ok || !ba_terrain::supportedSize(count)) { retry = true; continue; }
        data.resize(count);
        const unsigned source=data[8]==2?2u:1u;
        item.map = count==ba_terrain::fileSize ? ba_terrain::read(data,ba_custom_maps::points(source)) :
            ba_terrain::readPlaced(std::move(data),ba_custom_maps::siteModels(source));
        if (!item.map.layout)
            ba::log("Try Deck ignored a map with invalid terrain or blocked starts");
    }
    if (std::equal(next.begin(),next.end(),maps.begin(),maps.end(),[&](auto &a,auto &b){
            return same(a,b) && a.map.layout==b.map.layout;
        })) return false;
    maps = std::move(next);
    return true;
}
} // namespace ba_library
