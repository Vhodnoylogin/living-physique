/* Pure camera adapter for equal-world-scale Morphbench comparisons. No body math.
 * Uses detached public geometry; meshes and render pixels are never modified.
 */
;(function(global){
  "use strict";
  const dot=(a,b)=>a.reduce((sum,value,i)=>sum+value*b[i],0);
  function basis(yaw,pitch){
    const y=yaw*Math.PI/180,p=pitch*Math.PI/180;
    return {right:[-Math.cos(y),Math.sin(y),0],up:[-Math.sin(y)*Math.sin(p),-Math.cos(y)*Math.sin(p),Math.cos(p)]};
  }
  function geometryFrame(shapes,yaw,pitch){
    if(!Number.isFinite(yaw)||!Number.isFinite(pitch))throw new Error("Некорректная камера.");
    const visible=shapes.filter(s=>s.visible!==false&&s.triangles.length),lo=[Infinity,Infinity,Infinity],hi=[-Infinity,-Infinity,-Infinity],axes=basis(yaw,pitch),landmarks=[];
    for(const shape of visible){
      const points=shape.vertices;
      if(!points.length||points.length%3)throw new Error("Нет геометрии для сравнения.");
      for(let i=0;i<points.length;i+=3)for(let j=0;j<3;j++){
        const value=points[i+j];if(!Number.isFinite(value))throw new Error("Некорректная геометрия.");
        lo[j]=Math.min(lo[j],value);hi[j]=Math.max(hi[j],value);
      }
      for(const index of [0,Math.floor(points.length/6)*3,points.length-3])landmarks.push(points.slice(index,index+3));
    }
    const centre=lo.map((value,i)=>(value+hi[i])/2);let halfSpan=0;
    for(const shape of visible)for(let i=0;i<shape.vertices.length;i+=3){
      const offset=shape.vertices.slice(i,i+3).map((v,j)=>v-centre[j]);
      halfSpan=Math.max(halfSpan,Math.abs(dot(offset,axes.right)),Math.abs(dot(offset,axes.up)));
    }
    if(!Number.isFinite(halfSpan)||halfSpan<=0)throw new Error("Нет видимой поверхности для сравнения.");
    return {centre,halfSpan,axes,landmarks};
  }
  function normalizedCamera(current,reference,zoom,pan){
    const delta=current.centre.map((v,i)=>v-reference.centre[i]);
    return {zoom:zoom*current.halfSpan/reference.halfSpan,
      pan:[pan[0]+dot(delta,reference.axes.right),pan[1]+dot(delta,reference.axes.up)]};
  }
  const api={dot,basis,geometryFrame,normalizedCamera};global.LivingPhysiqueFraming=api;
  if(typeof module==="object"&&module.exports)module.exports=api;
})(globalThis);
