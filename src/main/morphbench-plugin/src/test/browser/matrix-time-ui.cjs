/* DOM + public-SDK checks of the installed matrix/time/comparison UI.
 * No archive installation, renderer internals, game/MO2 writes or user tabs.
 * Run only against the separately prepared private development host.
 */
"use strict";
const assert=require("node:assert/strict"),fs=require("node:fs"),path=require("node:path"),crypto=require("node:crypto");
const args={};for(let i=2;i<process.argv.length;i+=2){assert.ok(process.argv[i].startsWith("--")&&process.argv[i+1],"Use --name value pairs");args[process.argv[i].slice(2)]=process.argv[i+1];}
const root=path.resolve(__dirname,"../../.."),host=(args.url||"http://127.0.0.1:55572").replace(/\/$/,"");
assert.match(host,/^http:\/\/127\.0\.0\.1:\d+$/,"Use an explicit private loopback host");
const output=path.resolve(args.output||"target/evidence/ui");
require("./paths.cjs").checkEvidence(output);
const archive=path.resolve(args.zip||path.join(root,require("./paths.cjs").archive));
const playwright=require(args.playwright||process.env.LP_PLAYWRIGHT||"playwright");
const chrome=args.chrome||process.env.LP_CHROME;
const sha=bytes=>crypto.createHash("sha256").update(bytes).digest("hex");
fs.mkdirSync(output,{recursive:true});
const report={schema:1,kind:"actual-morphbench-matrix-time-ui",host,started:new Date().toISOString(),archive,archiveSha256:sha(fs.readFileSync(archive)),actualBrowserExecuted:false,gameLaunched:false,mo2FilesWritten:false,pluginInstalledByThisTest:false,tests:[],screenshots:[],console:[],pageErrors:[],failedRequests:[],failedResponses:[]};
const write=(name,value)=>fs.writeFileSync(path.join(output,name),JSON.stringify(value,null,2)+"\n");
const check=(name,evidence={})=>{report.tests.push({name,passed:true,...evidence});process.stdout.write(name+": passed\n");};
const numericCell=value=>value==="—"?0:Number(value);
const near=(actual,expected,tolerance=1e-12)=>assert.ok(Math.abs(actual-expected)<=tolerance,`${actual} differs from ${expected}`);

// Independently recover the host camera's world projection from detached public
// geometry. This does not call the production preview-framing implementation.
function worldProjection(shapes,camera){
 const visible=shapes.filter(s=>s.visible!==false&&s.triangles.length),lo=[Infinity,Infinity,Infinity],hi=[-Infinity,-Infinity,-Infinity];
 for(const shape of visible)for(let i=0;i<shape.vertices.length;i+=3)for(let j=0;j<3;j++){lo[j]=Math.min(lo[j],shape.vertices[i+j]);hi[j]=Math.max(hi[j],shape.vertices[i+j]);}
 const centre=lo.map((n,i)=>(n+hi[i])/2),y=camera.yaw*Math.PI/180,p=camera.pitch*Math.PI/180,right=[-Math.cos(y),Math.sin(y),0],up=[-Math.sin(y)*Math.sin(p),-Math.cos(y)*Math.sin(p),Math.cos(p)];
 const dot=(a,b)=>a.reduce((s,n,i)=>s+n*b[i],0);let span=0;
 for(const shape of visible)for(let i=0;i<shape.vertices.length;i+=3){const v=shape.vertices.slice(i,i+3).map((n,j)=>n-centre[j]);span=Math.max(span,Math.abs(dot(v,right)),Math.abs(dot(v,up)));}
 assert.ok(span>0&&Number.isFinite(span));
 return {scale:camera.zoom/span,projectedOrigin:[dot(centre,right)-camera.pan[0],dot(centre,up)-camera.pan[1]],centre,halfSpan:span,yaw:camera.yaw,pitch:camera.pitch,zoom:camera.zoom,pan:camera.pan};
}

async function run(){
 const registry=await(await fetch(host+"/api/addons")).json();
 const installed=registry.addons.find(addon=>addon.id==="living-physique");
 assert.ok(installed?.enabled&&installed.compatible,"Prepared plugin must already be enabled");
 assert.equal(installed.version,args.version||require("./paths.cjs").version,"Host has a different plugin version; this test never installs or updates it");
 report.plugin=installed;
 const build=JSON.parse(fs.readFileSync(path.join(path.dirname(archive),"build-report.json"),"utf8"));
 assert.equal(build.archiveSha256,report.archiveSha256);report.source=build.source;
 const context=await playwright.chromium.launchPersistentContext(path.join(output,"chromium-profile"),{executablePath:chrome,headless:true,viewport:{width:2560,height:1440},args:["--enable-unsafe-swiftshader"]});
 let sdk,owned=[];
 try{
  report.browser=context.browser()?.version();const page=context.pages()[0]||await context.newPage();
  page.on("console",m=>report.console.push({type:m.type(),text:m.text()}));page.on("pageerror",e=>report.pageErrors.push(e.stack||String(e)));
  page.on("requestfailed",r=>report.failedRequests.push({url:r.url(),error:r.failure()?.errorText}));page.on("response",r=>{if(r.status()>=400)report.failedResponses.push({url:r.url(),status:r.status()});});
  await page.goto(host+"/",{waitUntil:"networkidle"});await page.locator("#addon-tab-living-physique").click();
  const iframe=page.locator("iframe.addon-frame");await iframe.waitFor({state:"visible"});const frame=await(await iframe.elementHandle()).contentFrame();
  await frame.waitForFunction(()=>document.getElementById("status")?.textContent.includes("WebAssembly готово"),null,{timeout:30000});report.actualBrowserExecuted=true;
  sdk=(method,params={})=>frame.evaluate(({method,params})=>MorphbenchAddon.request(method,params),{method,params});
  assert.deepEqual((await sdk("previews.list")).previews,[],"Start with no previews in this isolated browser session");
  report.hostInfo=await sdk("host.info");report.frameUrl=frame.url();report.frameSandbox=await iframe.getAttribute("sandbox");assert.equal(report.frameSandbox,"allow-scripts");
  assert.deepEqual(await frame.evaluate(()=>LivingPhysiqueCatalog.source),build.source,"Installed source pin must match the package build report");
  const mainBefore={scene:await sdk("scene.get"),morphs:await sdk("morphs.get"),view:await sdk("view.get")};
  async function idle(){await frame.waitForFunction(()=>{const status=document.getElementById("status"),open=document.getElementById("open");return status&&open&&!open.disabled&&!status.textContent.startsWith("Выполняется");},null,{timeout:30000});assert.equal(await frame.locator("#status").evaluate(n=>n.classList.contains("error")),false,await frame.locator("#status").textContent());}
  async function click(id){await frame.locator("#"+id).click();await idle();}
  async function select(id,value){await frame.locator("#"+id).selectOption(value);await idle();}
  async function snapshot(name){await click("export");const data=JSON.parse(await frame.locator("#report").inputValue());if(name)write(name+".json",data);return data;}
  async function screenshot(name,locator){await locator.screenshot({path:path.join(output,name+".png")});const bytes=fs.readFileSync(path.join(output,name+".png"));report.screenshots.push({file:name+".png",sha256:sha(bytes),width:bytes.readUInt32BE(16),height:bytes.readUInt32BE(20)});}
  async function dryRun(snapshot,activity,units){return frame.evaluate(async({snapshot,activity,units})=>{const k=await LivingPhysiqueWorkbench.Kernel.create(LivingPhysiqueModule);return k.request({schema:1,op:"activity",config:snapshot.config,profile:snapshot.profile,state:snapshot.state,day:snapshot.result.day,activity,units});},{snapshot,activity,units});}
  async function forecastRows(){return frame.locator("#forecast tr").evaluateAll(nodes=>nodes.map(row=>[...row.children].map(c=>c.textContent)));}
  function compareForecast(rows,candidate){assert.equal(rows.length,6);["arms","shoulders","chest","core","back","legs"].forEach((name,index)=>{const effect=candidate.effects.regions[name],values=[effect.requestedLoad,effect.acceptedLoad,effect.cappedLoad,effect.remainingDailyLoad,effect.trainingDelta];values.forEach((value,j)=>assert.equal(Number(rows[index][j+1]),Number(value.toFixed(4))));});}
  async function readPairProjection(){
   const projected=[];
   for(const preview of owned){const view=(await sdk("previews.view.get",{preview})).state,scene=await sdk("previews.scene.get",{preview}),shapes=[];for(const shape of scene.shapes)shapes.push({...await sdk("previews.geometry",{preview,shape:shape.name}),visible:shape.visible});projected.push(worldProjection(shapes,view));}
   assert.equal(projected.length,2);near(projected[0].scale,projected[1].scale);projected[0].projectedOrigin.forEach((value,i)=>near(value,projected[1].projectedOrigin[i],1e-9));near(projected[0].yaw,projected[1].yaw);near(projected[0].pitch,projected[1].pitch);return projected;
  }

  await click("reset");const neutral=await snapshot("neutral");assert.equal(neutral.result.day,0);assert.ok(Object.values(neutral.result.regions).every(r=>r.condition===0));
  const order=["arms","shoulders","chest","core","back","legs"],matrix=await frame.locator("#activityMatrix tr").evaluateAll(nodes=>nodes.map(row=>({activity:row.dataset.activity,scale:Number(row.children[1].querySelector("input").value),cells:[...row.children].slice(3).map(c=>Number(c.querySelector("input").value))})));
  assert.equal(matrix.length,Object.keys(neutral.config.settings.activities).length);
  for(const row of matrix){const rule=neutral.config.settings.activities[row.activity];assert.equal(row.cells.length,6);row.cells.forEach((value,i)=>near(row.scale*value,rule.scale*(rule.regions[order[i]]||0),1e-10));}
  assert.equal(await frame.locator("#rules tr").count(),6);assert.match(await frame.locator("#rulesSummary").textContent(),/Дневной лимит: 1/);assert.match(await frame.locator("#rulesSummary").textContent(),/1 игровых суток/);
  check("All configured activity matrix cells and regional rules are visible",{rows:matrix.length,columns:6});
  await select("activity","swim");await frame.locator("#units").fill("10000");
  const prediction=await dryRun(neutral,"swim",10000);compareForecast(await forecastRows(),prediction);
  const afterInspection=await snapshot("after-dry-run");assert.deepEqual(afterInspection.state,neutral.state);assert.deepEqual(afterInspection.trace,neutral.trace);assert.equal(afterInspection.result.day,0);
  check("Selected action dry-run shows C++ requested, accepted and capped load without adopting state or time");
  await screenshot("activity-matrix",frame.locator("section").filter({has:frame.locator("#activityMatrix")}));
  await screenshot("forecast-before-training",frame.locator("section").filter({has:frame.locator("#forecast")}));
  await click("train");const trained=await snapshot("single-action");assert.deepEqual(trained.state,prediction.state);assert.equal(trained.result.day,0);
  assert.ok(Object.values(trained.result.regions).every(r=>r.condition>0&&r.dailyLoad===1));
  const event=trained.trace.at(-1);assert.deepEqual({op:event.op,activity:event.activity,units:event.units,fromDay:event.fromDay,toDay:event.toDay,day:event.day},{op:"activity",activity:"swim",units:10000,fromDay:0,toDay:0,day:0});
  const cappedPrediction=await dryRun(trained,"swim",10000);compareForecast(await forecastRows(),cappedPrediction);assert.ok(Object.values(cappedPrediction.effects.regions).every(r=>r.acceptedLoad===0&&r.trainingDelta===0&&r.cappedLoad>0));
  await click("train");const capped=await snapshot("same-day-cap");assert.deepEqual(capped.state,trained.state);assert.ok(Object.values(capped.result.effects.regions).every(r=>r.acceptedLoad===0));
  check("Actions stay on the same day, export exact action metadata and respect six independent daily quotas");
  await frame.locator("#hours").fill("6");await click("advanceHours");const hours=await snapshot("six-hours");assert.equal(hours.result.day,.25);assert.ok(Object.values(hours.result.regions).every(r=>r.dailyLoad===1));
  assert.deepEqual(Object.values(hours.result.regions).map(r=>r.condition),Object.values(trained.result.regions).map(r=>r.condition));assert.ok(Object.values(hours.result.effects.regions).every(r=>r.decayDelta===0&&r.trainingDelta===0));
  assert.equal(hours.trace.at(-1).fromDay,0);assert.equal(hours.trace.at(-1).toDay,.25);
  await click("nextDay");const nextDay=await snapshot("next-day");assert.equal(nextDay.result.day,1.25);assert.ok(Object.values(nextDay.result.regions).every(r=>r.dailyLoad===0));
  compareForecast(await forecastRows(),await dryRun(nextDay,"swim",10000));
  check("Six game hours advance fractional time; +one day resets quota without adding training");
  await click("reset");await click("train");const graceStart=await snapshot("grace-start");
  await frame.locator("#hours").fill("24");await click("advanceHours");const graceEnd=await snapshot("grace-end");assert.equal(graceEnd.result.day,1);assert.deepEqual(Object.values(graceEnd.result.regions).map(r=>r.condition),Object.values(graceStart.result.regions).map(r=>r.condition));
  await frame.locator("#hours").fill("0.5");await click("advanceHours");const gracePassed=await snapshot("grace-passed");assert.ok(Object.values(gracePassed.result.effects.regions).every(r=>r.decayDelta<0&&r.trainingDelta===0));
  await frame.locator("#restDays").fill("60");await click("rest");const declined=await snapshot("below-baseline");assert.ok(Object.values(declined.result.regions).every(r=>r.condition<0));assert.ok(Object.values(declined.result.effects.regions).every(r=>r.decayDelta<0&&r.trainingDelta===0));
  assert.equal(await frame.locator("#effects tr").count(),6);assert.match(await frame.locator("#effectSummary").textContent(),/Бездействие/);assert.ok(await frame.locator("#timeline li").count()>1);
  check("Grace lasts exactly its configured day; later inactivity drops all trained regions below initial form");
  await frame.locator("#clock").scrollIntoViewIfNeeded();await screenshot("clock-and-time-controls",iframe);
  await screenshot("last-time-effect",frame.locator("section").filter({has:frame.locator("#effects")}));

  await select("profile","cbbe");await select("model","CBBE-2.0.3/femalebody_1.nif");await click("reset");
  const cbbe=await snapshot("cbbe-neutral"),cbbeProfile=cbbe.config.profiles.find(p=>p.id==="cbbe");
  const armsRule=cbbeProfile.schema===2?cbbeProfile.matrices.athletic.rows.find(row=>row.output==="Arms"):cbbeProfile.morphs.find(row=>row.name==="Arms");assert.ok(armsRule.above.arms<0&&armsRule.below.arms>0);
  const armCells=await frame.locator("#morphMatrix tr").evaluateAll(nodes=>{const row=nodes.find(n=>n.firstChild.textContent==="Arms");return [...row.children].map(c=>[...c.querySelectorAll("input")].map(input=>Number(input.value)));});
  const signedArms=armCells[1];near(signedArms[0],armsRule.above.arms,1e-10);near(signedArms[1],armsRule.below.arms,1e-10);
  check("CBBE matrix preserves inverse signed Arms mapping instead of clamping coefficients to zero");
  await click("open");owned=(await sdk("previews.list")).previews.map(p=>p.preview);assert.equal(owned.length,2);
  await select("activity","swim");await frame.locator("#units").fill("600");await frame.locator("#trainingDays").fill("30");await click("repeat");
  const cbbeTrained=await snapshot("cbbe-trained");assert.equal(cbbeTrained.result.day,30);assert.ok(cbbeTrained.result.morphs.Arms<0);assert.equal(cbbeTrained.trace.length,31);
  for(let i=1;i<cbbeTrained.trace.length;i++){assert.equal(cbbeTrained.trace[i].fromDay,i-1);assert.equal(cbbeTrained.trace[i].toDay,i);assert.equal(cbbeTrained.trace[i].units,600);assert.equal(cbbeTrained.trace[i].activity,"swim");}
  const cameraChecks=[{control:"automatic-after-training",projection:await readPairProjection()}];
  for(const [control,yaw,zoom,pan] of [["front",0,1.25,[0,0]],["side",90,1.25,[0,0]],["back",180,1.25,[0,0]],["front",0,1.25,[0,0]],["torso",0,2,[0,-24]]]){
   await click(control);const projection=await readPairProjection();near(projection[0].yaw,yaw);near(projection[0].zoom,zoom);projection[0].pan.forEach((n,i)=>near(n,pan[i]));cameraChecks.push({control,projection});
  }
  await sdk("previews.view.set",{preview:owned[1],zoom:.9,pan:[3,4]});await click("align");cameraChecks.push({control:"align-after-independent-camera-perturbation",projection:await readPairProjection()});
  assert.deepEqual((await sdk("previews.morphs.get",{preview:owned[0]})).values,{});
  check("Training and front/side/back/torso/align controls preserve equal world scale and projected origin",{cameraChecks});
  await screenshot("cbbe-trained-torso-pair",page.locator(".addon-preview-grid"));
  await frame.locator("#morphMatrix").evaluate(n=>n.closest("details").open=true);
  await screenshot("signed-cbbe-morph-matrix",frame.locator("section").filter({has:frame.locator("#morphMatrix")}));
  await page.screenshot({path:path.join(output,"desktop-full-page.png"),fullPage:true});
  await page.setViewportSize({width:1280,height:1080});await frame.locator("#clock").scrollIntoViewIfNeeded();
  const layout=await frame.evaluate(()=>({width:innerWidth,clientWidth:document.documentElement.clientWidth,scrollWidth:document.documentElement.scrollWidth,tableScrolls:[...document.querySelectorAll(".table-scroll")].map(n=>({width:n.clientWidth,scrollWidth:n.scrollWidth}))}));
  assert.ok(layout.scrollWidth<=layout.clientWidth+1,"Tables must scroll within their containers, not overflow the page");
  await screenshot("narrow-clock-and-controls",iframe);check("Narrow panel keeps tables contained and time controls reachable",{layout});
  await page.setViewportSize({width:2560,height:1440});await page.evaluate(()=>new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve))));
  await click("close");owned=[];assert.deepEqual((await sdk("previews.list")).previews,[]);
  assert.deepEqual({scene:await sdk("scene.get"),morphs:await sdk("morphs.get"),view:await sdk("view.get")},mainBefore);check("Owned previews close and main model, morphs and camera remain unchanged");
  assert.deepEqual(report.pageErrors,[]);assert.deepEqual(report.failedRequests,[]);assert.deepEqual(report.failedResponses,[]);
  assert.deepEqual(report.console.filter(m=>m.type==="error"),[]);report.passed=true;
 }finally{
  if(sdk)for(const preview of owned)try{await sdk("previews.close",{preview});}catch(e){(report.cleanupErrors??=[]).push(String(e));}
  await context.close();
 }
}
run().catch(e=>{report.passed=false;report.error=e.stack||String(e);process.exitCode=1;}).finally(()=>{report.finished=new Date().toISOString();write("matrix-time-ui.json",report);process.stdout.write(JSON.stringify({passed:report.passed,tests:report.tests.length,report:path.join(output,"matrix-time-ui.json"),error:report.error||null},null,2)+"\n");});
