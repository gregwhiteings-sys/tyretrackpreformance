"""Real compiled graph plus bounded asynchronous inference and exact preprocessing contract."""
from pathlib import Path
from types import SimpleNamespace
import numpy as np
import depthai as dai
from oak_size_classifier import Client,prepare,validate,NAMES
from oak_rvc2 import build_pipeline
assert hasattr(dai.DataInputQueue,'send'), 'Use the real DepthAI v2 input-queue API'
ROOT=Path(__file__).resolve().parent
validate(dai,ROOT/'rvc2_models/size_classifier/classifier.blob')
p=build_pipeline(dai,ROOT/'rvc2_models',recording=True,foreign_enabled=True,size_classifier=True)
networks=[n for n in p.getAllNodes() if isinstance(n,dai.node.NeuralNetwork)]
assert len(networks)==3
assert sum(dai.OpenVINO.Blob(str(ROOT/n)).numShaves for n in ['tyre_detector_oak.blob','rvc2_models/foreign/foreign_object.blob','rvc2_models/size_classifier/classifier.blob'])==14
p.serializeToJson()
class Send:
 def __init__(self):self.items=[];self.allowed=True
 def send(self,p):
  if not self.allowed:raise RuntimeError('Device disconnected')
  self.items.append(p)
class Receive:
 def __init__(self):self.items=[]
 def tryGet(self):return self.items.pop(0) if self.items else None
class Packet:
 def __init__(self,seq,data):self.seq=seq;self.data=data
 def getSequenceNum(self):return self.seq
 def getLayerFp16(self,name):assert name=='logits';return self.data
clock=[0.];send=Send();recv=Receive();c=Client(dai,send,recv,lambda:clock[0])
frame=np.zeros((360,640,3),np.uint8);frame[:,:,2]=255
box=[260,140,420,256];edges=lambda *args:(200,450)
a=prepare(frame,box,250).reshape(3,224,224);assert a.dtype==np.uint8 and a[0].max()==255 and a[1].max()==0 and a[2].max()==0
assert c.observe(42,frame,box,[(42,box)],edges,True)
assert not c.observe(43,frame,box,[(43,box)],edges,True), 'only one request in flight'
recv.items=[Packet(999,[0,0,8]),Packet(1,[0,8,0])];c.poll()
assert c.decision(42)['final_class']=='passenger', 'single reply must not commit SUV'
clock[0]=.3;assert c.observe(42,frame,box,[(42,box)],edges,True)
recv.items=[Packet(2,[0,8,0])];c.poll();assert c.decision(42)['final_class']=='standard_suv'
assert c.decision(43)['final_class']=='passenger','never attach result to another track'
clock[0]=.6;assert not c.observe(42,frame,box,[(42,box)],edges,True),'two results freeze further requests'
# Malformed replies consume an attempt but never a vote; retries stay capped at three.
for attempt in range(3):
 clock[0]+=.3;assert c.observe(99,frame,box,[(99,box)],edges,True)
 seq=c.sequence;recv.items=[Packet(seq,[0,float('nan'),0])];c.poll();assert 'Invalid' in c.error
clock[0]+=.3;assert not c.observe(99,frame,box,[(99,box)],edges,True),'three-attempt cap'
assert not c.observe(55,frame,box,[(55,box),(56,box)],edges,True),'reject overlap'
assert not c.observe(55,frame,box,[(55,box)],edges,False)
clock[0]+=.3;assert c.observe(55,frame,box,[(55,box)],edges,True)
clock[0]+=2.;assert c.decision(55)['final_class']=='passenger';assert c.pending is None
recv.items=[Packet(c.sequence,[0,0,9])];assert c.decision(55)['final_class']=='passenger','late reply must not resurrect timeout'
c.freeze(55,c.decision(55));clock[0]+=.3
assert not c.observe(55,frame,box,[(55,box)],edges,True),'committed Passenger must stay frozen'
assert c.decision(55)['final_class']=='passenger'
c.reset();assert not c.states and c.pending is None
send.allowed=False;assert not c.observe(80,frame,box,[(80,box)],edges,True);assert c.pending is None
print('PASS real 3-NN RVC2 graph (14 SHAVEs), U8 RGB preprocessing, bounded nonblocking queue, stale/late replies, two-result votes, overlaps, timeout and Passenger fallback')
