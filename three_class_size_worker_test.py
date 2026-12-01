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
  cy=ys[self.index];left,right=worker.belt_assist.edges(cy,640,360);bw=(right-left)*(mm if mm is not None else 780)/1180;cx=(left+right)/2
  bh=bw*.7 if mm is not None else bw*1.1
  self.last_read_neural_output=((cx-bw/2,cy-bh/2,cx+bw/2,cy+bh/2),0 if self.index%5 in [0,1,3] else 1)
  self.index+=1;image=np.zeros((360,640,3),np.uint8);image[::2]=230
  return True,image,self.index
 def release(self):pass
m.OakSource=Source;m.oak_in_operating_hours=lambda:True
real_log_count=m.log_count
def log_count(*a,**k):
 counts.append(a);real_log_count(*a,**k)
m.log_count=log_count
for mm,expected,early in [(632,'passenger',False),(724,'standard_suv',False),(776,'heavy_4x4',False),(None,'passenger',False),(632,'passenger',True)]:
 ys=[286,280,276] if early else list(range(310,110,-4))
 with DatabaseTemporaryDirectory() as tmp:
  m.DATA=Path(tmp);m.DB=m.DATA/'counts.db';m.init_db();m.set_state('three_class_size_trial','1')
  counts.clear();statuses.clear()
  worker=m.CounterWorker('oak','','Bottom to Top',.35,.5)
  worker.belt_assist=BeltWidthAssist(BeltSettings(observe_only=True))
  worker.status.connect(statuses.append);worker.run()
  assert not any(s.startswith('ERROR') for s in statuses),statuses
  assert len(counts)==1 and counts[0][3]==expected,(mm,counts,statuses)
  assert worker.session_count==1 and sum(worker.session_type_counts.values())==1
  assert counts[0][4]==0., 'Size trial must not claim calibrated class confidence'
  rows=worker.audit.rows();assert len(rows)==1,rows
  p=rows[0]['payload'];assert p['original_class']=='passenger' and p['final_class']==expected
  assert p['size_passenger_default']==(mm is None or early)
  assert p['size_policy']=='belt-size-three-class-680-760-v1'
  assert not list(m.DATA.rglob('*.jpg'))
  import sqlite3
  from contextlib import closing
  with closing(sqlite3.connect(m.DB)) as c:
   records=c.execute('SELECT tyre_type,metric_utc FROM counts').fetchall()
  assert len(records)==1 and records[0][0]==expected,records
  assert records[0][1]==__import__('datetime').datetime.fromisoformat(p['timestamp']).timestamp()
  assert worker.candidate_trial is None
print('PASS actual OAK worker: three size classes and unmeasurable passenger default, one count only, original vote in AI Review, no snapshots or extra classifier')
