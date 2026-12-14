#pragma once
#include "native_settings.hpp"
#include <string>
#include <optional>
#include <stdexcept>

// Local Season One. The writer is the process holding native-settings.lock.
// A temporary inventory override never modifies earned XP or match identity.
namespace ba_pass {
constexpr int tiers=20, step=5500, maxXP=tiers*step;
struct Progress {
    int xp=0;
    bool all=false;
    std::string last="-";
    int level() const {return xp/step;}
    bool available(int tier) const {return tier==0 || all || level()>=tier;}
};
inline bool validId(const std::string& id) {
    return id.size()==32 && id.find_first_not_of("0123456789abcdef")==std::string::npos;
}
inline Progress award(Progress old,const std::string& id,int mode,int frame,unsigned winner) {
    if((mode!=1 && mode!=2 && mode!=5) || winner>1 || frame<=0 || !validId(id) ||
       id==old.last || old.xp==maxXP)return old;
    // 20 simulation frames/s, 90 XP/minute, 900 XP maximum. No wall clock.
    const int earned=frame>=12000?900:frame*3/40;
    if(!earned)return old;
    old.last=id;old.xp+=earned;
    if(old.xp>maxXP)old.xp=maxXP;
    return old;
}
inline std::string record(const Progress& p) {
    if(p.xp<0 || p.xp>maxXP || (p.last!="-" && !validId(p.last)))
        throw std::invalid_argument("invalid season progress");
    return std::to_string(p.xp)+(p.all?" 1 ":" 0 ")+p.last+"\n";
}
inline Progress parse(const std::string& data) {
    auto n=data.find(' ');
    if(n<1 || n>6 || data.size()<n+5 || data.size()>42)throw std::invalid_argument("invalid season record");
    Progress p{std::stoi(data.substr(0,n)),data[n+1]=='1',data.substr(n+3,data.size()-n-4)};
    if(record(p)!=data)throw std::invalid_argument("invalid season record");
    return p;
}
inline std::wstring path(const ba_native_settings::Session& session) {
    const auto& settings=session.path();
    return settings.substr(0,settings.find_last_of(L'\\')+1)+L"battle-pass-1.txt";
}
template<size_t capacity=128>
inline std::optional<std::string> readProgress(const std::wstring& file) {
    ba_native_settings::Handle input(CreateFileW(file.c_str(),GENERIC_READ,FILE_SHARE_READ|FILE_SHARE_DELETE,
        nullptr,OPEN_EXISTING,FILE_FLAG_OPEN_REPARSE_POINT,nullptr));
    if(input.value==INVALID_HANDLE_VALUE && GetLastError()==ERROR_FILE_NOT_FOUND)return {};
    ba_native_settings::ordinary(input.value);
    char data[capacity];DWORD count=0;
    if(!ReadFile(input.value,data,sizeof(data),&count,nullptr) || count>=sizeof(data))
        throw std::runtime_error("season progress unavailable");
    return std::string(data,count);
}
inline Progress read(const ba_native_settings::Session& session) {
    auto data=readProgress(path(session));
    return data?parse(*data):Progress{};
}
inline void writeProgress(const std::wstring& dest,const std::string& data) {
    const auto temp=dest+L"."+std::to_wstring(GetCurrentProcessId())+L"."+std::to_wstring(GetTickCount64())+L".tmp";
    HANDLE file=CreateFileW(temp.c_str(),GENERIC_WRITE,0,nullptr,CREATE_NEW,FILE_ATTRIBUTE_NORMAL,nullptr);
    if(file==INVALID_HANDLE_VALUE)throw std::runtime_error("cannot create season progress file");
    DWORD written=0;
    const bool okay=WriteFile(file,data.data(),static_cast<DWORD>(data.size()),&written,nullptr)
        && written==data.size() && FlushFileBuffers(file);
    if(!CloseHandle(file) || !okay || !MoveFileExW(temp.c_str(),dest.c_str(),MOVEFILE_REPLACE_EXISTING|MOVEFILE_WRITE_THROUGH)) {
        DeleteFileW(temp.c_str());
        throw std::runtime_error("cannot save season progress");
    }
}
inline void write(const ba_native_settings::Session& session,const Progress& p) {
    writeProgress(path(session),record(p));
}
}
