document.getElementById('eye').onclick=function(){const p=document.getElementById('pw'),show=p.type==='password';p.type=show?'text':'password';
this.setAttribute('aria-pressed',show);this.setAttribute('aria-label',show?'Hide password':'Show password');document.getElementById('slash').setAttribute('visibility',show?'visible':'hidden')}
