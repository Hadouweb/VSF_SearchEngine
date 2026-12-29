// Réutiliser la version du SDK déjà installée par le site VSF, sans sa configuration.
const path = require("node:path");
const fs = require("node:fs");
const root = path.resolve(__dirname, "..");
const web = path.resolve(root, "../VSF_Front_Web");
const esbuild = require(require.resolve("esbuild", {paths:[web]}));
const sdk = path.join(web,"node_modules/@maptiler/sdk/dist");
const target = path.join(root, "data/revue/sdk");
fs.mkdirSync(target, {recursive:true});
esbuild.buildSync({
    stdin:{contents:'export { Map, Marker, Popup, Language, config } from "@maptiler/sdk";',resolveDir:web},
    bundle:true, format:"esm", platform:"browser", target:"es2022", minify:true,
    outfile:path.join(target,"maptiler.js"), legalComments:"eof"
});
fs.copyFileSync(path.join(sdk,"maptiler-sdk.css"),path.join(target,"maptiler.css"));
