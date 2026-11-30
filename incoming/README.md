# Incoming match batches

Every exact text submission received through `NewMatches.txt` is archived here before validation or master-list changes.

- Each batch is stored byte-for-byte as `batches/<sha256>.txt`.
- The hash makes workflow retries idempotent and prevents overwriting a different batch.
- Invalid batches remain archived and are not merged into `Matches.txt`.
- Successful batches are merged into `Matches.txt`, then both resource-specific outputs are compiled.
