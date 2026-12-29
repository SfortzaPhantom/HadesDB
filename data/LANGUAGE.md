# Local game languages

## Global PC 293/303

The reader uses the Global client's own localization keys. `game_text.py` joins the file ID index to the matching English and source-language Unity tables. `story_index.py` resolves dialogue, speakers, scenes, summaries and stage text without executing embedded scripts.

BattleTips in the Config TextAsset has numeric row IDs but the Global translation arrays use positions. The reader aligns matching runs of original text, verifies each original row and preserves the numeric ID. This avoids shifting the remainder of a chapter when a row is absent. In the verified Global sample all 12,416 nonempty BattleTips records had English text. Chapter 0 includes 150 English lines, including 88 for stage 1030002. For the separate 2,344 story scripts, 134,339 of 134,378 line references had English text. The reader shows the source text or an unavailable state if a translation is missing.

## Historical PC 307/334 snapshot

On 26 December 2026 at 20:04 UTC+3 the PC cache contained `config.ys`. Its Config TextAsset included Chinese in field 2 and English in field 3, with Japanese, Korean, Traditional Chinese, German and French columns also present.

Of 12,431 physical records, there were 12,430 distinct IDs and 12,415 nonempty Chinese entries. Five entries with Chinese characters and one numeric reference were excluded from 2,031 English candidates. The resulting 2,025 included four short punctuation-only lines. Another 10,390 had Chinese only.

| Content | Nonempty | English |
| --- | ---: | ---: |
| Main story | 5,753 | 326 |
| Event stories | 505 | 115 |
| Character battle dialogue | 1,872 | 536 |
| Tutorials and skills | 1,930 | 521 |
| Playable names | 57 | 23 |
| Other battle tips | 2,298 | 504 |

The earlier English column covered 56 scenes, 31 forms with tutorials and 29 forms with combat lines. Verthandi 1084 had a name, 17 tutorial lines and 18 combat lines. [Reference labels](SOURCES.md) are maintained separately. PC 307/332 scripts64 included Chinese StoryWordCfg tables. That sample did not contain a complete English script. The downloaded `widget/system/pool.ys` contained `pool_10001@en.prefab`. The English lip sync bundle was missing.

### Earlier partial scans

Before Config arrived, the first scan covered 16 manifests. Three Android manifests reached 307/332, seven iOS manifests reached 308/331 and six PC manifests reached 307/334. Only the PC files were installed. Of 65,538 paths in PC 307/334, 827 contained i18n and three were installed. The two battle panel images used the zh_cn locale. The index referenced 499 English lip sync files and one English interface prefab. Optional scripts and translation files were still absent. Voice manifests listed ja and zh.

- At 14:11:53 UTC+3, the reader inspected 12,822 UnityFS bundles out of 14,239 files. It skipped 1,417 media files. It examined 5,690 TextAssets, 146,134 MonoBehaviours and 35,885 MonoScripts. Most TextAssets were maps. A name in a technical path and two binary identifiers did not establish English localization.
- At 14:17:23, the inventory contained 15,180 files. The 941 additional bundles provided no matching text.
- At 14:33:55, 17,891 files included 16,474 UnityFS bundles. All 2,712 changed bundles were readable. Nine MonoBehaviours and no TextAssets were found in that batch. The last two files arriving during the scan were excluded.

### Reproduce a local check

```powershell
.venv\Scripts\python.exe -X utf8 -m unittest tests.test_story tests.test_artwork -v
.venv\Scripts\python.exe -B tests\check_language.py --index-only
.venv\Scripts\python.exe -B tests\check_language.py
.venv\Scripts\python.exe -B tests\check_language.py --since '2026-12-26T14:17:23+03:00'
```

The [marker scan](../tests/check_language.py) inspects manifest references and selected serialized strings. It skips media and does not dump source bundles. The time filter limits content inspection to added or changed files. A negative marker result cannot exclude text embedded in images, unrecognized formats or resources absent from the sample.
