"use strict";
const fs=require("node:fs"), path=require("node:path");
const repeat=(days,action)=>Array.from({length:days},(_,i)=>({...action,day:i+1}));
const load=(activity,units)=>repeat(30,{op:"activity",activity,units});
const swim=load("swim",600);
const routines={training:[[],swim,[...swim,{op:"advance",day:90}]],
  workouts:[load("run",300),load("melee",100),swim],
  nutrition:[[{op:"advance",day:14}],repeat(14,{op:"feed",portions:3}),repeat(14,{op:"feed",portions:6})]};
module.exports={routines};

if(require.main===module){
  if(!process.argv[2])throw Error("Use node scenarios.cjs <new-directory>");
  const dest=path.resolve(process.argv[2]);
  fs.mkdirSync(dest,{recursive:false});
  const json=p=>JSON.parse(fs.readFileSync(path.join(__dirname,"../../src/main/resources",p),"utf8"));
  const write=(name,data)=>fs.writeFileSync(path.join(dest,name+".json"),JSON.stringify(data,null,2)+"\n");
  const settings=json("settings.json");
  settings.nutrition.mode="standalone";
  const profiles=["himbo","cbbe","3ba","bhunp","unp"].map(id=>json("profiles/"+id+".json"));
  write("standalone",{settings,profiles});
  for(const [name,labels] of [["workouts",["Running","Melee hits","Swimming"]],
                              ["nutrition",["No food","3 portions a day","6 portions a day"]]]){
    const [neutral,trained,rested]=routines[name];
    write(name,{states:{neutral,trained,rested},labels});
  }
  for(const w of [0,1]){
    write("w"+w,{
      himbo:{model:"HIMBO-5.8/malebody_"+w+".nif"},
      cbbe:{model:"CBBE-2.0.3/femalebody_"+w+".nif"},
      "3ba":{model:"3BA-2.48/femalebody_"+w+".nif"},
      bhunp:{model:"BHUNP-3.34-NeverNude/femalebody_"+w+".nif"}
    });
  }
}
