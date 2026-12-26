"use strict";
// The two full-resolution game captures share the same viewport and crop.
const $=id=>document.getElementById(id);
const params=new URLSearchParams(location.search);
let ru=params.get("lang")!=="en";
let view=["front","angle","right"].includes(params.get("view"))?params.get("view"):"front";
let pair=["01","12","02"].includes(params.get("pair"))?params.get("pair"):"01";
const days=[0,30,90],stages=["neutral","trained","rested"];
const data=window.LP_READBACK;
const t=(en,ruText)=>ru?ruText:en;
const text=(id,value)=>{$(id).textContent=value};
const day=i=>t("Day ","День ")+days[i];
function divider(){
 const n=Number($("divider").value);
 $("stage").style.setProperty("--split",n+"%");
 $("stage").toggleAttribute("data-edge",n===0||n===100);
 $("divider").setAttribute("aria-valuetext",day(pair[0])+" "+n+"%, "+day(pair[1])+" "+(100-n)+"%");
}
function render(){
 document.documentElement.lang=ru?"ru":"en";
 text("lang",ru?"English":"Русский");
 text("kind",t("In game · One character","В игре · Один персонаж"));
 text("title",t("90 days in Skyrim","90 дней в Скайриме"));
 text("description",t(
   "The test script reported ten minutes of swimming each day for 30 days. The character then rested for 60 days. The game clock ran faster. Nutrition was off.",
   "30 дней скрипт передавал моду нагрузку от десяти минут плавания в день. Потом персонаж отдыхал 60 дней. Игровое время шло быстрее. Питание было выключено."));
 text("compare",t("Compare days","Сравнить дни"));
 text("camera",t("Camera","Ракурс"));
 text("tip",t("Drag the line or use the arrow keys. Home and End reveal one image at a time.",
   "Двигайте разделитель мышью или стрелками. Home и End покажут каждый кадр целиком."));
 text("variable",t("Forearm morph · RaceMenu","Морф предплечья · RaceMenu"));
 text("explain",t("ArmsFore measures the mod’s contribution. Zero is the starting shape. Body weight and camera stayed fixed. Idle animations continued.",
   "ArmsFore показывает вклад мода. Ноль соответствует исходной форме. Вес тела и положение камеры не менялись. Анимация покоя продолжала работать."));
 text("runtime","Skyrim SE 1.7.104  ·  HIMBO  ·  "+t("Weight ","Вес ")+data.weight);
 text("mcm",t("SkyUI menu","Меню SkyUI"));
 $("divider").setAttribute("aria-label",t("Reveal the earlier image","Доля раннего кадра"));
 document.querySelectorAll("[data-pair]").forEach(b=>{
   const p=b.dataset.pair;
   b.textContent=days[p[0]]+" / "+days[p[1]];
   b.setAttribute("aria-pressed",String(p===pair));
 });
 document.querySelectorAll("[data-view]").forEach((b,i)=>{
   b.textContent=t(["Front","Three-quarter","Side"][i],["Спереди","Три четверти","Сбоку"][i]);
   b.setAttribute("aria-pressed",String(b.dataset.view===view));
 });
 const names={front:t("front","спереди"),angle:t("three-quarter","три четверти"),right:t("side","сбоку")};
 [...pair].forEach((i,j)=>{
   const img=$(j?"right":"left"),link=$(j?"after":"before");
   const file="frames/"+stages[i]+"-"+view+".png";
   if(img.getAttribute("src")!==file)img.src=file;
   img.alt=day(i)+", "+names[view];
   link.href=file;link.textContent=day(i)+t(" · original"," · оригинал");
   text(j?"to":"from",day(i));
   const n=data.forearmKey[i],b=$(j?"second":"first");
   const bar=b.previousElementSibling.firstElementChild;
   bar.style.width=(Math.abs(n)*50)+"%";bar.classList.toggle("negative",n<0);
   b.textContent=(n>0?"+":n<0?"−":"")+Math.abs(n).toFixed(3).replace(".",ru?",":".");
 });
 divider();
}
$("lang").addEventListener("click",()=>{ru=!ru;render()});
document.querySelectorAll("[data-view]").forEach(b=>b.addEventListener("click",()=>{view=b.dataset.view;render()}));
document.querySelectorAll("[data-pair]").forEach(b=>b.addEventListener("click",()=>{pair=b.dataset.pair;render()}));
const input=$("divider");
input.addEventListener("input",divider);
// Align pointer coordinates to the full width, independent of the native range thumb.
function position(e){
 const box=input.getBoundingClientRect();
 input.value=String(Math.round(100*(e.clientX-box.left)/box.width));
 divider();
}
input.addEventListener("pointerdown",e=>{
 if(!e.isPrimary || e.button!==0)return;
 e.preventDefault();
 input.focus({preventScroll:true});input.setPointerCapture(e.pointerId);position(e);
});
input.addEventListener("pointermove",e=>{if(input.hasPointerCapture(e.pointerId))position(e)});
input.addEventListener("pointerup",e=>{
 if(input.hasPointerCapture(e.pointerId)){position(e);input.releasePointerCapture(e.pointerId)}
});
render();
