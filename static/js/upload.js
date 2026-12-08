const $=i=>document.getElementById(i),event_=$('event'),tpl=$('tpl'),file=$('file');
const live=()=>$('live').textContent=tpl.value;tpl.oninput=live;live();
document.querySelectorAll('.tag').forEach(b=>b.onclick=()=>{tpl.setRangeText(b.textContent,tpl.selectionStart,tpl.selectionEnd,'end');live()});
file.onchange=async()=>{const f=file.files[0];if(!f)return;$('info').textContent=f.name+' ('+(f.size/1024).toFixed(1)+' KB)';
const d=new FormData(file.form),r=await fetch('/admin/check',{method:'POST',body:d}),j=await r.json();
$('sum').textContent=r.ok?j.total+' attendees, '+j.invalid+' invalid rows':j.error;$('bar').value=r.ok?100:0};
$('drop').ondragover=e=>e.preventDefault();$('drop').ondrop=e=>{e.preventDefault();file.files=e.dataTransfer.files;file.onchange()};
file.form.onsubmit=()=>$('bar').removeAttribute('value');
