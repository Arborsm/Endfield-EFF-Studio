from pathlib import Path
import struct, re, json, sys

def rotl(v,c): return ((v<<c)&0xffffffff)|(v>>(32-c))
def qr(x,a,b,c,d):
    x[a]=(x[a]+x[b])&0xffffffff; x[d]^=x[a]; x[d]=rotl(x[d],16)
    x[c]=(x[c]+x[d])&0xffffffff; x[b]^=x[c]; x[b]=rotl(x[b],12)
    x[a]=(x[a]+x[b])&0xffffffff; x[d]^=x[a]; x[d]=rotl(x[d],8)
    x[c]=(x[c]+x[d])&0xffffffff; x[b]^=x[c]; x[b]=rotl(x[b],7)
def chacha20_xor(data,key,nonce,counter=1):
    out=bytearray(data); pos=0
    while pos<len(out):
        st=[0x61707865,0x3320646e,0x79622d32,0x6b206574]+list(struct.unpack('<8I',key))+[counter]+list(struct.unpack('<3I',nonce))
        w=st[:]
        for _ in range(10):
            qr(w,0,4,8,12); qr(w,1,5,9,13); qr(w,2,6,10,14); qr(w,3,7,11,15)
            qr(w,0,5,10,15); qr(w,1,6,11,12); qr(w,2,7,8,13); qr(w,3,4,9,14)
        block=struct.pack('<16I',*((w[i]+st[i])&0xffffffff for i in range(16)))
        n=min(64,len(out)-pos)
        for i in range(n): out[pos+i]^=block[i]
        pos+=n; counter=(counter+1)&0xffffffff
    return bytes(out)
class R:
    def __init__(self,b): self.b=b; self.o=0
    def read(self,n):
        v=self.b[self.o:self.o+n]; self.o+=n
        if len(v)!=n: raise EOFError('truncated BLC')
        return v
    def u8(self): return self.read(1)[0]
    def u16(self): return struct.unpack('<H',self.read(2))[0]
    def i32(self): return struct.unpack('<i',self.read(4))[0]
    def u32(self): return struct.unpack('<I',self.read(4))[0]
    def i64(self): return struct.unpack('<q',self.read(8))[0]
    def u64(self): return struct.unpack('<Q',self.read(8))[0]
    def ascii(self,n): return self.read(n).decode('ascii','replace')
def norm(v):
    v=re.sub(r"[^ -~/" + chr(92) + "]", "", v).replace(chr(92), "/")
    m=re.search(r'(Data/|Assets/)[\x20-\x7e]+',v,re.I)
    if m: v=m.group(0)
    for p in ['Assets/StreamingAssets/','Assets/','Data/']:
        if v.lower().startswith(p.lower()): v=v[len(p):]; break
    return v.strip('/')
def parse_blc(path):
    raw=path.read_bytes(); key=bytes.fromhex('E95B317AC4F828569D23A86BF271DCB53E846FA75C924D671DBA8E38F4CA52E1')
    data=bytearray(raw[12:]); chacha20_xor(data,key,raw[:12],1)
    r=R(bytes(data[:-4])); paths=[]
    rawver=r.i32(); codever=rawver if rawver<11 else 3
    blockver=r.i32() if rawver<11 else rawver
    _=r.ascii(r.u16()); blockkey=f'{r.u64():016X}'; r.i32(); r.i64(); r.u8()
    cc=r.i32()
    for ci in range(cc):
        r.read(16); r.read(16); r.i64(); r.u8()
        if codever>3: _=r.u64() if codever>=5 else r.u32()
        fc=r.i32()
        for fi in range(fc):
            rawlp=r.ascii(r.u16()); lp=norm(rawlp)
            r.i64(); r.read(16); md5=r.read(16).hex().upper(); off=r.i64(); ln=r.i64(); ft=r.u8(); enc=r.u8()!=0; iv=r.i64() if enc else 0
            if codever>3: _=r.u64() if codever>=5 else r.u32()
            if lp: paths.append((lp,ln,ft,enc,md5,str(path)))
    return blockver,paths

def main():
    game=Path(sys.argv[1] if len(sys.argv)>1 else 'E:/Games/GRYPHLINK/games/Arknights Endfield')
    roots=[game/'Endfield_Data/StreamingAssets/VFS',game/'Endfield_Data/Persistent/VFS']
    allp=[]; errs=[]
    for root in roots:
        if not root.exists(): continue
        for p in root.rglob('*.blc'):
            try:
                bv,ps=parse_blc(p); allp.extend((root.parent.name,)+x for x in ps)
            except Exception as e: errs.append((str(p),repr(e)))
    print('entries',len(allp),'errors',len(errs))
    if errs: print('errs',errs[:5])
    hits=[]
    for layer,lp,ln,ft,enc,md5,src in allp:
        if 'zhuangfy' in lp.lower() or 'zhuangfang' in lp.lower(): hits.append((layer,lp,ln,ft,enc,md5))
    print('zhuangfy hits',len(hits))
    for h in sorted(set(hits),key=lambda x:x[1])[:500]: print('\t'.join(map(str,h)))
    out=Path(__file__).resolve().parents[2]/'outputs/reports/vfs-logical-paths.json'
    out.parent.mkdir(parents=True,exist_ok=True)
    out.write_text(json.dumps([{'layer':a,'path':b,'length':c,'type':d,'encrypted':e,'md5':f} for a,b,c,d,e,f,*_ in allp],ensure_ascii=False,indent=1),encoding='utf-8')
    print('saved',out)
if __name__=='__main__': main()
