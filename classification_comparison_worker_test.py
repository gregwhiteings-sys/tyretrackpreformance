"""Exercise real count worker; simulated OAK result tensors, real review persistence."""
import os,sys,types,tempfile,time
from pathlib import Path
os.environ['QT_QPA_PLATFORM']='offscreen'
import numpy as np
from PyQt5.QtCore import QCoreApplication
stub=types.ModuleType('ultralytics');stub.YOLO=object;sys.modules['ultralytics']=stub
import TyreTrack_Production_Monitor as m
import oak_rvc2
import candidate_trial
from test_resources import DatabaseTemporaryDirectory
real_trial=candidate_trial.Trial
class CandidateFixture:
 def __init__(self,path):pass
 def predict(self,image):return '4x4',.95
candidate_trial.Trial=lambda root,model,on_status:real_trial(root,model,on_status,predictor_factory=CandidateFixture)
from belt_width_assist import BeltSettings,BeltWidthAssist
app=QCoreApplication.instance() or QCoreApplication([])
class Tensor:
 def __init__(self,value):self.value=np.asarray(value)
 def cpu(self):return self
 def numpy(self):return self.value
 def int(self):return self
 def tolist(self):return self.value.tolist()
class Tracker:
 names={0:'passenger',1:'4x4'}
 def track_oak(self,frame,raw,*args):
  box,cls=raw;b=types.SimpleNamespace(xyxy=Tensor([box]),id=Tensor([1]),conf=Tensor([.9]),cls=Tensor([cls]))
  return types.SimpleNamespace(boxes=b)
oak_rvc2.OakTracker=Tracker
ys=list(range(310,110,-4));statuses=[];counts=[]
class Source:
 def __init__(self,*a,**k):self.index=0;self.last_read_frame_at=time.monotonic();self.recording_path='sample_recording.mp4'
 def read(self):
  if self.index==len(ys):worker.running=False;return False,None,None
  cy=ys[self.index];left,right=worker.belt_assist.edges(cy,640,360);bw=(right-left)*.76;cx=(left+right)/2
  self.last_read_neural_output=((cx-bw/2,cy-bw*.35,cx+bw/2,cy+bw*.35),0 if self.index%5 in [0,1,3] else 1)
  self.index+=1;image=np.zeros((360,640,3),np.uint8);image[::2]=230
  return True,image,self.index
 def release(self):pass
m.OakSource=Source;m.oak_in_operating_hours=lambda:True;m.log_count=lambda *a:counts.append(a)
with DatabaseTemporaryDirectory() as tmp:
 m.DATA=Path(tmp);m.DB=m.DATA/'counts.db';m.init_db();m.set_state('candidate_observe_enabled','1');m.set_state('three_class_size_trial','0')
 import hashlib
 original_db=hashlib.sha256(m.DB.read_bytes()).hexdigest()
 worker=m.CounterWorker('oak','','Bottom to Top',.35,.5)
 worker.belt_assist=BeltWidthAssist(BeltSettings(observe_only=True));worker.status.connect(statuses.append);worker.run()
 assert not any(s.startswith('ERROR') for s in statuses),statuses
 assert len(counts)==1 and worker.session_count==1,(counts,statuses)
 assert worker.audit.rows()==[], 'Live tyre crops must not be saved'
 assert worker.candidate_trial is None, 'Retired classifier must not start'
 assert not worker.live_comparison_enabled
 assert not list(m.DATA.rglob('*.jpg')), 'Per-tyre snapshots must not be saved'
 assert hashlib.sha256(m.DB.read_bytes()).hexdigest()==original_db
 # Even a stale setting or direct old hook cannot restart candidate inference.
 worker.candidate_observe_enabled=True
 worker.record_candidate_trial(dict(scope='production',candidate_observe_requested=True),np.ones((80,120,3),np.uint8))
 assert worker.candidate_trial is None
 print('PASS real OAK count worker: original count retained, persisted trial ON ignored, no candidate inference or per-tyre snapshots')
