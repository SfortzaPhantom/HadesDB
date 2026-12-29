# Functor and Sigil reference data

Snapshot prepared on 26 December 2026 for the PC cache with manifest 307/334. The local server can read both JSON files offline. The links open the public sources used to prepare the English reference entries. The artwork comes from locally available Unity bundles.

## Functors

[functors.json](functors.json) covers all 115 entries listed in [Mimir's Functor directory](https://mimir.cat/functors/) at the time of collection. The directory showed a 1 December 2026 update. Each row links to its own profile, for example [Elf – Vieruodis](https://mimir.cat/functors/vieruodis/) or [Otherworlder – Zheng](https://mimir.cat/functors/zheng/). [Skuld DB](https://aethergazer.nagami.moe/functors) provides a second English name reference.

- 84 Signature Functors have one owner each. Each of the 84 Modifier IDs in [profiles.json](profiles.json) has one corresponding Signature entry in this snapshot. All 84 Gen-zones agree with the Modifier profiles.
- 25 General Functors have an effect without a specific owner. Six Unawakened entries are used for selection within a Gen-zone. A blank `hero` identifies an entry without a designated Modifier.
- Rarity counts are 97 five-star, 12 four-star and 6 three-star. Gen-zone counts are 21 Asterism, 20 Yggdrasil, 19 Shinou, 19 Tian Yuan, 18 Olympus and 18 Nile.
- `id` is the seven-digit servant ID used by the local artwork. `effectId` is the separate ID used by the `weapon_effect` table in the local `config.ys` bundle. All 109 nonempty effect IDs matched that table. All 84 Signature owner IDs matched its packed field 4. For example, Vieruodis has servant ID 2540002, effect ID 108401 and owner 1084. The table also contains 100101 and 103601 without corresponding entries in this reference.
- `atk` is a flat ATK increase. `keyAtk` is the Access Key ATK increase in percent. `effect` summarizes selected properties at Transcend 1 where applicable. Open the linked profile for all conditions, alternate skills and scaling. Inclusion in this directory does not establish a release date or availability on a particular regional server.

The 420 verified artwork paths are under `textureconfig/weaponservant/`. They include 111 portrait, 103 illuservant, 116 icon438x238 and 90 icon bundles. Variants with the `$naive` suffix remain associated with the same servant ID. Ten other IDs had artwork without a matching public profile. These stay in the asset archive without an inferred name or owner.

```text
2310002  2320002  2330002  2340002  2350002
2410003  2420003  2430003  2440003  2450003
```

## Sigils

[sigils.json](sigils.json) covers 82 sets numbered 1 through 82 in the [Mimir Sigil table](https://mimir.cat/sigils/), which showed a 2 November 2026 update. [Skuld DB](https://aethergazer.nagami.moe/sigils) also lists the earlier sets by artwork number. Each set has an English name, a short summary of selected set effects, and two displayed enchantment stats per slot. The six `slots` pairs are ordered I through VI. The ID is the numeric artwork ID for a set, with leading zeroes removed. A set can have multiple equipment rarities.

All 82 sets have local artwork in the snapshot. The 226 paths include 66 large and 70 small icons under `textureconfig/equip/`, plus 43 portraits and 47 icons under `textures/equip/`. The latter folders provide the only local artwork found for sets 5, 12 and 51 at collection time.

## Verification

Run the following command from the project directory.

```powershell
.venv\Scripts\python.exe -X utf8 -m unittest tests.test_functors -v
```

Five tests passed against the local cache. They cover profile counts, owner and Gen-zone mapping, unique IDs, all 492 Sigil slot pairs, source links, artwork naming, local effect IDs and local Texture2D presence. A separate count found all 646 referenced paths present as complete bundles with textures. The checks of local data depend on the files installed at run time. Both tables record a snapshot of artwork paths. The server filters those paths against its current inventory, so partially populated caches may show fewer images.
