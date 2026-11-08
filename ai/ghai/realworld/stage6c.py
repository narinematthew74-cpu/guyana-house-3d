"""Research-preview coordinate alignment. Never reads or writes a project."""
import copy
import numpy as np
from .evaluate import transform_points

def similarity_scale(matrix):
    m=np.asarray(matrix,float)
    if m.shape!=(3,3) or not np.isfinite(m).all() or not np.allclose(m[2],[0,0,1],atol=1e-10,rtol=0):
        raise ValueError('Perspective-corrected drawings cannot yet be compared at a reliable shared scale. Use a flat, unwarped scan.')
    a=m[:2,:2];s=float(np.sqrt(np.linalg.det(a))) if np.linalg.det(a)>0 else 0
    if s<=0 or not np.allclose(a.T@a,np.eye(2)*s*s,atol=1e-8,rtol=1e-6):
        raise ValueError('Nonuniform or reflected drawing transforms cannot be aligned safely.')
    return s

def align_house(house,matrix,origin,prepared_mpp,source_mpp):
    """Read-only display copy in original-image metres, including opening offsets."""
    s=similarity_scale(matrix)
    if not np.isfinite([prepared_mpp,source_mpp]).all() or min(prepared_mpp,source_mpp)<=0:raise ValueError('A positive shared scale is required')
    result=copy.deepcopy(house);inverse=np.linalg.inv(matrix);ratio=source_mpp/(prepared_mpp*s)
    def points(v):return (np.asarray(transform_points((np.asarray(v)+origin)/prepared_mpp,inverse))*source_mpp).tolist()
    for w in result['walls']:w['start'],w['end']=points([w['start'],w['end']]);w['thickness']*=ratio
    for o in result['openings']:o['offset']*=ratio;o['width']*=ratio
    for r in result['rooms']:r['polygon']=points(r['polygon'])
    result['defaults']['wallThickness']*=ratio
    return result
