"""Check current source against contracts taken from the user's working source ZIP."""
from pathlib import Path
import ast,json,hashlib
ROOT=Path(__file__).resolve().parent
contract=json.loads((ROOT/'compatibility_baseline.json').read_text())
def digest(raw,name):
 if name.endswith('.json'):raw=json.dumps(json.loads(raw),sort_keys=True,separators=(',',':')).encode()
 elif name.endswith(('.py','.txt')):raw=raw.replace(b'\r\n',b'\n')
 return hashlib.sha256(raw).hexdigest()
tree=ast.parse((ROOT/'TyreTrack_Production_Monitor.py').read_text())
nodes={n.name:hashlib.sha256(ast.dump(n,include_attributes=False).encode()).hexdigest() for n in tree.body if isinstance(n,(ast.FunctionDef,ast.ClassDef))}
problems=[]
reporting=json.loads((ROOT/'reporting_changes.json').read_text())
audited=dict(reporting['functions'])
audited.update(json.loads((ROOT/'dashboard_performance_changes.json').read_text())['functions'])
audited.update(json.loads((ROOT/'three_class_count_changes.json').read_text())['functions'])
for name,change in audited.items():
 current=next(n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name==name)
 expected=ast.parse(change['new']).body[0]
 assert ast.dump(current,include_attributes=False)==ast.dump(expected,include_attributes=False), 'Reporting change mismatch: '+name
 original=ast.parse(change['old']).body[0]
 nodes[name]=hashlib.sha256(ast.dump(original,include_attributes=False).encode()).hexdigest()
for name,sha in contract['unchanged_top_level_nodes'].items():
 if nodes.get(name)!=sha:problems.append('Changed contract: '+name)
for name,sha in contract['unchanged_files'].items():
 raw=(ROOT/name).read_bytes()
 if name=='hourly_dashboard.py':
  change=json.loads((ROOT/'hourly_weight_change.json').read_text())
  assert digest(raw,name)==change['new_sha256'],'Hourly weight module differs from audited additive change'
  raw=change['old'].encode()
 if name=='no_count_replies.py':
  change=json.loads((ROOT/'no_count_reply_changes.json').read_text())
  assert digest(raw,name)==change['new_sha256'],'Reply module differs from audited repair'
  raw=change['old'].encode()
 if name=='oak_rvc2.py':
  size_change=json.loads((ROOT/'oak_size_pipeline_change.json').read_text())
  assert digest(raw,name)==size_change['new_sha256'],'OAK graph differs from audited bounded classifier addition'
  raw=size_change['old'].encode()
  change=json.loads((ROOT/'preview_pipeline_change.json').read_text())
  text=raw.decode().replace('\r\n','\n')
  assert text.count(change['new'])==1
  raw=text.replace(change['new'],change['old']).encode()
 if name=='oak_recording.py':
  change=json.loads((ROOT/'training_recording_change.json').read_text())
  assert digest(raw,name)==change['new_sha256'],'Recorder differs from audited finalisation callback'
  raw=change['old'].encode()
 if name=='requirements-windows.txt':
  text=raw.decode().replace('\r\n','\n')
  overlap_addition='\n# V7 overlap runs in a bounded CPU background worker.\nonnxruntime==1.23.2\n'
  assert text.endswith(overlap_addition),'V7 dependency differs from authorized pin'
  text=text[:-len(overlap_addition)];addition=reporting['requirements_added']
  assert text.endswith(addition);raw=text[:-len(addition)].encode()
 if digest(raw,name)!=sha:problems.append('Changed resource/module: '+name)
assert not problems,problems
report=dict(baseline=contract['baseline'],status='source compatibility checks passed',
 unchanged_function_or_class_contracts=len(contract['unchanged_top_level_nodes']),
 unchanged_model_module_or_dependency_files=len(contract['unchanged_files']),
 direct_video_preview_patch_validated=True,
checks=['Audited best-day SQL aggregation replaces Python full-history scan; original semantics covered by 100k-event parity fixture','Original inference and preview paths retained; recorder loop gains bounded automatic training evidence','OAK preview patch and four real graph combinations are checked by preview_performance_test; foreign YOLOv8 decoding is checked separately by oak_rvc2_test','Original hourly emails, alerts and count writes preserved; two audited daily/scheduler functions now produce PDF+CSV briefings','Existing Windows dependency pins preserved; ReportLab 4.4.9 added for PDFs and pypdf 6.10.0 for CI validation'],
 intentional_changes=['Owner-requested hourly/daily/weekly weight display and meter-matched reporting; raw count records retained; passenger fallback used for unclassified source weights','V7 automatic overlap +1: three stable observations, exactly one linked OAK count, unclassified addition included in totals, audited ledger and reversal; enabled by owner request','Automatic production training footage, clean event snapshots and count links; storage bounded, no deletion or count changes','Separate async classification review database, original/size/used totals, clean foreign evidence and human-labelled false-alert export; default Compare only; post-count size measurement and isolated replay comparisons','Experimental belt-width size support: confirmed 1180mm with one-time upgrade migration, five stable isolated-box observations, weak visual votes only, observe-only mode and camera-specific edge calibration','Independent grouped live totals; five-second historical refresh with no busy queue; fractional-position marquee on precise 33 ms timer','Branded daily and Friday weekly PDF+CSV management briefings; manual background export; HTML email','Twenty-one owner-supplied celebration clips shuffled on best-hour records only','Today class counts and owner-specified kg/EPU estimates','Native 640x360 live view with original-preview fallback; background PNG encoding retained','Optional sign-in shortcut installer and duplicate-instance lock','Camera stays connected outside shift; count gate remains weekday 05:00–17:05 Brisbane','Experimental shared three-line counter with adjustable top/bottom and horizontal span','OAK-only production input and separate on-screen video tester','Statistics dashboard with equal vertically stacked camera previews, live tyres-per-minute and next-best-hour cards, shift average updated through the current hour, primary-only counting, and 21 shuffled best-hour celebration clips','Additive database indexes and shift-only dashboard query','One-class OAK foreign-object blob and YOLOv8 tensor decoder; one email per confirmed object track; alarm clears after three seconds without detection','Malformed foreign-model output is isolated from the tyre capture stream and surfaces as a foreign-detector fault'],
 physical_site_validation=False,windows_exe_built_in_this_environment=False,speaker_playback_verified=False,
 limitations=['Host-side count logic changed; counting accuracy must be compared with a hand count.','Source checks cannot guarantee camera, network, Windows DLL or speaker behavior on the yard PC.'])
(ROOT/'BUILD_COMPARISON.json').write_text(json.dumps(report,indent=2))
(ROOT/'BUILD_COMPARISON.txt').write_text('WORKING BUILD VS CURRENT BUILD\n\n'+
 '\n'.join(report['checks'])+'\n\nINTENTIONAL CHANGES\n'+ '\n'.join(report['intentional_changes'])+
 '\n\nREADINESS\nSoftware compatibility checks passed. Use a separate trial folder and preserve existing data/reports.\nBuild the Windows EXE with the included workflow. Before production, close other OAK apps, run\nRUN_OAK_HARDWARE_TEST.bat (tyre-only, 60 seconds, no production counts) and use the sound test\non the actual PC. Then hand-check counts on representative conveyor footage. Keep the old\nworking build for rollback. Camera connectivity, live accuracy and physical sound are not\nverified by these offline checks.\n',encoding='utf-8')
print('PASS: retained source contracts and dependency integrity; authorized OAK preview and foreign-detector changes are accounted for')
