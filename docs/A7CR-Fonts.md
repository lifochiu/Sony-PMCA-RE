# Chinese menu restart on the Japanese Sony ILCE-7CR, firmware 2.01

A Japanese ILCE-7CR (A7CR, `CX89800_J1`) with both Chinese language entries enabled restarted when Chinese was selected. After the three resources listed below were restored, the owner could use **Traditional Chinese** and the selection survived a normal power cycle.

This is a replication on one camera. [Issue #769](https://github.com/ma1co/Sony-PMCA-RE/issues/769) describes the ILCE-7CM2 observation by Kookiejarz. [An earlier ILCE-7CR report by weslayxu](https://github.com/ma1co/Sony-PMCA-RE/issues/769#issuecomment-7680611549) covers the same model and firmware. This branch adds a dedicated workflow to PMCA and retains a standalone offline comparison tool.

## 在 PMCA 中使用

**只適用日規 ILCE-7CR（`CX89800_J1`）2.01。** 若目前繁體中文正常，請維持現況。若更新後版本不同，請保留可用的語言並停止，不要把新版本當成 2.01 操作。原先成功的機身早已開啟包括簡繁中文的 35 個語言旗標，也曾調整 `0x010d019f`。這次補檔沒有改動這些設定，不能據此推斷全新日規機只需兩個旗標。

使用本分支原始碼啟動 `pmca-gui.py`，選 **Tweaks → A7CR 中文選單**。也可用 `python3 pmca-gui.py --a7cr-chinese` 直接開啟。請選擇自己的 `firmware.tar_unpacked` 或上一層資料夾，保留同層的 `config.yaml`。每次只執行一個選項。

| 目前情況 | 建議操作 |
|---|---|
| 還沒接相機 | 選「核對原廠參考檔」。七檔吻合只表示本機參考資料正確。 |
| 看得到中文，但選取後重新開機 | 先用「確認缺檔」。需要下方的 macOS Font Care 控制器。一般 PMCA 讀取失敗不能證明缺檔。 |
| 確認有缺檔 | 選「補齊缺檔並重開複查」。重新掃描後，逐項確認檔名和大小。只允許本次仍缺少的項目。 |
| 完全看不到中文 | 先用「檢查中文選項與字型」。四檔都正確且旗標未開啟時，才考慮實驗性的「開啟中文選項」。原本的「Unlock all languages」不會補字型。 |
| 四檔都吻合，選中文仍會重開 | 保留可用的語言並停止。不要重複補檔、改區或覆寫備份。 |

開始實機操作前，請先確認有可用的復原備份及充足電量，只接一台相機，選 MSC 並關閉相片與同步工具。機型與版本需由機主在相機上確認。原生 PMCA 操作還會從 MSC 讀取機型和版本，並檢查機身區域。Font Care 依照機主確認的版本執行，會核對參考包與連接的機身。任何寫入都可能使相機無法正常開機，操作期間請勿休眠、斷電或拔線。

補檔時依畫面輸入「補齊 N 檔」，只在本機 Terminal 核對項目並授權。逐檔讀回與退出前複查都通過，且畫面顯示「現在可以關機」後，才關機。待燈熄滅，拔線並保持關機約 15 秒，接回原 USB 埠開機選 MSC。確認實際重開後，再次唯讀核對。中途失敗不會撤銷已寫入的檔案。完成後確認相機閒置，安全卸載並斷線，再由機主驗收繁體中文及下一次開機是否保留。簡體中文尚未獨立實機驗收。

## Running this fork

Run the source from this branch using a Python environment with the [usual PMCA dependencies](../requirements.txt). For the integrated GUI, use Python with Tk. The standalone [local comparator](../tools/a7cr_fonts.py) below only needs the standard library. The following commands do not access a camera.

```sh
python3 pmca-console.py a7cr-chinese --help
python3 pmca-console.py a7cr-chinese /local/path/firmware.tar_unpacked
python3 pmca-gui.py --a7cr-chinese /local/path/firmware.tar_unpacked
```

The optional `--action` selects one of the operations below. Live operations require an interactive terminal or the GUI and a fresh model/version confirmation. Exit code 0 means the chosen action completed, 1 indicates missing files or hidden entries from a check, and 2 means the operation was cancelled, unsupported or incomplete. No result establishes that a menu renders correctly.

| Action | Device access | What it establishes |
|---|---|---|
| `local` (default) | None | Matches the seven local files against the pinned reference. |
| `scan` | Font Care, read-only | Checks the control list and three runtime paths, requiring a repeat observation of any absence. |
| `repair` | Font Care, separate write confirmation | Runs a fresh scan, restores only approved missing files, reads each back, verifies all before exit and repeats the checks after a physical restart. Leaves language settings unchanged. |
| `check` | PMCA service mode, read-only | Checks the Japanese region, both language flags and four resources. A generic file error, including 128, is inconclusive. |
| `enable` | PMCA service mode, separate settings confirmation | Experimental. Enables only disabled entries among `0x010d0096` and `0x010d0097` after both checks pass. It does not select a language. |

**Native PMCA operations** use the existing libusb service-mode driver. Safely unmount camera volumes first. The settings reader parses the backup in memory. The experimental action uses PMCA's full backup transfer to apply a narrow patch. It checks the entire snapshot again after confirmation, rejects read-only targets, checks the result and never changes the region, `0x010d019f` or the other language flags. Any failed device or resource check prevents activation, even if an earlier Font Care check succeeded. There is no automatic fallback to a different transport. No camera has been used to validate this new two-flag action.

### Optional Font Care integration on macOS

**This checkout alone cannot restore files.** For `scan` and `repair`, you need the original matching **A7CR Font Care 1.2.0** macOS bundle and its matching `Python/src` directory. They are private local dependencies. There is no package to download from PyPI. Windows and Linux users can use the offline checker and the PMCA operations where their existing drivers support them. This bridge is for macOS source runs only.

On a Mac with that release, create a private directory outside the checkout as a normal user. Replace the example paths with local ones. The [link tool](../tools/link_a7cr_fontcare.py) verifies the pinned source fingerprints, executable, resource manifest and code signature. It prepares a local copy of the unprivileged controller bound to that app. It does not change the app or access USB. The selected parent directory goes on the Python path only for the process you start.

```sh
python3 tools/link_a7cr_fontcare.py /local/A7CR-Font-Care-1.2.0 /local/private/pmca-controller
PYTHONPATH=/local/private/pmca-controller python3 pmca-gui.py --a7cr-chinese
```

Use the same `PYTHONPATH` for `pmca-console.py`. Keep the original app in place. Use a new destination to recreate the binding after a move. Do not install a similarly named package or bypass a failed signature check. Missing controller support disables the two Font Care options in the GUI. The app's own Terminal authorization, device binding, storage checks, short-lived approval and per-file readback rules remain in effect. Never share the generated controller folder, backups, serial numbers or device logs.

### Offline tests

```sh
python3 -B -m unittest discover -s tests -p 'test_a7cr*.py' -v
```

The tests use generated files, an in-memory settings fixture and simulated sessions. The observed camera result below comes from the earlier owner-supervised procedure. The integrated fork has only been exercised offline.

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
