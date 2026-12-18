"""Outbound-only, opt-in summaries and safe dashboard stills; no remote controls."""
import json,os,threading,time,urllib.request
from pathlib import Path
from datetime import date,timezone,timedelta
import tyre_weight
ORIGIN='https://tyretrack-production-live.astute-loom-2153.chatgpt.site'
URL=ORIGIN+'/api/snapshot'

def validate_config(value):
    if value.get('schema')!=1 or value.get('url')!=URL:raise ValueError('Choose the connection file downloaded from your TyreTrack web dashboard')
    token=value.get('token','')
    if not isinstance(token,str) or not 32<=len(token)<=256 or any(c.isspace() for c in token):raise ValueError('Invalid connection file')
    return dict(schema=1,url=URL,token=token,enabled=bool(value.get('enabled',False)),snapshot_enabled=bool(value.get('snapshot_enabled',False)))

def public_oee(record,now):
    if not isinstance(record,dict):return None
    day=record.get('day')
    try:d=date.fromisoformat(day)
    except (TypeError,ValueError):return None
    if d.weekday()>=5 or d>now.date():return None
    metrics=('oee','availability','performance','quality')
    if all(isinstance(record.get(k),(int,float)) and record[k]>=0 for k in metrics):
        result={'day':day,'state':'complete'}
        result.update({k:float(record[k]) for k in metrics})
        for source,target in (('running_hours','running_hours'),('planned_hours','planned_hours'),
                              ('tyres','tyres'),('estimated_tonnes','estimated_tonnes'),
                              ('out_of_shift_tyres','out_of_shift_tyres')):
            value=record.get(source)
            if isinstance(value,(int,float)) and value>=0:result[target]=float(value)
        return result
    status=str(record.get('status','')).lower()
    if 'previous checked meter' in status:reason='opening_reading'
    elif 'meter reading' in status:reason='meter_reading'
    elif 'check meter readings' in status:reason='invalid_readings'
    elif 'planned break' in status or 'fully covered by breaks' in status:reason='planned_breaks'
    elif 'planned overtime' in status:reason='planned_overtime'
    elif 'ideal tonnes/hour' in status:reason='ideal_throughput'
    elif 'zero running hours' in status or 'divided by zero' in status:reason='zero_runtime'
    elif 'no tyres recorded' in status:reason='no_recorded_tyres'
    else:reason='unavailable'
    return {'day':day,'state':'pending','reason':reason}


def build_snapshot(live,cache,now,camera_connected=False,target=0,test_mode=False):
    if test_mode or not live or not cache:return None
    if live['day']!=now.date().isoformat() or live['hour']!=now.hour:return None
    if cache['metrics']['day_start'].date()!=now.date():return None
    v=tyre_weight.totals(live['types'],default_passenger=True);metrics=cache['metrics'];slots,best,_=cache['hourly']
    if slots:
        shift_start=slots[0]['start'];shift_end=shift_start.replace(hour=17,minute=5,second=0,microsecond=0)
        elapsed_seconds=max(0.0,min((now-shift_start).total_seconds(),(shift_end-shift_start).total_seconds()))
        elapsed_hours=max(elapsed_seconds/3600.0,1.0/60.0)
        cutoff=shift_start+timedelta(seconds=elapsed_seconds)
        produced=sum(s['count'] for s in slots if s['start']<cutoff)
        average_hour=produced/elapsed_hours if elapsed_seconds>0 else 0.0
    else:
        average_hour=0.0
    projections={}
    for period in ('day','week','month'):
        item=cache.get('production_projections',{}).get(period)
        if not item:continue
        # Send public numeric summaries only, never arbitrary cached fields.
        try:
            from datetime import datetime
            as_of=datetime.fromisoformat(item['as_of'])
            if as_of.astimezone(now.tzinfo).date()!=now.date() or not 0<=(now-as_of).total_seconds()<=180:continue
            projections[period]=dict(ready=bool(item['ready']),as_of=item['as_of'],
                tyres=item['projected_tyres'],tonnes=item['projected_tonnes'],
                observed_hours=item['observed_hours'],unknown=item['unknown'])
        except (KeyError,ValueError,TypeError):continue
    health=None
    sample=cache.get('public_health')
    if sample:
        try:
            from datetime import datetime
            if 0<=(now-datetime.fromisoformat(sample['at'])).total_seconds()<=30:
                health={k:sample.get(k) for k in ('at','camera','preview_age','ai_age','recording','processing_fps','app_cpu','free_gb')}
        except (KeyError,ValueError,TypeError):pass
    activity=[]
    for slot in cache.get('activity',[])[:13]:
        if slot.get('start','')[:10]==now.date().isoformat():
            activity.append({k:slot[k] for k in ('start','end','count','state')})
    def weight_fields(record):
        # A missing estimate is unknown, never reconstructed from a mixed count.
        kg=record.get('estimated_kg')
        return dict(estimated_kg=kg) if isinstance(kg,(int,float)) and kg>=0 else {}
    hours=[dict(label=item['start'].strftime('%H:%M'),count=item['count'],
                current=item['start']<=now<item['end'],future=item['start']>now,
                **weight_fields(item)) for item in slots]
    days=[dict(label=item['date'].strftime('%a %d %b'),count=item['count'],
               current=item['current'],future=item['date']>now.date(),
               **weight_fields(item)) for item in cache['weekdays']]
    weeks=[dict(label='Week '+str(index+1)+' · '+item['start'].strftime('%d %b')+'–'+
                (item['end']-timedelta(days=1)).strftime('%d %b'),
                start=item['start'].date().isoformat(),end=item['end'].date().isoformat(),
                count=item['count'],current=item['current'],future=item.get('future',False),
                **weight_fields(item)) for index,item in enumerate(cache.get('month_weeks',[]))]
    result=dict(schema=1,reporting_revision=2,health=health,activity=activity,captured_at=now.astimezone(timezone.utc).isoformat(timespec='milliseconds').replace('+00:00','Z'),
        today=live['daily'],this_hour=live['current_hour'],best_hour=best['count'] if best else 0,best_day=cache['best'][1],all_time=live['all_time'],
        passenger=v['counts']['passenger'],suv=v['counts']['4x4']+v['counts'].get('standard_suv',0)+v['counts'].get('heavy_4x4',0),truck=v['counts']['truck'],unclassified=0,estimated_kg=v['total_kg'],epu=v['total_epu'],
        flow=metrics['flow_per_minute'],average_hour=average_hour,
        production_status=metrics['no_count_status'],camera_connected=bool(camera_connected),projections=projections,
        hours=hours,days=days,weeks=weeks)
    oee=public_oee(cache.get('shredder_oee'),now)
    if oee is not None:result['shredder_oee']=oee
    return result


class Publisher:
    def __init__(self,path,opener=None,clock=time.monotonic):
        self.path=Path(path);self.clock=clock;self.opener=opener or urllib.request.urlopen;self.config=None
        self.status='Sharing off';self.last_attempt=-1e9;self.lock=threading.Lock();self.thread=None
        try:self.config=validate_config(json.loads(self.path.read_text(encoding='utf-8')))
        except (OSError,ValueError,TypeError):pass
    def import_file(self,path):
        config=validate_config(json.loads(Path(path).read_text(encoding='utf-8')));config['enabled']=False
        self.config=config;self.save();self.status='Connection loaded; enable sharing'
    def save(self):
        self.path.parent.mkdir(parents=True,exist_ok=True);tmp=self.path.with_suffix('.tmp')
        tmp.write_text(json.dumps(self.config),encoding='utf-8');os.chmod(tmp,0o600);os.replace(tmp,self.path)
    def enable(self,enabled):
        if not self.config:raise ValueError('Load the web connection file first')
        self.config['enabled']=bool(enabled);self.save();self.status='Waiting for production statistics' if enabled else 'Sharing off'
    def request(self,data):
        if not data or not self.config or not self.config['enabled']:return False
        with self.lock:
            if self.thread is not None and self.thread.is_alive():return False
            if self.clock()-self.last_attempt<10:return False
            self.last_attempt=self.clock();config=dict(self.config);body=json.dumps(data,allow_nan=False).encode()
            def send():
                try:
                    req=urllib.request.Request(config['url'],data=body,headers={'Authorization':'Bearer '+config['token'],'Content-Type':'application/json','Accept':'application/json','User-Agent':'TyreTrack-Publisher/1.0'},method='POST')
                    with self.opener(req,timeout=4) as response:
                        if response.status!=200:raise OSError('Upload failed')
                    self.status='Last update sent successfully'
                except Exception:self.status='Update failed; automatic retry (counting continues)'
            self.thread=threading.Thread(target=send,name='TyreTrack web statistics',daemon=True);self.thread.start();return True


def operator_image(full_image,rectangles):
    """Allow-list pixels from operator widgets; never publish admin settings."""
    from PyQt5.QtCore import QRect,QPoint
    from PyQt5.QtGui import QImage,QPainter,QColor,QFont
    result=QImage(full_image.size(),QImage.Format_RGB32)
    ratio=full_image.devicePixelRatio();result.setDevicePixelRatio(ratio);result.fill(QColor('#07111e'))
    painter=QPainter(result)
    for rect in rectangles:
        source=QRect(round(rect.x()*ratio),round(rect.y()*ratio),round(rect.width()*ratio),round(rect.height()*ratio)).intersected(full_image.rect())
        if not source.isEmpty():
            part=full_image.copy(source);part.setDevicePixelRatio(ratio)
            painter.drawImage(QPoint(rect.x(),rect.y()),part)
    painter.setPen(QColor('#6ee3d5'));painter.setFont(QFont('Segoe UI',17,QFont.Bold))
    painter.drawText(16,32,'TYRETRACK  |  OPERATOR DASHBOARD')
    painter.end();return result


class ImagePublisher:
    def __init__(self,publisher,clock=time.monotonic):
        self.publisher=publisher;self.clock=clock;self.last_attempt=-1e9;self.thread=None;self.lock=threading.Lock();self.status='Dashboard snapshot sharing off'
    def request(self,image,captured_at):
        config=self.publisher.config
        if not config or not config['enabled'] or not config.get('snapshot_enabled'):return False
        with self.lock:
            if self.thread is not None and self.thread.is_alive():return False
            if self.clock()-self.last_attempt<30:return False
            self.last_attempt=self.clock();config=dict(config);copy=image.copy()
            def send():
                try:
                    from PyQt5.QtCore import QBuffer,QIODevice,Qt
                    frame=copy.scaled(1280,960,Qt.KeepAspectRatio,Qt.SmoothTransformation)
                    buffer=QBuffer();buffer.open(QIODevice.WriteOnly)
                    if not frame.save(buffer,'JPEG',65):raise OSError('JPEG encoding failed')
                    body=bytes(buffer.data());buffer.close()
                    if len(body)>512*1024:raise OSError('Image too large')
                    # Sharing can be disabled while encoding; do not start a new upload.
                    current=self.publisher.config
                    if not current or not current['enabled'] or not current.get('snapshot_enabled'):return
                    req=urllib.request.Request(ORIGIN+'/api/dashboard-image',data=body,headers={'Authorization':'Bearer '+config['token'],'Content-Type':'image/jpeg','X-Captured-At':captured_at,'User-Agent':'TyreTrack-Publisher/1.0'},method='POST')
                    with self.publisher.opener(req,timeout=4) as response:
                        if response.status!=200:raise OSError('Upload failed')
                    self.status='Dashboard snapshot sent successfully'
                except Exception:self.status='Snapshot update failed; automatic retry (counting continues)'
            self.thread=threading.Thread(target=send,name='TyreTrack web JPEG',daemon=True);self.thread.start();return True
