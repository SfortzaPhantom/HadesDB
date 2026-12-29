# Model labels

The browser reads `heroes.json` locally for English search labels by four-digit model ID. It contains no models or images.

## Global model resolution

`game_names.py` checks the selected game's localization tables, character parameters, exact skin IDs and speaker references. `chibi_names.py` links the actual model field to its owner or NPC record. A speaker match is labeled as an inference. Multiple characters can use the same prefab.

`forms.json` is a small set of reference labels indexed by **the exact Global prefab key**. Each record contains the model code, display label and an optional owner ID. The lookup also requires a matching logical path. For example, 6071 references 109400 weapon resources for Hel and 6072 references Osiris resources for 1111 and 6052. The 6054 rig contains the 1081 motorcycle node. Other descriptive labels indicate visible geometry or object roles, without claiming an official translation. A changed prefab key requires a new review. Labels never merge records.

## Historical reference coverage

In the PC 307/334 v5.3.6 manifest, 117 of the 132 paths matching `comchar/assets/comchar/artresources/char/hero/NNNN.ys` had reference entries. The table included all 88 IDs starting with 1 and 29 of 44 starting with 6. A bundle does not guarantee a renderable standalone model.

The old snapshot lacked reliable labels for 6034, 6045, 6046, 6051, 6054, 6055, 6070, 6071, 6072, 6075, 6076, 6100, 6124, 6132 and 6148. Preserve numeric IDs even where two entries have identical display names, as with Osiris 6052 and 6053.

## Reference provenance

- The first 66 name and form pairs came from [Skuld DB](https://aethergazer.nagami.moe/modifier). Each link includes an ID, as in [1084](https://aethergazer.nagami.moe/modifier/1084) and [1284](https://aethergazer.nagami.moe/modifier/1284).
- The remaining 18 playable forms were matched by numeric ID using the [BWiki table](https://wiki.biligame.com/dhmmr/index.php?title=筛选页面:修正者筛选&oldid=22493). English labels were cross-checked against [Mimir teams](https://mimir.cat/teams/), [Xihe](https://mimir.cat/huaiyang/profile/), [Ookuninushi](https://mimir.cat/astrolabe/profile/) and [Pocket Gamer](https://www.pocketgamer.com/aether-gazer/tier-list/).
- IDs 1001, 1029, 1036 and 1069 were compared with the [character ID table](https://aethergazer.top/%E8%AE%BE%E5%AE%9A/%E8%A7%92%E8%89%B2id%E8%A1%A8). Jianbing uses pinyin.
- The [entity ID table](https://aethergazer.top/%E8%AE%BE%E5%AE%9A/%E5%AE%9E%E4%BD%93id%E8%A1%A8) supplied context for 6xxx search labels. English descriptions may differ from game localization. The Osiris form was checked against the [ability description](https://aethergazer.nagami.moe/modifier/1111).

The earlier sample of 13,348 PC files lacked the `textureconfig/` bundles listed in its manifest. The `atlas/1084.ys` bundle held ability icons. Check the current inventory directly before treating any asset as missing.
