using System;
using System.Collections.Generic;
using System.IO;
using System.IO.Compression;
using System.Text;

// Build 37822 saves raw Deflate(GamePb.Replay). Read only menu metadata.
// Native admission still validates and pins the chosen recording for playback.
internal sealed class ReplayInfo {
    internal string FileName,Mode,Duration,Arena,Left,Right;
    internal DateTime Saved;
    internal long Bytes;
    internal bool Available { get { return Left!=null && Right!=null; } }
    public override string ToString() {
        return Saved.ToString("g")+"   "+(Available?Mode+"   "+Left+" vs "+Right+"   "+Duration:"Recording unavailable");
    }
    static readonly UTF8Encoding Utf8=new UTF8Encoding(false,true);
    struct Message {
        readonly byte[] data;
        readonly int end;
        int position;
        internal Message(byte[] buffer,int start,int size) { data=buffer;position=start;end=start+size; }
        ulong Integer() {
            ulong result=0;
            for(int shift=0;shift<=63;shift+=7) {
                if(position>=end)throw new InvalidDataException();
                byte value=data[position++];
                if(shift==63 && value>1)throw new InvalidDataException();
                result|=(ulong)(value&127)<<shift;
                if(value<128)return result;
            }
            throw new InvalidDataException();
        }
        // Return the full wire tag so a field of the wrong type cannot
        // be mistaken for a nested message or a numeric mode.
        internal int Next(out Message payload,out ulong number) {
            payload=default(Message);number=0;
            if(position==end)return 0;
            ulong tag=Integer();
            if(tag<8 || tag>Int32.MaxValue)throw new InvalidDataException();
            ulong length;
            switch(tag&7) {
                case 0:number=Integer();return (int)tag;
                case 1:length=8;break;
                case 2:length=Integer();break;
                case 5:length=4;break;
                default:throw new InvalidDataException();
            }
            if(length>(ulong)(end-position))throw new InvalidDataException();
            payload=new Message(data,position,(int)length);
            position+=(int)length;
            return (int)tag;
        }
        internal Message Child(int field) {
            Message value;ulong ignored;
            int tag;
            var scan=this;
            while((tag=scan.Next(out value,out ignored))!=0)if(tag==(field<<3|2))return value;
            throw new InvalidDataException();
        }
        internal string Text() {
            if(end-position<1 || end-position>256)throw new InvalidDataException();
            string s=Utf8.GetString(data,position,end-position);
            foreach(char c in s)if(Char.IsControl(c))throw new InvalidDataException();
            return s;
        }
    }
    static string MapName(string scene) {
        switch(scene) {
            case "RGame1v1.unity":return "1v1 arena";
            case "RGame2v2.unity":return "2v2 arena";
            case "RGamePlane.unity":return "Test Grid";
            case "RGamePlaneLarge.unity":return "Desert";
            default:return Path.GetFileNameWithoutExtension(scene);
        }
    }
    void Parse(Message replay) {
        var teams=new[]{new List<string>(),new List<string>()};
        string arena=null;
        int tag,frames=0;ulong mode=0,value;
        Message game=default(Message),part;
        while((tag=replay.Next(out part,out value))!=0) {
            if(tag==10)game=part;
            if(tag==18)++frames;
        }
        if(frames==0)throw new InvalidDataException();
        game.Child(2); // At least one initial action.
        var config=game.Child(1);
        if(config.Child(33).Child(1).Text()!="37822")throw new InvalidDataException();
        while((tag=config.Next(out part,out value))!=0) {
            if(tag==36*8)mode=value;
            if(tag==34)arena=MapName(part.Child(2).Text());
            if(tag!=18)continue;
            // ArmyConfig.players -> PlayerHandleWithName -> player_name.
            string name=part.Child(2).Child(1).Child(2).Text();
            ulong side=0; Message ignored;int field;
            while((field=part.Next(out ignored,out value))!=0)if(field==32)side=value;
            if(side>1 || teams[side].Count>=2)throw new InvalidDataException();
            teams[side].Add(name);
        }
        if(teams[0].Count==0 || teams[0].Count!=teams[1].Count)throw new InvalidDataException();
        Mode=mode==4?"Try Deck":mode==5?"2 v AI":teams[0].Count==2?"2 v 2":"1 v 1";
        Duration=(frames/1200)+":"+((frames/20)%60).ToString("00");
        Arena=arena??"Unknown map";
        Left=String.Join(" & ",teams[0]);Right=String.Join(" & ",teams[1]);
    }
    internal static ReplayInfo Read(FileInfo file) {
        var result=new ReplayInfo {FileName=file.FullName,Saved=file.LastWriteTime,Bytes=file.Length};
        try {
            if((file.Attributes&FileAttributes.ReparsePoint)!=0 || file.Length<=0 || file.Length>64*1024*1024)return result;
            using(var input=file.OpenRead())
            using(var reader=new DeflateStream(input,CompressionMode.Decompress))
            using(var buffer=new MemoryStream()) {
                byte[] block=new byte[32768];
                int n;
                while((n=reader.Read(block,0,block.Length))>0) {
                    if(buffer.Length+n>16*1024*1024)return result;
                    buffer.Write(block,0,n);
                }
                result.Parse(new Message(buffer.GetBuffer(),0,(int)buffer.Length));
            }
        } catch(InvalidDataException) {}
          catch(IOException) {}
          catch(UnauthorizedAccessException) {}
          catch(ArgumentException) {}
        return result;
    }
}
