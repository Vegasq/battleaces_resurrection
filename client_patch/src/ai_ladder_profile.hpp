#pragma once
#include "ai_ladder.hpp"
#include "native_settings.hpp"

// The native settings session pins the per-profile directory and owns its
// writer lock. The launcher takes that same lock before changing either value.
// Both implementations publish one ASCII record by atomic replacement.
namespace ba_ai_ladder {
inline std::wstring path(const ba_native_settings::Session& session) {
    const auto& settings=session.path();
    return settings.substr(0,settings.find_last_of(L'\\')+1)+L"ai-ladder.txt";
}
inline std::string record(const Match& game) {
    return std::to_string(game.player)+" "+std::to_string(game.fixed?game.opponent:auto_rating)+"\n";
}
inline Match parse(const std::string& data) {
    const auto split=data.find(' ');
    if(split!=std::string::npos && split<=4 && data.size()<=10) {
        const auto game=match(std::stoi(data.substr(0,split)),std::stoi(data.substr(split+1)));
        if(record(game)==data)return game;
    }
    throw std::invalid_argument("invalid AI rating record");
}
inline Match read(const ba_native_settings::Session& session) {
    ba_native_settings::Handle input(CreateFileW(path(session).c_str(),GENERIC_READ,FILE_SHARE_READ|FILE_SHARE_DELETE,
        nullptr,OPEN_EXISTING,FILE_FLAG_OPEN_REPARSE_POINT,nullptr));
    if(input.value==INVALID_HANDLE_VALUE && GetLastError()==ERROR_FILE_NOT_FOUND)return match(initial);
    ba_native_settings::ordinary(input.value);
    char data[11];DWORD count=0;
    if(!ReadFile(input.value,data,sizeof(data),&count,nullptr) || count>=sizeof(data))
        throw std::runtime_error("AI rating unavailable");
    return parse(std::string(data,count));
}
inline void write(const ba_native_settings::Session& session,int player) {
    const auto data=record(match(player));
    const auto dest=path(session);
    const auto temp=dest+L"."+std::to_wstring(GetCurrentProcessId())+L"."+std::to_wstring(GetTickCount64())+L".tmp";
    HANDLE file=CreateFileW(temp.c_str(),GENERIC_WRITE,0,nullptr,CREATE_NEW,FILE_ATTRIBUTE_NORMAL,nullptr);
    if(file==INVALID_HANDLE_VALUE)throw std::runtime_error("cannot create AI rating file");
    DWORD written=0;
    const bool okay=WriteFile(file,data.data(),static_cast<DWORD>(data.size()),&written,nullptr)
        && written==data.size() && FlushFileBuffers(file);
    if(!CloseHandle(file) || !okay || !MoveFileExW(temp.c_str(),dest.c_str(),MOVEFILE_REPLACE_EXISTING|MOVEFILE_WRITE_THROUGH)) {
        DeleteFileW(temp.c_str());
        throw std::runtime_error("cannot publish AI rating");
    }
}
}
