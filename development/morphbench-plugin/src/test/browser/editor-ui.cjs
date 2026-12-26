/* Actual installed Morphbench editor checks. Uses DOM and public addon SDK only.
 * The private host must already contain the reviewed package; this never installs.
 */
"use strict";
const assert=require("node:assert/strict"),fs=require("node:fs"),path=require("node:path"),crypto=require("node:crypto");
const args={};for(let i=2;i<process.argv.length;i+=2){assert.ok(process.argv[i].startsWith("--")&&process.argv[i+1],"Use --name value pairs");args[process.argv[i].slice(2)]=process.argv[i+1];}
const root=path.resolve(__dirname,"../../.."),host=(args.url||"http://127.0.0.1:55572").replace(/\/$/,"");
assert.match(host,/^http:\/\/127\.0\.0\.1:\d+$/,"Use an explicit private loopback host");
const output=path.resolve(args.output||"target/evidence/editor-ui");
require("./paths.cjs").checkEvidence(output);
const archive=path.resolve(args.zip||path.join(root,require("./paths.cjs").archive));
const playwright=require(args.playwright||process.env.LP_PLAYWRIGHT||"playwright");
const sha=value=>crypto.createHash("sha256").update(value).digest("hex"),copy=value=>JSON.parse(JSON.stringify(value));
fs.mkdirSync(output,{recursive:true});
const report={schema:1,kind:"actual-morphbench-configuration-editor-ui",host,archive,archiveSha256:sha(fs.readFileSync(archive)),started:new Date().toISOString(),actualBrowserExecuted:false,gameLaunched:false,mo2FilesWritten:false,pluginInstalledByThisTest:false,tests:[],screenshots:[],downloads:[],console:[],pageErrors:[],failedRequests:[],failedResponses:[]};
const write=(name,value)=>fs.writeFileSync(path.join(output,name),JSON.stringify(value,null,2)+"\n");
const check=(name,evidence={})=>{report.tests.push({name,passed:true,...evidence});process.stdout.write(name+": passed\n");};
async function run(){
 const registry=await(await fetch(host+"/api/addons")).json(),installed=registry.addons.find(addon=>addon.id==="living-physique");
 assert.ok(installed?.enabled&&installed.compatible,"Prepared plugin must already be enabled");assert.equal(installed.version,args.version||require("./paths.cjs").version);report.plugin=installed;
 const build=JSON.parse(fs.readFileSync(path.join(path.dirname(archive),"build-report.json"),"utf8"));assert.equal(build.archiveSha256,report.archiveSha256);report.source=build.source;
 const context=await playwright.chromium.launchPersistentContext(path.join(output,"chromium-profile"),{executablePath:args.chrome||process.env.LP_CHROME,headless:true,acceptDownloads:true,viewport:{width:2560,height:1440},args:["--enable-unsafe-swiftshader"]});
 let sdk,owned=[];
 try{
  const page=context.pages()[0]||await context.newPage();report.browser=context.browser()?.version();
  page.on("console",m=>report.console.push({type:m.type(),text:m.text()}));page.on("pageerror",e=>report.pageErrors.push(e.stack||String(e)));page.on("requestfailed",r=>report.failedRequests.push({url:r.url(),error:r.failure()?.errorText}));page.on("response",r=>{if(r.status()>=400)report.failedResponses.push({url:r.url(),status:r.status()});});
  await page.goto(host+"/",{waitUntil:"networkidle"});await page.locator("#addon-tab-living-physique").click();const iframe=page.locator("iframe.addon-frame");await iframe.waitFor({state:"visible"});const frame=await(await iframe.elementHandle()).contentFrame();
  await frame.waitForFunction(()=>document.getElementById("status")?.textContent.includes("WebAssembly готово"),null,{timeout:30000});report.actualBrowserExecuted=true;
  sdk=(method,params={})=>frame.evaluate(({method,params})=>MorphbenchAddon.request(method,params),{method,params});
  assert.deepEqual(await frame.evaluate(()=>LivingPhysiqueCatalog.source),build.source);assert.equal(await iframe.getAttribute("sandbox"),"allow-scripts");assert.deepEqual((await sdk("previews.list")).previews,[]);
  const mainBefore={scene:await sdk("scene.get"),morphs:await sdk("morphs.get"),view:await sdk("view.get")};
  async function idle(){await frame.waitForFunction(()=>{const s=document.getElementById("status"),b=document.getElementById("open");return b&&!b.disabled&&!s.textContent.startsWith("Выполняется");},null,{timeout:30000});assert.equal(await frame.locator("#status").evaluate(n=>n.classList.contains("error")),false,await frame.locator("#status").textContent());}
  async function click(id){await frame.locator("#"+id).click();await idle();}
  async function editorIdle(valid=true){await frame.waitForFunction(valid=>{const s=document.getElementById("editorStatus");return s&&!s.textContent.includes("Проверка и пересчёт")&&s.dataset.valid===String(valid);},valid,{timeout:30000});}
  const setting=key=>frame.locator('[data-setting="'+key+'"]');
  async function edit(key,value,valid=true){await setting(key).fill(String(value));await editorIdle(valid);}
  async function scenario(id,value){await frame.locator("#"+id).fill(String(value));await editorIdle();}
  async function snapshot(name){await click("export");const data=JSON.parse(await frame.locator("#report").inputValue());if(name)write(name+".json",data);return data;}
  async function load(name,data){
   const file=data===undefined?path.join(output,"exports",name):{name,mimeType:"application/json",buffer:Buffer.from(JSON.stringify(data))};
   await frame.locator("#importFile").setInputFiles(file);await idle();
  }
  async function screenshot(name,locator){await locator.scrollIntoViewIfNeeded();await frame.evaluate(()=>new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve))));await iframe.scrollIntoViewIfNeeded();const target=await locator.boundingBox(),viewport=page.viewportSize();assert.ok(target&&target.x>=0&&target.y>=0&&target.x+target.width<=viewport.width&&target.y+target.height<=viewport.height,"Capture target must be visible in the browser viewport");await page.screenshot({path:path.join(output,name+".png")});const bytes=fs.readFileSync(path.join(output,name+".png"));report.screenshots.push({file:name+".png",scope:"browser viewport after scrolling the target input into view",target,sha256:sha(bytes),width:bytes.readUInt32BE(16),height:bytes.readUInt32BE(20)});}
  async function replayPreview(data){return frame.evaluate(async data=>{
   const kernel=await LivingPhysiqueWorkbench.Kernel.create(LivingPhysiqueModule),sim=new LivingPhysiqueWorkbench.Simulation(kernel,data.config,data.profile),s=data.previewScenario;
   sim.act("initial",{day:0,survival:s.survival});for(let day=1;day<=s.days;day++){sim.act("activity",{day,activity:s.activity,units:s.units,survival:s.survival});if(s.food>0&&["standalone","survival"].includes(sim.result.nutrition.source))sim.act("feed",{day,portions:s.food,survival:s.survival});}if(s.rest>0)sim.act("advance",{day:sim.result.day+s.rest,survival:s.survival});return sim.result;
  },data);}
  async function assertPair(data){const left=(await sdk("previews.morphs.get",{preview:owned[0]})).values,right=(await sdk("previews.morphs.get",{preview:owned[1]})).values;assert.deepEqual(left,{});const active=values=>Object.fromEntries(Object.entries(values).filter(([,value])=>value!==0));assert.deepEqual(active(right),active(data.previewResult.morphs));}
  async function nativeDownload(id,filename,savedAs=filename){await click(id);const pending=page.locator(".addon-export-controls");await pending.waitFor();const downloading=page.waitForEvent("download");await pending.locator("button").first().click();const download=await downloading;assert.equal(download.suggestedFilename(),filename);const destination=path.join(output,"exports",savedAs);fs.mkdirSync(path.dirname(destination),{recursive:true});await download.saveAs(destination);const bytes=fs.readFileSync(destination);report.downloads.push({filename,savedAs,bytes:bytes.length,sha256:sha(bytes)});return JSON.parse(bytes.toString("utf8"));}

  if(args["capture-only"]==="true"){
   report.captureOnly=true;
   await screenshot("activity-inputs",frame.locator("#activityMatrix input").first());
   await screenshot("growth-and-decay-inputs",setting("rules.gain.arms"));
   await screenshot("signed-morph-inputs",frame.locator("#morphMatrix input").first());
   await frame.locator("#nutritionMode").evaluate(n=>n.closest("details").open=true);
   await screenshot("nutrition-inputs",frame.locator("#nutritionMode"));
   await screenshot("scenario-inputs",frame.locator("#scenarioDays"));
   assert.deepEqual((await sdk("previews.list")).previews,[]);assert.deepEqual(report.pageErrors,[]);assert.deepEqual(report.failedRequests,[]);assert.deepEqual(report.failedResponses,[]);
   check("Five explicit editor viewport captures without configuration changes or preview creation");report.passed=true;return;
  }

  const initial=await snapshot("initial-calibration");assert.equal(initial.result.day,0);assert.equal(initial.previewMode,"calibration");assert.equal(initial.previewResult.day,30);assert.ok(initial.previewResult.regions.arms.condition>0);assert.deepEqual(initial.previewResult,await replayPreview(initial));
  assert.equal(await frame.locator("#activityMatrix input").count(),Object.keys(initial.config.settings.activities).length*8);assert.equal(await frame.locator("#rules input").count(),12);
  await frame.locator("#model").selectOption("HIMBO-5.8/malebody_1.nif");await idle();await click("open");owned=(await sdk("previews.list")).previews.map(p=>p.preview);assert.equal(owned.length,2);await assertPair(await snapshot());
  check("Visible default calibration uses the exact C++ scenario while real day and history stay initial");

  await edit("activity.swim.arms",.25);const weighted=await snapshot("edited-activity-weight");assert.equal(weighted.config.settings.activities.swim.regions.arms,.25);assert.notEqual(weighted.previewResult.regions.arms.condition,initial.previewResult.regions.arms.condition);assert.equal(weighted.result.day,0);assert.deepEqual(weighted.scenario,initial.scenario);assert.deepEqual(weighted.previewResult,await replayPreview(weighted));await assertPair(weighted);
  await edit("rules.gain.arms",.03);const slow=await snapshot("edited-growth-rate");assert.ok(slow.previewResult.regions.arms.condition<weighted.previewResult.regions.arms.condition);assert.deepEqual(slow.previewResult,await replayPreview(slow));await assertPair(slow);
  await edit("morph.ArmsBiceps.above.arms",.1);const mapped=await snapshot("edited-morph-above");assert.notEqual(mapped.previewResult.morphs.ArmsBiceps,slow.previewResult.morphs.ArmsBiceps);await assertPair(mapped);
  check("Activity weights, regional growth and signed morph coefficients immediately recalculate and update the owned result preview");

  const input=setting("morph.ArmsBiceps.above.arms");await input.evaluate(n=>{n.dataset.identity="retained";n.focus();});
  await page.evaluate(()=>{globalThis.__lpEditorWrites=[];addEventListener("message",event=>{const message=event.data;if(message?.type==="morphbench-addon:request"&&["previews.morphs.set","previews.morphs.batch"].includes(message.method))globalThis.__lpEditorWrites.push({method:message.method,params:message.params});});});
  for(const value of ["0.21","0.22","0.23","0.24"])await input.fill(value);await editorIdle();assert.equal(await input.getAttribute("data-identity"),"retained");assert.equal(await input.evaluate(n=>document.activeElement===n),true);assert.equal(await input.inputValue(),"0.24");
  const rapid=await snapshot("rapid-latest-edit"),editedProfile=rapid.config.profiles.find(p=>p.id==="himbo");assert.equal((editedProfile.schema===2?editedProfile.matrices.athletic.rows.find(m=>m.output==="ArmsBiceps"):editedProfile.morphs.find(m=>m.name==="ArmsBiceps")).above.arms,.24);const writes=await page.evaluate(()=>__lpEditorWrites);
  assert.equal(writes.length,1);
  if((await sdk("host.info")).capabilities.includes("previews.morphs.batch")){
    assert.equal(writes[0].method,"previews.morphs.batch");
    assert.deepEqual(writes[0].params.updates.map(item=>item.preview),owned);
    assert.ok(Number.isSafeInteger(writes[0].params.inputRevision)&&writes[0].params.inputRevision>0);
  }else assert.equal(writes[0].method,"previews.morphs.set");
  await assertPair(rapid);
  check("Rapid typing is debounced to one latest write and preserves the same focused input node");

  const beforeInvalid=copy(rapid),rightBefore=(await sdk("previews.morphs.get",{preview:owned[1]})).values;
  await edit("activity.swim.arms",2,false);assert.equal(await setting("activity.swim.arms").inputValue(),"2");const invalid=await snapshot("invalid-keeps-valid-config");assert.deepEqual(invalid.config,beforeInvalid.config);assert.deepEqual(invalid.state,beforeInvalid.state);assert.deepEqual(invalid.previewResult,beforeInvalid.previewResult);assert.deepEqual((await sdk("previews.morphs.get",{preview:owned[1]})).values,rightBefore);
  assert.match(await frame.locator("#editorStatus").textContent(),/Сохранены последние/);await edit("activity.swim.arms",.25);
  await edit("morph.ArmsBiceps.minimum",1,false);assert.equal(await setting("morph.ArmsBiceps.minimum").inputValue(),"1");await edit("morph.ArmsBiceps.minimum",-.65);
  check("C++ rejects out-of-range weights and reversed morph bounds while preserving typed errors, previous validated configuration, state and previews");

  await scenario("scenarioRest",60);await edit("rules.decay.arms",.08);await edit("morph.ArmsBiceps.below.arms",-.4);const decline=await snapshot("edited-decay-and-below");assert.ok(decline.previewResult.regions.arms.condition<0);assert.deepEqual(decline.previewResult,await replayPreview(decline));await assertPair(decline);
  await edit("rules.graceDays",2);await edit("rules.dailyLimit",.7);const ruled=await snapshot("edited-grace-cap");assert.equal(ruled.config.settings.rules.graceDays,2);assert.equal(ruled.config.settings.rules.dailyLimit,.7);assert.equal(ruled.result.day,0);assert.deepEqual(ruled.previewResult,await replayPreview(ruled));
  check("Decay, grace, daily cap and below-baseline signed coefficients replay the same finite scenario without advancing the real clock");

  await scenario("scenarioRest",0);await scenario("scenarioDays",5);await scenario("scenarioFood",0);await frame.locator("#nutritionMode").evaluate(n=>n.closest("details").open=true);await frame.locator("#nutritionMode").selectOption("standalone");await editorIdle();const unfed=await snapshot("standalone-unfed");assert.ok(unfed.previewResult.nutrition.reserve<0);assert.equal(unfed.previewResult.nutrition.source,"standalone");
  await scenario("scenarioFood",6);const fed=await snapshot("standalone-fed");assert.ok(fed.previewResult.nutrition.reserve>unfed.previewResult.nutrition.reserve);assert.deepEqual(fed.previewResult,await replayPreview(fed));
  await edit("activity.swim.energyPerUnit",.01);const burned=await snapshot("activity-energy-burn");assert.ok(burned.previewResult.nutrition.reserve<fed.previewResult.nutrition.reserve);assert.equal(burned.config.settings.activities.swim.energyPerUnit,.01);assert.deepEqual(burned.previewResult,await replayPreview(burned));await assertPair(burned);
  await edit("morph.Lean.nutritionBelow",.25);const nutritionEdited=await snapshot("edited-nutrition-matrix");assert.ok(burned.previewResult.morphs.Lean>nutritionEdited.previewResult.morphs.Lean);assert.equal(nutritionEdited.previewResult.nutrition.reserve,burned.previewResult.nutrition.reserve);assert.deepEqual(nutritionEdited.previewResult,await replayPreview(nutritionEdited));await assertPair(nutritionEdited);
  await frame.locator("#nutritionMode").selectOption("survival");await editorIdle();const missing=await snapshot("survival-unavailable");assert.equal(missing.previewResult.nutrition.source,"unavailable");assert.equal(missing.previewResult.nutrition.reserve,0);
  await frame.locator("#survivalSample").evaluate(n=>n.closest("details").open=true);await frame.locator("#survivalSample").selectOption("manual");await editorIdle();await scenario("survivalHunger",.8);const hunger=await snapshot("survival-manual-hunger");assert.equal(hunger.previewResult.nutrition.source,"survival");assert.ok(hunger.previewResult.nutrition.reserve<0);assert.deepEqual(hunger.previewResult,await replayPreview(hunger));
  check("Nutrition off/standalone/Survival provenance, daily food and activity energy are evaluated by C++; unavailable Survival data stays explicit");

  await frame.locator("#nutritionMode").selectOption("off");await editorIdle();await click("reset");await frame.locator("#activity").selectOption("swim");await frame.locator("#units").fill("600");await click("train");const actualBefore=await snapshot("actual-before-rate-edit");assert.equal(actualBefore.previewMode,"actual");assert.equal(actualBefore.scenario.steps.length,1);
  await edit("rules.gain.arms",.06);const actualAfter=await snapshot("actual-retained-replay");assert.equal(actualAfter.result.day,actualBefore.result.day);assert.equal(actualAfter.scenario.steps.length,1);assert.ok(actualAfter.result.regions.arms.condition>actualBefore.result.regions.arms.condition);assert.deepEqual(actualAfter.previewResult,actualAfter.result);await assertPair(actualAfter);
  const replayed=await frame.evaluate(async data=>{const k=await LivingPhysiqueWorkbench.Kernel.create(LivingPhysiqueModule),s=new LivingPhysiqueWorkbench.Simulation(k,data.config,data.profile);s.import(data);return s.reconfigured(data.config).result;},actualAfter);assert.deepEqual(replayed.state,actualAfter.state);
  check("Editing rates replays retained real operations from their original anchor without duplicating a training action");

  const settings=await nativeDownload("exportSettings","settings.json");assert.deepEqual(settings,actualAfter.config.settings);assert.equal(settings.settings,undefined);await frame.locator("#exportProfile").selectOption("himbo");const profile=await nativeDownload("exportBodyProfile","himbo.json");assert.deepEqual(profile,actualAfter.config.profiles.find(p=>p.id==="himbo"));assert.equal(profile.config,undefined);
  const nativeAccepted=await frame.evaluate(async({settings,profile,config})=>{const candidate=JSON.parse(JSON.stringify(config));candidate.settings=settings;candidate.profiles[candidate.profiles.findIndex(p=>p.id===profile.id)]=profile;const k=await LivingPhysiqueWorkbench.Kernel.create(LivingPhysiqueModule);return k.request({schema:1,op:"initial",day:0,profile:profile.id,config:candidate});},{settings,profile,config:actualAfter.config});assert.equal(nativeAccepted.ok,true);
  check("Native settings.json and profile.json are downloaded as raw installable parser-compatible files with the edited values",{downloads:report.downloads});

  const configuration=await nativeDownload("exportConfig","living-physique-configuration.json");assert.deepEqual(configuration,actualAfter.config);
  await edit("activity.swim.arms",.5);await edit("rules.gain.arms",.12);await edit("rules.decay.arms",.03);await edit("morph.ArmsBiceps.above.arms",.08);
  await load("settings.json");const settingsReloaded=await snapshot("native-settings-reimport");assert.deepEqual(settingsReloaded.config.settings,settings);assert.deepEqual(settingsReloaded.scenario,actualAfter.scenario);assert.notDeepEqual(settingsReloaded.config.profiles,actualAfter.config.profiles);await assertPair(settingsReloaded);
  await load("himbo.json");const profileReloaded=await snapshot("native-profile-reimport");assert.deepEqual(profileReloaded.config,actualAfter.config);assert.deepEqual(profileReloaded.result,actualAfter.result);assert.deepEqual(profileReloaded.scenario,actualAfter.scenario);await assertPair(profileReloaded);
  assert.deepEqual((await sdk("previews.list")).previews.map(p=>p.preview),owned);
  check("Raw settings and body profile round-trip both matrices and regional growth and decline rates through the existing live comparison");

  await load("workbench.json",nutritionEdited);const reportReloaded=await snapshot("workbench-report-reimport");assert.deepEqual(reportReloaded.config,nutritionEdited.config);assert.deepEqual(reportReloaded.state,nutritionEdited.state);assert.deepEqual(reportReloaded.scenario,nutritionEdited.scenario);assert.deepEqual(reportReloaded.previewScenario,nutritionEdited.previewScenario);assert.equal(reportReloaded.previewMode,"calibration");assert.deepEqual(reportReloaded.previewResult,nutritionEdited.previewResult);await assertPair(reportReloaded);
  await load("living-physique-configuration.json");const configReloaded=await snapshot("configuration-reimport");assert.deepEqual(configReloaded.config,configuration);assert.equal(configReloaded.result.day,0);assert.equal(configReloaded.scenario.steps.length,0);assert.equal(configReloaded.previewMode,"calibration");assert.deepEqual(configReloaded.previewResult,await replayPreview(configReloaded));await assertPair(configReloaded);

  assert.notEqual(configReloaded.previewResult.morphs.ArmsBicepsBack,0);const fewerOutputs=copy(profile);
  fewerOutputs.outputs=fewerOutputs.outputs.filter(row=>row.name!=="ArmsBicepsBack");for(const layer of Object.values(fewerOutputs.matrices))layer.rows=layer.rows.filter(row=>row.output!=="ArmsBicepsBack");
  await load("fewer-outputs.json",fewerOutputs);const omitted=await snapshot("removed-output-reimport");assert.equal(omitted.previewResult.morphs.ArmsBicepsBack,undefined);await assertPair(omitted);assert.deepEqual((await sdk("previews.list")).previews.map(p=>p.preview),owned);
  check("Reports restore their nutrition preview, configuration envelopes rerun calibration, and a removed output clears its previous SDK slider");

  const custom=copy(configuration);custom.settings.activities={probe:custom.settings.activities.swim};custom.settings.nutrition={mode:"standalone"};
  await load("custom-configuration.json",custom);assert.equal(await frame.locator("#scenarioActivity").inputValue(),"probe");assert.equal(await frame.locator("#activity").inputValue(),"probe");
  await edit("rules.decay.arms",.1);const customReloaded=await snapshot("custom-catalogue-reimport");assert.equal(customReloaded.previewScenario.activity,"probe");assert.equal(customReloaded.previewResult.nutrition.source,"standalone");assert.deepEqual(customReloaded.previewResult,await replayPreview(customReloaded));await assertPair(customReloaded);
  check("Imported custom activity catalogues drive both selectors and optional native nutrition defaults remain editable");

  const responseConfig=copy(configuration),responseProfile=responseConfig.profiles.find(p=>p.id==="himbo");responseConfig.settings.nutrition.mode="standalone";
  const responseRows=[{layer:"athletic",output:"ArmsFore",key:"morph.ArmsFore.above.arms",input:"arms",value:.5},{layer:"nutrition",output:"TorsoBellyChub",key:"morph.TorsoBellyChub.nutritionAbove",input:"reserve",value:.4}];
  for(const row of responseRows){assert.equal(responseProfile.matrices[row.layer].response,"signedSmoothstep");responseProfile.matrices[row.layer].rows=responseProfile.matrices[row.layer].rows.filter(item=>item.output!==row.output);responseProfile.matrices[row.layer].rows.push({output:row.output,response:"linear",above:{[row.input]:row.value}});}
  await load("row-response-configuration.json",responseConfig);await scenario("scenarioDays",2);await scenario("scenarioRest",0);await scenario("scenarioUnits",120);await scenario("scenarioFood",6);
  const responseBefore=await snapshot("row-response-before");assert.ok(responseBefore.previewResult.regions.arms.condition>0);assert.ok(responseBefore.previewResult.nutrition.reserve>0);assert.deepEqual(responseBefore.previewResult,await replayPreview(responseBefore));await assertPair(responseBefore);
  for(const row of responseRows){
   const find=profile=>profile.matrices[row.layer].rows.find(item=>item.output===row.output);
   await edit(row.key,0);const zero=await snapshot("row-response-"+row.layer+"-zero"),zeroRow=find(zero.config.profiles.find(p=>p.id==="himbo"));assert.deepEqual(zeroRow,{output:row.output,response:"linear"},row.layer+" zero row must preserve its explicit response and omit empty coefficients");assert.deepEqual(zero.previewResult,await replayPreview(zero));await assertPair(zero);
   const zeroFile="row-response-"+row.layer+"-zero.json",zeroExport=await nativeDownload("exportBodyProfile","himbo.json",zeroFile);assert.deepEqual(find(zeroExport),zeroRow);await load(zeroFile);const zeroReloaded=await snapshot("row-response-"+row.layer+"-zero-reimport");assert.deepEqual(find(zeroReloaded.config.profiles.find(p=>p.id==="himbo")),zeroRow);assert.deepEqual(zeroReloaded.previewResult,zero.previewResult);await assertPair(zeroReloaded);
   await edit(row.key,row.value);const restored=await snapshot("row-response-"+row.layer+"-restored");assert.deepEqual(find(restored.config.profiles.find(p=>p.id==="himbo")),{output:row.output,response:"linear",above:{[row.input]:row.value}});assert.deepEqual(restored.config,responseBefore.config);assert.deepEqual(restored.previewResult,responseBefore.previewResult);await assertPair(restored);
   const restoredFile="row-response-"+row.layer+"-restored.json",restoredExport=await nativeDownload("exportBodyProfile","himbo.json",restoredFile);assert.deepEqual(find(restoredExport),find(responseProfile));await load(restoredFile);const restoredReloaded=await snapshot("row-response-"+row.layer+"-restored-reimport");assert.deepEqual(restoredReloaded.config,responseBefore.config);assert.deepEqual(restoredReloaded.previewResult,responseBefore.previewResult);await assertPair(restoredReloaded);
  }
  check("Athletic and nutrition row response overrides survive zero coefficients, raw profile export/import and restoration without changing C++ output");

  const nearCapacity=await frame.evaluate(async data=>{const k=await LivingPhysiqueWorkbench.Kernel.create(LivingPhysiqueModule),s=new LivingPhysiqueWorkbench.Simulation(k,data.config,data.profile);for(let i=0;i<2000;i++)s.act("advance",{day:0});return s.snapshot(data.source);},actualAfter);
  await load("near-capacity.json",nearCapacity);assert.deepEqual((await sdk("previews.list")).previews.map(p=>p.preview),owned);const capacityBefore=await snapshot("repeat-capacity-before"),capacityMorphs=(await sdk("previews.morphs.get",{preview:owned[1]})).values;
  await frame.locator("#trainingDays").fill("365");await frame.locator("#repeat").click();await frame.waitForFunction(()=>!document.getElementById("open").disabled&&document.getElementById("status").classList.contains("error"));assert.match(await frame.locator("#status").textContent(),/2048/);
  const capacityAfter=await snapshot("repeat-capacity-rejected");assert.deepEqual(capacityAfter.state,capacityBefore.state);assert.deepEqual(capacityAfter.scenario,capacityBefore.scenario);assert.deepEqual(capacityAfter.previewResult,capacityBefore.previewResult);assert.deepEqual((await sdk("previews.morphs.get",{preview:owned[1]})).values,capacityMorphs);
  check("A repeat batch exceeding the retained 2048-operation limit is rejected atomically, leaving state and the applied mesh unchanged");

  const rightBeforeImport=(await sdk("previews.morphs.get",{preview:owned[1]})).values;const bad=copy(actualAfter.config),badProfile=bad.profiles.find(p=>p.id==="himbo");
  if(badProfile.schema===2){const oldName=badProfile.outputs[0].name;badProfile.outputs[0].name="NotInThisTRI";for(const layer of Object.values(badProfile.matrices))for(const row of layer.rows)if(row.output.toLowerCase()===oldName.toLowerCase())row.output="NotInThisTRI";}else badProfile.morphs[0].name="NotInThisTRI";
  await frame.locator("#importFile").setInputFiles({name:"unknown-morph.json",mimeType:"application/json",buffer:Buffer.from(JSON.stringify(bad))});await frame.waitForFunction(()=>document.getElementById("status").classList.contains("error"));assert.match(await frame.locator("#status").textContent(),/нет морфов/);assert.equal((await sdk("previews.list")).previews.length,2);assert.deepEqual((await sdk("previews.morphs.get",{preview:owned[1]})).values,rightBeforeImport);
  // Clear the expected operation error and prove the retained config is intact.
  const retained=await snapshot("missing-morph-import-rejected");assert.deepEqual(retained.config,actualAfter.config);await assertPair(retained);
  check("A same-profile import with an unknown TRI name is rejected before replacing configuration or touching the existing pair");

  await screenshot("activity-editor",frame.locator("#activityMatrix input").first());await screenshot("morph-editor",frame.locator("#morphMatrix input").first());await screenshot("scenario-controls",frame.locator("#scenarioDays"));
  await page.setViewportSize({width:1280,height:1080});const layout=await frame.evaluate(()=>({client:document.documentElement.clientWidth,scroll:document.documentElement.scrollWidth}));assert.ok(layout.scroll<=layout.client+1);await screenshot("narrow-editor",iframe);check("Editable matrices scroll inside their containers on a narrow panel",{layout});
  await page.setViewportSize({width:2560,height:1440});await page.evaluate(()=>new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve))));
  await load("game-profile-test-case.json",actualAfter);
  const defaultsBefore=await snapshot();
  const supported=defaultsBefore.config.profiles.filter(profile=>profile.supported).map(profile=>profile.id).sort();
  const defaults={maleProfile:"cbbe",femaleProfile:"bhunp"};
  for(const [field,value] of Object.entries(defaults)){
   const select=frame.locator("#"+field);
   assert.deepEqual((await select.locator("option").evaluateAll(options=>options.map(option=>option.value))).sort(),supported);
   assert.equal(await select.inputValue(),defaultsBefore.config.settings[field]);
   await select.selectOption(value);await editorIdle();
  }
  const defaultsEdited=await snapshot("game-profile-defaults-edited");
  assert.deepEqual(defaultsEdited.config,{...defaultsBefore.config,settings:{...defaultsBefore.config.settings,...defaults}});
  assert.equal(defaultsEdited.profile,defaultsBefore.profile);
  assert.deepEqual(defaultsEdited.previewResult,defaultsBefore.previewResult);
  assert.deepEqual((await sdk("previews.list")).previews.map(p=>p.preview),owned);
  await assertPair(defaultsEdited);
  const defaultsFile="game-profile-defaults.json";
  assert.deepEqual(await nativeDownload("exportSettings","settings.json",defaultsFile),defaultsEdited.config.settings);
  await load("original-settings.json",defaultsBefore.config.settings);
  for(const field of Object.keys(defaults))assert.equal(await frame.locator("#"+field).inputValue(),defaultsBefore.config.settings[field]);
  await load(defaultsFile);
  for(const [field,value] of Object.entries(defaults))assert.equal(await frame.locator("#"+field).inputValue(),value);
  const defaultsReloaded=await snapshot("game-profile-defaults-reimported");
  assert.deepEqual(defaultsReloaded.config,defaultsEdited.config);
  assert.deepEqual(defaultsReloaded.previewResult,defaultsEdited.previewResult);
  assert.deepEqual(defaultsReloaded.scenario,defaultsEdited.scenario);
  await assertPair(defaultsReloaded);
  await screenshot("game-profile-defaults",frame.locator("#femaleProfile"));
  await click("close");owned=[];
  await frame.locator("#profile").selectOption("3ba");await idle();
  const otherPreview=await snapshot("game-profile-defaults-after-preview-switch");
  assert.equal(otherPreview.profile,"3ba");
  assert.deepEqual(otherPreview.config.settings,defaultsReloaded.config.settings);
  for(const [field,value] of Object.entries(defaults))assert.equal(await frame.locator("#"+field).inputValue(),value);
  check("Supported game defaults round-trip in native settings independently of the preview profile");
  assert.deepEqual((await sdk("previews.list")).previews,[]);assert.deepEqual({scene:await sdk("scene.get"),morphs:await sdk("morphs.get"),view:await sdk("view.get")},mainBefore);check("Only the two owned previews were used; main model and camera are unchanged");
  assert.deepEqual(report.pageErrors,[]);assert.deepEqual(report.failedRequests,[]);assert.deepEqual(report.failedResponses,[]);assert.deepEqual(report.console.filter(m=>m.type==="error"&&!m.text.includes("нет морфов")&&!m.text.includes("2048")),[]);report.passed=true;
 }finally{if(sdk)for(const preview of owned)try{await sdk("previews.close",{preview});}catch(e){(report.cleanupErrors??=[]).push(String(e));}await context.close();}
}
run().catch(e=>{report.passed=false;report.error=e.stack||String(e);process.exitCode=1;}).finally(()=>{report.finished=new Date().toISOString();write("editor-ui.json",report);process.stdout.write(JSON.stringify({passed:report.passed,tests:report.tests.length,report:path.join(output,"editor-ui.json"),error:report.error||null},null,2)+"\n");});
