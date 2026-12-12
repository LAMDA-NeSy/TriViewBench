const $=id=>document.getElementById(id), names=['Front','Side','Top']
const tips=[
'Two stacks contain two objects each. The blue cube stands alone.',
'One cyan sphere disappears behind another object in the side view. Look for both cyan spheres from above.',
'The front view hides a gray cylinder. From above you can see both cylinders aligned with the cyan cube.',
'Look for the green cube, small gray sphere and brown cylinder in a single stack.',
'The brown cylinder sits on the red sphere. The overhead view hides the bottom of this stack.',
'The small cyan cylinder is hidden behind a green cube in front view. It appears between the cubes from above.',
'The small gray sphere sits between the yellow sphere and the upright purple cylinder.',
'The yellow sphere behind the blue cube is hidden from the front. Count both yellow spheres, then check the stacked cylinders.'
]
let index=0,s,answered=false,selected=0,viewer
const focusObjects=[3,0,2,4,2,1,1,6]
const file=(x,j)=>'assets/'+x.level+'-'+x.id+'-'+names[j].toLowerCase()+'.png'
function show(n){
 viewer?.dispose(); viewer=null
 index=(n+scenes.length)%scenes.length;s=scenes[index];answered=false
 $('stage').replaceChildren();$('space').hidden=$('explore').hidden=true
 $('meta').textContent='Level '+s.level+'  /  Scene '+s.id
 $('page').textContent='0'+(index+1)+' / 08'
 $('photos').innerHTML=names.map((v,j)=>`<div class="photo"><div class="plane"><img src="${file(s,j)}" alt="${v} view of scene ${s.id}"><div hidden class="box"></div></div><span>${v}</span><button class="zoom" aria-label="Enlarge ${v} view">⛶</button></div>`).join('')
 const options=[[4,5,6,7],[0,1,2,3],[3,4,5,6],[1,2,3,4],['above','below'],[4,5,6,7],[2,3,4,5],[5,6,7,8]][index]
 $('quiz').innerHTML='<h3>'+s.question+'</h3><div class="options">'+options.map(v=>'<button>'+v+'</button>').join('')+'</div>'
 for(const b of $('quiz').querySelectorAll('button'))b.onclick=()=>reveal(b.textContent)
 for(const [j,el] of [...document.querySelectorAll('.photo')].entries()){
  el.querySelector('.zoom').onclick=e=>{
   e.stopPropagation()
   $('detail').src=file(s,j)
   $('detail').alt=names[j]+' view'
   $('large').showModal()
  }
  el.onpointermove=el.onclick=e=>{
   if(!answered)return
   const rect=el.firstChild.getBoundingClientRect(),x=(e.clientX-rect.left)*512/rect.width,y=(e.clientY-rect.top)*512/rect.height
   let best=Infinity,id
   s.objects.forEach((o,i)=>{
    const [v,a,b,c,d]=o.vis[j],dist=Math.hypot(x-(b+d)/2,y-(a+c)/2)
    if(v&&x>=b-3&&x<=d+3&&y>=a-3&&y<=c+3&&dist<best){best=dist;id=i}
   })
   if(id!=null)select(id)
  }
 }
}
$('prev').onclick=()=>show(index-1);$('next').onclick=()=>show(index+1)
function reveal(val){
 answered=true
 $('quiz').innerHTML=`<div class="result"><strong>${val===s.answer?'Correct':'You chose '+val} · Answer: ${s.answer}</strong> <span>Gemini 2.5 Flash: ${s.prediction}</span></div><p>${tips[index]}</p><button class="solid" id="switch">Explore in 3D ↓</button> <button id="another">Next scene →</button>`
 $('another').onclick=()=>show(index+1)
 $('explore').hidden=false
 $('objects').innerHTML='<span>Hover over a shape or select an object</span>'+s.objects.map((o,i)=>`<button title="${o.color} ${o.shape}" aria-label="Object ${i+1}, ${o.color} ${o.shape}">${i+1}</button>`).join('')
 $('objects').querySelectorAll('button').forEach((b,i)=>b.onclick=()=>select(i))
 $('switch').onclick=async function(){
  const opening=$('space').hidden
  $('space').hidden=!opening;this.textContent=opening?'Close 3D ↑':'Explore in 3D ↓'
  if(opening){
   try{
    if(!window.THREE)await new Promise((resolve,reject)=>{const tag=document.createElement('script');tag.src='assets/three.js';tag.onload=resolve;tag.onerror=reject;document.head.append(tag)})
    if(!this.isConnected)return
    if(!viewer)viewer=buildViewer(s)
    select(selected)
   }catch(err){$('stage').textContent='3D requires WebGL 2. You can still track objects in the three views above.';console.warn(err)}
   $('space').scrollIntoView({block:'nearest'})
  }
 }
 select(focusObjects[index])
}
function select(i){
 selected=i
 const o=s.objects[i],title=o.color+' '+o.shape
 $('objects').querySelectorAll('button').forEach((b,j)=>b.setAttribute('aria-pressed',i===j))
 document.querySelectorAll('.photo').forEach((el,j)=>{
  const [v,a,b,c,d]=o.vis[j],box=el.querySelector('.box')
  box.hidden=!v
  box.style.cssText='top:'+a/5.12+'%;left:'+b/5.12+'%;width:'+(d-b)/5.12+'%;height:'+(c-a)/5.12+'%'
  el.children[1].textContent=names[j]+' · '+(v?v+'% visible':'Hidden')
 })
 $('status').textContent=title+' · Tower '+(o.tower+1)+' · Layer '+(o.layer+1)+' from bottom'
 $('selected').textContent=title
 $('bars').innerHTML=names.map((n,j)=>`<div>${n} <meter min="0" max="100" value="${o.vis[j][0]}"></meter> ${o.vis[j][0]}%</div>`).join('')
 viewer?.highlight(i)
}
document.querySelector('.levels').innerHTML=[0,5,3,7].map((n,i)=>`<button onclick="show(${n});$('demo').scrollIntoView()"><img src="${file(scenes[n],0)}" alt=""><b>Level ${i+1} ↗</b>${i<2?'1–5':'6–10'} objects<br>${i%2?'High':'Low'} occlusion</button>`).join('')
show(0)
function buildViewer(scene){
 const T=THREE, el=$('stage'), renderer=new T.WebGLRenderer({antialias:true}), canvas=renderer.domElement
 el.replaceChildren(canvas);renderer.setPixelRatio(Math.min(devicePixelRatio,2))
 const world=new T.Scene(),camera=new T.PerspectiveCamera(44,1,.1,100)
 world.background=new T.Color(0xe5e9e6)
 world.add(new T.HemisphereLight(0xffffff,0xdddede,2.2))
 const light=new T.DirectionalLight(0xfff9ea,2.1);light.position.set(5,4,10);world.add(light)
 function mesh(geometry,color,metal=false){
  const obj=new T.Mesh(geometry,new T.MeshStandardMaterial({color,roughness:metal?.28:.73,metalness:metal?.25:0}))
  world.add(obj);return obj
 }
 const floor=mesh(new T.BoxGeometry(8,8,.08),0xbfc5bf);floor.position.set(-1,1,-.045)
 const colors={red:0xbc4848,blue:0x4667bc,green:0x38873b,cyan:0x32bbc0,purple:0x8f41ae,yellow:0xf3d945,brown:0x996136,gray:0x737477}
 const angles=[[-15,15,0,0,-31],[0,-36,0,0,-14],[19],[0,0,0,23],[],[10,0,0,-15,-27],[0,0,0,-23,-8],[0,0,0,-19]][index]
 const meshes=scene.objects.map((o,i)=>{
  const d=o.size,r=d/2,geo=o.shape==='sphere'?new T.SphereGeometry(r,48,32):o.shape==='cube'?new T.BoxGeometry(d,d,d):new T.CylinderGeometry(r,r,d,64)
  const m=mesh(geo,colors[o.color],o.metal);m.position.set(...o.pos)
  if(o.shape==='cube')m.rotation.z=(angles[i]||0)*Math.PI/180
  if(o.shape==='cylinder'&&!['3-1','4-3','6-3','7-1'].includes(index+'-'+i))m.rotation.x=Math.PI/2
  return m
 })
 const ring=new T.Mesh(meshes[0].geometry,new T.MeshBasicMaterial({color:0xffdd60,side:T.BackSide}))
 ring.scale.setScalar(1.10);world.add(ring)
 const pick=new T.Raycaster()
 let az=.65,tilt=.58,radius=13,drag,fade=false,spread=false,current=0
 function draw(){
  if(!el.clientWidth)return
  camera.aspect=el.clientWidth/el.clientHeight
  camera.updateProjectionMatrix();renderer.render(world,camera)
 }
 function orbit(){
  camera.fov=48;camera.up.set(0,0,1)
  camera.position.set(-1+radius*Math.sin(az)*Math.cos(tilt),1+radius*Math.cos(az)*Math.cos(tilt),1.4+radius*Math.sin(tilt))
  camera.lookAt(-1,1,1.4);draw()
 }
 function highlight(i){
  current=i
  meshes.forEach((m,j)=>{
   m.material.emissive.setHex(i===j?0x44331a:0)
   m.material.transparent=fade&&i!==j;m.material.opacity=m.material.transparent?.16:1
   m.material.depthWrite=!m.material.transparent;m.material.needsUpdate=true
   m.position.z=scene.objects[j].pos[2]+(spread?.7*scene.objects[j].layer:0)
  })
  ring.geometry=meshes[i].geometry
  ring.position.copy(meshes[i].position)
  ring.quaternion.copy(meshes[i].quaternion)
  draw()
 }
 $('cams').innerHTML=[...names,'Reset'].map(t=>'<button>'+t+'</button>').join('')
 $('cams').querySelectorAll('button').forEach((b,i)=>b.onclick=()=>{
  if(i===3){az=.65;tilt=.58;radius=13;orbit();return}
  const c=scene.cameras[i];camera.position.set(...c.position);camera.up.set(0,i===2?-1:0,i===2?0:1)
  camera.lookAt(...c.lookat);camera.fov=2*Math.atan(18/c.focal_length)*180/Math.PI
  az=[0,-Math.PI/2,0][i];radius=camera.position.distanceTo(new T.Vector3(...c.lookat));tilt=Math.asin((camera.position.z-1.4)/radius);radius*=Math.tan(camera.fov*Math.PI/360)/Math.tan(24*Math.PI/180);draw()
 })
 for(const id of ['ghost','expand'])$(id).setAttribute('aria-pressed',false)
 $('ghost').onclick=()=>{$('ghost').setAttribute('aria-pressed',fade=!fade);highlight(current)}
 $('expand').onclick=()=>{$('expand').setAttribute('aria-pressed',spread=!spread);highlight(current)}
 canvas.onpointerdown=e=>{canvas.setPointerCapture(e.pointerId);drag=[e.clientX,e.clientY,az,tilt]}
 canvas.onpointermove=e=>{if(!drag)return;if(Math.hypot(e.clientX-drag[0],e.clientY-drag[1])<4)return;az=drag[2]+(e.clientX-drag[0])*.01;tilt=Math.max(.05,Math.min(1.56,drag[3]+(e.clientY-drag[1])*.01));orbit()}
 canvas.onpointercancel=()=>drag=null
 canvas.onpointerup=e=>{
  if(drag&&Math.hypot(e.clientX-drag[0],e.clientY-drag[1])<5){
   const r=canvas.getBoundingClientRect()
   pick.setFromCamera({x:2*(e.clientX-r.left)/r.width-1,y:1-2*(e.clientY-r.top)/r.height},camera)
   const hit=pick.intersectObjects(meshes)[0];if(hit)select(meshes.indexOf(hit.object))
  }drag=null
 }
 canvas.onwheel=e=>{e.preventDefault();radius=Math.max(5,Math.min(24,radius+e.deltaY*.009));orbit()}
 const observer=new ResizeObserver(()=>{if(el.clientWidth){renderer.setSize(el.clientWidth,el.clientHeight,false);draw()}})
 observer.observe(el);orbit()
 return {highlight,dispose(){observer.disconnect();world.traverse(m=>{m.geometry?.dispose();m.material?.dispose()});renderer.dispose();renderer.forceContextLoss()}}
}
