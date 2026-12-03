"""Extract accepted namelist names/types/dimensions from original XNAM routines."""
import hashlib
import json
from pathlib import Path
import re

ROOT=Path(__file__).resolve().parents[1]


def extract(source):
    def data(block,name):
        return re.search(r'\bDATA\s+'+name+r'\s*/(.*?)/',block,re.S).group(1).replace('&','')
    def ints(text):
        out=[]
        for token in text.split(','):
            token=token.strip()
            if '*' in token:
                n,v=token.split('*');out.extend([int(v)]*int(n))
            elif token:out.append(int(token))
        return out
    def chars(text):return ''.join(re.findall(r'4H(.)',text))
    groups={}
    for match in re.finditer(r'      SUBROUTINE (XNAM\d+)\(IOP\)(.*?)(?=      SUBROUTINE |\Z)',source,re.S):
        routine,raw=match.group(1,2)
        block='\n'.join(l for l in raw.splitlines() if not l.startswith('!'))
        args=re.search(r'CALL NAMER\((.*?)\)',block,re.S).group(1).replace('&','').replace('\n','').replace(' ','').split(',')
        group=chars(data(block,args[2]));letters=chars(data(block,args[4]))
        lengths=ints(data(block,args[6]));dims=ints(data(block,args[8]))
        assert len(lengths)==len(dims)==int(args[7]),routine
        assert len(letters)==sum(lengths),routine
        fields=[];start=0
        for length,dim in zip(lengths,dims):
            fields.append(dict(name=letters[start:start+length],count=abs(dim),type='logical' if dim<0 else 'real'))
            start+=length
        groups[group]=dict(routine=routine,source_line=source[:match.start()].count('\n')+1,fields=fields)
    assert len(groups)==23,len(groups)
    # CCARD's accepted DUMP identifiers are assembled from three DATA arrays.
    c=source[source.index('      SUBROUTINE CCARD'):source.index('      SUBROUTINE CDRAG')]
    dump=[]
    for names,lens in [('KEYARY','NDPARY'),('KEYINP','NDPINP'),('KEYIOM','NDPIOM')]:
        letters=chars(data(c,names));start=0
        for n in ints(data(c,lens)):
            dump.append(letters[start:start+n]);start+=n
        assert start==len(letters)
    return dict(source='references/digital_datcom/datcom.f',normalized_text_sha256=hashlib.sha256(source.encode('utf8')).hexdigest(),
                groups=groups,dump_identifiers=dump,control_routines=['CCARD','INPUTC'])


if __name__=='__main__':
    source=(ROOT/'references/digital_datcom/datcom.f').read_text(encoding='utf8')
    target=ROOT/'data/native_backend/input_catalog.json'
    result=extract(source)
    result['file_sha256']=hashlib.sha256((ROOT/'references/digital_datcom/datcom.f').read_bytes()).hexdigest()
    target.write_text(json.dumps(result,indent=2)+'\n',encoding='utf8')
    print(len(result['groups']),'groups;',sum(len(g['fields']) for g in result['groups'].values()),'field definitions')
