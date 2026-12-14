// Entry point. Every module enhances markup that already works without it. The small ones run on
// every page; the rest are fetched only by a page that carries their markup.
import { initBrand } from "./brand.js";
import { initLight } from "./light.js";
import { initReveal } from "./reveal.js";
import { initTone } from "./tone.js";

initLight();
initReveal();
initTone();
initBrand();

const present = (selector) => document.querySelector(selector) !== null;

// A solo on the mixer also puts its product on the monitor, so the mixer gets the stage (or null).
const stage = present("[data-rig]") ? import("./stage.js").then(({ initStage }) => initStage()) : Promise.resolve(null);
if (present("[data-matrix]")) {
  Promise.all([import("./mixer.js"), stage]).then(([{ initMixer }, ready]) => initMixer(ready));
}
if (present("[data-patch]")) import("./patch.js").then(({ initPatch }) => initPatch());
if (present("[data-inside-video]")) import("./inside.js").then(({ initInside }) => initInside());
if (present(".pair[data-reel]")) import("./reel.js").then(({ initReel }) => initReel());
if (present("[data-handset-src]")) import("./handsets.js").then(({ initHandsets }) => initHandsets());
