/* Serialized by scripting.executeScript; keep this function self-contained.
 * No network calls, cookies, page scripts, form contents or background scanning.
 * Only public metadata containers from the user-selected, displayed page.
 */
function capturePage() {
  const loc = new URL(location.href);
  if (loc.protocol !== 'https:' || !['traxsource.com','www.traxsource.com'].includes(loc.host)) {
    throw new Error('TraxsourceのHTTPSページを開いてください。');
  }
  const search = /^\/search\/(tracks|titles)\/?$/.exec(loc.pathname);
  const item = /^\/(track|title)\/([1-9][0-9]{0,15})(?:\/[A-Za-z0-9_%-]+)?\/?$/.exec(loc.pathname);
  if (!search && !item) throw new Error('検索結果、トラック、リリースのいずれかのページを開いてください。');
  if (/^(Just a moment|Access denied|Attention required|Forbidden|Request blocked)/i.test(document.title.trim())) {
    throw new Error('アクセス拒否ページです。通常の閲覧で楽曲情報が表示されたページだけを登録してください。');
  }
  const base = 'https://www.traxsource.com';
  let url;
  if (search) {
    const term = loc.searchParams.get('term');
    if (!term || !term.trim()) throw new Error('URLに検索語(term)がありません。');
    url = base + '/search/' + search[1] + '?' + new URLSearchParams({term});
  } else {
    url = base + '/' + item[1] + '/' + item[2];
  }
  const escape = value => String(value).replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;').replace(/"/g,'&quot;');
  const attrs = (name,value) => value ? ' ' + name + '="' + escape(value) + '"' : '';
  const forbidden = new Set(['script','style','form','textarea','select','button','iframe','object','embed','audio','video','svg','noscript','template','nav','aside','footer','link','base']);
  const allowed = new Set(['div','span','a','img','h1','h2','h3','p','table','thead','tbody','tfoot','tr','td','th','ul','ol','li','br','b','strong','em','i','small','sup','sub','section','article','header','figure','figcaption','input','meta']);
  const voids = new Set(['img','input','meta','br']);
  const publicLink = (value, image=false) => {
    if (!value) return '';
    try {
      const p = new URL(value, loc.origin);
      if (p.protocol !== 'https:' || p.username || p.password || p.port) return '';
      if (image) {
        if (!/(^|\.)traxsource\.(com|net)$/.test(p.hostname)) return '';
      } else if (!['traxsource.com','www.traxsource.com'].includes(p.hostname) || !/^\/(track|title|artist|genre|label)\//.test(p.pathname)) return '';
      return p.origin + p.pathname; // Never include tracking/query parameters.
    } catch (_) { return ''; }
  };
  const cart = value => {
    const title = /\btitle_id["']?\s*:\s*([1-9][0-9]{0,15})\b/.exec(value || '');
    const track = /\btrack_id["']?\s*:\s*([1-9][0-9]{0,15})\b/.exec(value || '');
    return title && track ? '{"title_id":'+title[1]+',"track_id":'+track[1]+'}' : '';
  };
  const serialize = (node, depth=0, shallow=false) => {
    if (depth > 80) throw new Error('ページ構造が深すぎます。');
    if (node.nodeType === 3) return escape(node.nodeValue || '');
    if (node.nodeType !== 1) return '';
    let tag = node.localName;
    if (forbidden.has(tag)) return '';
    if (tag === 'input' && node.id !== 'tpTrid') return '';
    if (tag === 'meta' && !['og:url','og:image'].includes(node.getAttribute('property') || node.getAttribute('name'))) return '';
    if (!allowed.has(tag)) tag = 'span';
    let a = '';
    for (const name of ['class','id','title','data-trid','data-tid']) {
      let v = node.getAttribute(name) || '';
      if (name === 'id' && !['tpTrid','ttlPageCont'].includes(v)) continue;
      if ((name === 'data-trid' || name === 'data-tid') && !/^[1-9][0-9]{0,15}$/.test(v)) continue;
      if (name === 'title' && tag !== 'a') continue;
      a += attrs(name,v);
    }
    a += attrs('data-cart',cart(node.getAttribute('data-cart')));
    if (tag === 'a') a += attrs('href',publicLink(node.getAttribute('href')));
    if (tag === 'img') a += attrs('src',publicLink(node.getAttribute('src'),true));
    if (tag === 'input' && /^[1-9][0-9]{0,15}$/.test(node.value || '')) a += attrs('value',node.value);
    if (tag === 'meta') {
      const key = node.getAttribute('property') || node.getAttribute('name');
      a += attrs('property',key) + attrs('content',publicLink(node.getAttribute('content'),key==='og:image'));
    }
    if (voids.has(tag)) return '<'+tag+a+'>';
    return '<'+tag+a+'>'+(shallow?'':Array.from(node.childNodes, n=>serialize(n,depth+1)).join(''))+'</'+tag+'>';
  };
  let fragments = [];
  if (search) {
    const selector = search[1] === 'tracks' ? '.trk-row[data-trid]' : '.grid-item[data-tid]';
    const nodes = Array.from(document.querySelectorAll(selector)).slice(0,99);
    if (!nodes.length) throw new Error('検索結果がまだ表示されていないか、ページ構造が変わっています。');
    fragments = nodes.map(n=>serialize(n));
  } else {
    const head = document.querySelector('.page-head');
    const heading = head?.querySelector('h1.title') || document.querySelector('h1.title');
    if (!heading || !heading.textContent.trim()) throw new Error('詳細ページのタイトルが見つかりません。');
    const selected = new Set(document.querySelectorAll('meta[property="og:url"], meta[name="og:url"], meta[property="og:image"], meta[name="og:image"], .page-head, .tr-image, .ttl-info, .cat-rdate, #tpTrid'));
    if (!head) {
      selected.add(heading);
      for (const node of document.querySelectorAll('h1.version, a.com-artists, a.com-remixers, .com-label')) {
        if (!node.closest('.trk-row,.grid-item')) selected.add(node);
      }
    }
    for (const node of document.querySelectorAll('tr')) if (node.querySelector('td.det,th.det') && !node.closest('.trk-row,.grid-item')) selected.add(node);
    // Keep the release's identifying marker, not its entire (possibly unrelated) track list.
    const marker = document.querySelector('#ttlPageCont');
    if (marker) fragments.push(serialize(marker,0,true));
    for (const node of selected) {
      if (!Array.from(selected).some(other=>other!==node && other.contains(node))) fragments.push(serialize(node));
    }
    // The fallback album ID is the only information needed from cart attributes.
    if (item[1]==='track') for (const node of document.querySelectorAll('[data-cart]')) {
      const value=cart(node.getAttribute('data-cart'));
      if (value && value.endsWith(',"track_id":'+item[2]+'}')) fragments.push('<div'+attrs('data-cart',value)+'></div>');
    }
  }
  const html = '<html><head><title>'+escape(document.title)+'</title></head><body>'+fragments.join('')+'</body></html>';
  if (new TextEncoder().encode(html).length > 8*1024*1024) throw new Error('ページが大きすぎます。');
  return {url,html};
}
