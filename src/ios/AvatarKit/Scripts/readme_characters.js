/* The nine characters at the top of the README: which colours each one has, and what each does in the loop.
 *
 * Called by readme_images.py:  node readme_characters.js <engine.js>
 * engine.js is the drawing code of the avatar prototype, a private page outside this repository (in Kairos, the board:
 * "Avatar generator"). Prints JSON: every picture of every character, as base64 RGBA bytes, light and dark.
 */
"use strict";
const path = require("path");
const Zoo = require(path.resolve(process.argv[2]));

const BEATS = 64;                 // one round of the loop; every movement below must fit it exactly
const BREATH = 16;                // the head sinks for the second half of every breath

// In the order they stand. The four letters after the second dash choose the colours; no two main colours are alike.
// `breath` shifts the breathing and `blinks` sets the moments, so they never move in step. `does` is [beat, gesture].
const CAST = [
  { code: "duck-0000-001d", breath: 3, blinks: [9, 41], does: [[2, "hop"], [46, "wag"]] },
  { code: "octopus-0000-0012", breath: 11, blinks: [20, 52], does: [[6, "hop"], [30, "wag"]] },
  { code: "rabbit-0000-0009", breath: 6, blinks: [4, 35], does: [[10, "hop"], [42, "twitch"], [50, "twitch"]] },
  { code: "narwhal-0000-0006", breath: 14, blinks: [26, 58], does: [[14, "hop"], [38, "smile"]] },
  { code: "giraffe-00k8-0jeq", breath: 0, blinks: [12, 44], does: [[18, "hop"], [32, "twitch"], [50, "smile"]] },
  { code: "frog-0000-0000", breath: 9, blinks: [6, 38], does: [[22, "hop"], [46, "lookLeft"]] },
  { code: "bat-0000-000g", breath: 4, blinks: [17, 49], does: [[26, "hop"], [52, "wag"]] },
  { code: "crocodile-0000-000d", breath: 13, blinks: [23, 60], does: [[8, "lookLeft"], [30, "hop"], [46, "smile"]] },
  { code: "axolotl-0000-001x", breath: 7, blinks: [2, 29], does: [[12, "twitch"], [34, "hop"], [50, "wag"]] },
];
const LASTS = { hop: 8, wag: 10, twitch: 4, smile: 10, lookLeft: 8 };

function pose(actor, beat) {
  const p = { f: beat, mood: Zoo.MOODS.neutral, blinking: actor.blinks.includes(beat) };
  p.sink = (beat + actor.breath) % BREATH >= BREATH / 2 ? 1 : 0;
  for (const [start, name] of actor.does) {
    const k = beat - start;
    if (k < 0 || k >= LASTS[name]) continue;
    if (name === "hop") { p.hop = k % 4 < 2 ? -1 : 0; p.sink = 0; p.mood = Zoo.MOODS.happy; }
    else if (name === "wag") p.tail = k % 2;
    else if (name === "twitch") p.ear = k % 2 === 0 ? "L" : null;
    else if (name === "smile") p.mood = Zoo.MOODS.happy;
    else if (name === "lookLeft") p.lookDx = -1;
  }
  return p;
}

const mix = (from, to, part) => "#" + [1, 3, 5].map((i) => {
  const a = parseInt(from.slice(i, i + 2), 16), b = parseInt(to.slice(i, i + 2), 16);
  return Math.round(a + (b - a) * part).toString(16).padStart(2, "0");
}).join("");

const characters = CAST.map((actor) => {
  const look = Zoo.genes(Zoo.parse(actor.code));
  const pictures = {};
  for (const theme of ["light", "dark"]) {
    // On a dark page the near-black outline would vanish: 30% of the way to the main colour (ADR-015).
    const palette = theme === "dark" ? { ...look.palette, o: mix(look.palette.o, look.palette.b, 0.3) } : look.palette;
    pictures[theme] = Array.from({ length: BEATS }, (_, beat) => {
      const drawn = Zoo.frame(look, pose(actor, beat));
      if (drawn.lost) throw new Error(`${actor.code}: ${drawn.lost} pixels cut off at beat ${beat}`);
      return Buffer.from(Zoo.toRGBA({ grid: drawn.grid, palette })).toString("base64");
    });
  }
  return { name: look.words, main: look.palette.b, pictures };
});
process.stdout.write(JSON.stringify({ size: Zoo.SIZE, milliseconds: Zoo.TICK, characters }));
