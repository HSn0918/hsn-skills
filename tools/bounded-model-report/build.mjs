import { build } from "esbuild";
import { createHash } from "node:crypto";
import { writeFile } from "node:fs/promises";
import { resolve } from "node:path";

const { outputFiles } = await build({
  entryPoints: ["Report.tsx"],
  bundle: true,
  write: false,
  outdir: "dist",
  format: "iife",
  minify: true,
  target: "es2022",
  legalComments: "eof",
  define: { "process.env.NODE_ENV": '"production"' },
  loader: {
    ".woff2": "dataurl",
    ".woff": "dataurl",
    ".ttf": "dataurl",
    ".svg": "dataurl",
    ".png": "dataurl",
  },
});
function resource(ext) {
  const source = outputFiles.find((file) => file.path.endsWith(ext))?.text;
  if (!source || source.includes("{{REPORT}}")) throw Error("Invalid bundle " + ext);
  return source;
}
const js = resource(".js").replace(/<\/script/gi, "<\\/script");
const css = resource(".css").replace(/<\/style/gi, "<\\/style");
if (/(?:@import|url\()\s*['"]?(?:https?:|\/\/)/i.test(css))
  throw Error("External stylesheet dependency");
const hash = createHash("sha256").update(js).digest("base64");
const html = `<!doctype html>
<html lang="zh-CN">
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; script-src 'sha256-${hash}'; style-src 'unsafe-inline'; font-src data:; img-src data:; base-uri 'none'; form-action 'none'">
<title>Bounded Model</title>
<style>${css}</style>
<body>
<main id="app" style="height:100dvh"></main>
<script id="report" type="application/json">{{REPORT}}</script>
<script>${js}</script>
</body>
</html>
`;
const target = resolve(
  "../../plugins/bounded-model/skills/bounded-model-review/scripts/graph.html",
);
await writeFile(target, html);
console.log("Offline graph compiled", Buffer.byteLength(html), "bytes");
