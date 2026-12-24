#!/usr/bin/env python3
"""Turn a profile recorded on the Pi into rpi5.profdata:  prepare.py TRAIN.profraw... rpi5.profdata

The recorder adds every run to one file. Two things in it need care; the counters are left alone.
- Each run loads the program at another address, and the file keeps the function addresses of the
  last run only, so the call targets of the others have no name. rebase() moves them back.
- llvm-profdata reports values that are listed twice as an invalid profile. clean() adds them up.
"""
import collections, os, struct, subprocess, sys, tempfile
import numpy as np

LLVM = os.environ.get("LLVM_PROFDATA", "llvm-profdata-17")


def rebase(src, dst):
    """A run's shift is the one that sends many of its unknown targets onto known functions at once."""
    b=bytearray(open(src,'rb').read())
    h=struct.unpack_from('<11Q',b,0); magic,ver,ids,nd,p1,nc,p2,nn,cd,ndl,vk=h
    assert ver&0xffffffff==8 and vk==1,(hex(magic),hex(ver),vk)
    data=88+ids; names=data+48*nd+p1+8*nc+p2; val=names+nn; val+=-val%8
    D=[struct.unpack_from('<5QI2H',b,data+48*i) for i in range(nd)]
    fn=np.unique(np.array([d[3] for d in D if d[3]],dtype=np.uint64)).astype(np.int64)
    lo,hi=int(fn[0]),int(fn[-1]); known=set(fn.tolist())
    sites=[]; o=val
    for d in D:
        if d[6]+d[7]==0: continue
        if o>=len(b): break
        tot,kinds=struct.unpack_from('<2I',b,o); q=o+8
        for _ in range(kinds):
            k,ns=struct.unpack_from('<2I',b,q); cnt=b[q+8:q+8+ns]; q+=8+ns; q+=-(q-o)%8
            for _ in range(sum(cnt)):
                v,c=struct.unpack_from('<2Q',b,q)
                if k==0: sites.append((q,v,c))
                q+=16
        assert q-o==tot,(q-o,tot); o+=tot
    print('functions',len(fn),'span %.1f MB'%((hi-lo)/1e6),'targets',len(sites),'end',o,len(b))
    W=lambda S:sum(c for _,_,c in S)
    unk=[s for s in sites if s[1] not in known]; print('known %.1f %%'%(100*(1-W(unk)/W(sites))))
    low=fn&4095; order=np.argsort(low,kind='stable'); fs=fn[order]; ls=low[order]; runs=[]
    left=unk
    while left:
        votes=collections.Counter()
        A=np.unique(np.array([v for _,v,_ in left if v<2**48],dtype=np.int64))
        for a in A.tolist():
            i,j=np.searchsorted(ls,a&4095),np.searchsorted(ls,(a&4095)+1)
            votes.update((a-fs[i:j]).tolist())
        if not votes: break
        top=votes.most_common(9); d,n=top[0]
        if not runs: print('votes',[(hex(x),y) for x,y in top])
        if n<20 or n<3*top[-1][1]: print('stop at',top[:3]); break
        hit=[s for s in left if s[1]-d in known]
        print('shift %#x: %d targets (noise %d), %.1f %% of the calls'%(d,n,top[-1][1],100*W(hit)/W(sites)))
        for q,v,c in hit: struct.pack_into('<Q',b,q,v-d)
        s=set(x[0] for x in hit); left=[x for x in left if x[0] not in s]; runs.append(d)
    print('still unknown %.1f %%'%(100*W(left)/W(sites)))
    for q,v,c in sorted(left,key=lambda x:-x[2])[:6]: print('  %#x %d'%(v,c), [hex(v-d) for d in runs if lo<=v-d<=hi][:2])
    open(dst,'wb').write(b)


def clean(src, dst):
    """Remove the targets that still have no name (code made while playing) and repeated values."""
    L=open(src,encoding='utf-8',errors='surrogateescape').read().split('\n')
    out=[]; i=0; kept=lost=dup=0; mem=[]
    state=None; kind=None; name=None
    while i<len(L):
        l=L[i]
        if l.startswith('# Num Value Kinds'):
            out.append(l); i+=1; nk=int(L[i]); out.append(L[i]); i+=1
            for _ in range(nk):
                while L[i].startswith('#'): out.append(L[i]); i+=1
                k=int(L[i]); out.append(L[i]); i+=1
                while L[i].startswith('#'): out.append(L[i]); i+=1
                ns=int(L[i]); out.append(L[i]); i+=1
                for s in range(ns):
                    while L[i].startswith('#'): out.append(L[i]); i+=1
                    nv=int(L[i]); i+=1; seen={}
                    for _ in range(nv):
                        v,c=L[i].rsplit(':',1); i+=1; c=int(c)
                        if k==0 and v.startswith('** External'): lost+=c; continue
                        if v in seen: dup+=1; k==1 and mem.append((v,seen[v],c)); 
                        if k==0: kept+=c
                        seen[v]=seen.get(v,0)+c
                    out.append(str(len(seen))); out += [f'{v}:{c}' for v,c in sorted(seen.items(),key=lambda x:-x[1])]
            continue
        out.append(l); i+=1
    open(dst,'w',encoding='utf-8',errors='surrogateescape').write('\n'.join(out))
    print(f'indirect calls: {kept} with a name, {lost} without ({100*lost/(kept+lost):.0f} %); repeated: {dup}; sizes: {mem}')


if __name__ == "__main__":
    *raws, final = sys.argv[1:]
    with tempfile.TemporaryDirectory() as t:
        parts = []
        for n, raw in enumerate(raws):
            rebase(raw, t + "/moved.profraw")
            subprocess.run([LLVM, "merge", "-text", "-o", t + "/moved.txt", t + "/moved.profraw"], check=True)
            clean(t + "/moved.txt", f"{t}/clean{n}.txt")
            parts.append(f"{t}/clean{n}.txt")
        subprocess.run([LLVM, "merge", "-o", final, *parts], check=True)
