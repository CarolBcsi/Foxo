---
name: foxo-game-pack-builder
description: >-
  Standard workflow for creating, updating, aligning, and validating Foxo
  game-specific terminology and direct-replacement packs (data/packs/<pack_id>.json).
---

# Foxo Game Pack Builder Workflow

Standard SOP for creating, updating, aligning, and validating Foxo game packs (`data/packs/<pack_id>.json`) for 0ms local matching and compact AI Prompt Cache prefixes.

## 1. JSON Schema

Save target: `data/packs/<pack_id>.json` (UTF-8 without BOM; `<pack_id>` must be lowercase ASCII `snake_case`, never `none` or `__global__`):

```json
{
  "meta": {
    "id": "pack_id",
    "name": "Chinese Display Name (Original/JP Title)",
    "src_lang": "ja",
    "dest_lang": "zh-CN",
    "version": "1.0.0",
    "archetype": "vn_gal | rpg_action | slg_strategy | other",
    "source": "Wiki URLs separated by |",
    "description": "Short Simplified Chinese description",
    "updated_at": "YYYY-MM-DD"
  },
  "terms": {
    "Japanese proper noun": "Official Simplified Chinese"
  },
  "entries": [
    {
      "category": "ui | system | story | location | character | dialogue | skill | anima | equipment | item | gift | dish | kibo | saddle | tool | other",
      "title": "Optional note",
      "src": "Japanese text (use {0}, {1} for dynamic numbers)",
      "dst": "Simplified Chinese (matching {0}, {1} placeholders)",
      "enabled": true
    }
  ]
}
```

## 2. Archetype Adaptation & Layering Rules

1. **Adapt to `meta.archetype` — never invent nonexistent systems**
   - `vn_gal` (Galgame / Visual Novel / ADV): `terms` = character full/short names, nicknames/honorifics, schools/orgs, lore; `entries` = save/load/backlog/gallery/auto/skip/config UI, route/chapter titles, location plates, fixed phrases. Do not invent equipment, skills, or combat templates.
   - `rpg_action` (RPG / Action / Gacha / Raising): `terms` = core characters, lore, stats, combat mechanics, currencies; `entries` = UI + skill/equipment/item names and `{0}` numerical templates.
   - `slg_strategy` / `other` (SLG / Tactics / Sim / Rhythm / Puzzle): include only real factions/units/buildings/tech/modes/judgments and UI.

2. **`terms` (AI Prompt Cache prefix + Level 1 exact match)**
   - Keep concise (80-550 short proper nouns). Never put long skill descriptions or full dialogue lines into `terms`.
   - Omit identical `src == dst` pairs and generic particles.

3. **`entries` (0ms local 3-tier match, zero AI Prompt cost)**
   - Store UI labels, dialogs, route/location plates, fixed phrases, and (when applicable) skill/equipment/item/dish templates.
   - Replace dynamic numbers (%, sec, stacks, turns) with `{0}`, `{1}` using matching placeholder index sets in `src` and `dst` (reordering such as `{1}` before `{0}` is supported).
   - Never fabricate unverified entries.

## 3. Bilingual Wiki Alignment

1. Identify the original JP title, official Simplified Chinese title, `archetype`, and authoritative sources (JP: `wikiru.jp`, `game8.jp`, `appmedia.jp`, official site; ZH: `BWIKI`, official CN site/wiki).
2. Build in stages: core `terms` -> UI/system `entries` -> archetype-specific `entries` consistent with `terms`.
3. Keep standard full-width katakana/hiragana and official kanji; ensure placeholder indices `{0}`, `{1}` match between `src` and `dst`.

## 4. Direct File Output & Validation

1. Write the completed UTF-8 JSON (without BOM) directly to the exact target file path specified in the prompt (creating parent directories if needed).
2. Validate the written file before finishing (for example using `python -c "import json, re; ..."`):
   - File parses as a valid UTF-8 JSON object containing `meta`, `terms`, and `entries`.
   - `meta.id` is lowercase ASCII `snake_case` matching the filename stem.
   - `terms` has non-empty concise string keys/values with `src != dst`.
   - Every entry in `entries` has non-empty `src` and `dst`, a valid `category`, boolean `enabled`, no duplicate `src`, and identical `{0}`, `{1}` placeholder index sets between `src` and `dst`.
3. Do not print the entire JSON in chat. Summarize the saved path and term/entry counts, and remind the user to click "Detect Packs" ("检测词库包") in Foxo to load and activate the pack.

## 5. Incremental Update Rules

When a game receives new patches, characters, events, or DLC:
1. Read the existing target `data/packs/<pack_id>.json` first. **Never delete or overwrite existing user-edited `terms` or `entries`.**
2. Append only verified missing `terms` and deduplicated `entries` (skip entries whose `src` already exists).
3. Bump patch `meta.version` (e.g. `1.6.2 -> 1.6.3`), refresh `meta.updated_at`, and re-run Section 4 validation before finishing.
