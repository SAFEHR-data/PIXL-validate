# Review files and view results

```mermaid
flowchart TD
    accTitle: PIXL Validate review workflow
    accDescr: Both valid and invalid series decisions and a copy of the file are saved. Review continues through the current series in a folder. The study is rejected only after all current series are reviewed and at least one series' latest decision is invalid.

    signIn["Sign in as a reviewer"] --> setup["Choose a source and folder<br/>Examples · Upload · Mounted folders"]
    setup --> useCase["Enter a use case"]
    useCase --> select["Select an unreviewed .dcm file"]
    select --> inspect["Inspect first and last frames<br/>and DICOM metadata"]
    inspect --> decision{"Record a decision<br/>Optional notes"}
    decision -->|Valid: no PID found| valid["Save decision and DICOM copy<br/>to SQLite"]
    decision -->|Invalid: PID found| invalid["Save decision and DICOM copy<br/>to SQLite; keep series recorded"]
    valid --> more{"More current series<br/>to review?"}
    invalid --> more
    more -->|Yes| select
    more -->|No| status["Study is rejected if any series'<br/>latest decision is invalid"]
    status --> summary["Summary: saved totals and review history"]
```

## Review a folder

1. Sign in on **Login** with a reviewer account.
2. On **Setup**, select an example, upload a folder, or choose a mounted
   folder. Enter a use case and select **Start reviewing**.
3. On **Review**, select a `.dcm` file. Inspect its first and last decoded
   frames and the displayed DICOM metadata.
4. Choose **Valid: no PID found** or **Invalid: PID found**. Add optional
   notes before saving the decision.

The app records the signed-in username, use case, file path, decision, notes,
timestamp, and a copy of the DICOM file in SQLite. It also stores the file's
Manufacturer, Study Instance UID, Modality, Series Number, and Series
Description tags, which appear on the Summary page and in the CSV download. A file already reviewed by
any reviewer is not offered again for that use case.

The prototype treats each DICOM file as one series and its containing folder
as a study. An invalid decision is saved for that series; it does not stop
review of other series in the folder. The study is shown as rejected only
after all current series in the folder have been reviewed for that use case,
and only if at least one series' latest decision is invalid. All saved
decisions and notes remain in the history; the latest decision for each
series determines its status. A latest invalid decision can still count if
that series file is later removed, provided the folder has at least one
current series. Older records without a source path remain in history but
cannot determine study status.

Review a folder per use case; use a different use case to start a separate
queue.

## View the summary

Open **Summary** to see review totals, accepted and rejected counts, acceptance
rate, a breakdown by use case, and the decision history. Filter the history by
use case, folder, reviewer, or decision. Counts represent saved decisions, not
unique files or remaining queue items. Use **Refresh** to load newer decisions.

The page also shows whether all reviews have been exported. If some are missing,
choose **Export now**. Do not copy patient details in your notes, instead describe what you found, for example "name visible in image".

## Review limitations

This prototype does not guarantee that data is de-identified and is not for
clinical decision-making. It previews the first and last frames available in
the selected file; it does not apply DICOM windowing or lookup tables. Binary
metadata values are hidden and nested sequences are summarized by item count.
Compressed image data may also require decoding plugins that are not included.

Use the pydicom test samples to explore the workflow. Do not review patient,
production, or otherwise identifiable data unless the use has been explicitly
approved and appropriate security, access, and retention controls are in place.
