import os,tempfile,sqlite3,time
os.environ['QT_QPA_PLATFORM']='offscreen'
from pathlib import Path
from contextlib import closing
from PyQt5.QtCore import QTimer,QDate,QTime
from PyQt5.QtWidgets import QApplication,QDialog,QDateEdit,QDoubleSpinBox,QCheckBox,QPushButton,QWidget,QVBoxLayout,QLabel,QLineEdit,QFileDialog,QListWidget,QSpinBox,QTableWidget,QTimeEdit
from machine_hours_ui import HoursPanel,open_hours
from machine_hours import HoursStore
app=QApplication.instance() or QApplication([])
host=QWidget();layout=QVBoxLayout(host);panel=HoursPanel(lambda:None);layout.addWidget(panel);host.resize(720,panel.height());host.show()
assert not panel.findChildren(QDoubleSpinBox) and not panel.findChildren(QLineEdit)
assert panel.button.text()=='History / OEE settings'
panel.show_result({'day':'2026-11-26','hours':9.7,'tyres':970,'rate':100,'tonnes_rate':1.2,'month_tonnes_rate':1.35,'unknown_weight':1,'month_unknown_weight':2,'status':'Recorded tyres / actual running hours'})
assert panel.values['hours'].text()=='9.7 h' and panel.values['rate'].text()=='100.0'
assert panel.values['tonnes_rate'].text()=='1.20 t/h' and panel.values['month_tonnes_rate'].text()=='1.35 t/h'
assert 'Passenger weight default' in panel.note.text()
for width in [640,720,880]:
 host.resize(width,panel.height())
 for _ in range(5):app.processEvents()
 for label in panel.findChildren(QLabel):
  at=label.mapTo(panel,label.rect().topLeft());assert at.x()>=0 and at.x()+label.width()<=panel.width()
  assert at.y()>=0 and at.y()+label.height()<=panel.height(),(width,label.text(),at.y(),label.height())
panel.show_result({'status':'Reading pending'});assert all(v.text()=='—' for v in panel.values.values())
host.close()
with tempfile.TemporaryDirectory() as tmp:
 root=Path(tmp);db=root/'counts.db';store=HoursStore(root/'hours')
 with closing(sqlite3.connect(db)) as c:
  c.execute('CREATE TABLE counts(ts TEXT,source TEXT,metric_utc REAL,tyre_type TEXT)');c.execute("INSERT INTO counts VALUES('2026-11-26T08:00:00+10:00','oak',NULL,'passenger')");c.commit()
 state={'phase':0,'error':None};deadline=time.monotonic()+15
 def step():
  dialog=app.activeModalWidget()
  try:
   assert time.monotonic()<deadline,'Entry dialog timed out'
   if not isinstance(dialog,QDialog):QTimer.singleShot(30,step);return
   date=dialog.findChild(QDateEdit);value=dialog.findChild(QDoubleSpinBox,'closingMeter');check=dialog.findChild(QCheckBox,'checkedReading')
   if state['phase']==0:
    date.setDate(QDate(2026,11,25));value.setValue(1000.0);check.setChecked(True)
    next(b for b in dialog.findChildren(QPushButton) if b.text()=='Save shift reading').click();state['phase']=1
   elif state['phase']==1:
    assert store.rows()[0]['meter']==1000.0
    date.setDate(QDate(2026,11,26));value.setValue(1009.7);check.setChecked(True)
    next(b for b in dialog.findChildren(QPushButton) if b.text()=='Save shift reading').click();state['phase']=2
   else:
    assert len(store.rows())==2 and store.rows()[0]['checked']==1
    with closing(sqlite3.connect(db)) as c:assert c.execute('SELECT count(*) FROM counts').fetchone()[0]==1
    dialog.accept();return
   QTimer.singleShot(30,step)
  except Exception as exc:
   state['error']=exc
   if isinstance(dialog,QDialog):dialog.reject()
 QTimer.singleShot(30,step);open_hours(None,store.root,db,'oak',allow_edit=True);assert state['error'] is None,state['error'];assert state['phase']==2
print('PASS read-only summary at 3 widths, pending-state clearing and advanced entry without production writes')
import sys,types
stub=types.ModuleType('ultralytics');stub.YOLO=object;sys.modules['ultralytics']=stub
import TyreTrack_Production_Monitor as m
from test_resources import DatabaseTemporaryDirectory
from hourly_dashboard import BRISBANE
from datetime import datetime
m.Main.tick=lambda self:None
m.Main._confirm_admin_pin=lambda *args:True
with DatabaseTemporaryDirectory() as tmp:
    root=Path(tmp);m.DATA=root/'data';m.DATA.mkdir();m.DB=m.DATA/'counts.db';m.REPORTS=root/'reports';m.REPORTS.mkdir();m.init_db()
    clock=datetime(2026,11,26,18,tzinfo=BRISBANE)
    m.brisbane_now=lambda:clock
    data=HoursStore(m.DATA/'machine_hours');data.save('2026-11-25',1000,now=clock);data.save('2026-11-26',1009.7,now=clock)
    data.save_oee_settings(.01,30)
    # Core reader uses its own clock. All fixture dates are completed shifts.
    with closing(sqlite3.connect(m.DB)) as c:
        c.execute('INSERT INTO counts(ts,source,track_id,confidence,tyre_type,class_confidence,metric_utc) VALUES(?,?,?,?,?,?,?)',
            ('2026-11-26T05:00:00+10:00',m.OAK_NAME,1,.9,'passenger',.9,datetime(2026,11,26,5,tzinfo=BRISBANE).timestamp()));c.commit()
    w=m.Main();w.clock.stop();w.refresh_comparison_dashboard();deadline=time.monotonic()+10
    while w.machine_hours_panel.values['hours'].text()!='9.7 h' and time.monotonic()<deadline:
        app.processEvents();time.sleep(.01)
    assert w.machine_hours_panel.values['hours'].text()=='9.7 h'
    assert w.machine_hours_panel.values['tyres'].text()=='1'
    w.resize(1280,720);w.show();app.processEvents()
    card=w.shift_close_card
    assert card.isVisible() and '2026-11-26' in card.heading.text()
    assert card.values['oee'].text()=='—' and 'scheduled breaks' in card.oee_status.text()
    card.show_result(dict(shift_entry={'day':'2026-11-26','state':'missing'},
        feed_oee=dict(day='2026-11-26',oee=.685,availability=.796,performance=.86,quality=1.,
                      feed_minutes=573.14,no_feed_minutes=146.86,unknown_minutes=0.,ideal=6.,live=True,
                      start='2026-11-26T05:00:00+10:00',elapsed_minutes=720,
                      first_tyre_at='2026-11-26T06:00:00+10:00',opening_no_feed_minutes=60)))
    assert card.values['oee'].text()=='68.5%' and 'assumed 100%' in card.oee_status.text()
    assert 'First tyre counted 06:00' in card.oee_status.text() and 'No feed before first tyre: 60 min' in card.oee_status.text()
    assert 'not belt availability' in card.values['availability'].toolTip()
    assert 'Not entered' in card.meter_status.text() and 'Live estimate' in card.oee_status.text()
    card.show_result({'shift_entry': {'day':'2026-11-26','state':'saved','meter':1009.7}})
    import machine_hours_ui as ui
    from machine_hours import latest
    ui.brisbane_now=lambda:clock
    image=root/'quick.jpg';image.write_bytes(b'test image')
    real_picker=QFileDialog.getOpenFileName;QFileDialog.getOpenFileName=lambda *args:(str(image),'')
    state={'error':None,'opened':False}
    def quick_save():
        dialog=app.activeModalWidget()
        try:
            assert isinstance(dialog,QDialog)
            date=dialog.findChild(QDateEdit,'quickShiftDate');value=dialog.findChild(QLineEdit,'quickShiftValue')
            save=dialog.findChild(QPushButton,'quickConfirmReading')
            assert date.date()==QDate(2026,11,26) and value.text()=='1009.7'
            date.setDate(QDate(2026,11,24));assert not value.text()
            save.click();assert not any(r['day']=='2026-11-24' for r in data.rows())
            dialog.findChild(QPushButton,'quickAttachPhoto').click()
            date.setDate(QDate(2026,11,23))
            assert not dialog.findChild(QPushButton,'quickSavePhoto').isEnabled()
            dialog.findChild(QPushButton,'quickAttachPhoto').click()
            dialog.findChild(QPushButton,'quickSavePhoto').click()
            assert data.documents('2026-11-23') and not data.rows()[-1]['checked']
            value.setText('999,0');save.click()
            assert data.rows()[-1]['meter']==999.0 and data.rows()[-1]['checked']
            def save_overtime():
                modal=app.activeModalWidget()
                try:
                    assert modal is not dialog and 'advanced shift options' in modal.windowTitle()
                    assert modal.findChild(QDateEdit).date()==QDate(2026,11,23)
                    next(box for box in modal.findChildren(QCheckBox) if 'planned production' in box.text()).setChecked(True)
                    modal.findChild(QSpinBox).setValue(120)
                    modal.findChild(QCheckBox,'checkedReading').setChecked(True)
                    next(b for b in modal.findChildren(QPushButton) if b.text()=='Save shift reading').click()
                except Exception as exc:state['error']=exc
                finally:
                    if modal is not None and modal is not dialog:modal.accept()
            QTimer.singleShot(40,save_overtime)
            dialog.findChild(QPushButton,'quickShiftAdvanced').click()
            assert data.rows()[-1]['planned_minutes']==120 and data.rows()[-1]['meter']==999.0
            state['opened']=True
        except Exception as exc:state['error']=exc
        finally:
            if isinstance(dialog,QDialog):dialog.accept()
    m.Main._confirm_admin_pin=lambda *args:False
    card.button.click();assert app.activeModalWidget() is None
    m.Main._confirm_admin_pin=lambda *args:True
    QTimer.singleShot(40,quick_save);card.button.click()
    QFileDialog.getOpenFileName=real_picker
    assert state['error'] is None,state['error']
    assert state['opened']
    before_history=data.rows()
    def read_history():
        modal=app.activeModalWidget()
        try:
            assert 'history and OEE settings' in modal.windowTitle()
            assert not modal.findChildren(QDoubleSpinBox) and not modal.findChildren(QDateEdit)
            assert not any('Save shift reading' in b.text() for b in modal.findChildren(QPushButton))
            assert any(b.text()=='OEE Settings' for b in modal.findChildren(QPushButton))
            table=modal.findChild(QTableWidget)
            assert table.rowCount()==3
            table.selectRow(2)
            assert modal.findChild(QListWidget).count()==1
        except Exception as exc:state['error']=exc
        finally:
            if modal is not None:modal.accept()
    w.shredder_hours_shortcut.click();app.processEvents()
    assert w.machine_hours_panel.isVisible() and not w.machine_hours_panel.findChildren(QLineEdit)
    QTimer.singleShot(40,read_history)
    w.machine_hours_panel.button.click()
    assert state['error'] is None,state['error']
    assert data.rows()==before_history
    with closing(sqlite3.connect(m.DB)) as c:assert c.execute('SELECT count(*) FROM counts').fetchone()[0]==1
    # Saturday's reading remains separate from the weekday OEE shown on the card.
    data.save('2026-11-27',1010.7,now=datetime(2026,11,27,18,tzinfo=BRISBANE))
    saturday=datetime(2026,11,28,18,tzinfo=BRISBANE)
    data.save('2026-11-28',1011.7,now=saturday)
    report=latest(m.DATA/'machine_hours',m.DB,m.OAK_NAME,saturday)
    assert report['shift_entry']['state']=='saved' and report['shift_entry']['day']=='2026-11-28'
    assert report['dashboard_oee']['day']=='2026-11-27' and 'camera coverage' in report['dashboard_oee']['status']
    card.show_result(report);assert all(value.text()=='—' for value in card.values.values())
    settings=w.shift_close_card.findChild(QPushButton,'dashboardOeeSettings')
    assert settings is not None
    m.Main._confirm_admin_pin=lambda *args:False
    settings.click();assert app.activeModalWidget() is None
    m.Main._confirm_admin_pin=lambda *args:True
    state['settings']=False
    def save_oee():
        modal=app.activeModalWidget()
        try:
            assert modal.windowTitle()=='Shredder OEE settings'
            clock=modal.findChild(QTimeEdit,'oeeRegularFinish')
            assert clock.time()==QTime(17,0)
            clock.setTime(QTime(17,10))
            modal.findChild(QDoubleSpinBox,'oeeIdealThroughput').setValue(6)
            modal.findChild(QSpinBox,'oeePlannedBreaks').setValue(0)
            next(b for b in modal.findChildren(QPushButton) if b.text()=='Save settings').click()
            state['settings']=True
        except Exception as exc:
            state['error']=exc
            if modal is not None:modal.reject()
    QTimer.singleShot(40,save_oee);settings.click()
    assert state['error'] is None,state['error']
    assert state['settings'] and data.oee_settings()==dict(ideal_tonnes_per_hour=6,break_minutes=0,regular_shift_minutes=730)
    w.close();app.processEvents()
print('PASS dashboard quick entry and overtime, no Admin meter editor, history and photos preserved, and clean reader shutdown')

