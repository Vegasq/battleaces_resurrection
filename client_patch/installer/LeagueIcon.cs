using System;
using System.Drawing;
using System.Drawing.Imaging;
using System.IO;
using System.Runtime.InteropServices;
using System.Security.Cryptography;

// Read the selected badge from the player's own build 37822 MenuSpriteAtlas.
// Each range covers only the UnityFS blocks intersecting the sprite's rows.
// Validate the compressed bytes before decoding. No artwork is redistributed.
internal static class LeagueIcon {
    const int Block=131072, Pitch=8192;
    const string Bundle="2fa2b6e70fed51f3d26c422052c7443a.bundle";
    sealed class Sheet {
        internal readonly int Start, Skip;
        readonly string digest;
        readonly int[] lengths;
        internal Sheet(int start,int skip,string hash,params int[] sizes) {
            Start=start; Skip=skip; digest=hash; lengths=sizes;
        }
        internal byte[] Read(string path) {
            int size=0;
            foreach(int length in lengths)size+=length;
            byte[] data;
            using(var reader=new BinaryReader(new FileStream(path,FileMode.Open,FileAccess.Read,FileShare.Read|FileShare.Delete))) {
                reader.BaseStream.Position=Start;
                data=reader.ReadBytes(size);
            }
            if(data.Length!=size)throw new EndOfStreamException();
            using(var sha=SHA256.Create())
                if(BitConverter.ToString(sha.ComputeHash(data)).Replace("-","").ToLowerInvariant()!=digest)
                    throw new InvalidDataException("Unknown menu atlas.");
            var raw=new byte[lengths.Length*Block];
            int src=0,dst=0;
            foreach(int length in lengths) {
                int end=src+length;
                // These pinned blocks are independent LZ4 sequences.
                while(src<end) {
                    int token=data[src++];
                    int literals=Length(data,ref src,token>>4);
                    Buffer.BlockCopy(data,src,raw,dst,literals);
                    src+=literals;dst+=literals;
                    if(src==end)break;
                    int distance=data[src]+(data[src+1]<<8);src+=2;
                    int count=4+Length(data,ref src,token&15);
                    for(int j=0;j<count;j++,dst++)raw[dst]=raw[dst-distance];
                }
            }
            return raw;
        }
        static int Length(byte[] data,ref int offset,int count) {
            if(count==15) {
                int b;
                do { b=data[offset++];count+=b; } while(b==255);
            }
            return count;
        }
    }
    static readonly Sheet sheet2508=new Sheet(137720814,125816,
        "fa2878308773c1a923253b978d5749a3779ffc535c45adef2ce16eafc47ea560",
        54845,26003,26260,29173,24150,26133,26691,27120,24004);
    static readonly Sheet sheet2835=new Sheet(157368504,100712,
        "48ac55502b308402bf52fcc38cc1cd1c41daa66c5407e58ca6cdff9d5ed1f0c3",
        44475,18362,23471,21544,18310,17916,21749,15087,3472);
    static readonly Sheet sheet2813=new Sheet(155664889,92520,
        "602fb9c46d815f96da1bd81de7ef3d6e2acc120c008d6b1c33e7ba6142f0f061",
        22709,74115,89278,88452,89800,92233,93740,84804);
    static readonly Sheet sheet2820=new Sheet(156215216,125288,
        "e4ebae8522686a3d3844e7f34c60c8c9fbb7aacca5bc13d7299908fee2541782",
        84804,69916,69043,70871,62943,72725,88355,86109,83422);
    static readonly Sheet sheet2828=new Sheet(156819982,26984,
        "b2ef54ec02e41e6f7cbffb0fbafae1dbe47d3e3e71ce587b916fc6adb3181f01",
        83422,89395,91075,83092,67513,66531,67494,44475);
    static readonly Sheet sheet2486=new Sheet(135888549,117624,
        "89a99393cc597ecbbf23339a3b0a997d7a3d83f4e9474308365ee140fb8e8764",
        52643,83385,92515,97037,98152,98979,97895,94182);
    sealed class Region {
        internal readonly Sheet Sheet;
        internal readonly int X,Y,Width,Height;
        internal Region(Sheet sheet,int x,int y,int width,int height) {
            Sheet=sheet; X=x;Y=y;Width=width;Height=height;
        }
    }
    static readonly Region[] regions={
        new Region(sheet2508,0,2,450,459), // Iron
        new Region(sheet2835,510,2,505,459), // Bronze
        new Region(sheet2813,1425,0,505,459), // Silver
        new Region(sheet2820,1425,0,505,459), // Gold
        new Region(sheet2828,1425,0,505,459), // Platinum
        new Region(sheet2835,1020,2,505,459), // Emerald
        new Region(sheet2835,0,2,505,459), // Diamond
        new Region(sheet2486,1425,0,512,432), // Legend
    };
    internal static Bitmap Read(string game,int index) {
        var r=regions[index];
        string path=Path.Combine(game,"Battle Aces_Data","StreamingAssets","aa","StandaloneWindows64",Bundle);
        byte[] data=r.Sheet.Read(path);
        var decoder=new Decoder(data);
        int[] pixels=new int[r.Width*r.Height];
        for(int y=0;y<r.Height+r.Y;y+=4)
            for(int x=r.X&~3;x<r.Width+r.X;x+=4)
                decoder.Decode(r.Sheet.Skip+(y/4)*Pitch+(x/4)*16,x-r.X,y-r.Y,pixels,r.Width,r.Height);
        var bitmap=new Bitmap(r.Width,r.Height,PixelFormat.Format32bppArgb);
        var bits=bitmap.LockBits(new Rectangle(0,0,r.Width,r.Height),ImageLockMode.WriteOnly,bitmap.PixelFormat);
        try { Marshal.Copy(pixels,0,bits.Scan0,pixels.Length); }
        finally { bitmap.UnlockBits(bits); }
        return bitmap;
    }

    // BC7 modes present in the eight rectangles. Two-subset masks and
    // anchors follow ARB_texture_compression_bptc tables P2 and A2.
    static readonly int[] subsets={
        0xcccc,0x8888,0xeeee,0xecc8,0xc880,0xfeec,0xfec8,0xec80,
        0xc800,0xffec,0xfe80,0xe800,0xffe8,0xff00,0xfff0,0xf000,
        0xf710,0x8e,0x7100,0x8ce,0x8c,0x7310,0x3100,0x8cce,
        0x88c,0x3110,0x6666,0x366c,0x17e8,0xff0,0x718e,0x399c,
        0xaaaa,0xf0f0,0x5a5a,0x33cc,0x3c3c,0x55aa,0x9696,0xa55a,
        0x73ce,0x13c8,0x324c,0x3bdc,0x6996,0xc33c,0x9966,0x660,
        0x272,0x4e4,0x4e40,0x2720,0xc936,0x936c,0x39c6,0x639c,
        0x9336,0x9cc6,0x817e,0xe718,0xccf0,0xfcc,0x7744,0xee22
    },anchors={
        15,15,15,15,15,15,15,15,15,15,15,15,15,15,15,15,
        15,2,8,2,2,8,8,15,2,8,2,2,8,8,2,2,
        15,15,6,8,2,8,15,15,2,8,2,2,2,15,15,6,
        6,2,6,8,15,15,2,2,15,15,15,15,15,2,2,15
    };
    static readonly int[][] weights={null,null,new[]{0,21,43,64},new[]{0,9,18,27,37,46,55,64},
        new[]{0,4,9,13,17,21,26,30,34,38,43,47,51,55,60,64}};
    sealed class Decoder {
        readonly byte[] data;
        readonly int[] endpoints=new int[16],primary=new int[16],color=new int[4];
        int bit;
        internal Decoder(byte[] data) { this.data=data; }
        int Bits(int n) {
            int i=bit>>3, shift=bit&7;
            bit+=n;
            return ((data[i]|(data[i+1]<<8))>>shift)&((1<<n)-1);
        }
        internal void Decode(int offset,int x,int y,int[] pixels,int width,int height) {
            bit=offset*8;
            int mode=0;
            while(mode<8 && Bits(1)==0)mode++;
            if(mode!=1 && (mode<4 || mode>7))throw new InvalidDataException("Unknown league texture mode.");
            bool split=mode==1 || mode==7,dual=mode==4 || mode==5;
            int partition=split?Bits(6):0, rotation=dual?Bits(2):0;
            bool swap=mode==4 && Bits(1)!=0;
            int count=split?4:2, rgb=mode==1?6:mode==4 || mode==7?5:7;
            int alpha=mode==1?0:mode==4?6:mode==5?8:rgb;
            for(int c=0;c<4;c++)for(int i=0;i<count;i++)
                endpoints[4*i+c]=c==3 && alpha==0 ? 255 : Bits(c==3?alpha:rgb);
            int pbit=0;
            for(int i=0;i<count;i++) {
                if(!dual && (mode!=1 || i%2==0))pbit=Bits(1);
                for(int c=0;c<4;c++) {
                    int n=c==3?alpha:rgb;
                    if(n==0)continue;
                    int v=endpoints[4*i+c];
                    if(!dual) { v=(v<<1)|pbit; n++; }
                    v<<=8-n;
                    endpoints[4*i+c]=v|(v>>n);
                }
            }
            int a=mode==6?4:mode==1?3:2, b=mode==4?3:2;
            for(int i=0;i<16;i++)
                primary[i]=weights[a][Bits(a-((i==0 || (split && i==anchors[partition]))?1:0))];
            for(int i=0;i<16;i++) {
                int secondary=dual?weights[b][Bits(i==0?b-1:b)]:primary[i];
                int px=x+(i&3), py=height-1-y-(i>>2);
                if(px<0 || py<0 || px>=width || py>=height)continue;
                int start=split && ((subsets[partition]>>i)&1)!=0?8:0;
                for(int c=0;c<4;c++) {
                    int w=(c==3)!=swap?secondary:primary[i];
                    int channel=c==3 && rotation!=0?rotation-1:c+1==rotation?3:c;
                    color[channel]=((64-w)*endpoints[start+c]+w*endpoints[start+4+c]+32)>>6;
                }
                pixels[py*width+px]=(color[3]<<24)|(color[0]<<16)|(color[1]<<8)|color[2];
            }
        }
    }
}
