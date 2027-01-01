"""HTML-страница локального веб-чата (используется в web_chat.py).

Простая одностраничная чат-оболочка: сообщения уходят на POST /api/chat,
«Новый диалог» чистит историю через POST /api/reset. Без сборки и зависимостей.
"""

from __future__ import annotations

PAGE = """<!doctype html>
<html lang="ru">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>AI-консультант</title>
<style>
  :root{color-scheme:dark}
  *{box-sizing:border-box}
  body{margin:0;font:16px/1.5 system-ui,Segoe UI,Roboto,sans-serif;background:#0f1115;color:#e8eaed}
  .wrap{max-width:720px;margin:0 auto;height:100dvh;display:flex;flex-direction:column}
  header{padding:14px 16px;border-bottom:1px solid #22262e;display:flex;justify-content:space-between;align-items:center}
  #log{flex:1;overflow-y:auto;padding:16px;display:flex;flex-direction:column;gap:10px}
  .msg{max-width:82%;padding:10px 14px;border-radius:14px;white-space:pre-wrap;word-wrap:break-word}
  .me{align-self:flex-end;background:#2563eb;color:#fff}
  .ai{align-self:flex-start;background:#1b1f27;border:1px solid #262b35}
  .meta{font-size:12px;color:#8b93a1;margin-top:4px}
  form{display:flex;gap:8px;padding:12px 16px;border-top:1px solid #22262e}
  input{flex:1;padding:12px 14px;border-radius:12px;border:1px solid #2b313c;background:#151a22;color:inherit;font:inherit}
  button{padding:12px 16px;border-radius:12px;border:0;background:#2563eb;color:#fff;font:inherit;cursor:pointer}
  button.ghost{background:#1b1f27;border:1px solid #2b313c}
  button:disabled{opacity:.5;cursor:default}
</style>
</head>
<body>
<div class="wrap">
  <header>
    <b>AI-консультант</b>
    <button class="ghost" id="reset" type="button">Новый диалог</button>
  </header>
  <div id="log">
    <div class="msg ai">Здравствуйте! Спросите что угодно об услугах, ценах и сроках.</div>
  </div>
  <form id="form">
    <input id="text" placeholder="Ваш вопрос..." autocomplete="off" autofocus>
    <button id="send" type="submit">Отправить</button>
  </form>
</div>
<script>
const log=document.getElementById('log'),form=document.getElementById('form'),
      input=document.getElementById('text'),send=document.getElementById('send');
function newSid(){try{if(window.crypto&&crypto.randomUUID)return crypto.randomUUID();}catch(e){}
  return 's-'+Date.now().toString(36)+'-'+Math.random().toString(36).slice(2,10);}
let sid=null;try{sid=localStorage.getItem('sid');}catch(e){}
if(!sid){sid=newSid();try{localStorage.setItem('sid',sid);}catch(e){}}
function add(text,cls,meta){const d=document.createElement('div');d.className='msg '+cls;
  d.textContent=text;
  if(meta){const m=document.createElement('div');m.className='meta';m.textContent=meta;d.appendChild(m);}
  log.appendChild(d);log.scrollTop=log.scrollHeight;}
form.addEventListener('submit',async(e)=>{e.preventDefault();
  const text=input.value.trim();if(!text)return;add(text,'me');input.value='';send.disabled=true;
  try{const r=await fetch('/api/chat',{method:'POST',headers:{'Content-Type':'application/json'},
      body:JSON.stringify({message:text,session_id:sid})});
    const data=await r.json();
    if(r.ok){add(data.reply,'ai',data.tokens+' токенов · ~$'+Number(data.cost_usd).toFixed(4));}
    else{add(data.error||'Ошибка','ai');}
  }catch(err){add('Сервер недоступен: '+err,'ai');}
  finally{send.disabled=false;input.focus();}});
document.getElementById('reset').addEventListener('click',async()=>{
  await fetch('/api/reset',{method:'POST',headers:{'Content-Type':'application/json'},
    body:JSON.stringify({session_id:sid})});
  log.innerHTML='';add('Диалог очищен. Задайте новый вопрос.','ai');input.focus();});
</script>
</body>
</html>
"""
