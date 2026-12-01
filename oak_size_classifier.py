"""Bounded, asynchronous OAK classifier. No PC inference, snapshots or count writes."""
from pathlib import Path
import hashlib,time
from collections import OrderedDict
import numpy as np
from PIL import Image

SHA256='30023e66e200296759c7f0bf8e4279d89a89f9311c0da7b46075ab991137e958'
NAMES=('passenger','standard_suv','heavy_4x4')
POLICY='oak-mobilenetv2-size-three-class-pilot-v1'

def validate(dai,path):
    if hashlib.sha256(Path(path).read_bytes()).hexdigest()!=SHA256:raise ValueError('OAK size classifier integrity mismatch')
    b=dai.OpenVINO.Blob(str(path))
    ins=list(b.networkInputs.values());outs=list(b.networkOutputs.values())
    if len(ins)!=1 or list(ins[0].dims)!=[224,224,3,1] or 'U8' not in str(ins[0].dataType):raise ValueError('Unexpected classifier input')
    if len(outs)!=1 or list(outs[0].dims)!=[3,1]:raise ValueError('Unexpected classifier output')
    if b.numShaves!=2 or b.numSlices!=2:raise ValueError('Unexpected classifier resource allocation')

def add_pipeline(dai,p,path):
    validate(dai,path)
    feed=p.create(dai.node.XLinkIn);feed.setStreamName('size_classifier_in');feed.setMaxDataSize(224*224*3+1024)
    nn=p.create(dai.node.NeuralNetwork);nn.setBlobPath(str(path));nn.setNumInferenceThreads(1)
    nn.input.setBlocking(False);nn.input.setQueueSize(1);feed.out.link(nn.input)
    out=p.create(dai.node.XLinkOut);out.setStreamName('size_classifier_out')
    out.input.setBlocking(False);out.input.setQueueSize(1);nn.out.link(out.input)

def prepare(frame,box,belt_pixels):
    if not np.isfinite(belt_pixels) or belt_pixels<=0:raise ValueError('Invalid calibrated belt width')
    # Match dataset's two-stage PIL resize, RGB order and black out-of-frame pad.
    x1,y1,x2,y2=map(float,box);h,w=frame.shape[:2]
    scale=640/w
    rgb=Image.fromarray(frame[:,:,::-1]).resize((640,360),Image.Resampling.BILINEAR)
    cx=(x1+x2)/2*scale;cy=(y1+y2)/2*360/h
    side=round(1.25*belt_pixels*scale);left=round(cx-side/2);top=round(cy-side/2)
    im=rgb.crop((left,top,left+side,top+side)).resize((320,320),Image.Resampling.LANCZOS).resize((224,224),Image.Resampling.BILINEAR)
    # RGB U8; mean/std are embedded in the compiled blob, exactly once.
    return np.ascontiguousarray(np.asarray(im).transpose(2,0,1)).reshape(-1)

class Client:
    def __init__(self,dai,send,receive,clock=time.monotonic):
        self.dai=dai;self.send=send;self.receive=receive;self.clock=clock
        self.pending=None;self.sequence=0;self.states=OrderedDict();self.error=''
    def poll(self):
        now=self.clock()
        if self.pending and now-self.pending[2]>1.5:self.pending=None;self.error='Classifier response timeout; Passenger fallback'
        for _ in range(4):
            try:packet=self.receive.tryGet()
            except Exception as exc:
                self.pending=None;self.error='Classifier unavailable; Passenger fallback: '+str(exc);return
            if packet is None:break
            if self.pending is None or packet.getSequenceNum()!=self.pending[0]:continue
            seq,ident,sent=self.pending;self.pending=None
            a=np.asarray(packet.getLayerFp16('logits'),np.float32)
            if a.shape!=(3,) or not np.isfinite(a).all():self.error='Invalid classifier output; Passenger fallback';continue
            a=np.exp(a-a.max());a/=a.sum()
            state=self.states.get(ident)
            if state is None:continue
            state['probs'].append(a.tolist());self.error=''
    def observe(self,ident,frame,box,boxes,edges,confident):
        self.poll();h,w=frame.shape[:2];x1,y1,x2,y2=map(float,box);cy=(y1+y2)/2
        if not confident or not .49<=cy/h<=.61 or x1<2 or y1<2 or x2>w-2 or y2>h-2:return False
        area=(x2-x1)*(y2-y1)
        if area<=0:return False
        for other,b in boxes:
            if other==ident:continue
            xx1,yy1,xx2,yy2=map(float,b);intersection=max(0,min(x2,xx2)-max(x1,xx1))*max(0,min(y2,yy2)-max(y1,yy1))
            if intersection/min(area,max(1,(xx2-xx1)*(yy2-yy1)))>.06:return False
        state=self.states.setdefault(ident,dict(probs=[],attempts=0,last=-1e9,first=self.clock()))
        if 'frozen' in state:return False
        self.states.move_to_end(ident)
        while len(self.states)>256:self.states.popitem(last=False)
        if self.pending is not None or state['attempts']>=3 or len(state['probs'])>=2 or self.clock()-state['last']<.25:return False
        left,right=edges(cy,w,h)
        if not (np.isfinite(left) and np.isfinite(right) and 0<=left<right<=w):return False
        data=prepare(frame,box,right-left)
        packet=self.dai.ImgFrame();packet.setType(self.dai.ImgFrame.Type.RGB888p);packet.setWidth(224);packet.setHeight(224)
        self.sequence+=1;packet.setSequenceNum(self.sequence);packet.setData(data)
        try:self.send.send(packet)
        except Exception as exc:
            self.error='Classifier submission failed; Passenger fallback: '+str(exc);return False
        self.pending=(self.sequence,ident,self.clock());state['attempts']+=1;state['last']=self.clock();return True
    def decision(self,ident):
        self.poll();state=self.states.get(ident)
        if state and 'frozen' in state:return dict(state['frozen'])
        p=np.mean(state['probs'],axis=0) if state and state['probs'] else None
        ready=bool(p is not None and len(state['probs'])>=2 and float(p.max())>=.60)
        kind=NAMES[int(p.argmax())] if ready else 'passenger'
        return dict(final_class=kind,size_candidate=kind,assisted_class=kind,classifier_ready=ready,
            size_passenger_default=not ready,classification_model=POLICY,model_sha256=SHA256,
            classifier_probabilities=p.tolist() if p is not None else None,
            evidence_observations=len(state['probs']) if state else 0,size_policy=POLICY,
            classification_is_estimate=True,diameter_mm=None,
            fallback_reason='' if ready else self.error or 'No two confident isolated OAK classifications before deadline')
    def freeze(self,ident,decision):
        state=self.states.setdefault(ident,dict(probs=[],attempts=0,last=-1e9,first=self.clock()))
        state['frozen']=dict(decision)
        if self.pending is not None and self.pending[1]==ident:self.pending=None
        while len(self.states)>256:self.states.popitem(last=False)
    def forget(self,ident):self.states.pop(ident,None)
    def reset(self):self.states.clear();self.pending=None
