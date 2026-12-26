"use strict";
// Compose a contact sheet from verified, original window captures of a single SE trial.
const fs=require("node:fs"),path=require("node:path"),crypto=require("node:crypto");
const {pathToFileURL}=require("node:url"),assert=require("node:assert/strict");
const {chromium}=require(process.env.LP_PLAYWRIGHT||"playwright");
const [folder,dest,report]=process.argv.slice(2).map(p=>path.resolve(p));
assert.ok(folder&&dest,"Expected the original shots folder and a new output directory");
const rows=fs.readFileSync(path.join(folder,"../photos.jsonl"),"utf8").trim().split("\n").map(r=>JSON.parse(r));
assert.equal(new Set(rows.map(r=>r.runId)).size,1);
const sha=b=>crypto.createHash("sha256").update(b).digest("hex");
const viewNames={front:["Front","Спереди"],angle:["Three-quarter","Три четверти"],right:["Side","Сбоку"]};
const files={};
for(const {label,rc,sameStep,sha256}of rows){
  assert.ok(/^[a-z0-9-]+$/.test(label)&&!Object.hasOwn(files,label));
  const p=path.join(folder,label+".png"),bytes=fs.readFileSync(p);
  assert.ok(rc===0 && sameStep);
  assert.equal(bytes.readUInt32BE(0),0x89504e47);
  assert.equal(bytes.readUInt32BE(16),3364);
  assert.equal(bytes.readUInt32BE(20),1946);
  assert.equal(sha(bytes),sha256);
  files[label]=pathToFileURL(p).href;
}
const svg=fs.readFileSync(path.join(__dirname,"index.html"),"utf8").match(/<svg[\s\S]*?<\/svg>/)[0];
const style=fs.readFileSync(path.join(__dirname,"gallery.css"),"utf8")+
  '.poster .intro p{max-width:1390px;font-size:23px}.poster .photo{height:633px;position:relative;overflow:hidden}'+
  '.poster .photo img{position:absolute;width:auto;height:103.4%;left:50%;top:-3.05%;transform:translateX(-50%)}'+
  '.poster .stamp{letter-spacing:2.3px}.poster .caption{background:#192123}'+
  '.poster .screen{height:750px;display:grid;grid-template-columns:1fr 425px;gap:38px}'+
  '.poster .menu{position:relative;overflow:hidden}.poster .menu img{width:100%;height:auto;position:absolute;left:0;top:-4%;}'+
  '.poster aside{display:flex;flex-direction:column;justify-content:center;gap:30px;padding-right:15px}'+
  '.poster aside section{border-top:1px solid #4c504c;padding-top:18px}.poster aside h2{font:normal 30px/1.2 Georgia,serif;color:var(--brass);margin:0 0 8px}'+
  '.poster aside p{font-size:21px;line-height:1.4;color:#d7d9d4}.poster footer{font-size:21px}';
function documentPage(lang,v){
 const t=(en,ru)=>lang==="ru"?ru:en,menu=v==="menu";
 const title=menu?t("Nutrition in SkyUI","Питание в SkyUI"):t("One character, 90 game days","Один персонаж за 90 игровых дней");
 const detail=menu?t("The With MCM package includes the full mod. Your choice is saved with your character.","Вариант With MCM включает весь мод. Выбранный режим сохраняется вместе с персонажем."):
  t("Each day, a script reports 10 minutes of swimming. After day 30, training stops. Nutrition is off.",
    "Скрипт имитирует 10 минут плавания в день. После 30-го дня тренировки прекращаются. Питание выключено.");
 const intro=menu?"Living Physique":"HIMBO",side=menu?"General → Mode":t("Weight 100","Вес 100")+" · "+viewNames[v][lang==="ru"?1:0];
 const titles=[t("Starting shape","Исходная форма"),t("30 days of training","30 дней тренировок"),t("60 days of rest","60 дней отдыха")];
 const image=(key,alt)=>{assert.ok(files[key],key);return '<img alt="'+alt+'" src="'+files[key]+'">';};
 const plates=menu?'<div class="screen"><div class="menu">'+image("mcm-choices","SkyUI")+'</div><aside>'+
 [["Fitness only",t("Exercise and rest affect your shape. Food has no effect.","На форму влияют только тренировки и отдых.")],
 ["Living Physique",t("Food adds to your reserves. Exercise and time use them up.","Еда пополняет запас энергии. Нагрузки и время его расходуют.")],
 ["Bethesda Survival",t("Reads hunger from the official Survival Mode. Enable it separately.","Используются данные о голоде из режима выживания Bethesda. Включите его отдельно.")]]
  .map(([h,p])=>'<section><h2>'+h+'</h2><p>'+p+'</p></section>').join("")+'</aside></div>':
 '<div id="plates">'+["neutral","trained","rested"].map((id,i)=>
  '<article><div class="photo">'+image(id+"-"+v,titles[i])+'</div><div class="caption"><span class="stamp">'+
  t("Day ","День ")+[0,30,90][i]+'</span><span class="heading">'+titles[i]+'</span></div></article>').join("")+'</div>';
 const note=menu?t("English menu · SkyUI required","Меню на английском · Требуется SkyUI"):
  t("Accelerated calendar · Fixed framing · Idle animations","Ускоренный календарь · Одна камера · Анимация покоя");
 return '<!DOCTYPE html><html lang="'+lang+'"><meta charset="utf-8"><style>'+style+'</style><body class="poster"><main>'+
 '<header><div class="brand">'+svg+'<span>Living Physique</span></div><div class="eyebrow game">Skyrim SE <i></i> 0.2.0</div></header>'+
 '<section class="intro"><div><h1>'+title+'</h1><p>'+detail+'</p></div><div class="meta"><strong>'+intro+'</strong><div>'+side+'</div></div></section>'+
 plates+'<footer><span>'+t("In game","В игре")+' · Skyrim SE 1.7.104 · QASmoke</span><span>'+note+'</span></footer></main></body></html>';
}
(async()=>{
 fs.mkdirSync(dest,{recursive:false});
 const browser=await chromium.launch({headless:true,executablePath:process.env.LP_CHROME});
 try{
  const page=await browser.newPage({viewport:{width:1920,height:1080},deviceScaleFactor:1});
  await page.route(/^https?:/,route=>route.abort());
  const tmp=path.join(dest,"preview.html");
  for(const lang of ["ru","en"]){
   const dir=path.join(dest,lang);
   fs.mkdirSync(dir);
   for(const [view,name]of [["front","11-Skyrim-SE"],["angle","12-Skyrim-SE-angle"],["right","13-Skyrim-SE-side"],["menu","14-SkyUI"]]){
    fs.writeFileSync(tmp,documentPage(lang,view));
    await page.goto(pathToFileURL(tmp).href);
    const info=await page.evaluate(async()=>{
     await document.fonts.ready;
     await Promise.all([...document.images].map(image=>image.decode()));
     return {size:[document.body.scrollWidth,document.body.scrollHeight],
       matched:[...document.querySelectorAll("header,.intro,footer,aside,.caption")].every(e=>e.scrollWidth<=e.clientWidth+1 && e.scrollHeight<=e.clientHeight+1),
       images:document.images.length};
    });
    assert.deepEqual(info,{size:[1920,1080],matched:true,images:view==="menu"?1:3},name+" "+JSON.stringify(info));
    await page.screenshot({path:path.join(dir,name+".png")});
   }
  }
  fs.unlinkSync(tmp);
  console.log("Verified and rendered 8 SE plates from",rows[0].runId);
  if(report){
   const doc=JSON.parse(fs.readFileSync(report,"utf8"));
   const run=Object.values(doc.game.credited).find(x=>x.run===rows[0].runId);
   assert.ok(run&&run.result==="passed"&&run.queueClosed&&run.restored);
   const {weight,forearmKey,gameDays}=run.metrics;
   assert.deepEqual(gameDays.map(d=>Math.round(d-gameDays[0])),[0,30,90]);
   assert.ok(Number.isFinite(weight)&&forearmKey.length===3&&forearmKey.every(n=>Number.isFinite(n)&&Math.abs(n)<=1));
   assert.equal(rows.length,11);
   for(const {label,sha256}of rows)assert.equal(sha256,run.photos.originalSha256[label]);
   for(const view of Object.keys(viewNames)){
    const poses=run.photos.posesXYZYawPitchFOV[view];
    assert.equal(poses.neutral.length,6);
    assert.deepEqual(poses.neutral,poses.trained);
    assert.deepEqual(poses.neutral,poses.rested);
   }
   const out=path.join(dest,"Skyrim");
   fs.mkdirSync(path.join(out,"frames"),{recursive:true});
   for(const name of ["compare.js","compare.css","index.html"])
    fs.copyFileSync(path.join(__dirname,"skyrim",name),path.join(out,name));
   for(const {label,sha256}of rows){
    const png=fs.readFileSync(path.join(folder,label+".png"));
    assert.equal(sha(png),sha256);
    fs.writeFileSync(path.join(out,"frames",label+".png"),png,{flag:"wx"});
   }
   fs.writeFileSync(path.join(out,"metrics.js"),"window.LP_READBACK="+JSON.stringify({weight,forearmKey})+";\n");
   console.log("Verified camera poses and exported original window images for the interactive comparison.");
  }
 }finally{await browser.close()}
})().catch(err=>{console.error(err);process.exitCode=1;});
