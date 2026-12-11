"""Regenerate the bounded skill-schema delta from the public canonical mapping.

No captured game table is read or emitted. Wire layout was independently checked
against the private updated table; aliases do not assert native property names.
"""
import argparse
import base64
import hashlib
import json
from pathlib import Path
import struct


def build(mapping):
    source=Path(mapping).read_bytes()
    if hashlib.sha256(source).hexdigest()!='a92da150edba465ba9d9fcfbbae88b081097541a83dda78e5c7b2264b12f11e1':
        raise ValueError('The canonical mapping checksum differs.')
    assert source[:8]==bytes.fromhex('c430040000000000')
    assert struct.unpack_from('<II',source,8)==(len(source)-16,)*2
    pos=16
    def read(fmt):
        nonlocal pos
        values=struct.unpack_from(fmt,source,pos);pos+=struct.calcsize(fmt)
        return values[0] if len(values)==1 else values
    count=read('<I');names=[]
    for _ in range(count):
        size=read('<H');names.append(source[pos:pos+size].decode());pos+=size
    names_end=pos
    enums=read('<I')
    for _ in range(enums):
        read('<I');n=read('<H');pos+=12*n
    schemas=read('<I');target=None
    def prop_data():
        kind=read('<B')
        if kind in (8,25,28): prop_data()
        elif kind==24:prop_data();prop_data()
        elif kind==26:prop_data();read('<I')
        elif kind==9:read('<I')
        elif kind not in range(31):raise ValueError('Unknown property type')
    for index in range(schemas):
        start=pos
        name,parent,props,serialized=read('<IIHH')
        entries=[]
        for _ in range(serialized):
            before=pos;slot,array,pname=read('<HBI');prop_data()
            entries.append((slot,array,names[pname],source[before:pos]))
        if names[name]=='SKILL_ASSET_DATA':target=(index,start,pos,name,parent,props,entries)
    assert target is not None
    schema_index,start,end,name,parent,props,entries=target
    assert props==5 and [e[2] for e in entries]==['ID','LevelSequence','soundSequence','bChangeNearClipPlane','NearClipPlane']
    assert [e[0] for e in entries]==list(range(5)) and all(e[1]==1 for e in entries)
    edits=[]
    def change(offset,before,after):
        assert source[offset:offset+len(before)]==before
        edits.append({'offset':offset,'before':base64.b64encode(before).decode(),'after':base64.b64encode(after).decode()})
    aliases=['_StudioPreservedSkillSequence3','_StudioPreservedSkillSound4']
    new_names=b''.join(struct.pack('<H',len(n.encode()))+n.encode() for n in aliases)
    change(16,struct.pack('<I',count),struct.pack('<I',count+2))
    change(names_end,b'',new_names)
    new_schema=struct.pack('<IIHH',name,parent,7,7)
    new_schema+=b''.join(e[3] for e in entries[:3])
    for slot,n in [(3,count),(4,count+1)]:new_schema+=struct.pack('<HBIB',slot,1,n,17)
    for slot,e in zip((5,6),entries[3:]):new_schema+=struct.pack('<H',slot)+e[3][2:]
    change(start,source[start:end],new_schema)
    assert source[pos:pos+4]==b'CEXT';pos+=4
    assert read('<B')==0
    extensions=read('<I');found_flags=False
    for _ in range(extensions):
        tag=source[pos:pos+4].decode();pos+=4;length_offset=pos;size=read('<I');extension_end=pos+size
        if tag=='EATR':
            assert read('<B')==0
            n=read('<I');pos+=4*n
            n=read('<I');assert n==schemas
            for i in range(n):
                kind,flags=read('<BI');num_offset=pos;nprops=read('<I');flags_offset=pos
                values=list(read('<'+'Q'*nprops)) if nprops>1 else ([read('<Q')] if nprops else [])
                if i==schema_index:
                    assert nprops==5
                    new_flags=values[:3]+[values[1],values[2]]+values[3:]
                    change(num_offset,struct.pack('<I',5),struct.pack('<I',7))
                    change(flags_offset,struct.pack('<5Q',*values),struct.pack('<7Q',*new_flags))
                    change(length_offset,struct.pack('<I',size),struct.pack('<I',size+16));found_flags=True
            assert pos==extension_end
        pos=extension_end
    assert found_flags and pos==len(source)
    delta=sum(len(base64.b64decode(e['after']))-len(base64.b64decode(e['before'])) for e in edits)
    change(8,struct.pack('<II',len(source)-16,len(source)-16),struct.pack('<II',len(source)-16+delta,len(source)-16+delta))
    edits.sort(key=lambda e:e['offset'])
    data=source
    for e in reversed(edits):
        before=base64.b64decode(e['before']);after=base64.b64decode(e['after']);o=e['offset']
        data=data[:o]+after+data[o+len(before):]
    profile={'schema':1,'name':'December 2026 skill-asset layout','mappingBefore':hashlib.sha256(source).hexdigest(),
        'mappingAfter':hashlib.sha256(data).hexdigest(),'mappingBytesBefore':len(source),'mappingBytesAfter':len(data),
        'nativeTable':{'uasset':'c42ea22ab8f96600ef86125c0c624919300b006828da5a787ac73d956a8a32ba',
                       'uexp':'ec8b9b7ab24ba016b523a3e176a2b308dbbe9be7f3127c748ff41e5d874667d7'},
        'wireLayout':{'struct':'SKILL_ASSET_DATA','properties':7,'preservedReferenceIndices':[3,4],
                      'internalAliases':aliases,'nativePropertyNamesConfirmed':False,
                      'note':'The aliases label preserved soft-object references for unversioned serialization. They do not assert the native field names or change the referenced source assets.'},
        'edits':edits}
    return profile


if __name__ == "__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mapping",type=Path)
    parser.add_argument("output",type=Path)
    args=parser.parse_args()
    args.output.write_text(json.dumps(build(args.mapping),indent=2)+"\n")
