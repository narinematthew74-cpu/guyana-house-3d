"""Experimental vectorization of the existing arc search. Never installed in inference."""
import numpy as np


def vectorized_door_swing(ink,box,axis):
    x0,y0,x1,y1=box;H,W=ink.shape
    if axis=='h':g,a0,a1,c,th=x1-x0,x0,x1,(y0+y1)/2,y1-y0
    else:g,a0,a1,c,th=y1-y0,y0,y1,(x0+x1)/2,x1-x0
    if g<4 or not H or not W:return 0.
    configs=[]
    for side in (-1,1):
        for shift in (-.2,-.1,0.,.1,.2):
            for factor in (.7,.8,.9,1.,1.1,1.2):
                for hinge,direction,radius in ((a0+shift*g,1,factor*g),(a1-shift*g,-1,factor*g),
                    (a0+shift*g,1,factor*g/2),(a1-shift*g,-1,factor*g/2)):
                    for off in (0.,th/2,.75*th,th):configs.append((hinge,direction,side,radius,c+side*off))
    hinge,direction,side,radius,cc=np.asarray(configs,np.float64).T
    angles=np.radians(np.linspace(12,78,23));cos=np.cos(angles);sin=np.sin(angles)
    def points(r):
        along=hinge[:,None]+(direction*r)[:,None]*cos
        across=cc[:,None]+(side*r)[:,None]*sin
        xs,ys=(along,across) if axis=='h' else (across,along)
        return np.round(xs).astype(int),np.round(ys).astype(int)
    def inside(xs,ys):return (xs>=0)&(xs<W)&(ys>=0)&(ys<H)
    xs,ys=points(radius);first=inside(xs,ys)
    delta=np.maximum(5.,.08*radius);xi,yi=points(radius-delta);xo,yo=points(radius+delta)
    valid=first&inside(xi,yi)&inside(xo,yo);count=valid.sum(1)
    thin=ink[ys.clip(0,H-1),xs.clip(0,W-1)]&~ink[yi.clip(0,H-1),xi.clip(0,W-1)]&~ink[yo.clip(0,H-1),xo.clip(0,W-1)]
    # Preserve the original mean(thin[valid])*mean(valid) operations, rather than
    # algebraically simplifying their floating-point rounding behavior.
    score=(thin&valid).sum(1)/np.maximum(count,1)*(count/23.)
    score[(first.sum(1)<.7*23)|(count<.7*23)|(radius<6)]=0.
    fractions=score.reshape(60,4,4).max(2)
    return float(max(0.,fractions[:,:2].max(),((fractions[:,2]+fractions[:,3])/2).max()))
