"""Operator shift-end entry; photos remain local and counts are read-only."""
from pathlib import Path
from datetime import datetime
from PyQt5.QtCore import Qt,QDate,QUrl
from PyQt5.QtGui import QDesktopServices
from PyQt5.QtWidgets import (QFrame,QLabel,QVBoxLayout,QHBoxLayout,QPushButton,QDialog,
    QFormLayout,QDateEdit,QDoubleSpinBox,QSpinBox,QCheckBox,QLineEdit,QFileDialog,QMessageBox,
    QTableWidget,QTableWidgetItem,QHeaderView,QListWidget,QSizePolicy,QScrollArea,QWidget,QApplication)
from machine_hours import HoursStore,latest,performance,previous_checked,oee_for_day
from hourly_dashboard import brisbane_now
from review_cards import FitLabel

class HoursPanel(QFrame):
    def __init__(self,callback,parent=None,root=None,on_saved=None):
        super().__init__(parent);self.setObjectName('machineHoursPanel');self.setFixedHeight(270)
        self.setStyleSheet('QFrame#machineHoursPanel {background:#17262b;border:1px solid #587078;border-radius:6px;}')
        self.entry_store=HoursStore(root) if root is not None else None
        self.on_saved=on_saved
        self._meter_image_path=None
        outer=QVBoxLayout(self);outer.setContentsMargins(8,5,8,5);outer.setSpacing(2)
        head=QHBoxLayout();self.title=FitLabel('SHREDDER PERFORMANCE · DAILY METER ENTRY')
        self.title.setStyleSheet('color:#f1c568;font:800 12px "Segoe UI";');head.addWidget(self.title,1)
        self.button=QPushButton('Photos / history / reset');self.button.setToolTip('Open detailed meter history, photo and reset entry.');self.button.setFixedHeight(25)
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
        entry_title=FitLabel('ENTER THE SHREDDER METER READING HERE')
        entry_title.setStyleSheet('color:#f1c568;font:900 12px "Segoe UI";');outer.addWidget(entry_title)
        date_row=QHBoxLayout();date_row.setSpacing(6)
        date_row.addWidget(QLabel('Shift date'))
        today=brisbane_now().date();self.entry_date=QDateEdit();self.entry_date.setObjectName('meterEntryDate')
        self.entry_date.setCalendarPopup(True);self.entry_date.setDisplayFormat('yyyy-MM-dd')
        self.entry_date.setDate(QDate(today.year,today.month,today.day));self.entry_date.setMaximumDate(self.entry_date.date());self.entry_date.setFixedWidth(118)
        date_row.addWidget(self.entry_date)
        date_row.addWidget(QLabel('Cumulative TOTAL HOURS'))
        self.entry_meter=QDoubleSpinBox();self.entry_meter.setObjectName('meterEntryValue')
        self.entry_meter.setDecimals(1);self.entry_meter.setRange(0,10000000);self.entry_meter.setSingleStep(.1);self.entry_meter.setFixedWidth(138)
        self.entry_meter.setToolTip('Type the cumulative total shown on the shredder running-hours meter.')
        date_row.addWidget(self.entry_meter);date_row.addStretch(1);outer.addLayout(date_row)
        action_row=QHBoxLayout();action_row.setSpacing(6)
        self.upload_meter_image=QPushButton('Upload meter image');self.upload_meter_image.setObjectName('uploadMeterImage')
        self.upload_meter_image.setToolTip('Attach a photo of the shredder hour meter as evidence.')
        self.upload_meter_image.clicked.connect(self._choose_meter_image);action_row.addWidget(self.upload_meter_image)
        self.meter_image_name=FitLabel('No image selected');self.meter_image_name.setStyleSheet('color:#c9e5ef;font:600 10px "Segoe UI";');action_row.addWidget(self.meter_image_name,1)
        self.photo_only=QCheckBox('Photo only · number pending');self.photo_only.setObjectName('meterPhotoOnly')
        self.photo_only.setToolTip('Save the meter photo now, then enter and check the number later to calculate running hours.')
        self.photo_only.toggled.connect(self._set_photo_only);action_row.addWidget(self.photo_only)
        self.reading_checked=QCheckBox('Number checked');self.reading_checked.setObjectName('meterReadingChecked')
        self.reading_checked.setToolTip('Confirm the typed meter value matches the meter display.')
        action_row.addWidget(self.reading_checked)
        self.save_meter_button=QPushButton('Save meter entry');self.save_meter_button.setObjectName('saveMeterEntry')
        self.save_meter_button.setFixedHeight(28);self.save_meter_button.clicked.connect(self._save_inline_entry);action_row.addWidget(self.save_meter_button)
        outer.addLayout(action_row)
        self.entry_status=FitLabel('Type a number, or upload a meter image and save it pending verification.')
        self.entry_status.setStyleSheet('color:#a9c9d2;font:600 10px "Segoe UI";');outer.addWidget(self.entry_status)
        self.entry_date.dateChanged.connect(self._load_inline_entry)
        self._load_inline_entry()
    def _choose_meter_image(self):
        path,_=QFileDialog.getOpenFileName(self,'Select shredder hour-meter image','','Images (*.jpg *.jpeg *.png *.webp)')
        if path:
            self._meter_image_path=Path(path)
            self.meter_image_name.setText(self._meter_image_path.name)
    def _set_photo_only(self,photo_only):
        self.entry_meter.setEnabled(not photo_only)
        self.reading_checked.setEnabled(not photo_only)
    def _load_inline_entry(self,*_):
        if self.entry_store is None:return
        day=self.entry_date.date().toString('yyyy-MM-dd');rows=self.entry_store.rows()
        record=next((r for r in rows if r['day']==day),{})
        previous=previous_checked(day,rows)
        value=record.get('meter')
        if value is None and previous:value=previous.get('meter')
        self.entry_meter.setValue(float(value or 0))
        self.reading_checked.setChecked(bool(record.get('checked')))
        self.note.setText(f"Previous checked meter: {previous['meter']:,.1f} TOTAL HOURS" if previous else 'No previous checked meter. First entry will be a baseline; running hours calculate from the next checked reading.')
    def _save_inline_entry(self):
        if self.entry_store is None:
            self.entry_status.setText('Meter storage is not configured.')
            return
        day=self.entry_date.date().toString('yyyy-MM-dd')
        try:
            if self.photo_only.isChecked():
                if self._meter_image_path is None:
                    self.entry_status.setText('Choose the meter image first. The photo will be saved pending a number.')
                    return
                self.entry_store.attach(day,[self._meter_image_path])
                self.entry_status.setText('Meter image saved as pending. Enter and check its TOTAL HOURS value to calculate running hours.')
                self._meter_image_path=None;self.meter_image_name.setText('No image selected')
            else:
                if not self.reading_checked.isChecked():
                    message='NOT SAVED. Tick “Number checked” after confirming the value shown on the meter, then click Save meter entry again.'
                    self.entry_status.setText(message)
                    QMessageBox.warning(self,'Meter reading not saved',message)
                    return
                rows=self.entry_store.rows();previous=previous_checked(day,rows)
                value=self.entry_meter.value()
                if self._meter_image_path is not None:self.entry_store.attach(day,[self._meter_image_path])
                self.entry_store.save(day,value,notes='Meter number checked in shredder admin panel')
                if previous:
                    message=f"Saved meter reading for {day}: {value:,.1f} total hours. Running hours since {previous['day']}: {value-previous['meter']:.1f} h."
                else:
                    message=f"Saved baseline meter reading for {day}: {value:,.1f} total hours. Running hours will calculate after the next checked reading."
                self.entry_status.setText(message)
                self.reading_checked.setChecked(False);self._meter_image_path=None;self.meter_image_name.setText('No image selected')
                if self.on_saved:self.on_saved()
                self._load_inline_entry()
                QMessageBox.information(self,'Meter reading saved',message)
        except Exception as exc:
            message='NOT SAVED — '+str(exc)
            self.entry_status.setText(message)
            QMessageBox.warning(self,'Meter reading not saved',message)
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
            note=(('OEE '+note+' · ') if oee.get('oee') is not None else (note+' · ' if oee.get('status') else ''))+'Weight estimates: passenger 8 kg · SUV/4×4 16 kg · truck 45 kg'
            unknown=data.get('unknown_weight',0);monthly=data.get('month_unknown_weight',0)
            if unknown or monthly:note+=f' · Passenger weight default: {unknown} shift / {monthly} month tyres'
        self.note.setText(note);self.note.setToolTip(data.get('error','') or note)

def open_hours(parent,root,counts_db,source):
    store=HoursStore(root);dialog=QDialog(parent);dialog.setWindowTitle('Shredder hours — daily readings and photos')
    screen=QApplication.primaryScreen().availableGeometry()
    dialog.resize(min(940,screen.width()-40),min(660,screen.height()-60));layout=QVBoxLayout(dialog)
    info=QLabel('After each shift: select the date, enter TOTAL HOURS from the meter photo, attach photos, check and save. '
        'The previous checked reading supplies the opening reading. Rates use OAK counts; OEE includes all counts on the shift date, including overtime. '
        'Weekday OEE uses 05:00–17:05 less configured breaks; weekend readings are retained for meter continuity but excluded from OEE. '
        'Extended weekday overtime needs planned minutes entered for that shift. '
        'Class-based tonnes are estimates, and OEE quality is assumed to be 100% until rejects are recorded. '
        'The machine meter measures actual running time; these entries never change tyre counts.')
    info.setWordWrap(True);layout.addWidget(info)
    setting_button=QPushButton('OEE Settings');setting_button.setFixedWidth(120);layout.addWidget(setting_button,0,Qt.AlignRight)
    table=QTableWidget(0,7);table.setHorizontalHeaderLabels(['Shift date','Meter hours','Status','Run hours','Tyres','Tyres / h','OEE'])
    table.setSelectionBehavior(QTableWidget.SelectRows);table.setSelectionMode(QTableWidget.SingleSelection)
    table.setEditTriggers(QTableWidget.NoEditTriggers);table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch);layout.addWidget(table,1)
    editor=QWidget();editor_layout=QVBoxLayout(editor);editor_layout.setContentsMargins(0,0,0,0)
    form=QFormLayout();day=QDateEdit();day.setCalendarPopup(True);day.setDisplayFormat('yyyy-MM-dd')
    today=brisbane_now().date();day.setDate(QDate(today.year,today.month,today.day));day.setMaximumDate(day.date());form.addRow('Shift date',day)
    meter=QDoubleSpinBox();meter.setDecimals(1);meter.setRange(0,10000000);meter.setSingleStep(.1);meter.setObjectName('closingMeter');meter.setToolTip('Enter the cumulative TOTAL HOURS shown on the meter. TyreTrack compares it with the previous checked reading to calculate actual hours run.')
    form.addRow('Hour meter TOTAL HOURS (closing)',meter)
    planned_override=QCheckBox('Enter planned production minutes (overtime/weekend/extended shift)');form.addRow('',planned_override)
    planned_minutes=QSpinBox();planned_minutes.setRange(1,1440);planned_minutes.setSuffix(' min');planned_minutes.setEnabled(False);planned_override.toggled.connect(planned_minutes.setEnabled);form.addRow('Planned production time',planned_minutes)
    opening_label=QLabel();form.addRow('Previous checked reading',opening_label)
    override=QCheckBox('Enter a known opening reading / meter reset');form.addRow('',override)
    opening=QDoubleSpinBox();opening.setDecimals(1);opening.setRange(0,10000000);opening.setEnabled(False);override.toggled.connect(opening.setEnabled);form.addRow('Manual opening (optional)',opening)
    notes=QLineEdit();notes.setPlaceholderText('Supervisor notes; explain any opening override or meter reset');form.addRow('Notes',notes)
    checked=QCheckBox('Shift is complete and I have checked this meter reading');checked.setObjectName('checkedReading');form.addRow('',checked)
    editor_layout.addLayout(form);photos=QListWidget();photos.setMaximumHeight(85);editor_layout.addWidget(photos)
    scroll=QScrollArea();scroll.setWidgetResizable(True);scroll.setWidget(editor);layout.addWidget(scroll,2)
    actions=QHBoxLayout();attach=QPushButton('Attach meter / log photos');import_button=QPushButton('Import daily photo ZIP');save=QPushButton('Save shift reading');close=QPushButton('Close')
    for button in [attach,import_button,save,close]:actions.addWidget(button)
    layout.addLayout(actions);status=QLabel('');status.setWordWrap(True);layout.addWidget(status)
    pending=[];records=[]
    def selected_day():return day.date().toString('yyyy-MM-dd')
    def load_day():
        pending.clear();checked.setChecked(False);override.setChecked(False);photos.clear()
        by_day={r['day']:r for r in store.rows()};r=by_day.get(selected_day(),{})
        p=previous_checked(selected_day(),list(by_day.values())) or {}
        previous=p.get('meter') if p.get('checked') else None
        opening_label.setText(str(previous) if previous is not None else 'Missing — save a baseline reading first, or enter a known opening')
        meter.setValue(r.get('meter') if r.get('meter') is not None else previous or 0)
        notes.setText(r.get('notes',''))
        planned_override.setChecked(r.get('planned_minutes') is not None)
        planned_minutes.setValue(int(r.get('planned_minutes') or 1))
        if r.get('opening') is not None:override.setChecked(True);opening.setValue(r['opening'])
        for doc in store.documents(selected_day()):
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
        load_day()
    def select_row():
        i=table.currentRow()
        if 0<=i<len(records):day.setDate(QDate.fromString(records[i]['day'],'yyyy-MM-dd'));load_day()
    def add_photos():
        paths,_=QFileDialog.getOpenFileNames(dialog,'Select meter photo and supervisor sheets','','Photos (*.jpg *.jpeg *.png *.webp)')
        for path in paths:
            pending.append(path);photos.addItem(Path(path).name);photos.item(photos.count()-1).setData(Qt.UserRole,path)
    def open_photo(item):
        path=item.data(Qt.UserRole)
        if path:QDesktopServices.openUrl(QUrl.fromLocalFile(path))
    def import_photos():
        path,_=QFileDialog.getOpenFileName(dialog,'Import WhatsApp daily photos or reviewed readings package','','ZIP files (*.zip)')
        if not path:return
        try:
            count,proposed=store.import_zip(path);refresh()
            status.setText(f'Imported {count} photos and {proposed} proposed readings. Select a date, verify the meter against its photo, then check and save. Re-importing does not duplicate photos or overwrite checked readings.')
        except Exception as exc:QMessageBox.warning(dialog,'Import failed',str(exc))
    def save_reading():
        if not checked.isChecked():QMessageBox.warning(dialog,'Check the reading','Confirm that the shift is complete and the meter reading has been checked.');return
        try:
            # Evidence is retained locally even if a reading needs correction.
            store.attach(selected_day(),pending)
            store.save(selected_day(),meter.value(),notes.text(),opening.value() if override.isChecked() else None,
                planned_minutes=planned_minutes.value() if planned_override.isChecked() else None)
            refresh();status.setText('Saved. The dashboard will refresh; original production counts are unchanged.')
        except Exception as exc:QMessageBox.warning(dialog,'Reading not saved',str(exc))
    def edit_oee_settings():
        current=store.oee_settings();settings=QDialog(dialog);settings.setWindowTitle('OEE Settings');form=QFormLayout(settings)
        ideal=QDoubleSpinBox();ideal.setDecimals(3);ideal.setRange(0,10000);ideal.setSingleStep(.1);ideal.setSuffix(' t/h');ideal.setSpecialValueText('Not set')
        ideal.setValue(current['ideal_tonnes_per_hour'] or 0)
        breaks_enabled=QCheckBox('Break duration is known');breaks_enabled.setChecked(current['break_minutes'] is not None)
        breaks=QSpinBox();breaks.setRange(0,720);breaks.setSuffix(' min per standard shift');breaks.setValue(current['break_minutes'] or 0);breaks.setEnabled(breaks_enabled.isChecked());breaks_enabled.toggled.connect(breaks.setEnabled)
        form.addRow('Ideal full-speed throughput',ideal);form.addRow('',breaks_enabled);form.addRow('Planned break time',breaks)
        help_text=QLabel('OEE uses EPU class-weight tonnes. Quality is set to 100% because rejects are not recorded yet. Standard shift: Brisbane 05:00–17:05.')
        help_text.setWordWrap(True);form.addRow(help_text)
        buttons=QHBoxLayout();save_settings=QPushButton('Save settings');cancel=QPushButton('Cancel');buttons.addWidget(save_settings);buttons.addWidget(cancel);form.addRow(buttons)
        save_settings.clicked.connect(settings.accept);cancel.clicked.connect(settings.reject)
        if settings.exec_():
            try:store.save_oee_settings(ideal.value() or None,breaks.value() if breaks_enabled.isChecked() else None);refresh();status.setText('OEE settings saved.')
            except Exception as exc:QMessageBox.warning(dialog,'OEE settings not saved',str(exc))
    setting_button.clicked.connect(edit_oee_settings)
    day.dateChanged.connect(load_day);table.itemSelectionChanged.connect(select_row);attach.clicked.connect(add_photos)
    photos.itemDoubleClicked.connect(open_photo);import_button.clicked.connect(import_photos);save.clicked.connect(save_reading);close.clicked.connect(dialog.accept)
    refresh();dialog.exec_()

