# Review DICOM series and view results

```mermaid
flowchart TD
    accTitle: PIXL Validate review workflow
    accDescr: One valid or invalid decision is saved per DICOM series. The study is rejected only after all its current series are reviewed and at least one series' latest decision is invalid.

    signIn["Sign in as a reviewer"] --> setup["Choose a source root<br/>Examples · Upload · Mounted folders"]
    setup --> scope["Choose the entire folder or one study"]
    scope --> useCase["Enter a use case"]
    useCase --> select["Select an unreviewed DICOM series"]
    select --> inspect["Inspect first and last series images<br/>and first-instance metadata"]
    inspect --> decision{"Record a decision<br/>Optional notes"}
    decision -->|Valid: no PID found| valid["Save series decision and representative DICOM<br/>to SQLite"]
    decision -->|Invalid: PID found| invalid["Save series decision and representative DICOM<br/>to SQLite"]
    valid --> more{"More current series<br/>to review?"}
    invalid --> more
    more -->|Yes| select
    more -->|No| status["Study is rejected if any series'<br/>latest decision is invalid"]
    status --> summary["Summary: saved totals and review history"]
```

## Review a folder

1. Sign in on **Login** with a reviewer account.
2. On **Setup**, select an example, upload a folder, or choose a mounted
   folder. Choose **Entire folder** or **One study**, enter a use case and select
   **Start reviewing**. In study mode, choose the study path and UID.
3. On **Review**, select a DICOM series. Inspect its first and last decoded
   images and the metadata from its first instance. Choose **Zoom** below an
   image to open its full-resolution view; scroll to zoom and drag to pan.
4. Choose **Valid: no PID found** or **Invalid: PID found**. Add optional
   notes before saving one decision for the entire series.

## Expected source structure

The source root may contain multiple studies and may have an optional
patient-level directory:

```text
source_root/
  patient_001/                 # patient folder is optional
    study_001/
      ultrasound/
        image001.dcm
        image002.dcm
      nuclear_medicine/
        image003.dcm
        image005.dcm
  patient_002/
    study_001/
      ultrasound/
        image001.dcm
        image002.dcm
```

The same hierarchy may be inside a ZIP archive. Each instance filename should
contain a numeric part matching `InstanceNumber`, and each `.dcm` should contain
one frame. Study and series folders should each contain a single corresponding
`StudyInstanceUID` or `SeriesInstanceUID`. DICOM UIDs are used for grouping;
folder names do not need to match DICOM descriptions.

The review page reports deviations such as missing hierarchy levels, DICOMs
outside a series folder, filename/`InstanceNumber` mismatches, multi-frame
instances, or mixed UIDs. These are warnings and do not by themselves prevent
review. Unreadable DICOM files and files with no `StudyInstanceUID` are reported
as errors and block review of that source to avoid approving an incomplete
series.

The first and last images of a series are chosen from the filenames alone: the
extension and any non-numeric prefix are removed, and the remaining numbers are
sorted numerically (so `MR2.dcm` comes before `MR10.dcm`). Image geometry and
`InstanceNumber` do not affect the order. If any filename in a series has no
trailing number, or two filenames share one, the series cannot be reviewed until
the files are renamed.

The app records the signed-in username, use case, study and series paths and
UIDs, decision, notes, timestamp, and a copy of the first instance in SQLite.
It also stores the instance's Manufacturer, Study Instance UID, Modality,
Series Number, and Series Description tags, which appear on the Summary page
and in the CSV download. A series already reviewed by any reviewer is not
offered again for that use case. If the set of instances in a series changes,
the changed series is offered for review again.

An invalid decision does not stop review of other series in the study. A study
is shown as rejected only after all of its current series have been reviewed
for that use case and at least one series' latest decision is invalid. All
decisions and notes remain in history; the latest series decision determines
its status. Existing file-level review history remains readable. A legacy
series counts as reviewed only when all of its current DICOM files have
file-level decisions; a partially reviewed legacy series remains in the queue.

Review a folder per use case; use a different use case to start a separate
queue. Folder and study modes share decisions for the same use case; switching
scope does not start a new review or re-offer already reviewed series.

## View the summary

Open **Summary** to see review totals, accepted and rejected counts, acceptance
rate, a breakdown by use case, and the decision history. Filter the history by
use case, folder, reviewer, or decision. Counts represent saved decisions, not
unique files or remaining queue items. Use **Refresh** to load newer decisions.

## Review limitations

This prototype does not guarantee that data is de-identified and is not for
clinical decision-making. Each DICOM file is expected to contain one slice;
multi-frame files are reported as structural warnings. The preview does not
apply DICOM windowing or lookup tables. Binary metadata values are hidden and
nested sequences are summarized by item count. Compressed image data may also
require decoding plugins that are not included.

Use the pydicom test samples to explore the workflow. Do not review patient,
production, or otherwise identifiable data unless the use has been explicitly
approved and appropriate security, access, and retention controls are in place.
