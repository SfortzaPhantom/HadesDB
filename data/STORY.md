# Story resources in the local Aether Gazer cache

Verified on 26 December 2026. The PC cache was still growing. `config.ys` is shared by builds 332 and 334. The locally available `scripts64` at indexing time was the version from build 332. The index records its exact manifest key and loads the corresponding file.

## Reading a scene

The local `StoryCfg` table lists story IDs and Chinese titles. Each `storyconfig/story<ID>.lua.bytes` contains literal `Play<number>` references. A line is included only when its referenced ID occurs in one of the ten `StoryWordCfg` tables with content. The reader sorts distinct line IDs numerically. A scene can include alternatives or choices. This order does not simulate the game's branching logic. A stored speaker label is shown when present. A referenced character prefab indicates a related model and may differ from the speaker.

The index contains 2,345 readable scenes, including 903 main story entries, 618 event entries, 198 character entries and 626 other stories. The total is 134,400 scene-to-line references for 134,357 distinct lines. The metadata file contains ID ranges, titles and links. Original dialogue stays in the local cache and is read on demand. No game code is executed.

The Chinese story reader and the multilingual battle text reader use separate ID spaces. For example, StoryCfg ID `101091001` links to 87 non-empty lines of Chinese dialogue beginning with `109101001`. The adjacent video uses StoryCfg ID `101091002` and file `SofdecAsset/story/story_1010910.usm`. BattleTips for stage `1010910` contains 17 English entries. The two sets of lines should not be treated as parallel translations.

## Artwork, movies and chapters

- `CollectPictureCfg` contains 909 entries, including 854 pictures in `comsingle/textureconfig/background` and 55 loading images. When available, the explicit `chapter_id` and `wedding_role_id` are used. Character story picture IDs with the established type 2 pattern carry a four-digit modifier ID. A matching `illustratedhandbook/collect_s` filename in the manifest identifies other gallery pictures. Only thumbnails that exist locally receive a download link.
- Literal background or gallery asset IDs in each StoryConfig are matched against the complete filename stem. The index references 1,354 distinct pictures, including backgrounds shared across multiple stories. Exact names are required. The index cannot infer dynamically assembled names. A picture may be referenced in only one branch of a scene.
- `CollectStoryCfg.chapter_client_id` identifies chapters and event collections. For main chapters, the last two digits match the numeric chapter label in `ChapterCfg`. Events keep the collection ID. Chapter labels and series are in English. Story titles remain in the original Chinese.
- `StoryCfg.videoPath` gives 26 direct video references. Stage labels use `SceneMap` and the story timeline folders where available. For dialogue-only stages and numeric movie names the reader also recognizes the chapter digits in the main stage ID pattern. Generic cutscenes without a known owner or chapter retain a generic label.
- `Story` contains 411 IDs. `SceneMap` supplies paths to main stages and event maps. A BattleTips scene groups records by their seven-digit stage prefix. Main stage groups include prompts alongside dialogue. Character voice and training records use separate ID patterns and require a matching playable character in the inventory.

## Rebuilding and verifying

Run these commands from the project directory after a change of the PC scripts bundle. Restart the server or refresh its inventory after rebuilding.

```powershell
.venv\Scripts\python.exe -X utf8 story_index.py
.venv\Scripts\python.exe -X utf8 -m unittest tests.test_story -v
```

The metadata builder reads named Unity text assets from the unmodified cache, extracts literal LuaJIT values, and writes `data/story_assets.json` atomically. The reader falls back to local manifest paths and battle tables if the indexed scripts bundle is absent. See [language coverage](LANGUAGE.md) for the partial English data.
