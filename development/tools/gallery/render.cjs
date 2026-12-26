"use strict";
// Render the HTML with local assets only. The original preview PNGs are never rewritten.
const path=require("node:path"),fs=require("node:fs"),{pathToFileURL}=require("node:url"),assert=require("node:assert/strict");
const {chromium}=require(process.env.LP_PLAYWRIGHT||"playwright");
const [root,dest]=process.argv.slice(2).map(p=>path.resolve(p));
assert.ok(root&&dest,"Use node render.cjs <gallery> <output>");
const shots=[
 ["01-Living-Physique","training","himbo","threequarter",100],
 ["02-HIMBO","training","himbo","front",100],
 ["03-3BA","training","3ba","threequarter",100],
 ["04-CBBE","training","cbbe","front",100],
 ["05-BHUNP","training","bhunp","threequarter",100],
 ["06-Training","workouts","himbo","threequarter",100],
 ["07-Nutrition","nutrition","3ba","side",100],
 ["08-Weight-0","training","himbo","back",0],
 ["09-Nutrition-HIMBO","nutrition","himbo","threequarter",100],
 ["10-Training-CBBE","workouts","cbbe","front",100]
];
(async()=>{
 const browser=await chromium.launch({headless:true,executablePath:process.env.LP_CHROME});
 try {
 const page=await browser.newPage({viewport:{width:1920,height:1080},deviceScaleFactor:1});
 const errors=[];page.on("pageerror",e=>errors.push(e.message));
 page.on("console",m=>{if(m.type()==="error")errors.push(m.text())});
 await page.route(/^https?:/,async route=>{errors.push("External URL");await route.abort()});
 const url=pathToFileURL(path.join(root,"index.html"));
 const loaded=()=>page.evaluate(async()=>{
   await document.fonts.ready;
   await Promise.all([...document.images].filter(i=>i.hasAttribute("src")).map(i=>i.decode()));
   return {images:document.querySelectorAll("article img").length,
     over:document.body.scrollWidth>innerWidth,
     overflow:[...document.querySelectorAll("article,.caption,main")].filter(x=>x.scrollHeight>x.clientHeight+1).length};
 });
 for(const lang of ["en","ru"]){
   const dir=path.join(dest,lang);fs.mkdirSync(dir,{recursive:true});
   for(const [name,story,profile,view,weight] of shots){
     const cover=name.startsWith("01");
     url.search=new URLSearchParams({lang,story,profile,view,weight,poster:cover?"cover":"detail"});
     await page.goto(url.href);
     const check=await loaded();
     assert.deepEqual(check,{images:cover?2:3,over:false,overflow:0},name+JSON.stringify(check));
     await page.screenshot({path:path.join(dir,name+".png")});
   }
 }
 url.search="?lang=ru";
 await page.goto(url.href);
 await page.setViewportSize({width:1350,height:1030});
 await loaded();
 await page.screenshot({path:path.join(dest,"desktop.png"),fullPage:true});
 const checked=await page.evaluate(async()=>{
   let count=0;
   for(const [file,digest] of Object.entries(evidence.frames)){
     if(!/^[0-9a-f]{64}$/.test(digest))throw Error("Invalid hash");
     let im=new Image();im.src="frames/"+file;await im.decode();count++;im=null;
   }
   return count;
 });
 assert.equal(checked,192);
 const select=(id,v)=>page.selectOption("#"+id,v);
 for(const story of ["workouts","nutrition","training"]){
   await select("story",story);
   assert.equal(await page.isDisabled("#weight"),story!=="training");
   for(const profile of ["3ba","himbo","bhunp","cbbe"]){
     await select("profile",profile);
     for(const w of story==="training"?["0","100"]:["100"]){
       if(story==="training")await select("weight",w);
       for(const view of ["side","front","back","threequarter"]){
         await select("view",view);
         const check=await loaded();
         assert.equal(check.images,3);assert.equal(check.over,false);
         const src=await page.locator("article img").nth(1).getAttribute("src");
         assert.equal(src,["frames/"+story,w,profile,view,1].join("-")+".png");
       }
     }
   }
 }
 await select("mode","split");await select("right","2");
 await page.focus("#divider");await page.keyboard.press("ArrowLeft");
 assert.equal(await page.inputValue("#divider"),"49");
 assert.equal(await page.locator("#split").evaluate(el=>el.style.getPropertyValue("--pos")),"49%");
 await select("left","2");
 assert.notEqual(await page.inputValue("#left"),await page.inputValue("#right"));
 await page.locator("#lang").click();
 assert.equal(await page.getAttribute("html","lang"),"en");
 await page.setViewportSize({width:375,height:850});
 for(const mode of ["split","all"]){
   await select("mode",mode);
   assert.equal((await loaded()).over,false);
   await page.screenshot({path:path.join(dest,"mobile-"+mode+".png"),fullPage:true});
 }
 for(const width of [320,375,650,820,1440]){
   await page.setViewportSize({width,height:770});
   for(const lang of ["en","ru"]){
     if(await page.getAttribute("html","lang")!==lang)await page.locator("#lang").click();
     for(const scenario of ["training","workouts","nutrition"]){
       await select("story",scenario);
       await select("mode","all");
       const check=await loaded();
       assert.ok(!check.over && !check.overflow,lang+" "+scenario+" "+width);
       const rows=await page.evaluate(()=>[...document.querySelectorAll("#chart .reading:first-of-type")].map(r=>r.getBoundingClientRect().top));
       assert.equal(rows.length,3);
       assert.ok(Math.max(...rows)-Math.min(...rows)<1,"Misaligned charts "+lang+" "+scenario+" "+width);
     }
   }
 }
 assert.deepEqual(errors,[]);
 console.log("Gallery passed. 192 PNG decodes, 64 combinations, slider and language, mobile, 20 posters.");
 }finally{await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1});
