"""Real dashboard refresh must leave unchanged rich-text cards alone."""
import os,sys,time,types,cProfile,pstats
from pathlib import Path
os.environ['QT_QPA_PLATFORM']='offscreen'
stub=types.ModuleType('ultralytics');stub.YOLO=object;sys.modules['ultralytics']=stub
from PyQt5.QtWidgets import QApplication
from PyQt5.QtGui import QTextDocument
from test_resources import DatabaseTemporaryDirectory
import TyreTrack_Production_Monitor as m
app=QApplication.instance() or QApplication([])
m.Main.tick=lambda self:None;m.Main._confirm_admin_pin=lambda *a:True
with DatabaseTemporaryDirectory() as folder:
 m.DATA=Path(folder);m.DB=m.DATA/'test.db';m.init_db()
 w=m.Main();w.clock.stop();w.resize(1280,720);w.show()
 deadline=time.monotonic()+5
 while w._dashboard_cache is None and time.monotonic()<deadline:app.processEvents();time.sleep(.005)
 assert w._dashboard_cache is not None
 w._last_dashboard_snapshot=time.monotonic()
 for _ in range(10):app.processEvents()
 w.refresh_counts(use_cached=True);app.processEvents()
 before=[b.text() for b in w.dashboard_hour_blocks+w.dashboard_day_blocks+w.dashboard_week_blocks]
 profile=cProfile.Profile();profile.enable();started=time.perf_counter()
 for _ in range(50):w.refresh_counts(use_cached=True);app.processEvents()
 elapsed=(time.perf_counter()-started)*1000;profile.disable()
 html_calls=sum(row[1] for key,row in pstats.Stats(profile).stats.items() if 'built-in method setHtml' in key[2])
 assert html_calls==0, f'Unchanged refresh rebuilt {html_calls} text documents'
 assert before==[b.text() for b in w.dashboard_hour_blocks+w.dashboard_day_blocks+w.dashboard_week_blocks]
 # A changed reading must still appear, and changed width/style must refit it.
 block=w.dashboard_hour_blocks[0]
 text='<span style="font-size:16px;font-weight:900">123,456 tyres</span><br><span style="font-size:10px;font-weight:700">987,654 kg</span>'
 block.setText(text);assert '123,456 tyres' in block.text() and '987,654 kg' in block.text()
 old_key=block._period_fit_key
 block.setStyleSheet(block.styleSheet()+'padding:3px;');app.processEvents()
 assert block._period_fit_key!=old_key
 block.setFixedSize(200,90);app.processEvents();block._fit_period()
 doc=QTextDocument();doc.documentLayout().setPaintDevice(block);doc.setDocumentMargin(0);doc.setDefaultFont(block.font());doc.setHtml(block.text());doc.setTextWidth(block.contentsRect().width()-4)
 assert doc.size().height()<=block.contentsRect().height()-4,(doc.size().height(),block.contentsRect(),block.text())
 # Projection values must invalidate their separate fit cache.
 from monthly_forecast import set_projection_card
 label=w.projection_labels['day'];set_projection_card(label,'TODAY','100 tyres\n0.8 tonnes');key=label._projection_fit_key
 set_projection_card(label,'TODAY','200 tyres\n1.6 tonnes')
 assert key!=label._projection_fit_key and '200 tyres' in label.text()
 w.close();app.processEvents()
 print(f'PASS real dashboard: 50 unchanged refreshes, zero rich-text rebuilds, {elapsed:.1f} ms total; changed readings/style/geometry still update and fit')
