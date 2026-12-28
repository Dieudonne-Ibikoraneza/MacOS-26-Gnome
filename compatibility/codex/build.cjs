const fs=require("node:fs"), path=require("node:path"), asar=require("@electron/asar");
async function main() {
 const base = "/usr/lib/chatgpt/resources/app.asar";
 const dest = path.resolve(process.argv[2], "resources/app.asar");
 const temp = fs.mkdtempSync(path.join(__dirname, "build-"));
 asar.extractAll(base,temp);
 const js=path.join(temp,'.vite/build/early-bootstrap-916-3539fd2a37f1bebe.js');
 let s=fs.readFileSync(js,'utf8');
 const replace=(a,b,n)=>{if(s.split(a).length!==n+1)throw Error('Unexpected title bar options');s=s.split(a).join(b)};
 replace('return{titleBarStyle:"hidden",titleBarOverlay:ej4(i)}','return{titleBarStyle:"default"}',2);
 replace('("win32"===process.platform||"linux"===process.platform)&&(this.windowZooms.set(r.id,t),r.setTitleBarOverlay','("win32"===process.platform)&&(this.windowZooms.set(r.id,t),r.setTitleBarOverlay',1);
 replace('if("win32"!==process.platform&&"linux"!==process.platform||"primary"!==t&&"detached"!==t)return;let r=()=>{e.isDestroyed()||e.setTitleBarOverlay','if("win32"!==process.platform||"primary"!==t&&"detached"!==t)return;let r=()=>{e.isDestroyed()||e.setTitleBarOverlay',1);
 fs.writeFileSync(js,s);
 await asar.createPackageWithOptions(temp, dest, {dot: true, unpack: "*.node"});
 // Check the full file list, unpacked modules and every untouched file.
 const entries = asar.listPackage(base).sort();
 if (JSON.stringify(entries) !== JSON.stringify(asar.listPackage(dest).sort()))
    throw Error("Unexpected changes to package entries");
 for (const entry of entries) {
    const name = entry.slice(1);
    const original = asar.statFile(base, name);
    const current = asar.statFile(dest, name);
    if (original.files) continue;
    const expected = path.join(temp, name) === js ? Buffer.from(s) : asar.extractFile(base, name);
    if (Boolean(original.unpacked) !== Boolean(current.unpacked) ||
        Boolean(original.executable) !== Boolean(current.executable) ||
        !expected.equals(asar.extractFile(dest, name)))
       throw Error("Package verification failed for " + name);
 }
 console.log("Verified", entries.length, "archive entries. Only the window configuration changed.");
}
main().catch(e => { console.error(e.message); process.exitCode = 1; });
