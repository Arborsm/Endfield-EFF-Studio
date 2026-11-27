import struct,sys,json
from pathlib import Path
HEADER=struct.Struct('<16sIIQQ32s')
OPS={0:'number',1:'variable',2:'not',3:'negative',4:'equal',5:'not_equal',6:'less',7:'less_equal',8:'greater',9:'greater_equal',10:'and',11:'or',12:'add',13:'subtract',14:'multiply',15:'divide',16:'modulo'}
class R:
 def __init__(self,d): self.d=d; self.o=0
 def i(self): v=int.from_bytes(self.d[self.o:self.o+8],'little'); self.o+=8; return v
 def f(self): v=struct.unpack_from('<d',self.d,self.o)[0]; self.o+=8; return v
 def s(self): n=self.i(); v=self.d[self.o:self.o+n].decode(); self.o+=n; return v
 def expr(self):
  if not self.i(): return None
  op=OPS[self.i()]; num=self.f(); var=self.s(); left=self.expr(); right=self.expr(); return [op,num,var,left,right]

def decode(p):
 d=Path(p).read_bytes(); magic,ver,kind,ms,ps,chk=HEADER.unpack(d[:HEADER.size]); assert magic==b'EFF_AUTHOR_FILE3' and ver==3 and kind==6
 r=R(d[HEADER.size:HEADER.size+ms]); magic=r.s(); assert magic in ('EFF_AUTHOR_RESOURCE_METADATA/3','EFF_AUTHOR_RESOURCE_METADATA/4'); assert r.i()==6 and r.i()==1
 out={'defaults':{},'persistent':[],'controls':{},'bindings':[],'parts':{},'animations':{},'materialIds':[],'materialTracks':{},'effects':{}}
 for _ in range(r.i()):
  k=r.s(); out['defaults'][k]=r.f()
 for _ in range(r.i()): out['persistent'].append(r.s())
 for _ in range(r.i()):
  k=r.s(); out['controls'][k]={'label':r.s(),'min':r.f(),'max':r.f()}
 for _ in range(r.i()):
  k=r.s(); out['bindings'].append({'id':k,'variable':r.s(),'type':r.s(),'vk':r.i(),'modifiers':r.i(),'speed':r.f(),'label':r.s(),'values':[r.f() for _ in range(r.i())]})
 for _ in range(r.i()):
  k=r.s(); visible=r.expr(); shapes={}
  for _ in range(r.i()): shapes[r.s()]=r.s()
  out['parts'][k]={'visible':visible,'shapes':shapes}
 for _ in range(r.i()):
  aid=r.s(); a={'id':aid,'label':r.s(),'speedVariable':r.s(),'vk':r.i(),'modifiers':r.i(),'duration':r.f(),'speed':r.f(),'loop':bool(r.i()),'autoplay':bool(r.i()),'tracks':{},'boneTracks':[]}
  for _ in range(r.i()): a['tracks'][r.s()]=[r.f() for _ in range(r.i())]
  for _ in range(r.i()):
   sk=r.s(); path=r.s(); n=r.i(); a['boneTracks'].append({'skeleton':sk,'path':path,'sampleCount':n}); r.o+=80*n
  out['animations'][aid]=a
 for _ in range(r.i()): out['materialIds'].append(r.s())
 for _ in range(r.i()):
  k=r.s(); out['materialTracks'][k]={'material':r.s(),'property':r.s(),'kind':r.s(),'component':r.i()}
 for _ in range(r.i()):
  eid=r.s(); e={'id':eid,'label':r.s(),'part':r.s(),'bone':r.s(),'variable':r.s(),'autoplay':bool(r.i())}
  e['transform']=[r.f() for _ in range(10)]
  e['target']=[r.s() for _ in range(4)]; e['targetBones']=[r.s() for _ in range(r.i())]
  e['native']={'key':r.s(),'prefab':r.s(),'rootName':r.s(),'root':r.i(),'particles':r.i()}
  out['effects'][eid]=e
 return out
if __name__=='__main__':
 for p in sys.argv[1:]:
  try: print('===',p); print(json.dumps(decode(p),ensure_ascii=False,indent=2))
  except Exception as e: print('ERROR',repr(e))
