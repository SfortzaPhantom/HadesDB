# English character profiles

`profiles.json` supplements `heroes.json` with a local snapshot of English reference data from 26 December 2026. The original review used the PC 307/334 cache to validate IDs. The browser can read these files offline. Current game labels take priority when resolved by ID.

## Coverage of the original snapshot

- 84 of 88 character IDs have profiles with rank, element, range, Gen-zone and weapon. IDs 1001, 1029, 1036 and 1069 lacked matching form profiles and used the labels in `heroes.json`.
- 81 forms include a combat resource. Fields without a stated value were omitted. Skuld 1085 retains the element label Blank.
- All 504 base ability IDs matched Sprite names in `atlas/<code>.ys`. The six main actions include dodge. Team attacks and replacement skills are excluded. `cd` is the base cooldown in seconds, with zero values omitted.
- 183 of 189 outfits were labeled by exact ID. Base forms use four digits and other outfits retain their full IDs including zeroes. Models and effects remain in the game cache.

## Sources and checks

Each card links to its reference profile in `source`. The primary source was [Mimir.cat](https://mimir.cat/). The original review compared `game_id` with local IDs and checked each skill sprite. The `alternate` field links 62 profiles to [Skuld DB](https://aethergazer.nagami.moe/modifier). [Verthandi at Mimir](https://mimir.cat/new-pact/profile/) and [Skuld DB entry 1084](https://aethergazer.nagami.moe/modifier/1084) describe the same form.

Names can vary by edition. Skill 1020209 uses [Mimir's label](https://mimir.cat/trim%C5%ABrti/profile/), which differs from [Skuld DB](https://aethergazer.nagami.moe/modifier/1020). For [Nuadha 1026](https://aethergazer.nagami.moe/modifier/1026), resource costs and the Skuld DB profile both indicate Divine Grace. [Mimir's resource field](https://mimir.cat/airgetlam/profile/) differs.

`cv` records the Japanese voice actor listed by the reference. Birthdays use month and day. The snapshot contains no game art, skill descriptions, dialogue, recordings or music.
