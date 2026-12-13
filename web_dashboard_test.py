"""No production DB or network: summary privacy, isolation, throttling, failures."""
from pathlib import Path
from datetime import datetime,timedelta
import tempfile,threading,time,json
from unittest.mock import MagicMock
from hourly_dashboard import BRISBANE
from web_dashboard import Publisher,build_snapshot,validate_config,URL
now=datetime(2026,10,30,10,tzinfo=BRISBANE)
start=now.replace(hour=5)
live=dict(day=now.date().isoformat(),hour=10,daily=4,current_hour=2,all_time=99,types={'passenger':2,'SUV':1,'truck':1})
cache=dict(metrics=dict(day_start=start,flow_per_minute=1.2,no_count_status='RUNNING'),hourly=([dict(start=start,end=start+timedelta(hours=1),completed=True,count=2)],dict(count=2),None),best=('2026-10-29',100),weekdays=[dict(date=now.date(),count=4,current=True)],private_email='not shared',comments='not shared')
payload=build_snapshot(live,cache,now,True,100)
assert payload['estimated_kg']==77 and payload['epu']==9
assert payload['passenger']==2 and payload['suv']==1 and payload['truck']==1
assert abs(payload['average_hour']-.4)<1e-9,payload['average_hour']
assert 'private_email' not in payload and 'comments' not in payload
assert build_snapshot(live,cache,now,test_mode=True) is None
assert build_snapshot(live,cache,now+timedelta(days=1)) is None
cache['hourly']=([dict(start=start,end=start+timedelta(hours=1),completed=True,count=2),
                  dict(start=now.replace(hour=10),end=now.replace(hour=11),completed=False,count=3)],dict(count=2),None)
later=now.replace(minute=30)
assert build_snapshot(live,cache,later)['average_hour']>payload['average_hour'],'Average pace should include and change with the current hour'
with tempfile.TemporaryDirectory() as tmp:
 path=Path(tmp)/'connection.json';cfg=Path(tmp)/'import.json';cfg.write_text(json.dumps(dict(schema=1,url=URL,token='x'*48)))
 clock=[0];entered=threading.Event();release=threading.Event()
 response=MagicMock();response.__enter__.return_value.status=200
 def slow(req,timeout):
  assert req.get_header('User-agent')=='TyreTrack-Publisher/1.0'
  entered.set();assert release.wait(2);return response
 p=Publisher(path,opener=slow,clock=lambda:clock[0]);p.import_file(cfg)
 assert not p.request(payload);p.enable(True);assert p.request(payload);assert entered.wait(1)
 assert not p.request(payload),'No overlapping jobs'
 release.set();p.thread.join(2);assert p.status=='Last update sent successfully'
 assert not p.request(payload),'Ten-second limit'
 clock[0]=11;p.opener=MagicMock(side_effect=OSError('secret detail'))
 assert p.request(payload);p.thread.join(2);assert 'secret' not in p.status
 p.enable(False);clock[0]=30;assert not p.request(payload)
 restored=Publisher(path);assert not restored.config['enabled']
 for invalid in ({'schema':1,'url':'http://evil.test','token':'x'*48},{'schema':1,'url':URL,'token':'short'}):
  try:validate_config(invalid)
  except ValueError:pass
  else:raise AssertionError('Unsafe config accepted')
print('PASS: kg/EPU summary, private-field exclusion, date/test isolation, opt-in persistence, nonblocking uploads, no overlap, ten-second limit, network failure isolation and connection-file validation')

cache['production_projections']={period:dict(ready=True,as_of=now.isoformat(),projected_tyres=120,projected_tonnes=1.2,observed_hours=5,unknown=1,private_email='never share') for period in ('day','week','month')}
payload=build_snapshot(live,cache,now,True,100)
assert set(payload['projections'])=={'day','week','month'}
assert payload['projections']['month']['tyres']==120 and payload['projections']['month']['tonnes']==1.2
assert 'private_email' not in json.dumps(payload) and 'target' not in payload and 'forecast' not in payload
cache['production_projections']['day']['as_of']=(now-timedelta(minutes=4)).isoformat()
assert 'day' not in build_snapshot(live,cache,now)['projections']
cache['production_projections']['week']['as_of']=(now-timedelta(days=1)).isoformat()
assert 'week' not in build_snapshot(live,cache,now)['projections']
print('PASS three-period public projection summaries, stale/date exclusion and retired target fields')

cache['public_health']=dict(at=now.isoformat(),camera='online',preview_age=.1,ai_age=.2,processing_fps=8,app_cpu=20,free_gb=30,recording='worker active',token='never-shared',backup_path='never-shared')
cache['activity']=[dict(start=start.isoformat(),end=now.isoformat(),count=4,state='activity',comments='never-shared')]
payload=build_snapshot(live,cache,now)
assert payload['health']['processing_fps']==8 and payload['activity'][0]['count']==4
assert 'never-shared' not in json.dumps(payload)
cache['public_health']['at']=(now-timedelta(minutes=1)).isoformat()
assert build_snapshot(live,cache,now)['health'] is None
print('PASS public health/activity field whitelists and stale health exclusion')

# Class-based period weights and monthly week cards; no estimates invented for old caches.
import copy
weighted=copy.deepcopy(cache)
weighted['hourly'][0][0]['estimated_kg']=24
weighted['weekdays'][0]['estimated_kg']=77
weighted['month_weeks']=[dict(start=now.replace(day=1,hour=0),end=now.replace(day=8,hour=0),
    count=100,current=False,future=False,estimated_kg=1104,private_email='never-share')]
new=build_snapshot(live,weighted,now)
assert new['reporting_revision']==2 and new['hours'][0]['estimated_kg']==24
assert new['days'][0]['estimated_kg']==77 and new['weeks'][0]['estimated_kg']==1104
assert new['weeks'][0]['count']==100 and 'never-share' not in json.dumps(new)
assert 'estimated_kg' not in build_snapshot(live,cache,now)['hours'][0]
assert build_snapshot(live,cache,now)['weeks']==[]
assert build_snapshot(live,weighted,now,test_mode=True) is None
print('PASS period class weights, monthly weeks, legacy-cache fallback and private-field exclusion')

public_oee=dict(day='2026-10-29',oee=.663,availability=.85,performance=.78,quality=1,
    meter=6741.2,notes='private-note',running_hours=9.8,estimated_tonnes=42)
cache['public_shredder_oee']=public_oee
snapshot=build_snapshot(live,cache,now)
assert snapshot['shredder_oee']==dict(day='2026-10-29',state='complete',oee=.663,availability=.85,performance=.78,quality=1)
assert '6741.2' not in json.dumps(snapshot) and 'private-note' not in json.dumps(snapshot)
public_oee.update(oee=None,status='OEE pending — previous checked meter reading required')
assert build_snapshot(live,cache,now)['shredder_oee']==dict(day='2026-10-29',state='pending',reason='opening_reading')
public_oee.update(status='Untrusted file path')
assert build_snapshot(live,cache,now)['shredder_oee']['reason']=='unavailable'
for invalid in ('2026-11-02','2026-10-25','invalid'):
 public_oee['day']=invalid
 assert build_snapshot(live,cache,now)['shredder_oee'] is None
assert build_snapshot(live,cache,now,test_mode=True) is None
print('PASS OEE mirrors dated dashboard percentages, pending codes, privacy and date/test isolation')
