# OAK three-class classifier — owner-authorized production trial

New classifier: MobileNetV2, RGB224, three logits ordered Passenger / Standard SUV / Heavy4x4.
Model ONNX SHA256: b822d11cb660a6e89c2e3e38879c766b0fa7279e59991fd059ded8ac94832209.
Compiled RVC2 OpenVINO2022.1,2SHAVEs/2CMX,FP16 weights,U8 RGB input. ImageNet mean/std embedded once. Conversion details and original test metrics are under rvc2_models/size_classifier.

## Production behavior
- Retain the existing OAK detection/tracking/counting network. The new detector's same-clip held-out recall was77.84%, so replacing it could introduce missed counts. Its supplied checkpoint is not made the live detector.
- With the Admin three-class production trial selected, use the new OAK classifier for new accepted tyre crossings. At most3 requests per track, at least250ms apart, only isolated confident detections centred near the training zone. Require2 responses with averaged top-class probability>=60%; otherwise Passenger.
- Classification is asynchronous, one request in flight, bounded queues and256 cached tracks. No CPU neural inference and no per-tyre snapshot writes are added. Ignore late/unmatched outputs and discard requests after1.5seconds.
- The accepted crossing is held for up to90 processed frames or8seconds so the tyre can reach the classifier reference zone. Commit exactly once with the ORIGINAL crossing timestamp. Shutdown/pause flushes pending crossings to their available class, otherwise Passenger. Counting lines and overlap+1 logic remain unchanged.
- Old OAK class vote and previous belt-size rule result are saved observe-only in Admin AI Review, alongside the new class. Neither adds a second count. Disabling the trial returns NEW crossings to original OAK labels; historical rows are unchanged.
- No extra dashboard panels. The usual three-class production cards show committed totals.

## Size semantics and limits
Passenger includes all measured sizes below680mm with no lower class/cutoff. Standard SUV680..759mm, Heavy4x4>=760mm were the provisional training targets. The learned model can disagree with those estimates; it does not output a physical measurement. Old geometric diameter is stored separately as observe_only_diameter_mm. Do not describe its predicted class as a confirmed tyre fitment or construction class.

The classifier achieved13/14 correct same-clip test tyres (92.86% raw accuracy,83.33% balanced accuracy). Only2 Passenger and2 SUV tyres were in that holdout; one Passenger was predicted SUV. No independent future-day acceptance has been performed. Training metadata correctly retains production_ready:false; the integration is an owner-authorized trial, not a certification of accuracy.

## Deployment check
Close the current app and back up data/reports before replacing application files. Keep the existing data and reports folders. In Admin leave the3-class OAK classifier production trial selected, confirm1180mm belt calibration and reconnect the camera. Check several known Passenger/SUV/Heavy4x4 tyres and review both old and new labels under AI Review. Verify stream smoothness and classifier fallback rates on the actual OAK-D; no physical device was connected during software tests.
