# OSRS Character Builder

Build an Old School RuneScape character from the real in-game models and save it as a picture.

| Panel | What it does |
|---|---|
| **Look** | Body type, hair, facial hair, top, sleeves, wrists, bottoms, shoes and every colour in the game's character creator |
| **Gear** | Search and wear any equippable item, by slot or across all of them. The Pet slot puts a pet beside the character, on either side |
| **Pose** | Stand, walk, run, an emote or a spell, the worn weapon's attacks, and special attacks with their effects. Choosing a special attack puts its weapon on. Pause and drag the slider to choose the exact frame |
| **Save** | Head and shoulders, full body or the current view, 256 to 2048 pixels, transparent or on a colour. Also copies a link to the character, keeps characters on the device, and backs them up to a file that loads in another browser or at another address |

Drag to turn the character, scroll or pinch to zoom in on the spot under the mouse or your fingers, and hold Shift while dragging to move it.

## Run it

It's a plain static site, so any web server will do:

```
python -m http.server 8775
```

Then open <http://localhost:8775>. Opening `index.html` directly doesn't work because browsers block the data files.

## Refresh it after a game update

1. Open RuneLite and wait at the login screen for a few minutes so it downloads the update.
2. Install Pillow once: `python -m pip install pillow`
3. Run `python tools/build.py`. It takes about 25 seconds.
4. Run `python -m unittest discover tests`.

The build only reads RuneLite's cache in `~/.runelite/jagexcache/oldschool/LIVE` and rewrites `data/`. To use another cache, such as a `disk.zip` from the [OpenRS2 archive](https://archive.openrs2.org/caches), unzip it and run `python tools/build.py --cache FOLDER`.

If the build stops with an unknown opcode, the update changed a file format. Compare the matching reader in `tools/build.py` with [RuneLite's loaders](https://github.com/runelite/runelite/tree/master/cache/src/main/java/net/runelite/cache/definitions/loaders).

## How it works

- `tools/osrscache.py` reads the cache, `tools/models.py` decodes models, animations and sprites, `tools/icons.py` draws the inventory icons, and `tools/build.py` writes `data/` (about 29 MB, of which a visitor downloads only what their character uses).
- `tools/pets.py` finds the pets and draws their pictures, and `tools/skeletal.py` works out the bone movements of the newer animations some of them use.
- `js/engine.js` merges, lights, animates and draws the model with the client's own rules, including its face-priority drawing order.
- `js/app.js` is the page: equipment rules, panels, links and pictures.

## What isn't exact

- **Weapon stances.** The game server decides how a weapon is held, so the cache doesn't say. `STANCES` in `tools/build.py` matches common weapons by name, and anything else uses the normal stance. Add a line there to fix one.
- **Attacks and special attacks.** The server picks these too. `tools/attacks.py` matches them to weapons by name, then by weapon category, using the names RuneLite gives the animations. A few pairings are worked out from matching names and lengths (the dragon hasta's special is one), and effect heights are set by eye. Held items with no known attack punch and kick.
- **Only the character's side.** Projectiles, hits on the target, and spell effects aren't drawn, and a few special attacks (such as the halberds' Sweep) show without an effect.
- **Newest colours.** The five newest hair colours and six special skin colours are matched to the creator's swatches, because their exact model values are in the client, not the cache.
- **Pets.** Every follower that can be picked up is listed, plus the pet rock. How far away a pet stands is chosen to suit the picture. Seasonal looks, such as Christmas hats, come and go with the game data, so rebuild to change them. Colours and forms are named in `tools/pets.py`; a new one without a name there makes a test fail.
- **Left out.** Particle effects, skill cape emotes, and minigame icons that players can't equip. Rings and ammo can be chosen but don't show, the same as in game.

## Rights

Game models, images and names belong to Jagex. This is an unofficial fan project and must stay non-commercial. Read Jagex's [Fan Content Policy](https://legal.jagex.com/docs/policies/fan-content-policy) before publishing it: section 4.2 allows fan content on your own website, but section 6.1.3 says Jagex Property can't be used to make "any other form of Software or Application". Jagex answers licensing questions at ip@jagex.com.

Code credits are in [THIRD-PARTY.md](THIRD-PARTY.md).
