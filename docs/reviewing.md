# Review series and view the summary

```mermaid
flowchart TD
    accTitle: PIXL Validate review workflow
    accDescr: A source is scanned and given a use case. Reviewers decide each series in order. A decision counts only while the series' files are unchanged; a study is rejected once all its series are decided and any is invalid.

    signIn["Sign in"] --> sources["Sources: scan a source<br/>and give it a use case"]
    sources --> next["Review: next undecided series<br/>in study and series order"]
    next --> inspect["Inspect the first and last images<br/>and the first instance's metadata"]
    inspect --> decision{"Record a decision<br/>Optional notes"}
    decision -->|Valid: no PID found| saved["Decision and a copy of the<br/>first instance are stored"]
    decision -->|Invalid: PID found| saved
    saved --> more{"More series<br/>to decide?"}
    more -->|Yes| next
    more -->|No| status["Study rejected if any series<br/>is Invalid"]
    status --> summary["Summary: status per series,<br/>Review again, exports"]
```

## Prepare a source

1. Sign in. If Chrome warns that the connection is not private, see
   [Accept the certificate in Chrome](deployment.md#accept-the-certificate-in-chrome).
2. On **Sources**, find the source. Sources are discovered each time the page
   loads: each mounted folder of DICOM files, each folder of zips, and the
   included examples.
3. Choose **Scan**. The scan reads every DICOM header (not the pixel data) in
   the worker; the row shows progress and then **Scanned**. Choose **Rescan**
   after files change.
4. Type a use case and choose **Save**. Any reviewer can rename it later.
5. Choose **Review**.

Scan errors (unreadable files or zips) block review of the whole source until
the files are fixed and the source is rescanned. Warnings are listed on the
source and, for a series, on its review panel.

## Review a series

The review page shows one series at a time: the next undecided series in study
and series order. It shows the series' first and last images and the metadata
of its first instance. Select an image to open it at full resolution in a new
tab.

Choose **Valid: no PID found** or **Invalid: PID found**, with optional notes.
The next series appears straight away. Press **V** to record **Valid** from
the keyboard; the shortcut is ignored while you type notes and until both images
have loaded. The decision is stored with your
username, the time, the app version, a metadata snapshot and a copy of the
series' first instance.

A save is refused, and nothing is stored, when:

- someone else decided the series after you opened it;
- the source was rescanned and the series changed while you were looking;
- the series' first or last file changed since the last scan (rescan the
  source); or
- the series cannot be decided (see below).

Two reviewers working on the same use case are shown the same next series, so
the second to save is refused. Work on a use case one reviewer at a time.

## Expected source structure

A source may contain several studies and an optional patient-level folder:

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
```

The same hierarchy may be inside a zip. Series are identified by
`SeriesInstanceUID` within a study; files without one are skipped with a
warning. Each filename should contain a number matching `InstanceNumber`, and
each file should hold one frame.

The review page reports deviations such as missing hierarchy levels, DICOMs
outside a series folder, filename/`InstanceNumber` mismatches, multi-frame
instances, or mixed UIDs. These are warnings and do not by themselves prevent
review. Unreadable DICOM files and files with no `StudyInstanceUID` are reported
as errors and block review of that source to avoid approving an incomplete
series.

The first and last instances are chosen from the filenames alone: the extension
and any non-numeric prefix are removed and the remaining numbers sorted
numerically (`MR2.dcm` comes before `MR10.dcm`). If any filename in a series has
no number, or two share one, the series is listed under **series need fixing
before review** and cannot be decided until the files are renamed and the source
rescanned. If an end file has no pixel data, its panel shows **Image not found**.

## Rejected studies and changed files

A study is rejected once all of its series are decided for the use case and at
least one is Invalid. Review carries on with the other series either way.

A decision counts only while the series' files are unchanged. If a rescan finds
that files in a decided series were added, removed or changed, the series goes
back into the queue and shows as **Changed since review** in the summary. The
old decision stays in the log.

## View the summary

**Summary** is for audit. For each use case it shows how many series are Valid,
Invalid, changed since review and not reviewed, the percentage of decided series
that are Valid, and any rejected studies. Below that is one row per series with
its status, who decided it, when, and the notes. Filter by use case, status and
reviewer.

To correct a decision, choose **Review again** on its row. The series opens with
its current decision shown; saving records a new decision that replaces it, and
the old one stays in the log.

**CSV** and **Parquet** download the full decision log, for every use case or the
filtered one. Each row says whether it is the current, counting decision.

Staff can delete one use case's reviews: open **Delete this use case's
reviews**, type the use case name and confirm. Its reviews, their stored copies
and the use case itself are deleted, and the deletion is recorded under
**Deleted reviews**.

## Limitations

A **Valid** decision is not a guarantee that data is de-identified, and the app
is not for clinical decision-making. Previews do not apply DICOM windowing or
lookup tables. Binary metadata values are hidden and nested sequences are
summarised by item count.
