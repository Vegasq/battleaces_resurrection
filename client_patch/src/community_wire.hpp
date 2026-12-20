#pragma once
// Authored community control v1 codec. No Unity objects, game assets or OS API.
#include <algorithm>
#include <array>
#include <cstdint>
#include <stdexcept>
#include <string>
#include <variant>
#include <vector>
#include <utility>

namespace ba_community_wire {
using Bytes=std::vector<unsigned char>;
using Deck=std::array<uint32_t,8>;
enum Kind : unsigned char { Hello=40,WelcomeKind,DirectoryKind,Create,LobbyKind,Invite,
    Reply,Cancel,Start,Ready,Leave,SetDeck,Return,AckKind,InvitationKind,Refresh,AbortedKind,Practice };
constexpr unsigned char SetLoadout=65,EnterLoadout=66,MatchLoadout=67,LobbyLoadout=68;
constexpr unsigned loadoutVersion=1;
constexpr unsigned char SetMap=80,mapTag=0x4d;
constexpr uint32_t mapRevision=3,teamRevision=5;
constexpr unsigned char Party=128,PartySearch=89;
constexpr unsigned char SetMode=84,SetSeat=85,SetBot=86,TeamWelcome=87,CoopAvailable=88,teamTag=0x54;
struct Selection {
    std::array<unsigned char,32> catalog{};
    std::array<std::pair<uint32_t,uint32_t>,17> slots{};
    void validate()const {
        std::vector<uint32_t> ids,items;
        for(const auto& pair:slots) {
            requireValid(pair.first && std::find(ids.begin(),ids.end(),pair.first)==ids.end(),"duplicate/zero full loadout slot");
            requireValid(!pair.second || std::find(items.begin(),items.end(),pair.second)==items.end(),"duplicate full loadout item");
            ids.push_back(pair.first);if(pair.second)items.push_back(pair.second);
        }
    }
    bool operator==(const Selection& other)const{return catalog==other.catalog && slots==other.slots;}
    bool operator!=(const Selection& other)const{return !(*this==other);}
private:
    static void requireValid(bool value,const char* why){if(!value)throw std::runtime_error(why);}
};
struct Loadout {
    Deck deck{};bool full=false;Selection cosmetics;
    bool operator==(const Loadout& other)const{return deck==other.deck && full==other.full && (!full || cosmetics==other.cosmetics);}
    bool operator!=(const Loadout& other)const{return !(*this==other);}
};
enum Phase : unsigned char { None,Open,Starting,Loading,Running,Results };
constexpr unsigned version=1,gameVersion=3,maxPlayers=136;
inline void require(bool condition,const char* message) {
    if(!condition)throw std::runtime_error(message);
}
constexpr int practiceCount=12, teamOptionCount=2+practiceCount+1;
inline const char* difficultyLabel(int id) {
    static const char* labels[]={"Easy","Normal","Hard","Beginner","Easy10p","Easy20p","Easy30p",
                                 "Easy40p","Easy50p","Easy60p","Easy70p","Easy80p","Matched"};
    require(id>=17 && id<=29,"invalid AI preset");
    return labels[id-17];
}
inline bool command(unsigned char kind) {
    // The separately versioned public queue (58..61) uses this shared ACK.
    return (kind>=SetMode && kind<=SetBot) || kind==SetMap || kind==Create || (kind>=Invite && kind<=Return) || kind==Refresh || kind==Practice ||
        (kind>=58 && kind<=61) || kind==SetLoadout || kind==EnterLoadout;
}
inline void key(const std::string& text,bool empty=false) {
    require((empty || !text.empty()) && text.size()<=48,"invalid community key size");
    for(unsigned char c:text)require((c>='A'&&c<='Z') || (c>='a'&&c<='z') ||
        (c>='0'&&c<='9') || c=='_' || c=='-',"invalid community key");
}
inline size_t utf8(const std::string& text) {
    size_t characters=0;
    for(size_t i=0;i<text.size();++characters) {
        const unsigned char lead=static_cast<unsigned char>(text[i++]);
        require(lead>=32,"community text contains control characters");
        if(lead<128)continue;
        unsigned count=0;uint32_t value=0,minimum=0;
        if(lead>=0xc2 && lead<=0xdf){count=1;value=lead&31;minimum=0x80;}
        else if(lead>=0xe0 && lead<=0xef){count=2;value=lead&15;minimum=0x800;}
        else if(lead>=0xf0 && lead<=0xf4){count=3;value=lead&7;minimum=0x10000;}
        else throw std::runtime_error("invalid community UTF8");
        require(count<=text.size()-i,"truncated community UTF8");
        while(count--) {
            const unsigned char next=static_cast<unsigned char>(text[i++]);
            require((next&0xc0)==0x80,"invalid community UTF8 continuation");
            value=(value<<6)|(next&63);
        }
        require(value>=minimum && value<=0x10ffff && !(value>=0xd800&&value<=0xdfff),
            "invalid community Unicode scalar");
    }
    return characters;
}
struct Reader {
    const Bytes& bytes;size_t offset=0;
    explicit Reader(const Bytes& value):bytes(value) {
        require(bytes.size()<=32768,"community message too large");
    }
    uint64_t number(size_t width) {
        require(width<=8 && width<=bytes.size()-offset,"truncated community field");
        uint64_t value=0;for(size_t i=0;i<width;++i)value|=uint64_t(bytes[offset++])<<(8*i);
        return value;
    }
    uint8_t u8(){return static_cast<uint8_t>(number(1));}
    uint16_t u16(){return static_cast<uint16_t>(number(2));}
    uint32_t u32(){return static_cast<uint32_t>(number(4));}
    uint64_t u64(){return number(8);}
    bool flag(){const auto value=u8();require(value<=1,"invalid community boolean");return value!=0;}
    std::string text(size_t maximum=128) {
        const size_t length=u16();require(length<=maximum && length<=bytes.size()-offset,"community string bound");
        std::string result(bytes.begin()+offset,bytes.begin()+offset+length);offset+=length;
        utf8(result);return result;
    }
    std::string id(bool empty=false){auto value=text(48);key(value,empty);return value;}
    Deck deck(){Deck value{};for(auto& item:value)item=u32();return value;}
    Selection selection() {
        Selection value;for(auto& byte:value.catalog)byte=u8();
        for(auto& pair:value.slots){pair.first=u32();pair.second=u32();}value.validate();return value;
    }
    void end(){require(offset==bytes.size(),"extra community fields");}
};
struct Writer {
    Bytes bytes;
    void number(uint64_t value,size_t width){for(size_t i=0;i<width;++i)bytes.push_back(static_cast<unsigned char>(value>>(8*i)));}
    void text(const std::string& value){require(value.size()<=128,"community string too long");utf8(value);number(value.size(),2);bytes.insert(bytes.end(),value.begin(),value.end());}
    void id(const std::string& value){key(value);text(value);}
    void deck(const Deck& value){for(auto item:value)number(item,4);}
    void selection(const Selection& value) {
        value.validate();bytes.insert(bytes.end(),value.catalog.begin(),value.catalog.end());
        for(const auto& pair:value.slots){number(pair.first,4);number(pair.second,4);}
    }
};
constexpr unsigned char DirectoryPortraits=69;
struct Welcome {std::string profile;Deck deck;unsigned version=1;};
struct Player {std::string profile,name;unsigned char status;bool invitable;uint32_t portrait=0;};
struct Directory {uint64_t revision;std::vector<Player> players;std::array<unsigned char,32> catalog{};bool portraits=false;};
struct Member {std::string profile;Deck deck;bool ready,returned;bool full=false;Selection cosmetics;unsigned char seat=0;};
struct Lobby {
    uint64_t revision=0;unsigned char phase=None;uint32_t epoch=0;
    std::string id,host,match,reason;std::vector<Member> members;
    bool full=false,maps=false;
    unsigned char mapId=0,mode=1;
    std::array<unsigned char,2> difficulties{18,18};
    // Native Custom supports only 1v1 and 2v2. Co-op uses the same four
    // visible seats as 2v2 while its authoritative match remains mode 5.
    int displayMode()const{return mode==5?2:mode;}
    bool filled()const{return members.size()==(mode==2?4u:2u);}
    const Member* assigned(int slot)const{
        for(const auto& member:members)if(member.seat==slot)return &member;
        return nullptr;
    }
};
struct Ack {uint32_t request;unsigned char kind;bool success;std::string reason,object;};
struct Invitation {unsigned char status;uint32_t milliseconds;std::string id,lobby,sender,target;unsigned char mode=1;
    bool group()const{return (mode&Party)!=0;}
    int partyType()const{return group()?1:3;}
    int displayMode()const{return group()?(mode&127):mode==5?2:mode;}
};
struct Aborted {std::string match,reason;};
struct Search {std::string party;unsigned mode;uint64_t ticket;};
using Event=std::variant<Welcome,Directory,Lobby,Ack,Invitation,Aborted,Search>;
inline Event decode(unsigned char kind,const Bytes& bytes) {
    Reader r(bytes);Event result;
    switch(kind) {
    case WelcomeKind: {
        Welcome value;value.version=r.u16();
        require((value.version==version || value.version==2) && r.u16()==gameVersion,"unsupported community welcome version");
        value.profile=r.id();value.deck=r.deck();result=std::move(value);break;
    }
    case DirectoryKind: case DirectoryPortraits: {
        Directory value;value.portraits=kind==DirectoryPortraits;bool catalog=false;
        if(value.portraits) {
            require(r.u16()==1,"unsupported portrait directory version");
            for(auto& byte:value.catalog){byte=r.u8();catalog|=byte!=0;}
        }
        value.revision=r.u64();const auto count=r.u16();
        require(count<=maxPlayers,"community directory capacity");
        for(unsigned i=0;i<count;++i) {
            Player row;row.profile=r.id();row.name=r.text();row.status=r.u8();row.invitable=r.flag();
            if(value.portraits){row.portrait=r.u32();require(!row.portrait || catalog,"portrait without catalog");}
            require(!row.name.empty() && utf8(row.name)<=32,"community display name bound");
            require(row.status<=3 && (!row.invitable || row.status==0),"invalid community availability");
            require(value.players.empty() || value.players.back().profile<row.profile,"unsorted or duplicate community profile");
            value.players.push_back(std::move(row));
        }
        result=std::move(value);break;
    }
    case LobbyKind: case LobbyLoadout: {
        Lobby value;value.full=kind==LobbyLoadout;
        if(value.full)require(r.u16()==loadoutVersion,"unsupported full lobby version");
        value.revision=r.u64();value.phase=r.u8();value.epoch=r.u32();
        require(value.phase<=Results,"invalid community lobby phase");
        value.id=r.id(true);value.host=r.id(true);value.match=r.id(true);value.reason=r.text(1024);
        const auto count=r.u8();require(count<=4,"community lobby member capacity");
        bool foundHost=false;
        for(unsigned i=0;i<count;++i) {
            Member member;member.seat=static_cast<unsigned char>(i);member.profile=r.id();member.deck=r.deck();member.full=value.full;
            if(member.full)member.cosmetics=r.selection();member.ready=r.flag();member.returned=r.flag();
            for(const auto& previous:value.members)require(previous.profile!=member.profile,"duplicate community member");
            foundHost|=member.profile==value.host;value.members.push_back(std::move(member));
        }
        if(r.offset!=bytes.size()) {
            const auto tag=r.u8();
            require(value.phase!=None,"unexpected empty lobby extension");
            if(tag==teamTag) {
                value.mode=r.u8();
                require(value.mode==2 || value.mode==5 || (value.mode==Party && value.phase==Open && count==2),"invalid custom team mode");
                unsigned used=0;
                for(auto& member:value.members) {
                    const auto seat=r.u8();
                    require(seat<4 && !(used&(1u<<seat)) && (value.mode==2 || !(seat%2)),"invalid custom seat");
                    member.seat=seat;used|=1u<<seat;
                }
                if(value.mode==5)for(auto& level:value.difficulties) {
                    level=r.u8();require(level>=17 && level<=29,"invalid custom bot difficulty");
                }
            }else{
                require(tag==mapTag,"invalid custom map extension");
                value.maps=true;value.mapId=r.u8();
                require(value.mapId<=2,"unsupported custom map");
            }
        }
        require(value.mode==2 || count<=2,"custom mode capacity exceeded");
        if(value.phase==None)require(!value.revision && !value.epoch && value.id.empty() && value.host.empty() && value.match.empty() && !count,"invalid empty community lobby");
        else require(value.revision && !value.id.empty() && foundHost && count,"invalid community lobby ownership");
        if(value.phase>=Running)require(!value.match.empty(),"community match identity missing");
        result=std::move(value);break;
    }
    case AckKind: {
        Ack value;value.request=r.u32();value.kind=r.u8();value.success=r.flag();value.reason=r.text(1024);value.object=r.id(true);
        require(value.request && command(value.kind),"invalid community acknowledgement");result=std::move(value);break;
    }
    case InvitationKind: {
        Invitation value;value.status=r.u8();value.milliseconds=r.u32();
        require(value.status<=5 && value.milliseconds<=30000,"invalid community invitation status/expiry");
        value.id=r.id();value.lobby=r.id();value.sender=r.id();value.target=r.id();
        if(r.offset!=bytes.size()){
            require(r.u8()==teamTag,"invalid invitation extension");
            value.mode=r.u8();require(value.mode==2 || value.mode==5 || value.mode==(Party|2) || value.mode==(Party|5),"invalid invitation mode");
        }
        require(value.sender!=value.target,"community self invitation");result=std::move(value);break;
    }
    case PartySearch: {
        Search value{r.id(),r.u8(),r.u64()};
        require(value.party.size()==32 && value.ticket && (value.mode==2 || value.mode==5),"invalid party search");
        result=std::move(value);break;
    }
    case AbortedKind: {Aborted value;value.match=r.id();value.reason=r.text(1024);result=std::move(value);break;}
    default:throw std::runtime_error("unknown community server message");
    }
    r.end();return result;
}
struct Packet {unsigned char kind;Bytes payload;};
inline Writer request(uint32_t id){require(id!=0,"community request ID must be positive");Writer w;w.number(id,4);return w;}
inline Packet create(uint32_t id,int mode=1){
    require(mode==1 || mode==2 || mode==5,"unsupported custom mode");
    auto w=request(id);w.number(mode,1);return {Create,std::move(w.bytes)};
}
inline Packet teamEdit(uint32_t id,const Lobby& lobby,unsigned char kind,int choice,const std::string& target={},int level=0){
    require(lobby.phase==Open && lobby.revision,"custom edit outside open lobby");
    auto w=request(id);w.id(lobby.id);w.number(lobby.revision,8);
    if(kind==SetMode)require(choice==1 || choice==2 || choice==5,"invalid custom mode");
    else if(kind==SetSeat) {
        require(lobby.mode==2 && choice>=0 && choice<4,"invalid team slot");w.id(target);
    }else require(kind==SetBot && lobby.mode==5 && (choice==1 || choice==3) && level>=17 && level<=29,"invalid bot");
    w.number(choice,1);if(kind==SetBot)w.number(level,1);
    return {kind,std::move(w.bytes)};
}
inline Packet invite(uint32_t id,const std::string& profile,int groupMode=0){
    require(!groupMode || groupMode==2 || groupMode==5,"unsupported group mode");
    auto w=request(id);w.id(profile);if(groupMode)w.number(groupMode,1);return {Invite,std::move(w.bytes)};
}
inline Packet reply(uint32_t id,const std::string& invitation,bool accept){auto w=request(id);w.id(invitation);w.number(accept,1);return {Reply,std::move(w.bytes)};}
inline Packet cancel(uint32_t id,const std::string& invitation){auto w=request(id);w.id(invitation);return {Cancel,std::move(w.bytes)};}
inline Packet setMap(uint32_t id,const Lobby& lobby,unsigned char choice) {
    require(lobby.maps && lobby.phase==Open && choice<=2,"custom map unavailable");
    auto w=request(id);w.id(lobby.id);w.number(lobby.revision,8);w.number(choice,1);
    return {SetMap,std::move(w.bytes)};
}
inline Packet start(uint32_t id,const Lobby& lobby){auto w=request(id);w.id(lobby.id);w.number(lobby.revision,8);return {Start,std::move(w.bytes)};}
inline Packet ready(uint32_t id,const Lobby& lobby,bool value){auto w=request(id);w.id(lobby.id);w.number(lobby.epoch,4);w.number(value,1);return {Ready,std::move(w.bytes)};}
inline Packet leave(uint32_t id,const std::string& lobby){auto w=request(id);w.id(lobby);return {Leave,std::move(w.bytes)};}
inline Packet setDeck(uint32_t id,const Deck& deck){auto w=request(id);w.deck(deck);return {SetDeck,std::move(w.bytes)};}
inline Packet setLoadout(uint32_t id,const Loadout& value) {
    require(value.full,"complete loadout required");auto w=request(id);w.number(loadoutVersion,2);w.deck(value.deck);w.selection(value.cosmetics);
    return {SetLoadout,std::move(w.bytes)};
}
inline Packet returned(uint32_t id,const std::string& match){auto w=request(id);w.id(match);return {Return,std::move(w.bytes)};}
inline Packet refresh(uint32_t id){auto w=request(id);return {Refresh,std::move(w.bytes)};}
inline Packet practice(uint32_t id,bool active){auto w=request(id);w.number(active,1);return {Practice,std::move(w.bytes)};}
}
