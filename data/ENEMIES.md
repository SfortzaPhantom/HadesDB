# Enemy names

The reference file `enemies.json` maps local opponent IDs to English names. It was checked against PC 307/334 v5.3.6 on 26 December 2026. Runtime lookups in the selected build may supply additional labels.

For 158 of the 290 monster groups, the earlier review matched [Mimir.cat Opponent Intel](https://mimir.cat/enemies/) by the `enemyData` key, numeric `id`, English `name.en` and local prefab ID in `catalog(inv)`. For instance, `2017` maps to `BGT <Visbit>`.

For 131 of those 158 IDs, both the `monster-<ID>` record and the English name matched [Skuld DB Enemies](https://aethergazer.nagami.moe/enemies) after trimming surrounding whitespace. Angle brackets were preserved as part of the name.

The remaining 132 groups kept their numbers in this reference snapshot. These external names alone do not establish which translations are installed. On Global 293/303 the reader also uses exact character parameter and localization keys.
