# Shredder shift-end readings

On the main dashboard, select **Enter shift meter**, enter the cumulative hours shown on the meter, then select **Confirm & save reading**. The date defaults to Brisbane today; select another date for a missed entry. A photo is optional; **Save photo only** leaves a new reading unconfirmed. Use the existing admin PIN to edit. The main card shows dated OEE, Availability, Performance and assumed Quality, or a pending reason. Use **Advanced shift options** in that same dashboard dialog for resets, overtime or photo ZIP imports. Use **OEE settings** beside the meter button to set ideal EPU tonnes/hour, weekday finish and planned breaks. The default OEE window is Brisbane **05:00–17:00**, with **0** planned break minutes (previously saved break settings are preserved). This does not change the counting window. Admin **Shredder Hours / OEE** keeps read-only history, saved photos and OEE settings, not a second meter entry form.

The dashboard shows the latest checked completed shift: actual running hours,
recorded production tyres, and recorded tyres per actual running hour. The
hour meter was confirmed by the owner to advance only while the shredder runs.
It is separate from scheduled-hours and existing pace calculations.

Two further figures show estimated tonnes per running hour for the displayed
shift and the current Brisbane calendar month's average. The monthly average
is total estimated tonnes divided by total matching running hours across checked
shifts with valid readings and recorded counts, not an average of daily rates.
The app's existing weight factors apply: passenger 8 kg, SUV/4x4 16 kg, truck 45 kg.
Unclassified tyres (including unclassified overlap additions) have no assumed
weight: they remain in tyre counts and are explicitly shown as excluded from
tonnage. An all-unclassified shift has no tonnage rate. These are weight estimates,
not weighbridge measurements. Missing shifts/counts and zero-hour shifts do not
contribute to the monthly rate. Partial month coverage is available in its tooltip.

From the dashboard, open **Enter shift meter**, select the shift date, enter the cumulative TOTAL HOURS
reading, optionally attach the meter photo and supervisor sheets, check that
the shift is complete and the reading verified, then save. The previous checked
weekday shift-end reading supplies the opening value. A first reading is a
baseline; missing prior shifts leave the rate pending. A known opening/reset
can be entered with an explanation. Negative, future, weekend and over-24-hour
shift deltas are rejected or flagged. All reading edits retain a history.

**Import daily photo ZIP** groups photos by filename date. An optional
`meter_readings.csv` with `day,meter` columns supplies proposed values only.
Imported values require operator checking and saving. Existing checked readings
and duplicate images are preserved. Double-click an attached photo to open it.
No OCR or automatic WhatsApp connection is enabled by this feature.

Rates use primary OAK counts from the same Brisbane weekday 05:00–17:05 window,
including automatic additions already committed to those totals. Test/replay
sources and out-of-window/future counts are excluded. No recorded counts is
shown as unavailable, not proof of zero production. Camera gaps can still make
recorded throughput lower than physical throughput. Missing data and zero
running hours never yield a fabricated rate.

Readings, history and evidence stay in `data/machine_hours`. They are separate
from the production database; this feature does not change tyre counts, model
settings, overlap rules, alerts or earlier reporting. Photos are imported locally
by the operator, never published to the source repository. Dashboard reads use
the existing background review reader and are joined during app shutdown.

