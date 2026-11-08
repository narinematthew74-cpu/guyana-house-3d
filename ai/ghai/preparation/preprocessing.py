"""Offline experimental preprocessing. Production inference imports none of this module."""
from __future__ import annotations
import numpy as np

CAPTURES=('clean','low_resolution','high_resolution','thin_ink','thick_ink','scan','jpeg_noise','rotated','photo','labels','color')
METHODS=('production','identity','clahe','rectify_deskew_flatten')


def capture(image, mask, name, seed=0):
    import cv2
    rng=np.random.default_rng(seed);g=image.copy();truth=mask.copy();H,W=g.shape
    transform=np.eye(3)
    if name=='low_resolution':
        g=cv2.resize(cv2.resize(g,(W//4,H//4),interpolation=cv2.INTER_AREA),(W,H),interpolation=cv2.INTER_LINEAR)
    elif name=='high_resolution':
        g=cv2.resize(g,(W*2,H*2),interpolation=cv2.INTER_CUBIC);truth=cv2.resize(truth,(W*2,H*2),interpolation=cv2.INTER_NEAREST);transform=np.diag([2.,2.,1.])
    elif name in ('thin_ink','thick_ink'):
        g=(cv2.dilate if name=='thin_ink' else cv2.erode)(g,np.ones((2,2),np.uint8))
    elif name=='scan':
        paper=np.linspace(.65,1,W)[None,:];g=np.clip(cv2.GaussianBlur(g,(3,3),.6)*paper+rng.normal(0,5,g.shape),0,255).astype(np.uint8)
    elif name=='jpeg_noise':
        g=np.clip(g.astype(float)+rng.normal(0,10,g.shape),0,255).astype(np.uint8)
        _,encoded=cv2.imencode('.jpg',g,[cv2.IMWRITE_JPEG_QUALITY,35]);g=cv2.imdecode(encoded,cv2.IMREAD_GRAYSCALE)
    elif name=='rotated':
        transform[:2]=cv2.getRotationMatrix2D((W/2,H/2),7,.85)
    elif name=='photo':
        source=np.float32([[0,0],[W-1,0],[W-1,H-1],[0,H-1]])
        target=np.float32([[W*.09,H*.14],[W*.93,H*.05],[W*.86,H*.94],[W*.14,H*.87]])
        transform=cv2.getPerspectiveTransform(source,target)
    elif name=='labels':
        cv2.line(g,(10,H//2),(W-10,H//2),90,1);cv2.putText(g,'12 ft 6 in',(W//4,H//2-4),cv2.FONT_HERSHEY_SIMPLEX,.45,60,1)
    elif name=='color':
        # Controlled luminance change of colored ink/paper; source labels remain unchanged.
        rgb=np.stack([g,np.minimum(255,g.astype(int)+30).astype(np.uint8),np.minimum(255,g.astype(int)+65).astype(np.uint8)],axis=-1)
        g=cv2.cvtColor(rgb,cv2.COLOR_RGB2GRAY)
    elif name!='clean':raise ValueError(name)
    if name in ('rotated','photo'):
        g=cv2.warpPerspective(g,transform,(W,H),flags=cv2.INTER_CUBIC,borderValue=255)
        truth=cv2.warpPerspective(truth,transform,(W,H),flags=cv2.INTER_NEAREST,borderValue=0)
    return g,truth,{'capture':name,'generated':True,'seed':seed,'sourceToCapture':transform.tolist(),
                   'note':'Controlled rendering/capture perturbation; not a real photograph or independent house.'}


def prepare(image, truth, name, input_size):
    import cv2
    from ..nn.infer import rectify_page,deskew,prepare_input
    from ..resolution import flatten_background
    g=image.copy();truth=truth.copy();actions=[];offset=(0,0)
    if name in ('production','rectify_deskew_flatten'):
        rectified,rect=rectify_page(g)
        if rect:
            if 'corners' in rect:
                h,w=rectified.shape
                M=cv2.getPerspectiveTransform(np.float32(rect['corners']),np.float32([[0,0],[w-1,0],[w-1,h-1],[0,h-1]]))
                g=cv2.warpPerspective(g,M,(w,h),flags=cv2.INTER_CUBIC,borderValue=255)
                truth=cv2.warpPerspective(truth,M,(w,h),flags=cv2.INTER_NEAREST,borderValue=0)
            else:
                x,y,x1,y1=rect['sheet'];g=g[y:y1,x:x1];truth=truth[y:y1,x:x1]
            actions.append(rect)
        _,skew=deskew(g)
        if skew:
            H,W=g.shape;a=skew['angle'];M=cv2.getRotationMatrix2D((W/2,H/2),a,1)
            c,s=abs(M[0,0]),abs(M[0,1]);nw,nh=round(H*s+W*c),round(H*c+W*s)
            M[0,2]+=nw/2-W/2;M[1,2]+=nh/2-H/2
            g=cv2.warpAffine(g,M,(nw,nh),flags=cv2.INTER_CUBIC,borderValue=255)
            truth=cv2.warpAffine(truth,M,(nw,nh),flags=cv2.INTER_NEAREST,borderValue=0);actions.append(skew)
    if name=='production':
        work,offset,diagnostics=prepare_input(g,input_size);actions.append(diagnostics)
    elif name=='rectify_deskew_flatten':work=flatten_background(g)
    elif name=='clahe':work=cv2.createCLAHE(clipLimit=2.,tileGridSize=(8,8)).apply(g)
    elif name=='identity':work=g
    else:raise ValueError(name)
    return work,truth,offset,actions


def restore(probs, truth_shape, offset):
    x,y=offset;h,w=probs.shape[:2]
    output=np.zeros((*truth_shape,probs.shape[-1]),np.float32);output[:,:,0]=1
    output[y:y+h,x:x+w]=probs
    return output
