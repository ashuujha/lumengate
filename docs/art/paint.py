"""Paints the Lumengate landscape: watercolour washes, computed."""
import sys, numpy as np
from scipy.ndimage import gaussian_filter as G, zoom, map_coordinates
from PIL import Image
W,H,seed,out=int(sys.argv[1]),int(sys.argv[2]),int(sys.argv[3]),sys.argv[4]
r=np.random.default_rng(seed); tall=H>W
def fbm(w,h,cell,octs=5,ax=1.0):
    a=np.zeros((h,w)); amp=1; tot=0
    for _ in range(octs):
        gw,gh=max(3,int(w/cell)+3),max(3,int(h/(cell*ax))+3)
        n=r.random((gh,gw)); z=zoom(n,((h+2)/(gh-1),(w+2)/(gw-1)),order=3)[:h,:w]
        if z.shape!=(h,w): z=np.pad(z,((0,h-z.shape[0]),(0,w-z.shape[1])),'edge')
        a+=z*amp; tot+=amp; amp*=.5; cell=max(cell/2,2)
    a/=tot; return (a-a.min())/(np.ptp(a)+1e-9)
c=lambda s:np.array([int(s[i:i+2],16) for i in (0,2,4)])/255
Y,X=np.mgrid[0:H,0:W]; y=Y/H; x=X/W
stops=[(0,'86a9bd'),(.16,'b9c6cb'),(.30,'edd3c0'),(.42,'f9e3cb'),(1,'f9e3cb')]
img=np.zeros((H,W,3))
for k in range(3): img[...,k]=np.interp(y,[s[0] for s in stops],[c(s[1])[k] for s in stops])
cloud=fbm(W,H,W*.45,5,.35); wash=fbm(W,H,W*.2,6)
img+= (cloud[...,None]-.45)*np.array([.16,.11,.10])*np.clip(1.3-y*2.2,0,1)[...,None]
sx,sy=(.68,.335) if not tall else (.66,.40)
d=np.hypot((x-sx)*W/H,(y-sy)); img+=np.exp(-(d/.20)**2)[...,None]*np.array([.16,.10,.02]); 
disc=0*d; img=img*(1-disc[...,None]*.85)+disc[...,None]*.85*c('fffaf0')
water=.70 if not tall else .74
paper=fbm(W,H,5,2)
grain=G(r.standard_normal((H,W)),.7); soft=G(r.standard_normal((H,W)),2.2); soft/=soft.std()
def ridge(base,amp,cell,rough,peaks=1.0):
    n=fbm(W,8,cell,7)[4]; t=1-np.abs(2*fbm(W,8,cell*.8,6)[4]-1)
    v=(n*(1-rough)+t**1.6*rough); return base-amp*(v**peaks)
def layer(top,col,mist,alpha=1.0,edge=.10,bottom=None):
    global img
    wob=(fbm(W,H,34,3)-.5)*7*H/1200
    m=np.clip((Y-top[None,:]*H+wob)/1.6,0,1)
    depth=np.clip((y-top[None,:])/mist,0,1)
    fade=1-depth**.8*.93                       # paint thins out into mist
    pig=.82+.36*(wash-.5)+.22*(paper-.5)
    a=np.clip(m*fade*pig*alpha,0,1)
    rim=np.exp(-np.clip(Y-top[None,:]*H+wob,0,None)/(5*H/1200))*m*edge   # wet edge
    a=np.clip(a+rim,0,1)[...,None]; img=img*(1-a)+c(col)*a
def trees(base,amp,cell,size,dens,col,mist,alpha,lean=0):
    """A line of conifers, drawn as one mask."""
    global img
    line=ridge(base,amp,cell,.25); mask=np.zeros((H,W)); n=int(W/(size*W)*dens)
    xs=np.sort(r.random(n)); 
    for px in xs:
        s=size*W*(.45+r.random()**1.5*.95); hgt=s*(2.5+r.random()*.9); cx=int(px*W); gy=line[min(cx,W-1)]*H+hgt*.05
        y0,y1=int(gy-hgt),int(gy+s*.4); x0,x1=int(cx-s),int(cx+s)
        if y1<=0 or y0>=H or x1<=0 or x0>=W: continue
        ya,yb,xa,xb=max(y0,0),min(y1,H),max(x0,0),min(x1,W)
        if yb<=ya or xb<=xa: continue
        yy,xx=np.mgrid[ya:yb,xa:xb]; t=np.clip((yy-y0)/hgt,0,1.1)
        tiers=9+int(r.random()*4); saw=(t*tiers)%1
        half=s*(.06+.40*t**.95)*(.52+.62*saw)*(1+.24*np.sin(yy*.9+cx))
        jag=(soft[ya:yb,xa:xb])*s*.05
        droop=np.abs(xx-cx)*.16
        t2=np.clip((yy-droop-y0)/hgt,0,1.1); half=s*(.03+.42*t2**.95)*(.5+.6*((t2*tiers)%1))
        e=np.clip((half+jag-np.abs(xx-cx))/1.4,0,1)*(yy-droop>=y0)
        body=e*(.72+.28*r.random()); mask[ya:yb,xa:xb]=np.maximum(mask[ya:yb,xa:xb],body)
    ground=np.clip((Y-line[None,:]*H)/3,0,1); m=np.maximum(mask,ground)
    fade=1-np.clip((y-(line[None,:]-.005))/mist,0,1)**.7*.97
    a=np.clip(m*fade*alpha*(.80+.45*(wash-.45)+.15*(paper-.5)),0,1)[...,None]; img=img*(1-a)+c(col)*a
def mist(at,thick,amt):
    global img
    n=fbm(W,H,W*.3,4,.22); a=np.exp(-((y-at)/thick)**2)*(.45+.9*n)*amt; a=np.clip(a,0,.96)[...,None]
    img=img*(1-a)+c('fbeedd')*a
S=1 if not tall else .84
layer(ridge(.44,.20*S,W*.42,.65),'9fb6c4',.20,.85)
layer(ridge(.51,.20*S,W*.34,.6),'7f9fb2',.20,.9)
mist(.53,.045,.8)
layer(ridge(.575,.16*S,W*.28,.5),'5d8496',.15,.95)
mist(.60,.04,.85)
f=1 if not tall else 1.75
trees(.655,.07,W*.3,.011*f,3.0,'4b7480',.10,.75)
mist(.665,.026,.8)
trees(.69,.045,W*.26,.016*f,2.2,'2f5b66',.06,.9)
# water: the scene upside down, stretched and rippled
wy=int(water*H); hgt=H-wy
rip=(fbm(W,hgt,70,4,.06)-.5); dep=np.linspace(0,1,hgt)[:,None]
src_y=wy-(np.arange(hgt)[:,None]*.92)+rip*26*(.3+dep)*H/1200; src_x=np.arange(W)[None,:]+rip*60*(.2+dep)*H/1200
ref=np.stack([map_coordinates(img[...,k],[np.clip(src_y,0,H-1),np.clip(np.broadcast_to(src_x,(hgt,W)),0,W-1)],order=1) for k in range(3)],-1)
ref=np.stack([G(ref[...,k],(2.4,5)) for k in range(3)],-1)
tint=c('7fa3ad'); k=(.24+.30*dep)[...,None]; ref=ref*(1-k)+tint*k
st=np.clip((fbm(W,hgt,90,5,.035)-.56)*5,0,1)*(.30-.1*dep); ref=ref*(1-st[...,None])+c('fff3e2')*st[...,None]
img[wy:]=ref
mist(water,.022,.95)
img=img+(paper-.5)[...,None]*.035+grain[...,None]*.012+(wash-.5)[...,None]*.03
Image.fromarray((np.clip(img,0,1)*255).astype('uint8')).save(out+'-back.png')
# the near shore, on its own layer
img=np.zeros((H,W,3)); keep=np.zeros((H,W))
def near(side,n,size):
    global keep
    for _ in range(n):
        u=r.random()**1.25; px=u*(.27 if not tall else .30); px=px if side<0 else 1-px
        s=size*W*(1.15-u*.75)*(.75+r.random()*.5); hh=s*(2.7+r.random()*.7); cx=px*W; gy=H*(1.03-.10*(1-u)+.03*r.random())
        y0=gy-hh; ya,yb,xa,xb=max(int(y0),0),H,max(int(cx-s),0),min(int(cx+s),W)
        if xb<=xa or ya>=yb: continue
        yy,xx=np.mgrid[ya:yb,xa:xb]; ax=np.abs(xx-cx); tiers=13+int(r.random()*5)
        t=np.clip((yy-ax*.22-y0)/hh,0,1.05); half=s*(.02+.50*t**.95)*(.40+.72*((t*tiers+.12*np.sin(xx*.05+cx))%1))
        e=np.clip((half+soft[ya:yb,xa:xb]*s*.045-ax)/2.2,0,1)*(yy-ax*.22>=y0)*(.86+.14*r.random()); trunk=(ax<s*.018)*(yy>y0+hh*.04)
        keep[ya:yb,xa:xb]=np.maximum(keep[ya:yb,xa:xb],np.maximum(e,trunk*.9))
near(-1,9,.085 if not tall else .17); near(1,11,.085 if not tall else .17)
bank=(1.0-.085*np.abs(2*x[0]-1)**2.2-.02*fbm(W,8,W*.12,5)[4]); keep=np.maximum(keep,np.clip((Y-bank[None,:]*H)/4,0,1))
shade=.5+.5*fbm(W,H,60,5); col=c('12343d')*(1-shade[...,None]*.5)+c('2c6063')*(shade[...,None]*.5); col=col+(paper-.5)[...,None]*.05
a=np.clip(keep*(.90+.2*(wash-.5)),0,1)
Image.fromarray((np.dstack([np.clip(col,0,1),a])*255).astype('uint8')).save(out+'-front.png')
