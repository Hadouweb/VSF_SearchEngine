"use strict";
const $=id=>document.getElementById(id);
const esc=v=>String(v??"").replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const fold=v=>String(v).normalize("NFD").replace(/[\u0300-\u036f]/g,"").toLowerCase();
const date=v=>v?new Date(v).toLocaleDateString("fr-FR",{timeZone:"UTC"}):"—";
function link(url,label){
    if(!/^https:\/\//.test(url))return esc(label);
    return '<a href="'+esc(url)+'" target="_blank" rel="noreferrer">'+esc(label)+' ↗</a>';
}
function position(lat,lon){
    return link("https://www.google.com/maps/search/?api=1&query="+encodeURIComponent(lat+","+lon),lat+", "+lon);
}
function start(data){
    if(data.schema!==1)throw Error("Version de lot inconnue");
    const {communes,pages,proposals,meta}=data;
    const sourceCity=p=>p.codes.map(code=>communes[code].city).join(" / ");
    const today=date(meta.date);
    const all=Object.values(pages);
    $("summary").textContent=today+" · "+meta.documents+" documents · "+meta.excerpts+" extraits · "+proposals.length+" dossiers à examiner";
    $("method").hidden=false;
    $("dates").textContent="Références figées · VSF du "+date(meta.vsf)+" · OpenStreetMap du "+date(meta.osm)+" · DATAtourisme du "+date(meta.dt)+". Les propositions de modification et de création restent à valider.";
    const towns=Object.entries(communes).sort((a,b)=>a[1].city.localeCompare(b[1].city,"fr"));
    for(const [code,t] of towns)$("city").add(new Option(t.city,code));
    const groups=["Modifications","Créations","Vérifications"];
    const byPage=new Map(all.map(p=>[p.id,proposals.filter(c=>c.pages.includes(p.id))]));
    const row=(id,title,sub,codes,html,text)=>({id,title,sub,codes,html,search:fold([title,sub,text].join(" "))});
    function proof(p,opened){
        const text=p.excerpts.map((e,i)=>'<blockquote>'+(p.kind==="pdf"?"p. "+esc(e.page)+" · ":"")+
            esc(e.excerpt).replace(/\b(camping[\s-]*cars?|autocaravanes?)\b/gi,"<mark>$1</mark>")+
            p.signals.filter(s=>s.index===i).map(s=>'<small>Indice · '+esc(s.field)+' · '+esc(s.value)+'</small>').join("")+
            '</blockquote>').join("");
        return '<details '+(opened?"open":"")+'><summary>'+esc(p.title||p.url)+'</summary>'+
            '<p>'+esc(sourceCity(p))+' · '+esc(p.kind.toUpperCase())+' · '+date(p.at)+'</p>'+
            link(p.url,"Ouvrir la source")+text+'<small>SHA-256 · '+esc(p.sha256)+'</small></details>';
    }
    function dossier(c){
        const spot=c.spot;
        const match=spot?'<h3>Rapprochement VSF proposé</h3>'+
            link("https://vanspotfinder.com/fr/spots/site-"+spot.id,spot.name+" · #"+spot.id)+
            ' · '+esc(spot.category)+' · '+position(spot.lat,spot.lon):
            '<p>'+ (c.group==="Créations"?"Création possible · vérifier la position et les doublons.":"Aucun rattachement retenu. Vérifier le lieu avant toute proposition.")+'</p>';
        return '<span class="tag">'+esc(c.kind)+' · '+esc(communes[c.code].city)+'</span><h2>'+esc(c.name)+'</h2>'+
            (c.gps?'Position publiée · '+position(...c.gps):'')+match+
            (c.check?'<p class="note">'+esc(c.check)+'</p>':'')+
            '<h3>Observations municipales</h3><div class="fact muted"><b>Champ</b><span>Copie VSF</span><span>Source</span></div>'+
            c.facts.map(f=>'<div class="fact"><b>'+esc(f.label)+'</b><span>'+esc(f.current||"—")+'</span><span>'+
                esc(f.value)+'<small>'+esc(f.state)+'</small></span></div>').join("")+
            '<small>— Valeur non comparée ou absente de la copie.</small>'+
            (c.nearby.length?'<h3>Autres pistes à vérifier</h3>'+c.nearby.map(n=>'<p><b>'+esc(n.ref==="DT"?"DATAtourisme":n.ref==="service"?"Service VSF":n.ref)+'</b> · '+
                esc(n.name)+' · '+esc(n.why)+'<small>'+esc(n.id)+'</small></p>').join(""):'')+
            '<h3>Preuves · '+c.pages.length+' page(s)</h3><small>La page peut décrire plusieurs lieux. Seuls les faits attribués ci-dessus sont proposés.</small>'+
            c.pages.map((k,i)=>proof(pages[k],!i)).join("");
    }
    const jump=(id,name)=>'<button data-jump="'+esc(id)+'">'+esc(name)+'</button>';
    const pageRows=all.map(p=>row(p.id,p.title||p.url,sourceCity(p)+" · "+p.reason,p.codes,
        ()=>'<span class="tag">'+esc(p.reason)+'</span><h2>'+esc(sourceCity(p))+'</h2>'+
            byPage.get(p.id).map(c=>jump(c.id,c.name)).join("")+proof(p,true),
        p.url+" "+p.excerpts.map(e=>e.excerpt).join(" ")));
    const menu=new Map(groups.map(g=>[g,proposals.filter(c=>c.group===g).map(c=>
        row(c.id,c.name,communes[c.code].city+" · "+c.kind,[c.code],()=>dossier(c),
            JSON.stringify(c)+" "+c.pages.map(k=>pages[k].excerpts.map(e=>e.excerpt).join(" ")).join(" ")))]));
    menu.set("Pages camping-car",pageRows.filter(r=>pages[r.id].priority));
    menu.set("Toutes les pages avec extraits",pageRows);
    menu.set("Communes",towns.map(([code,t])=>{
        const linked=proposals.filter(c=>c.code===code),sources=pageRows.filter(r=>r.codes.includes(code));
        const end=({quota:"Quota atteint",terminé:"Terminé",SSLCertVerificationError:"Certificat invalide",
                    gaierror:"Échec DNS",ConnectionRefusedError:"Connexion refusée"})[t.reason]||t.reason;
        return row(code,t.city,(t.domain||end)+" · "+t.count+" documents",[code],()=>
            '<h2>'+esc(t.city)+'</h2><p>INSEE '+esc(code)+' · '+esc(t.domain||"")+'</p><p>'+esc(end)+
            ' · '+t.count+' documents · '+(t.pending||0)+' liens en attente</p>'+
            (t.shared?'<p>Ce domaine est partagé par plusieurs communes.</p>':'')+
            '<h3>Dossiers du territoire · '+linked.length+'</h3>'+linked.map(c=>jump(c.id,c.name)).join("")+
            '<h3>Pages du site avec extraits · '+sources.length+'</h3>'+sources.map(p=>jump(p.id,p.title)).join(""),end);
    }));
    let tab=groups[0],active=null;
    function select(id){
        const item=menu.get(tab).find(r=>r.id===id);
        active=id;
        $("detail").innerHTML=item?item.html():"Aucun résultat pour cette sélection.";
        for(const b of $("list").children)b.setAttribute("aria-pressed",String(b.dataset.id===id));
        if(item)history.replaceState(null,"","#"+item.id);
    }
    function show(id){
        $("tabs").innerHTML=Array.from(menu,([k,v])=>'<button aria-pressed="'+(k===tab)+'" data-tab="'+esc(k)+'">'+esc(k)+' · '+v.length+'</button>').join("");
        const words=fold($("query").value.trim()).split(/\s+/),town=$("city").value;
        const hits=menu.get(tab).filter(r=>(!town||r.codes.includes(town))&&words.every(w=>r.search.includes(w)));
        $("total").textContent=hits.length+" résultat"+(hits.length>1?"s":"");
        $("list").innerHTML=hits.map(r=>'<button data-id="'+esc(r.id)+'">'+esc(r.title)+'<small>'+esc(r.sub)+'</small></button>').join("");
        $("list").scrollTop=0;
        select(hits.some(r=>r.id===id)?id:hits[0]?.id);
        if(id&&active===id)$("list").querySelector('[aria-pressed="true"]')?.scrollIntoView({block:"nearest"});
    }
    function visit(id){
        for(const [k,v] of menu)if(v.some(r=>r.id===id)){tab=k;break;}
        $("city").value=$("query").value="";
        show(id);
    }
    $("tabs").onclick=e=>{if(e.target.dataset.tab){tab=e.target.dataset.tab;show();}};
    $("query").oninput=$("city").onchange=()=>show();
    $("clear").onclick=()=>visit();
    $("list").onclick=e=>{
        const b=e.target.closest("[data-id]");
        if(b){select(b.dataset.id);if(window.innerWidth<=800)$("detail").scrollIntoView();}
    };
    $("detail").onclick=e=>{if(e.target.dataset.jump){visit(e.target.dataset.jump);$("detail").scrollIntoView();}};
    visit(location.hash.slice(1));
}
fetch("/api/vsf/revue?section=mairies22",{cache:"no-store"})
    .then(r=>{if(!r.ok)throw Error();return r.json();}).then(start)
    .catch(()=>{$("summary").textContent="Lot municipal indisponible. Réessayer après actualisation.";});
