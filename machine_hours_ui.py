"""Operator shift-end entry; photos remain local and counts are read-only."""
import re,sqlite3
from pathlib import Path
from datetime import datetime
from PyQt5.QtCore import Qt,QDate,QTime,QUrl
from PyQt5.QtGui import QDesktopServices
from PyQt5.QtWidgets import (QFrame,QLabel,QVBoxLayout,QHBoxLayout,QPushButton,QDialog,
    QFormLayout,QDateEdit,QTimeEdit,QDoubleSpinBox,QSpinBox,QCheckBox,QLineEdit,QFileDialog,QMessageBox,
    QTableWidget,QTableWidgetItem,QHeaderView,QListWidget,QSizePolicy,QScrollArea,QWidget,QApplication)
from machine_hours import HoursStore,latest,performance,previous_checked,oee_for_day
from hourly_dashboard import brisbane_now
from review_cards import FitLabel

class HoursPanel(QFrame):
    def __init__(self,callback,parent=None):
        super().__init__(parent);self.setObjectName('machineHoursPanel');self.setFixedHeight(155)
        self.setStyleSheet('QFrame#machineHoursPanel {background:#17262b;border:1px solid #587078;border-radius:6px;}')
        outer=QVBoxLayout(self);outer.setContentsMargins(8,5,8,5);outer.setSpacing(2)
        head=QHBoxLayout();self.title=FitLabel('SHREDDER PERFORMANCE · HISTORY')
        self.title.setStyleSheet('color:#f1c568;font:800 12px "Segoe UI";');head.addWidget(self.title,1)
        self.button=QPushButton('History / OEE settings');self.button.setToolTip('View saved readings and photos, or open OEE settings.');self.button.setFixedHeight(25)
        self.button.setStyleSheet('font:700 11px "Segoe UI";padding:2px 6px;');self.button.clicked.connect(callback);head.addWidget(self.button)
        outer.addLayout(head);row=QHBoxLayout();self.values={}
        for key,name in [('hours','ACTUAL RUNNING HOURS'),('tyres','RECORDED TYRES'),('rate','TYRES / RUNNING HOUR'),('tonnes_rate','EST. TONNES / RUNNING HOUR'),('month_tonnes_rate','MONTH AVG. EST. TONNES / RUN HOUR')]:
            if key=='tonnes_rate':outer.addLayout(row);row=QHBoxLayout()
            box=QFrame();box.setSizePolicy(QSizePolicy.Ignored,QSizePolicy.Expanding);box.setMinimumWidth(0)
            layout=QVBoxLayout(box);layout.setContentsMargins(4,0,4,0);layout.setSpacing(0)
            title=FitLabel(name);title.setStyleSheet('color:#c9e5ef;font:700 12px "Segoe UI";');layout.addWidget(title)
            value=FitLabel('—');value.setStyleSheet('color:#57e5ca;font:700 24px "Segoe UI";');layout.addWidget(value);self.values[key]=value;row.addWidget(box,1)
        outer.addLayout(row);self.note=FitLabel('Running hours = this closing meter reading minus the previous checked reading.')
        self.note.setStyleSheet('color:#c9e5ef;font:700 11px "Segoe UI";');outer.addWidget(self.note)
        location=FitLabel('Enter shift readings on the main dashboard.')
        location.setStyleSheet('color:#f1c568;font:700 11px "Segoe UI";');outer.addWidget(location)

    def show_result(self,data):
        data=data or {};day=data.get('day')
        self.title.setText('SHREDDER · LAST COMPLETED SHIFT · '+day if day else 'SHREDDER PERFORMANCE · SHIFT-END READINGS')
        for key,value in self.values.items():
            n=data.get(key)
            value.setText('—' if n is None else f'{n:.1f} h' if key=='hours' else f'{n:,.2f} t/h' if key.endswith('tonnes_rate') else f'{n:,.1f}' if key=='rate' else f'{n:,.0f}')
        self.values['month_tonnes_rate'].setToolTip(f"This month's {data.get('month_shifts',0)} checked shifts: total estimated tonnes divided by total matching running hours. Missing readings/counts are excluded.")
        note=data.get('status','Readings unavailable')
        oee=data.get('oee') or {}
        if oee.get('oee') is not None:
            note=f"OEE {oee['oee']:.1%} · Availability {oee['availability']:.1%} · Performance {oee['performance']:.1%} · Quality {oee['quality']:.0%}"
            self.note.setToolTip('Based on EPU class-weight tonnes and checked meter readings. Quality is assumed to be 100% until rejects are recorded.')
        elif oee.get('status'):
            note=oee['status']
        if data.get('tonnes_rate') is not None or data.get('month_tonnes_rate') is not None:
            note=(('OEE '+note+' · ') if oee.get('oee') is not None else (note+' · ' if oee.get('status') else ''))+'Class factors: passenger 8 kg · SUV 12 kg · 4×4 16 kg · full-size truck 45 kg'
            unknown=data.get('unknown_weight',0);monthly=data.get('month_unknown_weight',0)
            if unknown or monthly:note+=f' · Passenger weight default: {unknown} shift / {monthly} month tyres'
        self.note.setText(note);self.note.setToolTip(data.get('error','') or note)

class ShiftCloseCard(QFrame):
    """Small main-dashboard readout; editing stays behind the existing PIN."""
    def __init__(self,open_entry,parent=None,open_settings=None):
        super().__init__(parent)
        self.setObjectName('dashboardShiftClose')
        self.setStyleSheet('QFrame#dashboardShiftClose {background:#17262b;border:1px solid #587078;border-radius:6px;}')
        outer=QVBoxLayout(self);outer.setContentsMargins(8,5,8,5);outer.setSpacing(3)
        header=QHBoxLayout()
        self.heading=FitLabel('CONVEYOR FEED OEE');self.heading.setStyleSheet('color:#f1c568;font:800 13px "Segoe UI";')
        header.addWidget(self.heading,1)
        self.button=QPushButton('Enter shift meter');self.button.setObjectName('quickShiftMeter')
        self.button.clicked.connect(open_entry);header.addWidget(self.button)
        if open_settings is not None:
            settings=QPushButton('OEE settings');settings.setObjectName('dashboardOeeSettings')
            settings.setToolTip('Set target throughput, regular shift finish and planned break minutes.')
            settings.clicked.connect(open_settings);header.addWidget(settings)
        outer.addLayout(header)
        metrics=QHBoxLayout();metrics.setSpacing(4);self.values={}
        for key,label in [('oee','OEE'),('availability','Feed time %'),('performance','Performance'),('quality','Quality*')]:
            box=QVBoxLayout();box.setSpacing(0)
            name=QLabel(label);name.setStyleSheet('color:#c9e5ef;font:700 11px "Segoe UI";')
            value=QLabel('—');value.setObjectName('shiftMetric_'+key)
            value.setStyleSheet('color:#57e5ca;font:800 19px "Segoe UI";')
            self.values[key]=value;box.addWidget(name);box.addWidget(value);metrics.addLayout(box,1)
        outer.addLayout(metrics)
        self.values['availability'].setToolTip('Estimated share of monitored shift time after subtracting no-count gaps of 10 minutes or more. This is not belt availability.')
        self.values['quality'].setToolTip('Quality assumed 100% until rejects are recorded.')
        self.oee_status=QLabel('Loading shift results…');self.meter_status=QLabel('')
        self.oee_status.setToolTip('Tyre counts converted by class: passenger 8 kg (1 EPU), SUV 12 kg (1.5 EPU), 4×4 16 kg (2 EPU). Full-size trucks use their separate configured class factor. Not a scale reading.')
        for label in (self.oee_status,self.meter_status):
            label.setStyleSheet('color:#c9e5ef;font:600 11px "Segoe UI";');label.setWordWrap(True);outer.addWidget(label)
        self.setAccessibleName('Conveyor feed OEE and optional shredder meter')

    def show_result(self,data):
        from production_support import feed_oee_text,feed_start_text
        item=data.get('feed_oee') or {'status':'Waiting for feed observations'}
        day=item.get('day')
        self.heading.setText('CONVEYOR FEED OEE · '+day if day else 'CONVEYOR FEED OEE')
        complete=item.get('oee') is not None
        for key,value in self.values.items():
            number=item.get(key) if complete else None
            value.setText('—' if number is None else f'{number:.1%}')
        lines=[feed_oee_text(item),feed_start_text(item)]
        self.oee_status.setText('\n'.join(line for line in lines if line))
        entry=data.get('shift_entry') or {};state=entry.get('state');meter=entry.get('meter')
        label={'saved':f'Saved: {meter:,.1f} total h' if meter is not None else 'Saved',
               'pending':'Awaiting number confirmation','missing':'Not entered'}.get(state,'Meter status unavailable')
        self.meter_status.setText(f"Meter · {entry['day']} Brisbane · {label}" if entry.get('day') else label)
        self.button.setText('View / edit shift meter' if state=='saved' else 'Enter shift meter')


def open_shift_entry(parent,root,open_advanced=None):
    """Enter this shift's cumulative reading with one explicit save confirmation."""
    store=HoursStore(root);dialog=QDialog(parent);dialog.setWindowTitle('Shredder · close shift')
    dialog.setMinimumWidth(440);form=QFormLayout(dialog)
    description=QLabel('After the shift ends, type the total hours shown on the shredder meter, not hours run today. A photo is optional.')
    description.setWordWrap(True);form.addRow(description)
    today=brisbane_now().date().isoformat()
    day=QDateEdit(QDate.fromString(today,'yyyy-MM-dd'));day.setCalendarPopup(True)
    day.setDisplayFormat('yyyy-MM-dd');day.setMaximumDate(day.date());day.setObjectName('quickShiftDate')
    form.addRow('Shift date (Brisbane)',day)
    meter=QLineEdit();meter.setObjectName('quickShiftValue');meter.setPlaceholderText('e.g. 1234.5')
    meter.setMaxLength(12);form.addRow('Meter TOTAL HOURS',meter)
    prior=QLabel();prior.setWordWrap(True);form.addRow(prior)
    photo_button=QPushButton('Attach meter photo');photo_button.setObjectName('quickAttachPhoto')
    photo_label=QLabel();photo_label.setWordWrap(True)
    form.addRow(photo_button,photo_label)
    status=QLabel();status.setWordWrap(True);form.addRow(status)
    buttons=QHBoxLayout()
    pending=QPushButton('Save photo only');pending.setObjectName('quickSavePhoto')
    save=QPushButton('Confirm & save reading');save.setObjectName('quickConfirmReading')
    done=QPushButton('Close');done.setAutoDefault(False)
    for button in (pending,save,done):
        button.setAutoDefault(False);buttons.addWidget(button)
    form.addRow(buttons);dialog.setTabOrder(day,meter)
    if open_advanced is not None:
        advanced=QPushButton('Advanced shift options');advanced.setObjectName('quickShiftAdvanced')
        advanced.setToolTip('Set overtime minutes, record a known opening or reset, or import a photo ZIP.')
        advanced.setAutoDefault(False);form.addRow(advanced)
    changed=False;photo=None
    def selected_day():return day.date().toString('yyyy-MM-dd')
    def load_date(*_):
        nonlocal photo
        photo=None;pending.setEnabled(False);photo_label.setText('No new photo')
        meter.clear();status.clear()
        try:
            rows=store.rows();record=next((r for r in rows if r['day']==selected_day()),{})
            earlier=previous_checked(selected_day(),rows)
            prior.setText(f"Previous checked meter ({earlier['day']}): {earlier['meter']:,.1f} total h." if earlier
                else 'No previous checked reading for this shift. This may be a baseline only.')
            if record.get('meter') is not None:
                meter.setText(f"{record['meter']:.1f}");meter.selectAll()
                status.setText('A confirmed reading is already saved for this date.' if record['checked'] else 'Compare the proposed reading with the meter photo before saving.')
            count=len(store.documents(selected_day()))
            if count:photo_label.setText(f'{count} photo(s) already saved for this date')
        except (OSError,ValueError,sqlite3.Error) as exc:
            status.setText('Could not load meter records: '+str(exc))
    def attach_photo():
        nonlocal photo
        path,_=QFileDialog.getOpenFileName(dialog,'Choose shredder meter photo','','Images (*.jpg *.jpeg *.png *.webp)')
        if path:photo=Path(path);photo_label.setText(photo.name);pending.setEnabled(True)
    def save_photo():
        nonlocal changed
        if photo is None:return
        try:
            row=next((r for r in store.rows() if r['day']==selected_day()),{})
            store.attach(selected_day(),[photo])
        except (OSError,ValueError,sqlite3.Error) as exc:
            status.setText('Photo not saved: '+str(exc));return
        changed=True;load_date()
        status.setText('Photo saved. Confirmed reading unchanged.' if row.get('checked') else 'Photo saved. OEE is pending until a reading is confirmed.')
    def save_meter():
        nonlocal changed
        value=meter.text().strip().replace(',','.')
        if not re.fullmatch(r'[0-9]+(?:\.[0-9])?',value):
            status.setText('Reading not saved. Enter the displayed total, with up to one decimal place.');meter.setFocus();return
        closing=float(value);chosen=selected_day()
        try:
            row=next((r for r in store.rows() if r['day']==chosen),{})
            if row.get('checked') and row.get('meter')!=closing:
                if QMessageBox.question(dialog,'Replace saved meter reading?',
                    f"Replace {row['meter']:,.1f} h with {closing:,.1f} h for {chosen}?",
                    QMessageBox.Yes|QMessageBox.No,QMessageBox.No)!=QMessageBox.Yes:return
            # Keep notes, reset/opening and planned overtime already entered in Admin.
            if not row.get('checked') or row.get('meter')!=closing:
                store.save(chosen,closing,row.get('notes') or 'Confirmed at shift close',
                    row.get('opening'),planned_minutes=row.get('planned_minutes'))
        except (OSError,ValueError,sqlite3.Error) as exc:
            status.setText('Reading not saved: '+str(exc));return
        changed=True
        if photo is not None:
            try:store.attach(chosen,[photo])
            except (OSError,ValueError,sqlite3.Error) as exc:
                status.setText(f'Reading saved ({closing:,.1f} h). Photo not saved: {exc}');return
        load_date()
        status.setText(f'Saved and confirmed: {closing:,.1f} total h for {chosen}.')
    def show_advanced():
        nonlocal changed
        if open_advanced(dialog,selected_day()):
            changed=True;load_date()
    if open_advanced is not None:advanced.clicked.connect(show_advanced)
    day.dateChanged.connect(load_date);photo_button.clicked.connect(attach_photo)
    pending.clicked.connect(save_photo);save.clicked.connect(save_meter);done.clicked.connect(dialog.accept)
    load_date();meter.setFocus();dialog.exec_();return changed


def open_hours(parent,root,counts_db,source,*,allow_edit=False,start_day=None):
    store=HoursStore(root);dialog=QDialog(parent);dialog.setWindowTitle('Shredder · advanced shift options' if allow_edit else 'Shredder · history and OEE settings')
    changed=False
    screen=QApplication.primaryScreen().availableGeometry()
    dialog.resize(min(940,screen.width()-40),min(660,screen.height()-60));layout=QVBoxLayout(dialog)
    info=QLabel(('Use this for overtime, a known opening reading, or a meter reset. Check the shift date and closing meter before saving. '
        'Weekend readings preserve meter continuity but are excluded from OEE.') if allow_edit else
        'Read-only shift history. Select a shift to view its saved photos. Enter or correct shift readings from the main dashboard.')
    info.setWordWrap(True);layout.addWidget(info)
    if not allow_edit:
        setting_button=QPushButton('OEE Settings');setting_button.setFixedWidth(120);layout.addWidget(setting_button,0,Qt.AlignRight)
    table=QTableWidget(0,7);table.setHorizontalHeaderLabels(['Shift date','Meter hours','Status','Run hours','Tyres','Tyres / h','OEE'])
    table.setSelectionBehavior(QTableWidget.SelectRows);table.setSelectionMode(QTableWidget.SingleSelection)
    table.setEditTriggers(QTableWidget.NoEditTriggers);table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch);layout.addWidget(table,1)
    if allow_edit:
        editor=QWidget();editor_layout=QVBoxLayout(editor);editor_layout.setContentsMargins(0,0,0,0)
        form=QFormLayout();day=QDateEdit();day.setCalendarPopup(True);day.setDisplayFormat('yyyy-MM-dd')
        today=brisbane_now().date();day.setDate(QDate(today.year,today.month,today.day));day.setMaximumDate(day.date());form.addRow('Shift date',day)
        if start_day:day.setDate(QDate.fromString(start_day,'yyyy-MM-dd'))
        meter=QDoubleSpinBox();meter.setDecimals(1);meter.setRange(0,10000000);meter.setSingleStep(.1);meter.setObjectName('closingMeter');meter.setToolTip('Enter the cumulative TOTAL HOURS shown on the meter. TyreTrack compares it with the previous checked reading to calculate actual hours run.')
        form.addRow('Hour meter TOTAL HOURS (closing)',meter)
        planned_override=QCheckBox('Enter planned production minutes (overtime/weekend/extended shift)');form.addRow('',planned_override)
        planned_minutes=QSpinBox();planned_minutes.setRange(1,1440);planned_minutes.setSuffix(' min');planned_minutes.setEnabled(False);planned_override.toggled.connect(planned_minutes.setEnabled);form.addRow('Planned production time',planned_minutes)
        opening_label=QLabel();form.addRow('Previous checked reading',opening_label)
        override=QCheckBox('Enter a known opening reading / meter reset');form.addRow('',override)
        opening=QDoubleSpinBox();opening.setDecimals(1);opening.setRange(0,10000000);opening.setEnabled(False);override.toggled.connect(opening.setEnabled);form.addRow('Manual opening (optional)',opening)
        notes=QLineEdit();notes.setPlaceholderText('Supervisor notes; explain any opening override or meter reset');form.addRow('Notes',notes)
        checked=QCheckBox('Shift is complete and I have checked this meter reading');checked.setObjectName('checkedReading');form.addRow('',checked)
        editor_layout.addLayout(form)
        scroll=QScrollArea();scroll.setWidgetResizable(True);scroll.setWidget(editor);layout.addWidget(scroll,2)
    photos=QListWidget();photos.setMaximumHeight(85);layout.addWidget(photos)
    actions=QHBoxLayout();close=QPushButton('Close')
    if allow_edit:
        attach=QPushButton('Attach meter / log photos');import_button=QPushButton('Import daily photo ZIP');save=QPushButton('Save shift reading')
        for button in (attach,import_button,save):actions.addWidget(button)
    actions.addWidget(close)
    layout.addLayout(actions);status=QLabel('');status.setWordWrap(True);layout.addWidget(status)
    pending=[];records=[]
    def selected_day():
        if allow_edit:return day.date().toString('yyyy-MM-dd')
        i=table.currentRow()
        return records[i]['day'] if 0<=i<len(records) else None
    def load_day():
        pending.clear();photos.clear()
        chosen=selected_day()
        if not chosen:return
        if allow_edit:
            checked.setChecked(False);override.setChecked(False)
            by_day={r['day']:r for r in store.rows()};r=by_day.get(chosen,{})
            p=previous_checked(chosen,list(by_day.values())) or {}
            previous=p.get('meter') if p.get('checked') else None
            opening_label.setText(str(previous) if previous is not None else 'Missing — save a baseline reading first, or enter a known opening')
            meter.setValue(r.get('meter') if r.get('meter') is not None else previous or 0)
            notes.setText(r.get('notes',''))
            planned_override.setChecked(r.get('planned_minutes') is not None)
            planned_minutes.setValue(int(r.get('planned_minutes') or 1))
            if r.get('opening') is not None:override.setChecked(True);opening.setValue(r['opening'])
        for doc in store.documents(chosen):
            photos.addItem(doc['name']);photos.item(photos.count()-1).setData(Qt.UserRole,str(store.root/doc['path']))
    def refresh():
        nonlocal records
        records=store.rows();table.setRowCount(len(records))
        for i,r in enumerate(records):
            p=performance(records,r['day'],counts_db,source)
            oee=oee_for_day(records,counts_db,source,r['day'],store.oee_settings())
            values=[r['day'],'' if r['meter'] is None else f"{r['meter']:.1f}",'Checked' if r['checked'] else 'Check photo',
                '—' if p['hours'] is None else f"{p['hours']:.1f}",'—' if p['tyres'] is None else f"{p['tyres']:,}",'—' if p['rate'] is None else f"{p['rate']:,.1f}",
                '—' if oee.get('oee') is None else f"{oee['oee']:.1%}"]
            for j,text in enumerate(values):table.setItem(i,j,QTableWidgetItem(text))
        if not allow_edit and records and table.currentRow()<0:table.selectRow(0)
        load_day()
    def select_row():
        i=table.currentRow()
        if allow_edit and 0<=i<len(records):day.setDate(QDate.fromString(records[i]['day'],'yyyy-MM-dd'))
        load_day()
    def add_photos():
        paths,_=QFileDialog.getOpenFileNames(dialog,'Select meter photo and supervisor sheets','','Photos (*.jpg *.jpeg *.png *.webp)')
        for path in paths:
            pending.append(path);photos.addItem(Path(path).name);photos.item(photos.count()-1).setData(Qt.UserRole,path)
    def open_photo(item):
        path=item.data(Qt.UserRole)
        if path:QDesktopServices.openUrl(QUrl.fromLocalFile(path))
    def import_photos():
        nonlocal changed
        path,_=QFileDialog.getOpenFileName(dialog,'Import WhatsApp daily photos or reviewed readings package','','ZIP files (*.zip)')
        if not path:return
        try:
            count,proposed=store.import_zip(path);changed=True;refresh()
            status.setText(f'Imported {count} photos and {proposed} proposed readings. Select a date, verify the meter against its photo, then check and save. Re-importing does not duplicate photos or overwrite checked readings.')
        except Exception as exc:QMessageBox.warning(dialog,'Import failed',str(exc))
    def save_reading():
        nonlocal changed
        if not checked.isChecked():QMessageBox.warning(dialog,'Check the reading','Confirm that the shift is complete and the meter reading has been checked.');return
        try:
            # Evidence is retained locally even if a reading needs correction.
            store.attach(selected_day(),pending)
            store.save(selected_day(),meter.value(),notes.text(),opening.value() if override.isChecked() else None,
                planned_minutes=planned_minutes.value() if planned_override.isChecked() else None)
            changed=True;refresh();status.setText('Saved. The dashboard will refresh; original production counts are unchanged.')
        except Exception as exc:QMessageBox.warning(dialog,'Reading not saved',str(exc))
    def edit_oee_settings():
        if open_oee_settings(dialog,root):
            refresh();status.setText('OEE settings saved.')
    if allow_edit:
        day.dateChanged.connect(load_day);attach.clicked.connect(add_photos)
        import_button.clicked.connect(import_photos);save.clicked.connect(save_reading)
    else:setting_button.clicked.connect(edit_oee_settings)
    table.itemSelectionChanged.connect(select_row);photos.itemDoubleClicked.connect(open_photo);close.clicked.connect(dialog.accept)
    refresh();dialog.exec_();return changed



def open_oee_settings(parent,root):
    store=HoursStore(root)
    settings=QDialog(parent);settings.setWindowTitle('Shredder OEE settings')
    settings.setMinimumWidth(450);form=QFormLayout(settings)
    current=store.oee_settings()
    ideal=QDoubleSpinBox();ideal.setObjectName('oeeIdealThroughput')
    ideal.setDecimals(3);ideal.setRange(0,10000);ideal.setSingleStep(.1);ideal.setSuffix(' EPU t/h');ideal.setSpecialValueText('Not set')
    ideal.setValue(current['ideal_tonnes_per_hour'] or 0)
    finish=QTimeEdit();finish.setObjectName('oeeRegularFinish');finish.setDisplayFormat('HH:mm')
    finish.setTimeRange(QTime(5,1),QTime(23,59));finish.setTime(QTime(5,0).addSecs(60*current['regular_shift_minutes']))
    breaks=QSpinBox();breaks.setObjectName('oeePlannedBreaks');breaks.setRange(0,720)
    breaks.setSuffix(' min');breaks.setValue(current['break_minutes'])
    form.addRow('Ideal throughput',ideal);form.addRow('Weekday shift end (Brisbane)',finish)
    form.addRow('Planned breaks per shift',breaks)
    help_text=QLabel('The OEE shift starts at 05:00 Brisbane time. Weekends are excluded. Use 0 if the line has no scheduled breaks. For overtime on one date, use Advanced shift options from Enter shift meter. Camera counting hours are unchanged.')
    help_text.setWordWrap(True);form.addRow(help_text)
    status=QLabel();status.setWordWrap(True);form.addRow(status)
    buttons=QHBoxLayout();save=QPushButton('Save settings');cancel=QPushButton('Cancel')
    buttons.addWidget(save);buttons.addWidget(cancel);form.addRow(buttons)
    def apply():
        try:
            store.save_oee_settings(ideal.value() or None,breaks.value(),QTime(5,0).secsTo(finish.time())//60)
        except (OSError,ValueError,sqlite3.Error) as exc:
            status.setText('Settings not saved: '+str(exc));return
        settings.accept()
    save.clicked.connect(apply);cancel.clicked.connect(settings.reject)
    return settings.exec_()==QDialog.Accepted
