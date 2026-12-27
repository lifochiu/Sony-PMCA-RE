# Chinese menu restart on the Japanese Sony ILCE-7CR, firmware 2.01

A Japanese ILCE-7CR (A7CR, `CX89800_J1`) with both Chinese language entries enabled restarted when Chinese was selected. After the three resources listed below were restored, the owner could use **Traditional Chinese** and the selection survived a normal power cycle.

This is a replication on one camera. [Issue #769](https://github.com/ma1co/Sony-PMCA-RE/issues/769) describes the ILCE-7CM2 observation by Kookiejarz. [An earlier ILCE-7CR report by weslayxu](https://github.com/ma1co/Sony-PMCA-RE/issues/769#issuecomment-7680611549) covers the same model and firmware. This fork adds a dedicated workflow to PMCA and retains a standalone offline comparison tool.

## 在 PMCA 中使用

**只適用日規 ILCE-7CR（`CX89800_J1`）2.01。** 繁體中文已正常的相機不必再操作。若更新後版本不同，請保留可用的語言並停止。此版只做過離線驗證。早先成功的實機已有 35 個語言旗標開啟，也曾調整 `0x010d019f`。目前無法保證全新日規機只開兩個旗標就能解鎖，簡中顯示也未獨立實機驗收。

### 先離線核對

下載這個 fork 的程式碼，從 repo 根目錄執行 `python3 -m pmca.a7cr --gui`。已有完整 PMCA 環境的使用者也可以從 **Tweaks → A7CR 中文選單** 進入。無須 Font Care、外部控制器、額外的 Python 路徑或私有參考包。請自行提供下列原廠資料之一。

| 來源 | 程式如何處理 |
|---|---|
| 原廠 2.01 的 `firmware.tar` | 選「韌體檔」。核對整個封存檔的容量與 SHA-256，在記憶體讀取固定的六個項目，逐一核對大小、CRC-32 與 SHA-256。無須自行整理字型。 |
| 完整的 `firmware.tar_unpacked` 目錄 | 選「解包目錄」。保留目錄旁的 `config.yaml`。核對三份中繼資料、字型清單和三個字型。 |
| 只有 `BODYDATA.DAT` | 只能辨識完全相同的 2.01 更新包。若同層或 `unpacked/` 下已有上述資料，會接著核對。沒有可讀取的參考檔就停止，不會連線。 |

程式不會下載、解密或重刷韌體。其他機種、版本或重新打包的檔案可能無法通過核對。請勿自行放寬驗證。

### 依機身現況選擇一個操作

| 目前情況 | 操作 |
|---|---|
| 看得到中文，但選取後重開機 | 維持原本可用的語言，先執行「確認缺檔」。只要回應不明、存取被拒、檔案為空或內容不同，就停止。 |
| 確認缺少一至三檔 | 執行「補齊缺檔並重開複查」。會重查實機，只對兩次確認缺少的檔案要求授權。 |
| 看不到中文 | 先執行「檢查中文選項與字型」。確認字型齊全、旗標未開啟且已有可用復原備份後，才考慮實驗性的「開啟中文選項」。 |
| 已補檔並通過重開驗證 | 若中文已列出，略過旗標操作。相機恢復正常且閒置後，安全卸載並斷線，手動選繁體中文並再次關機、開機驗收。 |
| 四檔都吻合但仍會重開機 | 保留可用的語言並停止。請勿重複補檔、改區或覆寫備份。 |

**實機操作有風險。** 先確認機身版本、充足電量和復原備份。只接一台相機，選 MSC，關閉相片與同步程式。每次連線都要確認機型與版本。若 USB 或身分檢查失敗，請停止。中斷寫入可能造成相機無法正常開機，已完成的檔案不會自動回滾。

1. 補檔前核對檔名和大小，在 10 分鐘內輸入「補齊 N 檔」。macOS 每個階段都會開啟本機 Terminal。核對 Python 和程式路徑，只在系統的 Password 提示輸入密碼。Windows 使用目前權限與現有驅動。
2. 工具會再次核對缺檔清單，寫入前重查每個目標。每檔完整讀回並比較位元組和雜湊值後，才處理下一檔。退出前重查三檔和唯讀清單。
3. 只有畫面顯示「現在可以關機」後才關機。待指示燈熄滅再拔線，關機約 15 秒後接回同一 USB 埠，開機選 MSC。在 10 分鐘內完成重新連接並確認實際關機。這一階段只讀回清單和三檔。
4. 「開啟中文選項」獨立執行。需再次確認實驗性設定變更，macOS 的額外確認在 Terminal 中完成。此操作無法補檔，也不會替你選擇顯示語言。

## Running from source

Use Python 3.9 or newer. The short entry point needs only the standard library for offline checks and Tk for the GUI. Both commands below start offline. The file argument can also be the full unpacked folder.

```sh
python3 -m pmca.a7cr --gui
python3 -m pmca.a7cr /local/path/firmware.tar
```

For camera operations use a trusted source checkout with the [PMCA dependencies](../requirements.txt), libusb and compatible drivers for both MSC and service mode. A virtual environment keeps the Python packages together. Do not run the entire GUI as administrator. The same actions are available via `python3 pmca-console.py a7cr-chinese` and `python3 pmca-gui.py --a7cr-chinese`.

| `--action` | Behavior |
|---|---|
| `local` (default) | Check the source only. No USB access. |
| `scan` | Read the control list before and after the three resources. Require repeated evidence of absence. |
| `repair` | Run a fresh scan, ask for the exact missing subset and check the same camera and port. Restore only missing files, verify each immediately and repeat the checks before exit and after a physical restart. No settings writes. |
| `check` | Verify the resources and inspect the two Chinese visibility flags without changing them. |
| `enable` | Experimental. Requires a separate explicit confirmation. Uses PMCA's full backup transfer to change only disabled flags among `0x010d0096` and `0x010d0097`. Rejects read-only targets and changed snapshots. Verifies the result. |

Live commands require an interactive terminal or the GUI. Exit code 0 indicates the chosen action completed, 1 reports a verified missing resource or hidden entry during inspection, and 2 indicates a stopped or incomplete operation. A file check cannot establish that a menu renders correctly.

### Platform and safety boundaries

- **macOS** runs the source worker with the selected Python interpreter in isolated mode. Terminal requests system authorization separately for each operation. Review the checkout, interpreter and dependencies before granting access. User-site packages alone may be unavailable in isolated mode. Keep the program and reference files on a local drive. The private request expires after five minutes. No password is passed to PMCA.
- **Windows** uses existing USB access and requires a compatible driver with no mounted camera storage. The tool does not install drivers or request elevation. The Windows backend has only been tested with generated device data.
- **Other platforms** support local checks. The existing PMCA language path is available where service mode works. The missing-file repair flow requires macOS or Windows.
- **Source verification** accepts the matching stock archive (1,134,543,360 bytes) or a complete extracted tree. The [reference profile](../pmca/a7cr/reference.py) pins both formats. A matching raw update alone cannot supply the resources. It must be accompanied by the readable archive or tree.
- **Device verification** checks the model and version in MSC, then the Japanese region in service mode. The integrated file client uses only the four canonical paths. Its access on a physical 2.01 camera remains unverified. A denied selection, an ambiguous response, a failed control check or error 128 stops the operation. There is no alternate path or overwrite option.
- **Privacy** keeps the device identity in memory. Font tasks read region status without downloading a backup. Language settings use an in-memory backup. Do not upload your firmware, resources, device identifiers or backups.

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
