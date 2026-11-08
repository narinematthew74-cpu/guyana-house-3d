"""Explicit SVG affine coordinates; refuse unsupported transforms rather than guess."""
import math
import re
import numpy as np

NUM = r'[-+]?(?:\d*\.\d+|\d+\.?\d*)(?:[eE][-+]?\d+)?'


def numbers(value):
    parts = re.findall(NUM, value or '')
    if re.sub(NUM, '', value or '').strip(' ,\t\n\r'):
        raise ValueError('Invalid SVG numeric coordinates')
    values = [float(v) for v in parts]
    if not all(math.isfinite(v) for v in values):
        raise ValueError('Non-finite SVG coordinate')
    return values


def matrix(value):
    result = np.eye(3)
    if re.sub(r'[A-Za-z]+\s*\([^)]*\)', '', value or '').strip(' ,\t\n\r'):
        raise ValueError('Invalid SVG transform')
    for kind, text in re.findall(r'([A-Za-z]+)\s*\(([^)]*)\)', value or ''):
        p = numbers(text);m = np.eye(3)
        if kind == 'matrix' and len(p) == 6:
            a,b,c,d,e,f=p;m=np.array([[a,c,e],[b,d,f],[0,0,1.]])
        elif kind == 'translate' and len(p) in (1,2):
            m[:2,2]=[p[0],p[1] if len(p)>1 else 0]
        elif kind == 'scale' and len(p) in (1,2):
            m[0,0]=p[0];m[1,1]=p[-1]
        elif kind == 'rotate' and len(p) in (1,3):
            a=math.radians(p[0]);m[:2,:2]=[[math.cos(a),-math.sin(a)],[math.sin(a),math.cos(a)]]
            if len(p)==3:
                centre=np.array(p[1:]);m[:2,2]=centre-m[:2,:2]@centre
        elif kind in ('skewX','skewY') and len(p)==1:
            m[0 if kind=='skewX' else 1,1 if kind=='skewX' else 0]=math.tan(math.radians(p[0]))
        else:
            raise ValueError(f'Unsupported SVG transform: {kind}')
        if abs(np.linalg.det(m))<1e-12:
            raise ValueError('Singular SVG transform')
        result=result@m
    return result


def polygons(root, image_size=None, known_ids=()):
    """Yield polygon plus inherited nearest group and exact composed image-frame transform."""
    base=np.eye(3)
    if root.get('viewBox') and image_size:
        x,y,w,h=numbers(root.get('viewBox'))
        if w<=0 or h<=0:
            raise ValueError('Invalid SVG viewBox')
        W,H=image_size;sx,sy=W/w,H/h
        if root.get('preserveAspectRatio')=='none':
            base=np.array([[sx,0,-x*sx],[0,sy,-y*sy],[0,0,1.]])
        elif root.get('preserveAspectRatio','xMidYMid meet') in ('xMidYMid','xMidYMid meet'):
            f=min(sx,sy);base=np.array([[f,0,(W-w*f)/2-x*f],[0,f,(H-h*f)/2-y*f],[0,0,1.]])
        else:
            raise ValueError('Unsupported SVG aspect-ratio alignment')
    def visit(node, parent, group):
        transform=parent@matrix(node.get('transform'))
        tag=node.tag.rsplit('}',1)[-1]
        if tag=='g' and (node.get('class') or node.get('id') in known_ids or (group is None and node.get('id'))):
            group=node
        if tag=='polygon':
            nums=numbers(node.get('points'))
            if len(nums)%2 or len(nums)<6:
                raise ValueError('Invalid SVG polygon')
            p=np.array([[nums[i],nums[i+1],1.] for i in range(0,len(nums),2)])
            pts=(transform@p.T).T[:,:2].tolist()
            if pts[0]==pts[-1]:pts.pop()
            yield group,pts
        for child in node:
            yield from visit(child,transform,group)
    yield from visit(root,base,None)
