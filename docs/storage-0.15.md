# Storage 0.15.x

## Local data flow

F9 or automatic scoreboard watcher → transactional PNG and recognition job → recognition worker → persistent recognition result → review or confirmed match repository → derived exports.

SQLite is the source of truth. The screenshot and recognition task are one committed transaction: no external screenshot file can become an orphan. Recognition is independent from the GUI, and closing a review leaves its draft intact. Interrupted processing, including an auto-ready result not yet committed to history, is reset to pending at startup. Failed jobs retain the original PNG and can be retried from Match queue. Explicit discard erases the retained screenshot/result.

## Identity and field semantics

Every match has a UUID and every capture has a separate UUID. Only the game core's exact session ID (frame epoch and sequence), or an explicit user association, authorizes linking a capture. There is no score/character fingerprint matching in the live or repository save path. A session created from a scoreboard alone is unverified and requires review. Frame identities from an earlier process cannot be rebound to a later process. If a capture cannot be tied to the same session, select the existing match explicitly in the queue or confirm a new match.

Historical integer IDs remain stable. Version 1 archives without UUIDs never merge solely by scoreboard fingerprint: a repeated legacy history archive is recognized by its archive identity, while a different ambiguous archive is retained as separate history. Existing fingerprint and alias columns are kept for reading legacy transfers, not matching new captures. Unknown scores and maps are SQL NULL; MatchData and Encounter adapt these to the original UI's missing-value representation. Perk JSON distinguishes null (unknown) and empty string (verified absence). Unknown outcomes do not count as losses. Anonymous/bot seats do not create named player profiles.

Manual changes are audited at the level of each seat field, each individual perk, and map. Only a deliberate change gets manual priority; recapture can fill unrelated unknown fields even while an older history editor is open. If a capture was reassociated during review, the stale form cannot commit. History → Corrections allows undo of the most recent active correction of a field. Legacy match-level manual flags cannot be decoded into individual changes, so these rows receive conservative locks.

## SQLite and exports

The existing matches, encounters, player metadata and timeline tables remain. A versioned migration creates capture/job/result, field-source/correction, reference, export and storage-policy tables with a verified pre-migration database backup. Migration copies historical data in an atomic transaction, checks row counts and foreign keys, and converts only the known missing-score/map sentinels. WAL, FULL synchronous commits, busy timeout, foreign keys and FIFO admission are shared by repository, timeline, archive and recognition writers. History uses indexed SQL pages for unfiltered browsing. The derived CSV/Sheets tables are cached by a transactional revision.

CSV and Google Sheets are independent durable coalescing jobs. A newer revision requested while an export is processing is retained. An export error cannot roll back a match; the Storage window permits retry. Google synchronization retains its existing remote history safety check. The selective ZIP transfer is still available for settings/layout and compatible history; the complete SQLite backup is the lossless database transfer format (including pending captures, drafts, corrections and learned references).

## Backup and retention

Storage → Create full backup exports the consistent database, including committed WAL content. Storage → Restore prepares a validated copy and stops the application; the next launch restores before migration. The existing database is backed up before replacement. If the existing database is corrupt, its raw files are quarantined before a validated snapshot is installed. The source is not overwritten. If the application cannot open the database at startup, it offers selection of a backup before starting capture. The default daily backup retention is seven; the default confirmed capture retention is seven days. Both are configurable in Storage; pending/error/review captures are not pruned. Keep backup files private: they contain local match history and screenshots. No captured user material is committed to source control.

## Verification

Run the portable storage suite: python -m unittest discover -s tests -p test_storage_015.py -v

Run all application/integration tests on Windows with the existing requirements: python -m unittest discover -s tests -v

The portable suite exercises abrupt subprocess termination inside an uncommitted write, interrupted recognition recovery, queue ordering, exact identity separation, revision coalescing, migration with foreign keys, backups and restoration, seven-copy retention, recovery from a damaged database, and indexed paging with 50,000 fixture matches. The repository suite covers atomic capture commits and field-level correction locks. Real game capture and the Windows GUI must be acceptance-tested on the user's Windows machine.
