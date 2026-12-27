# Chinese menu restart on the Japanese Sony ILCE-7CR, firmware 2.01

A Japanese ILCE-7CR (A7CR, `CX89800_J1`) with both Chinese language entries enabled restarted when Chinese was selected. After the three resources listed below were restored, the owner could use **Traditional Chinese** and the selection survived a normal power cycle.

This is a replication on one camera. [Issue #769](https://github.com/ma1co/Sony-PMCA-RE/issues/769) describes the ILCE-7CM2 observation by Kookiejarz. [An earlier ILCE-7CR report by weslayxu](https://github.com/ma1co/Sony-PMCA-RE/issues/769#issuecomment-7680611549) covers the same model and firmware. The accompanying tool provides a reproducible offline check for the A7CR reference set and local copies.

## What was observed

- The [language tweak](../pmca/platform/tweaks.py) changes which languages are enabled. Seeing Chinese in the list does not establish that the required resources are present.
- Changing region-related backup properties did not resolve the reboot. Those changes were reverted before the successful repair. No model or region conversion was needed.
- The reference package contained both Chinese fonts. The on-camera list at `/usr/share/app/fontlist.dat` matched the stock file. Earlier attempts to read individual files had also returned generic errors. A read error alone is inconclusive.
- The final pre-repair check of the exact `/tmp/images/` paths found all three files absent. Identical names elsewhere in a firmware image do not establish what the menu can load.
- Each missing file was restored from the matching 2.01 update, read back in full before proceeding and checked again before leaving the session. All three matched after a normal power-off and restart. The control list remained unchanged.
- The owner separately confirmed the Traditional Chinese menu worked after restarting. Simplified Chinese, battery removal and persistence across firmware updates were not tested in this case. Restoring three files together does not establish which individual file was necessary.

## Reference set

The source directory below `firmware.tar_unpacked` is `0800_appli/tmp/images/`. The update manifest is `0801_appli_sum/appli.sum`. The control list is read-only.

| File | Bytes | CRC-32 | Before | Immediate readback | Before exit | After restart |
|---|---:|---|---|---|---|---|
| `Sony_DI_Icons.ttf` | 622,344 | `603c124b` | Absent | Match | Match | Match |
| `MYingHeiC-Big5-SJ_wIcon.ltt` | 1,150,740 | `4f5e5327` | Absent | Match | Match | Match |
| `MYingHeiC-GB18030-SJ_wIcon.ltt` | 2,054,740 | `df498135` | Absent | Match | Match | Match |

## How the repair was verified

1. Confirm the actual camera model and firmware in the camera menu. If either differs, stop. Preserve a working menu language. The language entries were already enabled in this case.
2. Check the matching stock files locally. On the camera, the control list was checked before and after the three paths. Each missing result had to repeat. A timeout, a generic read error or an empty response is inconclusive.
3. In a separate, explicitly authorized maintenance session, recheck each absence immediately before restoring the corresponding stock file. Skip matching files and stop on any other difference. The control list is never a restoration target. The offline checker does not perform this step.
4. A successful transfer alone is insufficient. Compare a complete readback against the reference before proceeding to the next file. Recheck all three and the control list before ending the session. Stop on any failed comparison.
5. Once the camera has returned to normal operation, power-cycle it and independently verify all four resources again. Check the menu separately and verify that the chosen language survives another restart.

If a camera cannot boot normally, or all four resources match but the reboot persists, this report does not establish a remedy. Avoid repeating the restore.

## Reproduce the comparison offline

Use your own unpacked ILCE-7CR 2.01 update. Keep `config.yaml` next to `firmware.tar_unpacked`. The [checker](../tools/a7cr_fonts.py) uses the Python standard library. It checks size, CRC-32 and SHA-256 for the three files, the control list, `config.yaml`, `0110_backup/MainDest.txt` and the manifest. Exact metadata fingerprints intentionally limit this check to the known extraction. A different unpacker or line ending can produce a mismatch.

Run from the repository root with the camera disconnected.

```sh
python3 -B tools/a7cr_fonts.py /local/path/firmware.tar_unpacked
```

If you already have independent local copies from before and after a restart, put the three files and `fontlist.dat` directly in each directory. Use separate local directories outside this checkout.

```sh
python3 -B tools/a7cr_fonts.py /local/path/firmware.tar_unpacked --snapshot /local/first --after-restart /local/second
```

| Exit code | Meaning |
|---|---|
| 0 | All supplied sets match. Without a snapshot this covers only the reference. |
| 1 | At least one local snapshot file is absent, unreadable, unstable or different. |
| 2 | Invalid arguments or unverified reference. |

The checker never opens USB, sends data, copies files or modifies the camera. A local absence may simply mean the file was never collected. It cannot prove a restart occurred or a menu works. Do not infer permission to write from its output. If the menu already works, leave the camera unchanged. Do not overwrite different files or reuse this profile for other models or firmware versions.

Keep firmware, fonts, snapshots, serial numbers, private keys and raw camera data out of commits and issue reports. The [tests](../tests/test_a7cr_fonts.py) use generated data only.

```sh
python3 -B -m unittest discover -s tests -p 'test_a7cr_fonts.py' -v
```
