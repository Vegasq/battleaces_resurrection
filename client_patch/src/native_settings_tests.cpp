#define WIN32_LEAN_AND_MEAN
#include "native_storage.hpp"
#include "ai_ladder_profile.hpp"
#include "contracts.hpp"
#include "ace_progress.hpp"
#include "native_backup_store.hpp"
#include <iostream>
#include <functional>
namespace settings=ba_native_settings;
static void check(bool value,const char* message){if(!value)throw std::runtime_error(message);}
static void rejects(const std::function<void()>& action){bool failed=false;try{action();}catch(const std::exception&){failed=true;}check(failed,"unsafe native settings path accepted");}
static void write(const std::wstring& path,const std::string& text) {
    settings::Handle file(CreateFileW(path.c_str(),GENERIC_WRITE,0,nullptr,CREATE_NEW,FILE_ATTRIBUTE_NORMAL,nullptr));
    settings::ordinary(file.value);DWORD count=0;
    check(WriteFile(file.value,text.data(),static_cast<DWORD>(text.size()),&count,nullptr) && count==text.size() && FlushFileBuffers(file.value),"fixture write failed");
}
static std::string read(const std::wstring& path) {
    settings::Handle file(CreateFileW(path.c_str(),GENERIC_READ,FILE_SHARE_READ,nullptr,OPEN_EXISTING,FILE_ATTRIBUTE_NORMAL,nullptr));
    settings::ordinary(file.value);char text[4096];DWORD count=0;check(ReadFile(file.value,text,sizeof(text),&count,nullptr)!=0,"fixture read failed");return std::string(text,count);
}
struct Folder {
    std::wstring path;
    Folder() {
        wchar_t current[32768],full[32768];check(GetCurrentDirectoryW(32768,current)>0,"test cwd missing");
        static unsigned sequence=0;
        const auto selected=std::wstring(current)+L"\\native-settings-tests-\u00e9-"+std::to_wstring(GetCurrentProcessId())+L"-"+std::to_wstring(GetTickCount64())+L"-"+std::to_wstring(++sequence);
        check(GetFullPathNameW(selected.c_str(),32768,full,nullptr)>0,"test canonical path unavailable");
        check(std::wstring(full)==selected && CreateDirectoryW(full,nullptr),"test directory unsafe or exists");path=selected+L"\\";
    }
    ~Folder() {
        // Fixed owned fixtures only. No recursive/enumerated deletion.
        for(const auto key:{L"alpha",L"beta"}) {
            const auto folder=path+L".battleaces-resurrection\\profiles\\"+key;
            DeleteFileW((folder+L"\\ai-ladder.txt").c_str());
            DeleteFileW((folder+L"\\battle-pass-1.txt").c_str());
            DeleteFileW((folder+L"\\contracts-1.txt").c_str());
            for(const auto child:{L"AutoSaveReplays",L"StorageSyncBackup"}) {
                const auto directory=folder+L"\\"+child;
                DeleteFileW((directory+L"\\authored-fixture").c_str());RemoveDirectoryW(directory.c_str());DeleteFileW(directory.c_str());
            }
            for(const auto suffix:{L"\\gameconfig-localuser.toml",L"\\gameconfig-localuser.toml.link",L"\\native-settings.lock"}) {
                const auto file=folder+suffix;SetFileAttributesW(file.c_str(),FILE_ATTRIBUTE_NORMAL);DeleteFileW(file.c_str());
            }
            RemoveDirectoryW(folder.c_str());
        }
        RemoveDirectoryW((path+L".battleaces-resurrection\\profiles").c_str());
        RemoveDirectoryW((path+L".battleaces-resurrection").c_str());RemoveDirectoryW(path.substr(0,path.size()-1).c_str());
    }
};
static void arguments() {
    check(settings::profile(ba_command_line::parse(L"game.exe"))=="default","default profile missing");
    {
        namespace ladder=ba_ai_ladder;
        Folder root;
        settings::Session alpha(root.path,"alpha"),beta(root.path,"beta");
        namespace pass=ba_pass;
        const std::string first(32,'a'),second(32,'b');
        namespace aces=ba_ace;
        aces::Logins login;
        check(!login.count() && login.visit(20801) && !login.visit(20801) &&
              !login.visit(20800) && login.visit(20804),"daily login monotonic and nonconsecutive");
        login=aces::parseLogins(aces::record(login));
        for(int i=1;i<=5;++i)check(login.visit(20804+i),"login progression");
        check(login.count()==7 && !login.visit(20810) && aces::parseLogins(aces::record(login)).dates==login.dates,
              "login reward cap and reload");
        for(auto invalid:{"1 1 0 0 0 0 0\n","1 0 2 0 0 0 0\n","0 0 0 0 0 0 0","-1 0 0 0 0 0 0\n"})
            rejects([&]{aces::parseLogins(invalid);});
        aces::Profile stats;
        check(!stats.finish("invalid",true) && stats.finish(first,true) &&
              !stats.finish(first,true) && stats.finish(second,false),"profile completed matches");
        stats=aces::parseProfile(aces::record(stats));
        check(stats.wins==1 && stats.games==2 && !stats.finish(second,true),"persistent win count");
        rejects([&]{aces::parseProfile("1 2 "+second+" 0\n");});
        rejects([&]{aces::parseProfile("0 0 "+first+" 0\n");});
        aces::Game game{1796499999,12942,4,5,false};
        for(auto& seat:game.seats)seat={98,111,{1,6,17,11,37,29,41,30}};
        for(int i=0;i<6;++i) {
            ++game.end;
            check(stats.finish(i%2?second:first,false,&game),"history update");
        }
        stats=aces::parseProfile(aces::record(stats));
        check(stats.recent.size()==5 && stats.recent.front().end==game.end &&
              stats.recent.back().end==game.end-4 && stats.recent.front().seats[3].units[7]==30 &&
              stats.games==8 && stats.wins==1,"recent games bounded independently of totals");
        rejects([&]{aces::parseProfile(aces::record(stats)+"garbage");});
        stats.recent.front().seats[0].units[0]=9999;
        rejects([&]{aces::record(stats);});
        namespace contracts=ba_contracts;
        constexpr int monday=20458;
        check(contracts::seasonStart(monday-1)==monday-28 &&
              contracts::seasonStart(monday+27)==monday &&
              contracts::seasonStart(monday+28)==monday+28,"UTC season boundaries");
        auto boundary=uint64_t(monday)*86400;
        check(contracts::refresh(boundary-1).today==10000000 &&
              contracts::refresh(boundary-1).week==10000000 &&
              contracts::refresh(boundary).today==864000000000LL &&
              contracts::refresh(boundary).week==6048000000000LL,"midnight and Monday countdowns");
        auto tasks=contracts::schedule(20801);
        check(tasks[0].stat==contracts::win && tasks[0].target==2 &&
              tasks[1].stat==contracts::build && tasks[1].target==160,"shared calendar fixture");
        for(int day=monday;day<monday+365;++day) {
            auto plan=contracts::schedule(day);
            check(plan[0].xp==500 && plan[1].xp==500,"daily payout");
            auto full=contracts::schedule(contracts::seasonStart(day)+27);
            for(int i=2;i<6;++i) {
                if(i>2+(day-monday)%28/7)check(plan[i].target==0,"future week");
                else check(plan[i].stat==full[i].stat && plan[i].target==full[i].target &&
                           plan[i].xp==full[i].xp && plan[i].xp>0,"season continuity");
                for(int j=i+1;j<6;++j)check(full[i].stat!=full[j].stat,"season variety");
            }
        }
        bool persist=false;
        auto book=contracts::read(alpha,20801,false,&persist);
        check(persist && !book.legacy && !book.owned && !contracts::allows(5,book.owned,118) && book.balance==300,"fresh contract track");
        check(book.credit(20801,first,{false,1,123},1200)==0 && !book.done[0] && book.done[1]==1,"loss and local production");
        check(!book.credit(20801,first,{true,999,12},1200) && !book.done[0] && book.done[1]==1,"duplicate result");
        check(book.credit(20801,second,{true,159,0},1200)==500 && book.done[0]==1 && book.done[1]==160,"first contract");
        check(contracts::matchCredits(239,true)==0 && contracts::matchCredits(1200,false)==5 &&
              contracts::matchCredits(1200,true)==15 && contracts::matchCredits(INT_MAX,true)==60,"match time and cap");
        check(book.balance==420 && book.owned==0,"credits change without automatic unlock");
        check(!book.purchase(-1) && !book.purchase(40) && !book.purchase(24) && book.balance==420,"unavailable purchase");
        check(book.purchase(1) && !book.purchase(1) && book.balance==120 &&
              !contracts::allows(5,book.owned,118) && contracts::allows(1,book.owned,78) &&
              contracts::allows(5,book.owned,115) && contracts::allows(5,book.owned,79),"out of order purchase and rotation");
        auto exact=book;
        exact.balance=1500;
        check(exact.purchase(24) && exact.balance==0 && exact.owns(24),"spend exact balance");
        for(int i=0;i<contracts::totalUnits;++i) {
            auto& row=contracts::units[i];
            check(contracts::unitIndex(row.id)==i && row.price>0,"catalog");
            auto buyer=contracts::Book{};
            buyer.balance=row.price;
            check(buyer.purchase(i) && buyer.balance==0 && contracts::allows(0,buyer.owned,row.key),"catalog access");
            for(int j=0;j<i;++j)check(row.key!=contracts::units[j].key,"duplicate item key");
        }
        const auto oldProgress=contracts::legacyRecord(book);
        write(contracts::path(alpha),oldProgress);
        persist=false;
        auto migrated=contracts::read(alpha,20801,false,&persist);
        check(persist && migrated.owns(0) && !migrated.owns(1) && migrated.balance==300 &&
              migrated.done==book.done && migrated.last==second,"preserve old earned roster and match progress");
        check(migrated.purchase(1) && contracts::parse(contracts::record(migrated)).balance==0,"no repeated welcome grant");
        {
            settings::Handle busy(CreateFileW(contracts::path(alpha).c_str(),GENERIC_READ,FILE_SHARE_READ,nullptr,
                OPEN_EXISTING,FILE_ATTRIBUTE_NORMAL,nullptr));
            settings::ordinary(busy.value);
            rejects([&]{contracts::write(alpha,migrated);});
        }
        check(read(contracts::path(alpha))==oldProgress,"failed wallet write changed the profile");
        contracts::write(alpha,migrated);
        auto saved=contracts::read(alpha,20801,false,&persist);
        check(!persist && saved.balance==0 && saved.owns(0) && saved.owns(1),"restore purchased units and zero balance");
        rejects([&]{contracts::parse("WC1 -1 0 "+contracts::legacyRecord(book));});
        rejects([&]{contracts::parse("WC1 400 1099511627776 "+contracts::legacyRecord(book));});
        contracts::write(alpha,book);
        auto resumed=contracts::read(alpha,20801,true);
        check(!resumed.legacy && resumed.owned==book.owned && !resumed.credit(20801,second,{true,999,0},1200) && resumed.balance==120,"session recovery");
        check(resumed.credit(20801,std::string(32,'c'),{true,10,12},1200)==500 && resumed.points==1000,"one payout per task");
        auto tomorrow=resumed;
        tomorrow.roll(20802);
        check(!tomorrow.done[0] && !tomorrow.done[1] && tomorrow.done[2]==resumed.done[2] &&
              tomorrow.points==1000 && !tomorrow.credit(20801,first,{true,10,0},1200),"day rollover and clock rollback");
        auto graduate=contracts::read(beta,monday,true);
        check(graduate.legacy && contracts::allows(5,graduate.owned,118),"keep graduate access");
        const auto weekly=contracts::schedule(monday)[2];
        graduate.done[2]=weekly.target-1;
        graduate.done[0]=contracts::schedule(monday)[0].target;
        graduate.done[1]=contracts::schedule(monday)[1].target;
        check(graduate.credit(monday,first,{true,1,1},1200)==weekly.xp &&
              !graduate.credit(monday,second,{true,1,1},1200) &&
              graduate.balance==330+weekly.xp/5 && !graduate.purchase(0),"seasonal payout once");
        graduate.roll(monday+7);
        check(graduate.done[2]==weekly.target && !graduate.done[3],"second weekly release");
        graduate.roll(monday+28);
        check(!graduate.done[2] && graduate.points==weekly.xp,"keep lifetime points");
        check(contracts::unlocked(499)==0 && contracts::unlocked(1500)==2 &&
              contracts::unlocked(1000000000)==40,"permanent unit thresholds");
        for(auto invalid:{"","20801 0 0 0 0 0 0 0 1 -\n","20801 -1 0 0 0 0 0 0 0 -\n",
                          "20801 0 0 3 0 0 0 0 0 -\n","20801 0 0 0 0 0 0 0 0 junk\n"})
            rejects([&]{contracts::parse(invalid);});
        const auto fresh=pass::read(alpha);
        check(!fresh.all && !fresh.available(1) && fresh.available(0),"fresh inventory");
        for(auto mode:{1,2,5}) {
            check(pass::award(fresh,first,mode,1200,0).xp==90,"one minute XP");
            check(pass::award(fresh,first,mode,INT_MAX,1).xp==900,"loss and cap");
        }
        check(pass::award(fresh,first,4,1200,0).xp==0 && pass::award(fresh,first,1,1200,31).xp==0 &&
              pass::award(fresh,"",1,1200,0).xp==0 && pass::award(fresh,first,2,-1,0).xp==0,"invalid pass match");
        auto reward=pass::award({5499,false,"-"},first,1,20,1);
        check(reward.xp==5500 && reward.level()==1 && reward.available(1) && !reward.available(2),"tier boundary");
        reward.all=true;
        pass::write(alpha,reward);
        check(pass::read(alpha).available(20) && pass::read(beta).xp==0,"profile isolation and override");
        check(pass::award(pass::read(alpha),first,1,1200,1).xp==5500,"duplicate result");
        auto earned=pass::award(pass::read(alpha),second,2,1200,1);
        check(earned.xp==5590 && earned.all,"progress while unlocked");
        earned.all=false;
        check(!earned.available(2) && earned.available(1),"return to earned rewards");
        auto final=pass::award({109999,false,"-"},first,5,1200,0);
        check(pass::parse(pass::record(final)).xp==110000 && final.available(20),"final level");
        for(auto invalid:{"","1 1","01 0 -\n","1 2 -\n","110001 0 -\n","2 1 !\n","0 0 -\nX"})
            rejects([&]{pass::parse(invalid);});
        check(ladder::read(alpha).player==1000 && ladder::read(alpha).wins==0,"initial MMR and onboarding");
        for(auto invalid:{"5 2 5\n","1000 0 01\n","1 2 -1\n","1 -1 3 4\n"})
            rejects([&]{ladder::parse(invalid);});
        write(ladder::path(alpha),"2000 1777\n");
        const auto fixed=ladder::read(alpha);
        check(fixed.fixed && fixed.player==2000 && fixed.opponent==1777 && fixed.wins==5,"legacy practice record");
        ladder::write(alpha,ladder::Match{2000,1999,true,4});
        check(ladder::read(alpha).wins==4 && read(ladder::path(alpha))=="2000 1999 4\n","placement persistence");
        ladder::write(alpha,0);
        check(read(ladder::path(alpha))=="0 -1\n","rating reset format");
        ladder::write(alpha,968);
        check(ladder::read(alpha).player==968 && ladder::read(beta).player==1000,"AI profile isolation");
        for(auto invalid:{"","a -1\n","0 -2\n","1 2001\n","2001 0\n","001 0\n","1 0\nX"})
            rejects([&]{ladder::parse(invalid);});
    }
    check(settings::profile(ba_command_line::parse(L"game.exe -local-profile=alpha_2"))=="alpha_2","profile option missing");
    for(const auto key:{L"",L"..",L"../alpha",L"CON",L"con",L"com1",L"lpt9",L"Upper",L"\u00e9",L"alpha.beta",L"alpha beta"})
        rejects([&]{settings::profile({L"game.exe",std::wstring(L"-local-profile=")+key});});
    rejects([]{settings::profile({L"game.exe",L"-local-profile=alpha",L"-local-profile=beta"});});
    rejects([]{settings::profile({L"game.exe",L"-local-profile="+std::wstring(49,L'a')});});
}
static void storage() {
    Folder first,second;std::wstring target;
    {
        settings::Session alpha(first.path,"alpha");target=alpha.path();
        check(target==first.path+L".battleaces-resurrection\\profiles\\alpha\\gameconfig-localuser.toml","path selection mismatch");
        check(GetFileAttributesW(target.c_str())==INVALID_FILE_ATTRIBUTES,"preparation fabricated a native config");
        write(target,"[account]\ndecks = 'authored selection A'\n");
        DWORD before=0,after=0;GetProcessHandleCount(GetCurrentProcess(),&before);
        for(int i=0;i<30;++i)rejects([&]{settings::Session conflict(first.path,"alpha");});
        GetProcessHandleCount(GetCurrentProcess(),&after);check(before==after,"failed competing writer leaked handles");
        settings::Session beta(first.path,"beta");write(beta.path(),"authored selection B");
        settings::Session other(second.path,"alpha");write(other.path(),"authored other installation");
        check(read(target)=="[account]\ndecks = 'authored selection A'\n","another profile/installation changed state");
        check(read(beta.path())=="authored selection B" && read(other.path())=="authored other installation","profile state not independent");
    }
    {
        settings::Session restart(first.path,"alpha");
        check(restart.hadExistingInput() && restart.inputProtected(),"existing input is not protected before native deck acceptance");
        check(read(restart.path())=="[account]\ndecks = 'authored selection A'\n","protected input is not readable/unchanged");
        settings::Handle blockedWrite(CreateFileW(target.c_str(),GENERIC_WRITE,FILE_SHARE_READ,nullptr,OPEN_EXISTING,FILE_ATTRIBUTE_NORMAL,nullptr));
        check(blockedWrite.value==INVALID_HANDLE_VALUE && GetLastError()==ERROR_SHARING_VIOLATION,"startup writer can modify unvalidated input");
        restart.acceptInput();check(!restart.inputProtected(),"accepted input guard was not released");
        settings::Handle allowedWrite(CreateFileW(target.c_str(),GENERIC_WRITE,FILE_SHARE_READ,nullptr,OPEN_EXISTING,FILE_ATTRIBUTE_NORMAL,nullptr));
        check(allowedWrite.value!=INVALID_HANDLE_VALUE,"accepted input is still unwritable");
    }
    check(SetFileAttributesW(target.c_str(),FILE_ATTRIBUTE_READONLY)!=0,"readonly fixture failed");
    rejects([&]{settings::Session readonly(first.path,"alpha");});check(SetFileAttributesW(target.c_str(),FILE_ATTRIBUTE_NORMAL)!=0,"readonly reset failed");
    check(CreateHardLinkW((target+L".link").c_str(),target.c_str(),nullptr)!=0,"hard-link fixture unavailable");
    rejects([&]{settings::Session hardlink(first.path,"alpha");});check(DeleteFileW((target+L".link").c_str())!=0,"hard-link fixture cleanup failed");
    check(read(target)=="[account]\ndecks = 'authored selection A'\n","rejected paths changed config");
    rejects([&]{settings::Session traversal(first.path,"../alpha");});
    rejects([&]{settings::Session relative(L"relative\\","alpha");});
    Folder blocked;const auto parent=blocked.path+L".battleaces-resurrection";write(parent,"ordinary blocker");
    rejects([&]{settings::Session noDirectory(blocked.path,"alpha");});
    check(read(parent)=="ordinary blocker" && DeleteFileW(parent.c_str()),"blocked parent was changed");
}
static void nativeChildren() {
    using namespace ba_native_storage;Folder first,second;
    {
        settings::Session alpha(first.path,"alpha"),beta(first.path,"beta"),other(second.path,"alpha");
        Directory a(alpha,Kind::Replays),b(beta,Kind::Replays),c(other,Kind::Replays),backup(alpha,Kind::Backup);
        check(a.apiPath()==L"\\\\?\\"+a.path() && a.path().rfind(L"\\\\?\\",0)!=0 && backup.apiPath()==backup.path(),
            "native replay API spelling changed canonical or backup paths");
        write(a.apiPath()+L"\\authored-fixture","replay alpha");write(b.path()+L"\\authored-fixture","replay beta");
        write(c.path()+L"\\authored-fixture","replay other installation");write(backup.path()+L"\\authored-fixture","native functional backup");
        check(read(a.path()+L"\\authored-fixture")=="replay alpha" && read(b.path()+L"\\authored-fixture")=="replay beta" &&
            read(c.path()+L"\\authored-fixture")=="replay other installation","native child stores crossed profiles/installations");
        check(!MoveFileW(a.path().c_str(),(a.path()+L"-moved").c_str()),"held native storage directory could be renamed");
        const auto parent=alpha.path().substr(0,alpha.path().find_last_of(L'\\'));
        check(!MoveFileW(parent.c_str(),(parent+L"-moved").c_str()),"held native profile directory could be renamed");
        rejects([&]{Directory invalid(alpha,static_cast<Kind>(99));});
    }
    {
        settings::Session restart(first.path,"alpha");Directory a(restart,Kind::Replays),backup(restart,Kind::Backup);
        check(read(a.path()+L"\\authored-fixture")=="replay alpha" && read(backup.path()+L"\\authored-fixture")=="native functional backup",
            "native stores changed on profile restart");
    }
    Folder blocked;settings::Session owner(blocked.path,"alpha");
    const auto folder=owner.path().substr(0,owner.path().find_last_of(L'\\'));
    write(folder+L"\\AutoSaveReplays","owned blocker");
    rejects([&]{Directory refused(owner,Kind::Replays);});
    check(read(folder+L"\\AutoSaveReplays")=="owned blocker","refused native replay destination changed blocker");
    Directory stillIndependent(owner,Kind::Backup);
}
static void backupAdmission() {
    Folder first;settings::Session session(first.path,"alpha");
    ba_native_storage::Directory folder(session,ba_native_storage::Kind::Backup);
    const auto path=folder.path()+L"\\authored-fixture";
    {
        ba_native_backup::Input missing(path);check(missing.prepare(),"missing backup cannot use defaults");
        check(!missing.writable(),"backup writer admitted before native read");missing.finish(false);
        check(missing.writable(),"missing backup cannot be saved after defaults");
    }
    write(path,"authored native backup");
    {
        ba_native_backup::Input invalid(path);check(invalid.prepare(),"existing backup preflight failed");invalid.finish(false);
        check(!invalid.writable() && read(path)=="authored native backup","rejected backup writable/changed");
        settings::Handle writer(CreateFileW(path.c_str(),GENERIC_WRITE,FILE_SHARE_READ,nullptr,OPEN_EXISTING,0,nullptr));
        check(writer.value==INVALID_HANDLE_VALUE && GetLastError()==ERROR_SHARING_VIOLATION,"rejected backup not pinned against later saves");
        check(!DeleteFileW(path.c_str()),"rejected backup can be deleted during session");
    }
    {
        ba_native_backup::Input accepted(path);check(accepted.prepare(),"restart did not reexamine input");accepted.finish(true);
        check(accepted.writable(),"original accepted backup cannot be saved");
        settings::Handle writer(CreateFileW(path.c_str(),GENERIC_WRITE,FILE_SHARE_READ,nullptr,OPEN_EXISTING,0,nullptr));
        check(writer.value!=INVALID_HANDLE_VALUE,"accepted backup still pinned");
    }
    {
        settings::Handle external(CreateFileW(path.c_str(),GENERIC_READ,0,nullptr,OPEN_EXISTING,0,nullptr));
        check(external.value!=INVALID_HANDLE_VALUE,"external input lock fixture failed");
        ba_native_backup::Input locked(path);check(!locked.prepare() && !locked.writable(),"locked input admitted");
        CloseHandle(external.value);external.value=INVALID_HANDLE_VALUE;
        check(!locked.writable(),"removing external lock silently admitted unread input");
    }
    check(read(path)=="authored native backup","admission checks changed original bytes");
}
int main(){try{arguments();storage();nativeChildren();backupAdmission();std::cout<<"Native settings/storage Unicode paths, writer-lock, isolation, restart, pinned directories, backup admission and failure checks passed\n";return 0;}
    catch(const std::exception& error){std::cerr<<error.what()<<'\n';return 1;}}
