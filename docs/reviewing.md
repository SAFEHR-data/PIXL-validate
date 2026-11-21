# Review files and view results

## Review a folder

1. Sign in on **Login** with a reviewer account.
2. On **Setup**, select an example, upload a folder, or choose a mounted
   folder. Enter a use case and select **Start reviewing**.
3. On **Review**, select a `.dcm` file. Inspect its first and last decoded
   frames and the displayed DICOM metadata.
4. Choose **Valid: no PID found** or **Invalid: PID found**. Add optional
   notes before saving the decision.

The app records the signed-in username, use case, file path, decision, notes,
timestamp, and a copy of the DICOM file in SQLite. A file already reviewed by
any reviewer is not offered again for that use case.

The prototype treats each DICOM file as one series and its containing folder
as a study. Rejecting a file marks its parent folder as rejected for the same
use case, so other files in that folder are no longer offered in the queue.
Review a folder per use case; use a different use case to start a separate
queue.

## View the summary

Open **Summary** to see review totals, accepted and rejected counts, acceptance
rate, a breakdown by use case, and the decision history. Filter the history by
use case, folder, reviewer, or decision. Counts represent saved decisions, not
unique files or remaining queue items. Use **Refresh** to load newer decisions.

## Review limitations

This prototype does not guarantee that data is de-identified and is not for
clinical decision-making. It previews the first and last frames available in
the selected file; it does not apply DICOM windowing or lookup tables. Binary
metadata values are hidden and nested sequences are summarized by item count.
Compressed image data may also require decoding plugins that are not included.

Use the pydicom test samples to explore the workflow. Do not review patient,
production, or otherwise identifiable data unless the use has been explicitly
approved and appropriate security, access, and retention controls are in place.
