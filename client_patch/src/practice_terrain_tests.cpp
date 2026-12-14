#include "practice_scenery.hpp"
#include <cassert>
#include <cstdio>
#include <cstring>

int main() {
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
    file[header+80*448+80]=255;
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
    for(size_t i=0;i<area;i++)map.materials[i]=static_cast<unsigned char>(i%11);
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
    puts("Try Deck terrain, guard, worker connectivity, file bounds and mesh limits passed");
}
