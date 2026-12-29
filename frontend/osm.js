"use strict";
const $=id=>document.getElementById(id);
const esc=v=>String(v??"").replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const fmt=n=>n.toLocaleString("fr-FR");
const day=d=>new Date(d).toLocaleDateString("fr-FR",{timeZone:"UTC"});
const labels={all:"Tout",changed:"Écarts de tags",candidate:"Candidats",near:"Doublon possible",
    hint:"Indices",restricted:"Restrictions",schema:"Schéma à vérifier",retired:"Retraits VSF",
    reclass:"Type à revoir",usage:"Usage à établir",linked_id:"Avec lien VSF",documented:"Avec dossier"};
const types={parking:"Parking",parking_cc:"Parking CC",camp_site:"Camping",rest_area:"Aire de repos",
 water:"Eau",shower:"Douche",electricity:"Électricité",dump:"Vidange",toilets:"Toilettes",picnic_table:"Table",trash:"Poubelle"};
const colors={diff:"correct",restricted:"restrict",schema:"conflict",retired:"history",candidate:"spot",linked:"confirm"};
const statuses={...labels,linked:"Référence VSF",diff:"Écart de tags",candidate:"Candidat",hint:"Indice",retired:"Retrait ou fusion"};
const tag=v=>`<span class="tag ${colors[v]||""}">${esc(statuses[v]||v)}</span>`;
const category=o=>types[o.category]||o.category;
const objectLink=k=>`<a href="https://www.openstreetmap.org/${esc(k.replace(":","/"))}" target="_blank" rel="noopener noreferrer">${esc(k)} ↗</a>`;
const kv=pairs=>`<dl class="keyvals">${pairs.map(([k,v])=>`<dt>${esc(k)}</dt><dd>${esc(v)}</dd>`).join("")}</dl>`;
const params=new URLSearchParams(location.search);
let status=Object.hasOwn(labels,params.get("status"))?params.get("status"):"all";
let offset=Number(params.get("offset"))||0,serial=0,detailSerial=0,records=[],timer;
let current=params.get("ref")||"";
const ref=o=>[o.key,o.kind,o.category].join("/");
$("query").value=params.get("q")||"";
$("kind").value=params.get("kind")||"";
function url(){
    const p=new URLSearchParams();
    for(const [k,v] of Object.entries({q:$("query").value.trim(),kind:$("kind").value,category:$("category").value,status,offset,ref:current}))
        if(v)p.set(k,v);
    history.replaceState(null,"","?"+p);
}
async function request(path){
    const r=await fetch("/api/osm/bretagne"+path,{cache:"no-store"});
    if(!r.ok)throw Error((await r.json()).detail||"Erreur de lecture");
    return r.json();
}
function render(o){
    const important=["access","motorhome","motorcar","fee","charge","charge:conditional","maxstay","maxheight","opening_hours","capacity","drinking_water","power_supply","power_supply:fee","sanitary_dump_station","shower","toilets","tourism","amenity","highway","parking"];
    const v=o.vsf.map(p=>`<h3><a href="/vsf?${p.kind}=${p.id}">${esc(p.name||p.category)} · Fiche VSF →</a></h3><p>${esc(p.category)} · ${p.kind==="spot"?"Spot":"Service"} #${p.id}</p>
        <p>${esc(p.charge||({free:"Gratuit",paid:"Payant",included:"Inclus",unknown:"Tarif inconnu"}[p.pricing]))}
        ${p.owner_spot_id?" · Hôte #"+p.owner_spot_id:""} ${p.access_type==="customers"?" · Clientèle":p.access_type==="public"?" · Public":""}</p>
        <p>${esc(p.opening_hours||"")} ${esc(p.kind==="spot"?p.maxstay||"":"")}</p>`).join("");
    const delta=o.vsf.flatMap(p=>Object.entries(p.changes).filter(([k])=>p.kind==="spot"||k!=="maxstay").map(([k,[before,after]])=>
        `<section class="fact"><div class="facttitle"><b>${esc(k)}</b> #${p.id}</div><div class="compare"><div><small>Tag de l’export VSF</small>${esc(before)}</div><div><small>Tag OSM régional</small><strong>${esc(after)}</strong></div></div></section>`)).join("");
    $("detail").innerHTML=`<section class="heading"><div class="line"><small>${esc(category(o))} · ${o.kind==="spot"?"Spot":"Service"}</small>${tag(o.status)}</div>
       <h2>${esc(o.name||category(o))}</h2>
       ${o.lat!=null&&o.lon!=null?`<a href="/vsf/carte?${new URLSearchParams({lat:o.lat,lon:o.lon,z:18,focus:"osm:"+ref(o)})}">Voir sur la carte →</a>`:""}
       <p>${objectLink(o.key)} · Version ${o.version} · modifié le ${day(o.ts)}</p></section>
       <div class="body"><div class="pair"><section class="reference"><small>OSM · ${o.mode==="indice"?"Mention sur un site":o.mode==="ancien"?"Ancienne fonction":"Objet cartographié"}</small>
       <h3>${esc(o.tags.name||category(o))}</h3>
       <p>${o.lat==null?"Position indisponible":o.lat.toFixed(5)+", "+o.lon.toFixed(5)} · ${esc(o.tags["addr:city"]||"")}</p>
       ${o.kind==="service"&&o.mode==="indice"?"<p>Prix et accès du site à distinguer de ceux du service.</p>":""}</section>
       <section class="context"><small>VSF · Export local</small>${v||"<h3>Aucun lien direct de ce type</h3><p>Vérifier le voisinage et les anciens identifiants.</p>"}</section></div>
       ${o.reasons.length?`<ul class="osmlist">${o.reasons.map(x=>"<li>"+esc(x)+"</li>").join("")}</ul>`:""}
       ${delta?"<h3>Écarts entre les tags disponibles</h3>"+delta:""}
       ${o.docs.length?"<h3>Revue des découvertes</h3>"+o.docs.map(d=>`<p><a href="/vsf/revue?groupe=${d.gid}">Dossier G${d.gid} →</a> · ${d.relation==="id"?"Référence VSF dans le dossier":"Voisinage à "+d.distance+" m · identité à vérifier"}</p>`).join(""):""}
       ${o.nearby.length?"<h3>Voisins de même famille</h3>"+o.nearby.map(([m,k])=>`<p>${k.includes(":")?objectLink(k):esc(k)} · ${m} m</p>`).join(""):""}
       ${o.kind==="spot"&&o.status==="candidate"&&o.vicinity?`<h3>Contrôle des doublons à 500 m</h3>`+(o.vicinity.map(n=>`<p><a href="https://vanspotfinder.com/fr/spots/site-${n.spot}" target="_blank" rel="noopener noreferrer">${esc(n.name||"Spot")} #${n.spot} ↗</a> · ${n.distance} m</p>`).join("")||"<p>Aucun spot de l’export dans ce rayon. Vérifier l’accès et l’usage.</p>"):""}
       <h3>Attributs OSM</h3>${kv(important.filter(k=>k in o.tags).map(k=>[k,o.tags[k]]))}
       <details><summary>Tous les tags · ${Object.keys(o.tags).length}</summary>${kv(Object.entries(o.tags))}</details>
       <p>© Contributeurs OpenStreetMap · ODbL</p></div>`;
}
async function select(row,clicked=false){
    const rev=++detailSerial;
    current=ref(row);url();
    document.querySelectorAll(".result").forEach((b,i)=>b.setAttribute("aria-pressed",String(ref(records[i])===current)));
    try {
        const o=await request("/objet/"+current.split("/").map(encodeURIComponent).join("/"));
        if(rev!==detailSerial)return;
        render(o);$("detail").scrollTop=0;
        if(clicked&&innerWidth<850)$("detail").scrollIntoView();
    }catch(e){if(rev===detailSerial)$("detail").textContent=e.message;}
}
async function load(reset=true){
    if(reset){current="";offset=0;}
    const rev=++serial;detailSerial++;
    const p=new URLSearchParams({q:$("query").value,kind:$("kind").value,category:$("category").length===1?params.get("category")||"":$("category").value,
        status:status==="all"?"":status,offset});
    try{
        const {meta:m,items,total}=await request("?"+p);
        if(rev!==serial)return;
        records=items;
        $("source").textContent=fmt(m.count)+" objets OSM · "+fmt(m.linked_ids.spot)+" spots et "+fmt(m.linked_ids.service)+" services VSF reliés · Export VSF du "+day(m.vsf_date);
        $("stamp").textContent="Lecture seule · OSM du "+day(m.date);
        $("filters").innerHTML=Object.entries(labels).map(([k,v])=>`<button data-tag="${k}" aria-pressed="${status===k}">${v}</button>`).join("");
        if($("category").length===1){
            for(const k of Object.keys(m.categories))$("category").add(new Option(types[k]||k,k));
            $("category").value=p.get("category");
        }
        $("total").textContent=fmt(total)+" résultats";
        $("page").textContent=total?Math.floor(offset/40)+1+" / "+Math.ceil(total/40):"0";
        $("prev").disabled=offset===0;$("next").disabled=offset+40>=total;
        $("results").innerHTML=items.map((o,i)=>`<button class="result" data-index="${i}"><span class="line"><small>${esc(category(o))}</small><small>${esc(o.key)}</small></span><b>${esc(o.name||category(o))}</b><span class="badges">${tag(o.status)}${o.changed&&o.status!=="diff"?tag("diff"):""}${o.linked&&o.status!=="linked"?tag("linked"):""}</span></button>`).join("");
        $("results").scrollTop=0;
        if(items.length)await select(items.find(i=>ref(i)===current)||items[0]);
        else{$("detail").innerHTML='<div class="empty">Aucun objet pour ces critères.</div>';current="";url();}
    }catch(e){if(rev===serial)$("source").textContent=e.message;}
}
$("query").oninput=()=>{clearTimeout(timer);timer=setTimeout(()=>load(),230);};
$("kind").onchange=()=>{$("category").value="";load();};
$("category").onchange=()=>load();
$("filters").onclick=e=>{const b=e.target.closest("[data-tag]");if(b){status=b.dataset.tag;load();}};
$("results").onclick=e=>{const b=e.target.closest("[data-index]");if(b)select(records[+b.dataset.index],true);};
$("prev").onclick=()=>{offset=Math.max(0,offset-40);current="";load(false);};
$("next").onclick=()=>{offset+=40;current="";load(false);};
$("reset").onclick=()=>{$("kind").value=$("query").value=$("category").value="";status="all";load();};
load(false);
