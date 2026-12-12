const full=document.querySelector('#table'),target=full||document.querySelector('#preview')
const columns=['Model','Level 1','Level 2','Level 3','Level 4','Overall']
const human=scores.find(r=>r[0]==='Human')
const type=r=>/^(GPT-|Claude-|Gemini-|Kimi-)/.test(r[0])?'Proprietary':'Open-source'
let col=5,dir=-1,shown
function update(){
 const search=document.querySelector('input')?.value.toLowerCase()||'',group=document.querySelector('select')?.value
 shown=scores.filter(r=>r!==human&&r[0].toLowerCase().includes(search)&&(!group||group==='All models'||type(r)===group))
 shown.sort((a,b)=>dir*(col?a[col]-b[col]:a[0].localeCompare(b[0])))
 if(!full)shown=shown.slice(0,3)
 target.innerHTML='<table><thead><tr>'+columns.map((v,i)=>'<th>'+(full?'<button>'+v+(i===col?(dir===1?' ↑':' ↓'):'')+'</button>':v)+'</th>').join('')+'</tr></thead><tbody>'+[human,...shown].map(row=>'<tr>'+row.map((v,i)=>i?'<td style="background:rgba(42,131,106,'+(v*.0024)+')">'+v+'</td>':'<td>'+v+'</td>').join('')+'</tr>').join('')+'</tbody></table>'
 target.querySelectorAll('button').forEach((b,i)=>b.onclick=()=>{dir=col===i?-dir:i?-1:1;col=i;update();target.querySelectorAll('button')[i].focus()})
 if(full)document.querySelector('#count').textContent=shown.length+' of 20 models · Table 2 · Higher is better'
}
update()
if(full){
 document.querySelectorAll('input,select').forEach(e=>e.oninput=update)
 document.querySelectorAll('.tools button').forEach(b=>b.onclick=()=>{
  const ext=b.textContent.toLowerCase(),rows=[human,...shown]
  const data=ext==='csv'?[columns,...rows].map(r=>r.join(',')).join('\n'):JSON.stringify(rows.map(r=>Object.fromEntries(columns.map((c,i)=>[c,i?+r[i]:r[i]]))),null,2)
  const a=document.createElement('a');a.href=URL.createObjectURL(new Blob([data],{type:'text/plain'}));a.download='triviewbench.'+ext;a.click();setTimeout(()=>URL.revokeObjectURL(a.href),1000)
 })
}
