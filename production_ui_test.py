"""Real Qt layout and operator controls; camera and inference are not started."""
import os,sys,types,tempfile,shutil
from pathlib import Path
os.environ['QT_QPA_PLATFORM']='offscreen'
stub=types.ModuleType('ultralytics');stub.YOLO=object;sys.modules['ultralytics']=stub
from PyQt5.QtWidgets import QApplication,QPushButton,QScrollArea
root=Path(__file__).resolve().parent
folder=Path(tempfile.mkdtemp(prefix='oak_experiment_ui_'))
for path in root.glob('*.py'):shutil.copy2(path,folder/path.name)
sys.path.insert(0,str(folder))
import TyreTrack_Production_Monitor as m
m.Main.tick=lambda self:None
m.Main._confirm_admin_pin=lambda self,action:True
app=QApplication([]);w=m.Main();w.show()
assert not w.controls_tabs.isVisible()
assert not w.review_cards.isVisible()
assert not w.counters_panel.isAncestorOf(w.review_cards)
assert w.review_admin_page.isAncestorOf(w.review_cards)
assert w.foreign_switch.isChecked()
assert w.source_combo.count()==1 and w.selected_source()==('oak','')
assert not w.browse_btn.isVisible() and not w.manual_oak_test.isVisible()
assert not w.show_fixed_lines.isChecked()
assert w.line_mode.currentData()=='zigzag' and not w.middle_control.isEnabled()
w.line_mode.setCurrentIndex(w.line_mode.findData('horizontal'))
assert w.middle_control.isEnabled()
w.line_mode.setCurrentIndex(w.line_mode.findData('zigzag'))
for label,value in ((w.day_lbl,6026),(w.hour_lbl,227),(w.session_lbl,671)):
 label.setText(m.tyre_total_text(value))
 assert 'tyres' in label.text()
w.passenger_lbl.setText('5181');w.suv_lbl.setText('845')
w.record_progress.setText("445 tyres to beat today's best hour")
assert w.line_angle.value()==0 and w.line_length.value()==100
for width,height in ((1450,850),(1366,768),(1280,720)):
 w.resize(width,height)
 for _ in range(5):app.processEvents()
 expected_top=104 if w._dashboard_expanded else 84
 expected_class_row=80 if w._dashboard_expanded else 64
 expected_font=48 if w._dashboard_expanded else 38
 assert w.today_metric_card.height()==w.alltime_metric_card.height()==expected_top,(height,w.today_metric_card.height(),w.class_summary.height())
 assert all(w.class_summary.layout().itemAt(i).widget().height()==expected_class_row for i in range(3))
 assert f'{expected_font}px' in w.day_lbl.styleSheet()
 assert w.class_summary.height()==expected_class_row
 today_pos=w.today_metric_card.mapTo(w,w.today_metric_card.rect().topLeft())
 alltime_pos=w.alltime_metric_card.mapTo(w,w.alltime_metric_card.rect().topLeft())
 assert today_pos.y()==alltime_pos.y() and today_pos.x()<alltime_pos.x()
 assert abs(w.today_metric_card.width()-w.alltime_metric_card.width())<=1
 cards=[w.class_summary.layout().itemAt(i).widget() for i in range(3)]
 assert len({card.y() for card in cards})==1
 assert max(card.width() for card in cards)-min(card.width() for card in cards)<=1
 assert w.class_summary.mapTo(w,w.class_summary.rect().topLeft()).y()>today_pos.y()
 assert not w.machine_hours_panel.isVisibleTo(w.counters_panel)
 assert w.machine_hours_panel.parentWidget() is not w.counters_panel

 for label,value in ((w.day_lbl,6026),(w.hour_lbl,227),(w.session_lbl,671)):
  label.setText(m.tyre_total_text(value))
 w.passenger_lbl.setText('5181');w.suv_lbl.setText('845')
 w.record_progress.setText("445 tyres to beat today's best hour")
 assert w.width()==width,(w.width(),width)
 assert len(w.dashboard_hour_blocks)==13 and w.hourly_strip.isVisible()
 assert w.hourly_strip.mapTo(w,w.hourly_strip.rect().bottomRight()).y()<w.height()
 assert "18px" in w.current_hour_card.findChild(m.QLabel,"metricName").styleSheet()
 assert w.counters_panel.width()>w.video.width(),(w.counters_panel.width(),w.video.width())
 assert w.video.width()>=350 and w.video.height()>=120
 assert abs(w.video.height()-w.camera2_view.height())<=1
 assert w.camera2_view.parentWidget().y()>w.primary_camera_view.y()
 for control in w.findChildren(QPushButton):
  if control.isVisible():
   at=control.mapTo(w,control.rect().topLeft());assert at.x()>=0 and at.x()+control.width()<=w.width()
 w.grab().save(str(root/f'experiment_dashboard_{width}.png'))
assert not hasattr(w.record_progress, '_motion')
w.record_progress.setText("Fixed message")
assert w.record_progress.toolTip()=="Fixed message"
assert w.dashboard_flow_card.isVisible() and w.dashboard_record_progress.isVisible()
assert w.dashboard_flow_card.height()==w.averages_metric_card.height()==list(w.projection_labels.values())[0].height()
assert w.dashboard_record_progress.mapTo(w,w.dashboard_record_progress.rect().topLeft()).y() >= w.weekday_strip.mapTo(w,w.weekday_strip.rect().bottomLeft()).y()
assert w.today_metric_card.height()==w.alltime_metric_card.height()==84
assert all(w.class_summary.layout().itemAt(i).widget().height()==64 for i in range(3))
assert '38px' in w.day_lbl.styleSheet()
assert all('30px' in label.styleSheet() for label in (w.passenger_lbl,w.suv_lbl,w.truck_lbl))
w.set_flow_rate(4.9)
assert w.dashboard_flow_lbl.text()=='4.9' and '#FF5C68' in w.dashboard_flow_lbl.styleSheet()
w.set_flow_rate(5)
assert w.dashboard_flow_lbl.text()=='5.0'
w.test_events=[5,20]
w.refresh_production_hours(test_mode=True,test_seconds=600)
first_average=w.production_average.text()
w.test_events.append(700)
w.refresh_production_hours(test_mode=True,test_seconds=1200)
assert w.production_average.text()!=first_average
assert w.dashboard_record_progress.text()==w.record_progress.text()
w.set_flow_rate(4.9);assert '#FF5C68' in w.flow_lbl.styleSheet()
w.set_flow_rate(5);assert not w.flow_lbl.styleSheet()
assert not hasattr(w, 'flow_flash_timer')
assert w.oak_view_combo.currentText() == 'Smooth'
assert not w.show_tyre_labels.isChecked()
assert not hasattr(w, 'target_button')
assert len(w.projection_labels)==3
assert 'PROJECTED THIS MONTH' in w.forecast_label.text()
assert '900 16px' in w.forecast_label.styleSheet()
print('PASS: stationary accessible message, steady low-flow threshold, monthly projection and smooth unlabelled defaults')
print('PASS: actual Qt operator dashboard at 1450,1366,1280; OAK only, foreign off, hidden fixed lines')
w.resize(1353,689)
for _ in range(5):app.processEvents()
assert w.width()==1353 and w.height()==689,(w.width(),w.height())
assert w.video.height()>=120 and abs(w.video.height()-w.camera2_view.height())<=1 and w.weekday_strip.mapTo(w,w.weekday_strip.rect().bottomRight()).y()<w.height()
assert all(label.height()==(84 if w._dashboard_tight else 88) and "font:900 16px" in label.styleSheet() for label in w.projection_labels.values())
# Qt isVisible() includes children clipped by a scroll viewport. Fixed operator
# controls must fit immediately; scrollable review actions must be reachable
# and fit inside their own viewport once scrolled into view.
scroll_positions={area:area.verticalScrollBar().value() for area in w.findChildren(QScrollArea)}
review_actions=set()
for control in w.findChildren(QPushButton):
 if not control.isVisible():continue
 ancestor=control.parentWidget()
 while ancestor is not None and not isinstance(ancestor,QScrollArea):ancestor=ancestor.parentWidget()
 if ancestor is not None:
  ancestor.ensureWidgetVisible(control,0,0)
  for _ in range(3):app.processEvents()
  at=control.mapTo(ancestor.viewport(),control.rect().topLeft())
  assert at.y()>=0 and at.y()+control.height()<=ancestor.viewport().height(),(control.text(),at.y(),control.height(),ancestor.viewport().height())
  assert not control.visibleRegion().isEmpty(),control.text()
  if control.text() in ('Overlap trial results / count verification','Open overlap count reviews'):review_actions.add(control.text())
 else:
  at=control.mapTo(w,control.rect().topLeft());assert at.y()>=0 and at.y()+control.height()<=w.height(),(control.text(),at.y(),control.height(),w.height())
assert not review_actions,review_actions
transport=w.test_transport.text()
w.on_review_status('OVERLAP +1 saved: fixture')
assert w.test_transport.text()==transport
assert w.review_status_label.text()=='OVERLAP +1 saved: fixture'
assert w.review_cards.cards[0].height()==168
assert w.review_cards.cards[1].isHidden(), "Retired size classifier readings must stay hidden"
assert w.overlap_auto_checkbox.isChecked()
for area,value in scroll_positions.items():area.verticalScrollBar().setValue(value)
for _ in range(3):app.processEvents()
w.resize(1280,720)
for _ in range(5):app.processEvents()
print('PASS: laptop-height 1353x689 layout keeps projection text and operator buttons in view')
shredder_button=next(button for button in w.findChildren(QPushButton) if button.objectName()=="shredderHoursShortcut")
assert shredder_button.isVisible()
w._confirm_admin_pin=lambda action:False
shredder_button.click();app.processEvents()
assert not w.controls_tabs.isVisible()
w._confirm_admin_pin=lambda action:True
shredder_button.click();app.processEvents()
assert w.controls_tabs.isVisible() and not w.stats_scroll.isVisible()
assert w.controls_tabs.currentWidget() is w.shredder_hours_tab_page
admin_button=next(button for button in w.findChildren(QPushButton) if button.text()=="SHREDDER HOURS / OEE SETTINGS")
admin_button.click();app.processEvents()
assert not w.controls_tabs.isVisible() and w.stats_scroll.isVisible()
w._confirm_admin_pin=lambda action:False
admin_button.click();app.processEvents()
assert not w.controls_tabs.isVisible() and not w.review_cards.isVisible()
w._confirm_admin_pin=lambda action:True
admin_button.click();app.processEvents()
assert w.controls_tabs.isVisible() and not w.stats_scroll.isVisible()
assert admin_button.text()=='Dashboard'
for index in range(w.controls_tabs.count()):
 w.controls_tabs.setCurrentIndex(index)
 for _ in range(3):app.processEvents()
 scroll=w.controls_tabs.widget(index);host=scroll.widget()
 assert host.width()==scroll.viewport().width()
w.controls_tabs.setCurrentWidget(w.review_admin_page)
for _ in range(3):app.processEvents()
assert w.review_cards.isVisible() and w.overlap_auto_checkbox.isVisible()
w.review_admin_page.ensureWidgetVisible(w.review_cards.review_button,0,0)
for _ in range(3):app.processEvents()
assert not w.review_cards.review_button.visibleRegion().isEmpty()
admin_button.click();app.processEvents()
assert w.stats_scroll.isVisible() and not w.review_cards.isVisible()
assert admin_button.text()=='SHREDDER HOURS / OEE SETTINGS'
assert not w.overlap_auto_checkbox.isVisible()
print('PASS: protected AI reviews page; overlap/observe cards and overlap status absent from operator dashboard, review action reachable in admin')
print('PASS: administration pages fit scroll viewport')

# Exercise actual health label wiring without camera, files or background requests.
from types import SimpleNamespace
import time
class SupportFixture:
 def request(self,*args,**kwargs):pass
 def snapshot(self):return dict(app_cpu=12,free_gb=5,processing_fps=8,backup='Saved fixture',last_backup='2026-11-02',error='')
w._support=SupportFixture()
saved_worker=w.worker
w.worker=SimpleNamespace(source_kind='oak',manual_test=False,processing_frame=20,isRunning=lambda:True,oak_source=SimpleNamespace(live_frame_at=time.monotonic(),latest_frame_at=time.monotonic(),recorder=SimpleNamespace(is_alive=lambda:True)))
w.update_system_support()
assert 'CAMERA ONLINE' in w.system_health_label.text() and 'LOW SPACE' in w.system_health_label.text()
assert 'Processing 8.0 FPS' in w.system_health_label.text()
assert 'Last successful' in w.backup_status.text()
w.worker=saved_worker
print('PASS actual system-health CPU/FPS/disk and backup status labels')

del w._support
w.close();shutil.rmtree(folder,ignore_errors=True)
