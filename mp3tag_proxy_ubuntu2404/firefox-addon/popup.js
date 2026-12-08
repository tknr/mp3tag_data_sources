'use strict';
const port=document.getElementById('port'), token=document.getElementById('token'), remember=document.getElementById('remember'), status=document.getElementById('status');
const button=document.getElementById('import'), forget=document.getElementById('forget');
function message(text){status.textContent=text;}
async function init(){
  try {
    const config=await browser.storage.local.get(['port','token']);
    port.value=config.port||9787;
    token.value=config.token||'';
    message('Traxsourceの検索結果または詳細を表示してから登録してください。');
    button.disabled=false;forget.disabled=false;
  }catch(e){message('設定を読めません: '+String(e.message||e));}
}
forget.addEventListener('click',async()=>{
  try {await browser.storage.local.remove(['port','token']);token.value='';port.value=9787;message('このFirefoxの接続設定を消去しました。');}
  catch(e){message(String(e.message||e));}
});
button.addEventListener('click',async()=>{
  button.disabled=true;forget.disabled=true;
  try{
    const p=Number(port.value),key=token.value.trim();
    if(!Number.isInteger(p)||p<1024||p>65535) throw new Error('ポート番号を確認してください。');
    if(!/^[A-Za-z0-9_-]{43}$/.test(key)) throw new Error('browser-tokenで発行したローカル接続トークンを入力してください。');
    const [tab]=await browser.tabs.query({active:true,currentWindow:true});
    if(!tab||!tab.url||!/^https:\/\/(www\.)?traxsource\.com\//i.test(tab.url)) throw new Error('Traxsourceの公開カタログページを開いてください。');
    message('表示中の楽曲情報を読み取り中…');
    const results=await browser.scripting.executeScript({target:{tabId:tab.id},func:capturePage});
    const capture=results[0];
    if(capture?.error) throw new Error(capture.error.message||String(capture.error));
    if(!capture?.result) throw new Error('ページを読み取れません。再読み込みしてからお試しください。');
    const response=await fetch('http://127.0.0.1:'+p+'/traxsource/browser-import',{
      method:'POST',headers:{'Content-Type':'application/json','Authorization':'Bearer '+key},
      body:JSON.stringify(capture.result),credentials:'omit',redirect:'error',cache:'no-store',signal:AbortSignal.timeout(30000)
    });
    const result=await response.json();
    if(!response.ok||!result.ok) throw new Error('HTTP '+response.status+': '+(result.error||'登録失敗'));
    if(remember.checked) await browser.storage.local.set({port:p,token:key});else await browser.storage.local.remove(['port','token']);
    message(result.kind==='search'?'登録成功: '+result.count+'件\n選んだ楽曲の詳細ページも登録してください。':'登録成功: '+result.name+'\nMp3tagの検索結果またはDirect by IDから取得できます。');
  }catch(e){message('登録できません: '+String(e.message||e));}
  finally{button.disabled=false;forget.disabled=false;}
});
init();
