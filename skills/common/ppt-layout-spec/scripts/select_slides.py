"""Create an internal draft by selecting slides from a single source. Requires lxml."""
from argparse import ArgumentParser
from pathlib import Path
from zipfile import ZipFile, BadZipFile
from lxml import etree as et
from deck_check import parts, read, target, relpath, P, REL


def pages(spec):
    out=[]
    for section in spec.split(','):
        a, dash, b=section.strip().partition('-')
        start, end=int(a),int(b if dash else a)
        if start<1 or end<start or end>10000:
            raise ValueError('页码范围无效')
        out.extend(range(start,end+1))
    if len(set(out))!=len(out):
        raise ValueError('页码重复')
    return out


def select(source,dest,nums):
    if dest.exists() or source.suffix.lower()!='.pptx' or dest.suffix.lower()!='.pptx':
        raise ValueError('仅支持另存为全新 PPTX')
    before=read(source)
    if not nums or not all(1<=n<=len(before) for n in nums) or len(set(nums))!=len(nums):
        raise ValueError('页码无效或重复')
    if any(before[i-1]['hidden'] or before[i-1]['missing'] for i in nums):
        raise ValueError('包含隐藏页或缺失引用，需另行确认')
    parse=lambda data:et.fromstring(data,parser=et.XMLParser(resolve_entities=False,no_network=True))
    dump=lambda root:et.tostring(root, encoding='UTF-8',xml_declaration=True,standalone=True)
    created=False
    try:
        with ZipFile(source) as z:
            if any(n.startswith('_xmlsignatures/') or n.endswith('vbaProject.bin') for n in z.namelist()):
                raise ValueError('带签名或宏的文件应在原应用内处理')
            order=parts(z)
            dropped=set(order)-{order[n-1] for n in nums}
            main='ppt/presentation.xml'
            doc=parse(z.read(main))
            slide_ids=doc.find(P+'sldIdLst')
            original=list(slide_ids)
            slide_ids[:]=[original[n-1] for n in nums]
            for el in list(doc.iter()):
                if isinstance(el.tag,str) and et.QName(el).localname in ('custShowLst','sectionLst'):
                    parent=el.getparent()
                    parent.remove(el)
                    if not len(parent) and et.QName(parent).localname=='ext':
                        parent.getparent().remove(parent)
            edits={main:dump(doc)}
            # Traverse the package instead of copying unused slides, notes and media.
            needed=set()
            queue=['']
            visited=set()
            while queue:
                part=queue.pop()
                if part in visited:
                    continue
                visited.add(part)
                rpath=relpath(part)
                xml=parse(z.read(rpath)) if rpath in z.NameToInfo else []
                if part.endswith('.xml'):
                    root=parse(edits[part] if part in edits else z.read(part))
                    known={r.get('Id') for r in xml}
                    for el in root.iter():
                        if not isinstance(el.tag,str):
                            continue
                        if any(k.startswith(REL) and v and v not in known for k,v in el.attrib.items()):
                            raise ValueError('缺失内部引用 '+part)
                        if el.get('action','').startswith('ppaction://customshow'):
                            raise ValueError('需在原应用处理自定义放映跳转')
                    required={P+'sld':'slideLayout', P+'sldLayout':'slideMaster'}.get(root.tag)
                    if required and not any(r.get('Type','').endswith('/'+required) and
                                            r.get('TargetMode')!='External' for r in xml):
                        raise ValueError('缺少版式或母版 '+part)
                if rpath not in z.NameToInfo:
                    continue
                altered=False
                for rel in list(xml):
                    if not isinstance(rel.tag,str):
                        continue
                    if rel.get('TargetMode')=='External':
                        continue
                    destpart=target(part,rel.get('Target'))
                    if not part and rel.get('Type','').endswith('/thumbnail'):
                        xml.remove(rel)
                        altered=True
                        continue
                    if destpart in dropped:
                        if part!=main or not rel.get('Type','').endswith('/slide'):
                            raise ValueError('选中页仍依赖未选页，请检查跨页链接')
                        xml.remove(rel)
                        altered=True
                        continue
                    if destpart not in z.NameToInfo:
                        raise ValueError('源文件内部引用不存在 '+destpart)
                    needed.add(destpart)
                    queue.append(destpart)
                if altered:
                    edits[rpath]=dump(xml)
                needed.add(rpath)
            types=parse(z.read('[Content_Types].xml'))
            for node in list(types):
                if node.get('PartName') and node.get('PartName').lstrip('/') not in needed:
                    types.remove(node)
            edits['[Content_Types].xml']=dump(types)
            needed.add('[Content_Types].xml')
            if 'docProps/app.xml' in needed:
                props=parse(z.read('docProps/app.xml'))
                for item in list(props):
                    if not isinstance(item.tag,str):
                        continue
                    tag=et.QName(item).localname
                    if tag in ('TitlesOfParts','HeadingPairs','Notes','MMClips'):
                        props.remove(item)
                    elif tag=='Slides':
                        item.text=str(len(nums))
                    elif tag=='HiddenSlides':
                        item.text='0'
                edits['docProps/app.xml']=dump(props)
            with ZipFile(dest,'x') as out:
                created=True
                for item in z.infolist():
                    if item.filename in needed:
                        content=edits.get(item.filename)
                        if content is None:
                            content=z.read(item)
                        out.writestr(item.filename,content,compress_type=item.compress_type)
        expected=[dict(before[n-1],page=j+1) for j,n in enumerate(nums)]
        if read(dest)!=expected:
            raise ValueError('输出复读结果与选择不一致')
    except BaseException:
        if created:
            dest.unlink(missing_ok=True)
        raise


if __name__=='__main__':
    p=ArgumentParser(description=__doc__)
    p.add_argument('source',type=Path)
    p.add_argument('output',type=Path)
    p.add_argument('sequence')
    args=p.parse_args()
    try:
        select(args.source,args.output,pages(args.sequence))
        print('结构与选页复读通过。仅供内部编辑，请检查备注、敏感信息、跨页跳转及实际放映。')
    except (KeyError,ValueError,OSError,BadZipFile) as exc:
        p.error(str(exc))
