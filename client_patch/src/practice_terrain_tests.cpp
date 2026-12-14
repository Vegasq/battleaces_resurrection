#include "practice_scenery.hpp"
#include <cassert>
#include <cstdio>
#include <cstring>

// Synthetic offsets exercise the decoder and connectivity without game data.
static void placementTests() {
    using namespace ba_terrain;
    Bytes resource;
    auto coordinate=[&](int n) {
        const auto v=static_cast<uint64_t>(n*ba_sites::unit);
        for(unsigned k=0;k<64;k+=8)resource.push_back(static_cast<unsigned char>(v>>k));
    };
    for(int i=0;i<4;i++){
        coordinate(i%2?-40:40);coordinate(i<2?-55:45);resource.push_back(0);
        for(int q=0;q<4;q++)for(int j=0;j<(i<2?33:17);j++){
            coordinate(j?3:0);coordinate(0);coordinate(j?q:0);resource.push_back(0);
        }
    }
    Bytes file(fileSize,6);
    std::memcpy(file.data(),"BAMAP002",8);
    file[8]=3;file[9]=2;
    file.insert(file.end(),{5,0,0,0,0,0,0, 1,0,1,0,1,0,
                            0,2,70,0,140,0, 1,0,1,1,150,0, 1,3,200,0,244,0});
    auto m=readPlaced(file,resource);
    assert(m.layout==1 && m.placement.sites.size()==5 && !m.placement.actions.empty());
    assert(m.placement.required.size()==117 && m.placement.required[1]!=m.placement.required[0]);
    assert(m.placement.sites[1].x==-40 && m.placement.sites[1].z==55);
    assert(m.placement.sites[4].order==1 && m.placement.sites[4].turn==3);
    auto blocked=file;
    const auto i=m.placement.required.back();
    for(int dy=-2;dy<=2;dy++)for(int dx=-2;dx<=2;dx++)blocked[header+i+dy*448+dx]=1;
    assert(!readPlaced(blocked,resource).layout);
    for(const auto &invalid : std::vector<Bytes>{{2,0,88,0,80,0},{0,4,88,0,80,0},
         {1,0,70,0,140,0},{0,0,88,0,19,0},{0,0,171,1,180,0}}) {
        auto b=file;
        std::copy(invalid.begin(),invalid.end(),b.end()-6);
        assert(!readPlaced(b,resource).layout);
    }
    auto bad=file;bad[fileSize+1]=1;
    assert(!readPlaced(bad,resource).layout);
    bad=file;bad[fileSize]=10;
    assert(!readPlaced(bad,resource).layout);
    bad=file;bad.pop_back();
    assert(!readPlaced(bad,resource).layout && !read(file,{12000}).layout);
    resource.pop_back();
    assert(!readPlaced(file,resource).layout);
    puts("Practice site records, rotations, bounds, ownership and worker checks passed");
}

int main() {
    placementTests();
    using namespace ba_terrain;
    Bytes file(fileSize, 6);
    std::memcpy(file.data(),"BAMAP001",8);
    file[8]=2;file[9]=4;
    constexpr uint32_t a=30*448+30,b=402*448+402;
    const std::vector<uint32_t> required{a,b};
    auto map=read(file,required);
    assert(map.layout==2 && map.cells[a]==2 && map.cells[b]==2);
    assert(map.cells[19*448+80]==0 && map.cells[20*448+80]==2);
    assert(map.cells[427*448+80]==2 && map.cells[428*448+80]==0);
    file[header+a]=1;
    assert(!read(file,required).layout);
    file[header+a]=7;
    assert(read(file,required).materials[a]==7);
    for(unsigned id=11;id<sizeof(walkable);++id){
        file[header+a]=static_cast<unsigned char>(id);
        assert(bool(read(file,required).layout)==(id==16||id==20));
    }
    file[header+a]=7;
    file[header+80*448+80]=23;
    assert(!read(file,required).layout);
    file[header+80*448+80]=4;
    for(size_t i=0;i<448;i++)file[header+222*448+i]=0;
    assert(!read(file,required).layout);
    file[header+222*448+225]=6;
    assert(read(file,required).layout==2);
    assert(!read(file,{}).layout && !read(file,{a,area}).layout);
    for(auto field : {0,8,9}) {
        auto broken=file;broken[field]=0;
        assert(!read(broken,required).layout);
    }
    file.pop_back();
    assert(!read(file,required).layout);
    assert(checksum(reinterpret_cast<const unsigned char*>("123456789"),9)==0xcbf43926u);
    Bytes pack(100,0);
    for(size_t i=0;i<area;i++)map.materials[i]=static_cast<unsigned char>((i%448)/20);
    geometry(pack,100,map.materials);
    size_t offset=100;
    while(offset<pack.size()) {
        assert(offset+16<=pack.size());
        uint32_t count;
        std::memcpy(&count,pack.data()+offset+12,4);
        assert(count>=3 && count<=60000 && count%3==0);
        offset+=16+6*count;
    }
    assert(offset>100 && offset==pack.size());
    Bytes again(100);
    geometry(again,100,map.materials);
    assert(again==pack);
    for(unsigned id:{3,11,12,13,14,19,22}){
        geometry(again,100,Bytes(area,static_cast<unsigned char>(id)),required);
        assert(again.size()>100 && again.size()<16*1024*1024);
    }
    puts("Try Deck terrain, guard, worker connectivity, file bounds and mesh limits passed");
}
