"""Run existing regression fixture, then real worker with real OAK classifier client and simulated device replies."""
import three_class_size_worker_test as f
import depthai as dai
from oak_size_classifier import Client,POLICY
from test_resources import DatabaseTemporaryDirectory
from pathlib import Path
import numpy as np
class Reply:
 def __init__(self,seq,logits):self.seq=seq;self.logits=logits
 def getSequenceNum(self):return self.seq
 def getLayerFp16(self,name):return self.logits
class Queues:
 def __init__(self,kind):self.items=[];self.kind=kind
 def trySend(self,p):
  if self.kind is not None:
   a=[-4.,-4.,-4.];a[self.kind]=4.;self.items.append(Reply(p.getSequenceNum(),a))
  return True
 def tryGet(self):return self.items.pop(0) if self.items else None
class Source(f.Source):
 def __init__(self,*a,**k):
  super().__init__(*a,**k);self.clock=[0.];q=Queues(model_class)
  self.size_model=Client(dai,q,q,lambda:self.clock[0])
 def read(self):self.clock[0]+=.1;return super().read()
f.m.OakSource=Source
for model_class,expected in [(1,'standard_suv'),(0,'passenger'),(2,'heavy_4x4'),(None,'passenger')]:
 f.mm=776;f.ys=list(range(310,110,-2))
 with DatabaseTemporaryDirectory() as tmp:
  f.m.DATA=Path(tmp);f.m.DB=f.m.DATA/'counts.db';f.m.init_db();f.m.set_state('three_class_size_trial','1')
  f.counts.clear();f.statuses.clear();f.worker=f.m.CounterWorker('oak','','Bottom to Top',.35,.5)
  f.worker.belt_assist=f.BeltWidthAssist(f.BeltSettings(observe_only=True))
  f.worker.status.connect(f.statuses.append);f.worker.run()
  assert not any(x.startswith('ERROR') for x in f.statuses),f.statuses
  assert len(f.counts)==1 and f.counts[0][3]==expected,(f.counts,f.statuses)
  assert f.worker.session_count==1
  rows=f.worker.audit.rows();assert len(rows)==1
  p=rows[0]['payload'];assert p['final_class']==expected and p['original_class']=='passenger'
  assert p['observe_only_size_class']=='heavy_4x4',p
  assert p['classification_model']==POLICY and p['mode']=='oak-classifier-production-trial'
  assert p['size_passenger_default']==(model_class is None)
  assert not list(Path(tmp).rglob('*.jpg'))
print('PASS real worker uses new OAK class once per crossing; old OAK and size rule observe-only; timeout Passenger; no extra counts/snapshots')
