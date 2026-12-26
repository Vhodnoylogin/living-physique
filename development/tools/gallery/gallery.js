"use strict";
const $=id=>document.getElementById(id), q=new URLSearchParams(location.search);
const opts=["story","profile","weight","view","mode"];
const profiles={himbo:"HIMBO","3ba":"CBBE 3BA",cbbe:"CBBE",bhunp:"BHUNP"};
const poster=q.has("poster"), cover=q.get("poster")==="cover";
let ru=q.get("lang")==="ru"||(!q.has("lang")&&navigator.language.startsWith("ru"));
const t=(en,rus)=>ru?rus:en, text=(id,value)=>{$(id).textContent=value};
const fill=(id,items,start)=>{
  $(id).replaceChildren(...Object.entries(items).map(([key,value])=>new Option(value,key)));
  if(Object.hasOwn(items,start))$(id).value=start;
};
const val=id=>$(id).value;
const titles=()=>({
  training:t("Training and rest","Тренировки и отдых"),
  workouts:t("Three ways to train","Три вида нагрузки"),
  nutrition:t("Food and body reserves","Питание и запас энергии")
});
function init(){
 const current=id=>val(id)||q.get(id);
 document.documentElement.lang=ru?"ru":"en";
 text("lang",ru?"English":"Русский");
 ["Scenario","Body profile","Body weight","Camera","Compare"].forEach((name,i)=>
  text(opts[i]+"Label",t(name,["Сценарий","Профиль тела","Вес тела","Камера","Сравнение"][i])));
 fill("story",titles(),current("story")||"training");
 fill("profile",profiles,current("profile")||"himbo");
 fill("weight",{0:"0",100:"100"},current("weight")||"100");
 fill("view",{front:t("Front","Спереди"),threequarter:t("Three-quarter","Три четверти"),side:t("Side","Сбоку"),back:t("Back","Сзади")},current("view")||"threequarter");
 fill("mode",{all:t("Side by side","Рядом"),split:t("Slider","Шторка")},current("mode")||"all");
 if(cover){
   document.body.classList.add("cover");
   const el=document.createElement("section");el.id="coverText";
   el.innerHTML='<div class="insignia">'+document.querySelector(".brand svg").outerHTML+
     'Skyrim SE&nbsp; · &nbsp;0.2.0</div><h1>Living<br><em>Physique</em></h1><div class="rule"></div><p>'+
     t("Your character’s body changes with training, rest and food.","Фигура персонажа меняется от тренировок, отдыха и питания.")+
     '</p><div class="tags">HIMBO &nbsp;·&nbsp; CBBE &nbsp;·&nbsp; 3BA &nbsp;·&nbsp; BHUNP</div>';
   document.querySelector("main").append(el);
 }
 text("how",t("Choose two states. Drag the divider or use the arrow keys.","Выберите два состояния. Перемещайте разделитель мышью или стрелками."));
 text("about",t("How to read these previews","Как читать сравнение"));
 text("method",t("Each image is an actual Morphbench 0.11.0 RC2 preview of a covered body mesh. Living Physique 0.2.0 uses the same C++ calculations in Skyrim and the WebAssembly editor. The editor advances virtual days and applies the resulting sliders to matching NIF and TRI files. The two weight endpoints use separate meshes. All three frames within a comparison share the same scale and camera.",
 "Здесь показаны модели в белье из Morphbench 0.11.0 RC2. Редактор Living Physique 0.2.0 в WebAssembly и мод Skyrim используют один и тот же код расчёта на C++. Редактор отсчитывает игровые дни и применяет рассчитанные значения морфов к моделям NIF с данными TRI. У крайних значений веса разные модели. В каждой тройке сохранены ракурс и масштаб."));
 text("limits",t("The figures show the model’s condition or reserve, rounded to two decimals. Zero is the starting point. Values describe the simulation, without changing Skyrim skill levels or base weight. Your preset, outfit, animation and RaceMenu settings can change the in-game result.",
 "Числа показывают состояние каждой группы мышц или запас энергии с округлением до сотых. Ноль соответствует исходной форме. Базовый вес и навыки персонажа не меняются. На вид в игре влияют пресет, одежда, анимация и настройки RaceMenu."));
 render();
}
function captions(story){
 const day=t("Day ","День ");
 if(story==="training")return [[day+"0",day+"30",day+"90"],
  [t("Starting shape","Исходная форма"),t("30 days of swimming","30 дней плавания"),t("60 days of rest","60 дней отдыха")],
  t("10 minutes of swimming per game day, then 60 days without exercise. Nutrition off.",
    "По 10 минут плавания в игровой день, затем 60 дней отдыха. Питание выключено.")];
 if(story==="workouts")return [[t("5 min / day","5 минут в день"),t("100 hits / day","100 ударов в день"),t("10 min / day","10 минут в день")],
  [t("Running","Бег"),t("Melee","Ближний бой"),t("Swimming","Плавание")],
  t("Three separate 30-day schedules from the same starting shape. Nutrition off.",
    "Три независимых режима по 30 дней с одной исходной формой. Питание выключено.")];
 return [[t("0 portions / day","0 порций в день"),t("3 portions / day","3 порции в день"),t("6 portions / day","6 порций в день")],
  [t("Depleted","Дефицит"),t("Balanced","Баланс"),t("Surplus","Избыток")],
  t("14 game days at rest. Only food intake varies. Standalone nutrition is enabled.",
    "14 игровых дней без тренировок. Меняется только количество еды. Включено питание Living Physique.")];
}
function render(){
 const story=val("story"), id=val("profile"), angle=val("view"), split=val("mode")==="split";
 $("weight").disabled=story!=="training";
 if($("weight").disabled)$("weight").value="100";
 const weight=val("weight"), key=[story,weight,id].join("-"), data=evidence.series[key];
 const src=i=>"frames/"+key+"-"+angle+"-"+i+".png";
 const [stamps,labels,desc]=captions(story);
 text("title",titles()[story]);text("detail",desc);
 text("model",profiles[id]);text("brief",t("Weight ","Вес ")+weight+"  ·  "+$("view").selectedOptions[0].text);
 text("source",t("Morphbench preview","Предпросмотр Morphbench")+(cover?"   ·   HIMBO   ·   "+t("Weight 100","Вес 100"):"  ·  0.11.0 RC2"));
 text("note",cover?t("10 minutes of swimming per game day","10 минут плавания в игровой день"):
  t("Same camera and scale  ·  Simulated game days","Один ракурс и масштаб  ·  Игровые дни в симуляции"));
 $("plates").hidden=split;$("split").hidden=!split;
 $("plates").replaceChildren();$("chart").replaceChildren();
 for(const [i,entry] of data.entries()){
   if(cover&&i===2)continue;
   const plate=document.createElement("article");
   const img=new Image();img.alt=[profiles[id],labels[i],$("view").selectedOptions[0].text].join(" · ");
   img.src=src(i);plate.append(img);
   const caption=document.createElement("div");caption.className="caption";
   for(const [label,cls] of [[stamps[i],"stamp"],[labels[i],"heading"]]){
     const span=document.createElement("div");span.className=cls;span.textContent=label;caption.append(span);
   }
   plate.append(caption);$("plates").append(plate);
   const stats=document.createElement("div");const h=document.createElement("span");h.className="chartTitle";h.textContent=labels[i];stats.append(h);
   const names={arms:t("Arms","Руки"),shoulders:t("Shoulders","Плечи"),chest:t("Chest","Грудь"),core:t("Core","Корпус"),back:t("Back","Спина"),legs:t("Legs","Ноги")};
   if(story==="nutrition")names.reserve=t("Reserve","Запас");
   for(const [k,label] of Object.entries(names)){
     const v=k==="reserve"?entry.reserve:entry.condition[k];
     const row=document.createElement("div");row.className="reading";
     const formatted=(v<0?"−":v>0?"+":"")+Math.abs(v).toFixed(2).replace(".",ru?",":".");
     row.innerHTML="<div>"+label+'</div><div class="axis"><b></b></div><span class="value">'+formatted+"</span>";
     const bar=row.querySelector("b");
     bar.style.width=Math.min(50,50*Math.abs(v))+"%";bar.classList.toggle("loss",v<0);stats.append(row);
   }
   $("chart").append(stats);
 }
 text("stat",story==="nutrition"?t("Condition and reserve","Форма и запас энергии"):t("Regional condition","Форма по группам мышц"));
 text("scale",t("−1 to +1   ·   0 is the starting shape","От −1 до +1  ·  0 соответствует исходной форме"));
 $("metric").hidden=split;
 if(split){
   const pairs=Object.fromEntries(labels.map((v,i)=>[i,v+" · "+stamps[i]]));
   fill("left",pairs,val("left")||"0");fill("right",pairs,val("right")||"1");
   for(const [el,select,label] of [["base","left",t("Left image","Слева")],["changed","right",t("Right image","Справа")]]){
     $(select).setAttribute("aria-label",label);
     $(el).src=src(val(select));$(el).alt=labels[+val(select)];
   }
   $("divider").setAttribute("aria-label",t("Comparison divider","Разделитель изображений"));
 }
}
if(poster)document.body.classList.add("poster");
$("lang").onclick=()=>{ru=!ru;init()};
for(const id of [...opts,"left","right"])$(id).onchange=()=>{
 if(id==="story"){$("left").value="0";$("right").value=val("story")==="nutrition"?"2":"1"}
 if(["left","right"].includes(id)&&val("left")===val("right"))$(id==="left"?"right":"left").value=String((+val(id)+1)%3);
 render();
};
$("divider").oninput=()=>$("split").style.setProperty("--pos",val("divider")+"%");
init();
