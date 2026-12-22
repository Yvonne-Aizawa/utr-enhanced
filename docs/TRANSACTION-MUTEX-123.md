# Proposed transaction mutex for experimental BZ.6.6.123 persistence

At reference `f73fe80518be847e2fd4a3f4581b9ef5d21063ae`, the host selects an owner directory under `/tmp/utr123-operation` and invokes several device commands. A directory can identify the transaction after a command exits. Its existence cannot tell recovery whether a disconnected command is still changing the device.

## Admission and ownership

Use one exclusive device-local flock for all experimental install, removal and recovery requests. Provision a root-owned 0700 runtime directory once per boot. Open a fixed, root-owned 0600 regular lock file there without following links. Keep its inode for the entire boot, outside the removable journal and staging trees. Never unlink or replace it to clear contention. Failure to validate the directory, file, or lock support refuses the operation.

The authenticated root maintenance caller supplies the expected device, boot ID, transaction ID (a fresh 128-bit random value per transaction), and expected phase. The ID distinguishes operations and grants no privilege. The device worker opens the lock independently and acquires it with a bounded wait. On timeout it returns busy without touching state. **After acquisition**, reopen the current private journal by its canonical path and validate the complete record, owner, boot, device, phase and applicable firmware and baseline gates. Reject missing, malformed, retired or mismatched records before any effect. Retries of later phases cannot begin transactions.

Only an explicit begin may create a journal. While holding the mutex, verify journal absence, the device and boot identity, and the private host baseline. Then exclusively create a private admission marker named for the validated, fixed-width hexadecimal transaction ID in a separate root-only directory provisioned for this boot. Record admission before creating the journal or issuing any transaction effect. An existing marker rejects the begin as a replay. Any other marker creation failure refuses admission. Keep every marker until reboot, including after journal retirement or a crash between admission and journal creation. Recovery requires the active journal. A marker alone never authorizes continuation.

## Critical section and lifetime

Obtain operator consent and prepare host inputs before entry. The outer worker holds the device lock continuously from admission through LCD handoff, service teardown, staging, any rollback, flash command, full readback, service disposition and journal update or retirement. Uploads go into private inert storage. Only the locked worker may activate them. Recovery follows the identical entry path. Journal each intended effect before issuing it, using checked, atomic private-file replacement. On journal failure stop before the next effect. Retire only after all postconditions and readback agree.

Acquire in order: host operation lock, device transaction lock, then any required subsystem lock. Release in reverse. Nested steps use the admitted worker context and never reopen the transaction lock. Subsystem workers never request an outer lock. Bound waits and fail closed on contention. Never wait for host input while holding a device lock.

SSH transports requests and results. Losing the connection cannot cancel ownership. Run the device worker independently of the session. Use close-on-exec on the lock descriptor and explicitly close forked copies before unrelated work, including service restart and daemon launch. A worker that delegates a synchronous mutating command must deliberately share its **same open file description** with that specific foreground process until its last effect completes. The parent retains its copy while waiting and closes it only after final verification. Neither process explicitly unlocks the shared description. This preserves exclusion even if the parent dies first. This requires auditing each mutator for descriptor closure, daemonization and descendant inheritance. If a command cannot meet this contract, refuse that path. A shell wrapper holding the only copy while a surviving child writes is insufficient.

## Interrupted operations and reboot

After a crash, acquire normally and validate the journal again. Compare live state and fresh full flash readback with the private baseline and intended image. Restore staged RAM only when original flash and the expected staged state are proven. A verified target image permits finalization after all remaining postconditions are checked. Mixed or unreadable state requires operator inspection with evidence retained. Do not retry an uncertain flash write or issue a compensating write.

Reboot destroys runtime locks, admission markers and journals. Keep an outstanding private host journal before beginning any device mutation. Bind it to the device and boot. On boot change or lost evidence, block continuation and fresh qualification until an operator reconciles the recorded baseline and observed image under the new boot's mutex. A stale request cannot reconstruct its old journal. This design assumes one designated maintenance host and cooperating device-side mutators.

## Evidence

`python3 tools/test-transaction-mutex123.py -v` exercises kernel flock contention with temporary files and independent host processes. It models a disconnected transport, a paused writer, stale admission and process death. Device command descriptor lifetimes, actual LCD/service behavior, reboot and flash recovery require separate physical hardware evidence.
