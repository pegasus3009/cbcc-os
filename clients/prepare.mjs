import {build} from "esbuild";
import {execFileSync} from "node:child_process";
import {existsSync, cpSync, readdirSync, readFileSync, writeFileSync} from "node:fs";

const target = process.argv[2];
if (!["desktop", "ios", "android"].includes(target)) throw Error("Expected desktop, ios or android");
const run = (file, ...args) => execFileSync(process.execPath, ["node_modules/" + file, ...args], {stdio:"inherit"});
await build({entryPoints:["launcher.mjs"], bundle:true, format:"esm", outfile:"www/app.mjs"});
cpSync("../dashboard/icon-192.png", "www/icon.png");
const icons = "src-tauri/icons";
run("@tauri-apps/cli/tauri.js","icon","../dashboard/icon-512.png","-o",icons);
if (target !== "desktop") {
  run("@capacitor/cli/bin/capacitor", existsSync(target) ? "sync" : "add",target);
}
if (target === "android") {
  const res = "android/app/src/main/res";
  cpSync(icons + "/android", res, {recursive:true});
  for (const dir of readdirSync(res)) {
    const splash = res + "/" + dir + "/splash.png";
    if (existsSync(splash)) cpSync("../dashboard/icon-512.png", splash);
  }
}
if (target === "ios") {
  const root = "ios/App/App/";
  const assets = root + "Assets.xcassets/";
  const icon = "AppIcon-512@2x.png";
  cpSync(icons + "/ios/" + icon, assets + "AppIcon.appiconset/" + icon);
  const splash = assets + "Splash.imageset/";
  for (const file of readdirSync(splash).filter(f => f.endsWith(".png"))) {
    cpSync("../dashboard/icon-512.png", splash + file);
  }
  const storyboard = root + "Base.lproj/LaunchScreen.storyboard";
  writeFileSync(storyboard, readFileSync(storyboard,"utf8").replace("scaleAspectFill","scaleAspectFit"));
}
if (target === "desktop" && process.platform === "win32") {
  const version = readFileSync("../VERSION", "utf8").trim();
  if (!/^\d+\.\d+\.\d+$/.test(version)) throw Error("Invalid CBCC OS VERSION");
  writeFileSync("src-tauri/tauri.windows.conf.json", JSON.stringify({version}) + "\n");
}
