"use strict";
// A publication gallery must contain real frames from the declared build and scenarios.
const fs=require("node:fs"), path=require("node:path"), assert=require("node:assert/strict");
const sha=b=>require("node:crypto").createHash("sha256").update(b).digest("hex");
const read=p=>JSON.parse(fs.readFileSync(p,"utf8"));
const [evidence,out]=process.argv.slice(2).map(p=>path.resolve(p));
assert.ok(evidence && out,"Use node collect.cjs <evidence-root> <new-output>");
const root=path.resolve(__dirname,"../.."), native=path.join(root,"src/main/resources");
const lock=read(path.join(root,"morphbench-plugin/src/main/resources/native-source.json"));
const settings=read(path.join(native,"settings.json"));
const files={}, index={version:"0.2.0",frames:{},series:{}}, profiles=["himbo","cbbe","3ba","bhunp"];
const cameras={front:0,side:90,back:180,threequarter:35};
const keys=["neutral","trained","rested"];
const {routines}=require("./scenarios.cjs");
for(const [folder,story,weight] of [["rc2-w1","training",100],["rc2-w0","training",0],["workouts","workouts",100],["nutrition","nutrition",100]]){
  const source=path.join(evidence,folder);
  const r=read(path.join(source,"captures.json"));
  assert.equal(r.kind,"actual-morphbench-calibration-captures");
  assert.equal(r.passed,true);assert.equal(r.mainUnchanged,true);assert.deepEqual(r.pageErrors,[]);
  assert.deepEqual(r.source,lock);
  assert.deepEqual(r.profiles.map(p=>p.profile).sort(),[...profiles].sort());
  const spec=structuredClone(settings);
  if(story==="nutrition")spec.nutrition.mode="standalone";
  for(const p of r.profiles){
    const id=p.profile, name=[story,weight,id].join("-");
    assert.equal(p.strictGeometryPassed,true);
    assert.deepEqual(p.morphCoverage.missing,[]);
    assert.ok(p.model.endsWith(weight?"body_1.nif":"body_0.nif"));
    const result=index.series[name]=[];
    for(const [i,k] of keys.entries()){
      const s=p.states[k], v=s.result;
      assert.equal(v.ok,true);assert.equal(v.profile,id);
      assert.deepEqual(s.config.settings,spec);
      assert.deepEqual(s.config.profiles.find(q=>q.id===id),read(path.join(native,"profiles",id+".json")));
      assert.deepEqual(s.scenario.origin,{op:"initial",day:0});
      assert.deepEqual(s.scenario.steps,routines[story][i]);
      result.push({day:v.day,reserve:v.nutrition.reserve,condition:Object.fromEntries(Object.entries(v.regions).map(([k,a])=>[k,a.condition]))});
    }
    assert.deepEqual(p.views.map(x=>x.view).sort(),Object.keys(cameras).sort());
    for(const v of p.views){
      assert.equal(v.fixedWorldFrame.yaw,cameras[v.view]);
      assert.equal(v.fixedWorldFrame.pitch,0);
      assert.equal(v.fixedWorldFrame.requestedZoom,story==="training"?1.25:1.19);
      assert.deepEqual(v.fixedWorldFrame.requestedPan,[0,0]);assert.equal(v.framing,"body");
      assert.deepEqual(v.singles.map(x=>x.state),keys);
      for(const [i,frame] of v.singles.entries()){
        assert.equal(path.basename(frame.file),frame.file);
        const b=fs.readFileSync(path.join(source,frame.file));
        assert.equal(sha(b),frame.sha256);assert.equal(b.readUInt32BE(0),0x89504e47);
        assert.equal(b.readUInt32BE(16),frame.width);assert.equal(b.readUInt32BE(20),frame.height);
        const dest=name+"-"+v.view+"-"+i+".png";
        assert.ok(!files[dest]);files[dest]=b;index.frames[dest]=frame.sha256;
      }
    }
  }
}
assert.equal(Object.keys(files).length,192);
if(fs.existsSync(out))throw Error("Choose a new gallery directory");
fs.mkdirSync(path.join(out,"frames"),{recursive:true});
for(const [k,b] of Object.entries(files))fs.writeFileSync(path.join(out,"frames",k),b);
for(const n of ["index.html","gallery.css","gallery.js"])fs.copyFileSync(path.join(__dirname,n),path.join(out,n));
fs.writeFileSync(path.join(out,"data.js"),"const evidence="+JSON.stringify(index)+";\n");
console.log("Verified and copied 192 frames and 48 simulation snapshots.");
