import {surface,paintBase} from "./fond.js";

const $=id=>document.getElementById(id);
const fmt=n=>n.toLocaleString("fr-FR");
const day=d=>new Date(d).toLocaleDateString("fr-FR");
const layers={
    spot:["Spots VSF","#006b56"],service:["Services VSF","#2964c6"],
    osm:["OSM Bretagne","#c5620a"],doc:["Découvertes","#9436a8"]
};
const categories={water:"Eau",shower:"Douche",electricity:"Électricité",dump:"Vidange",toilets:"Toilettes",
    picnic_table:"Table",trash:"Poubelle",parking_cc:"Parking CC",parking:"Parking",camp_site:"Camping",rest_area:"Aire de repos"};
const tags={correct:"Correction",enrich:"Enrichissement",conflict:"Contradiction",spot:"Nouveau spot",
    service:"Nouveau service",restrict:"Restriction",confirm:"Confirmation",review:"À vérifier",near:"Service proche",
    history:"Retrait ou fusion",delete:"Suppression proposée"};
const statusNames={linked:"Référence VSF",diff:"Écart de tags",candidate:"Candidat",hint:"Indice",retired:"Retrait ou fusion",
    near:"Doublon possible",schema:"Schéma à vérifier",restricted:"Restriction",usage:"Usage à établir",reclass:"Type à revoir"};
const params=new URLSearchParams(location.search);
const mobile=matchMedia("(max-width:760px)");
const initial=[48.76862,-3.57785];
let focus=params.get("focus");
function node(tag,text,className){
    const el=document.createElement(tag);el.textContent=text;
    if(className)el.className=className;
    return el;
}
function dot(key){
    const el=node("span","","dot");
    el.style.setProperty("--color",layers[key][1]);
    return el;
}
function enabled(key){return $("layer-"+key).checked;}
for(const [key,[name]] of Object.entries(layers)){
    const label=node("label","","layer");
    const box=document.createElement("input");
    box.type="checkbox";box.id="layer-"+key;
    box.checked=!params.has("layers")||params.get("layers").split(",").includes(key);
    const count=node("b","…");count.id="total-"+key;
    label.append(box,dot(key),name,count);
    $("layers").append(label);
}
for(const id of ["tag","status"]){
    $(id).value=params.get(id)||"";
    if($(id).selectedIndex<0)$(id).selectedIndex=0;
}

const map=L.map("map",{minZoom:6,maxZoom:19,zoomAnimation:false,attributionControl:false,
    maxBounds:[[-85,-180],[85,180]],maxBoundsViscosity:1});
const background=surface(map,"bretonBase",210);
const overlay=surface(map,"places",430);
L.control.scale({imperial:false}).addTo(map);
L.control.attribution({prefix:false}).addAttribution(
    '© <a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noopener noreferrer">OpenStreetMap</a> · ODbL · Geofabrik · Leaflet'
).addTo(map);

let current={},markers=[],controller,baseController,baseKey="",baseDate="",baseMessage="",dataMessage="",dates="";
const identify=p=>p.layer+":"+(p.layer==="osm"?[p.key,p.kind,p.category].join("/"):p.id);
function save(){
    const c=map.getCenter();
    const url=new URLSearchParams({lat:c.lat.toFixed(6),lon:c.lng.toFixed(6),z:map.getZoom()});
    const visible=Object.keys(layers).filter(enabled);
    if(visible.length<4)url.set("layers",visible.join(","));
    for(const id of ["tag","status"])if($(id).value)url.set(id,$(id).value);
    if(focus)url.set("focus",focus);
    history.replaceState(null,"","?"+url);
}
function feedback(){
    $("state").textContent=[dataMessage,baseMessage].filter(Boolean).join(" · ");
    $("dates").textContent=[baseDate,dates].filter(Boolean).join(" · ");
}

function title(p){return p.name||categories[p.category]||p.category||"Sans nom";}
function caption(p){
    if(p.layer==="city")return "Localité · Bretagne";
    return layers[p.layer][0]+" · "+(p.layer==="osm"?p.key:p.layer==="doc"?"G"+p.id:"#"+p.id);
}
function destination(p){
    if(p.layer==="doc")return "/vsf/revue?groupe="+p.id;
    if(p.layer==="osm")return "/vsf/osm?"+new URLSearchParams({q:p.key,kind:p.kind,category:p.category,ref:[p.key,p.kind,p.category].join("/")});
    return "/vsf?"+new URLSearchParams({[p.layer]:p.id});
}
function description(p){
    if(p.layer==="doc")return [p.city,p.docs+" doc.",p.facts+" observations",...Object.keys(p.tags).map(k=>tags[k]||k)].join(" · ");
    const category=categories[p.category]||p.category;
    if(p.layer==="osm")return [category,p.mode==="indice"?"Mention sur un site":"",statusNames[p.status]||p.status,
        p.changed&&p.status!=="diff"?"Écart de tags":""].filter(Boolean).join(" · ");
    return category;
}
function card(p){
    const a=node("a","","entry");a.href=destination(p);
    const heading=node("span","","entry-title");
    heading.append(dot(p.layer),caption(p));
    a.append(heading,node("strong",title(p)+" →"),node("small",description(p)));
    return a;
}
function references(p){
    if(p.layer==="osm")return p.refs?p.refs.split(","):[];
    if(p.layer==="doc")return p.spot?["spot:"+p.spot]:[];
    return [identify(p)];
}
function inspect(marker,clicked=false){
    const target=$("selection");
    target.replaceChildren();
    if(!marker){
        target.append(node("h2","Explorer la zone"),
            node("p",Object.keys(layers).some(enabled)?"Sélectionnez un point pour ouvrir sa fiche. Les anneaux multicolores regroupent les sources proches.":"Activez une couche pour afficher ses points."));
        const docs=current.doc||[];
        if(enabled("doc")&&docs.length){
            target.append(node("p","Découvertes dans la zone"));
            const c=map.getCenter();
            const distance=p=>c.distanceTo([p.lat,p.lon]);
            [...docs].sort((a,b)=>distance(a)-distance(b)).slice(0,5).forEach(p=>target.append(card(p)));
        }
        return;
    }
    const bar=node("div","","selection-title");
    const close=node("button","Fermer");
    close.onclick=()=>{focus=null;inspect(null);draw();save();};
    bar.append(node("h2",marker.n===1?"Fiche sélectionnée":fmt(marker.n)+" entrées au repère"),close);
    target.append(bar);
    if(marker.n>1&&map.getZoom()<map.getMaxZoom()){
        const zoom=node("button","Zoomer ici +");
        zoom.onclick=()=>map.setView(marker.center,Math.min(map.getZoom()+2,19));
        bar.insertBefore(zoom,close);
    }
    const active=marker.items.find(p=>identify(p)===focus);
    if(active)target.append(card(active));
    const linked=marker.related||[];
    if(linked.length){
        target.append(node("h2","Même référence VSF"));
        for(const p of linked){
            const entry=card(p);
            const distance=map.distance([active.lat,active.lon],[p.lat,p.lon]);
            entry.append(node("small",Math.round(distance)+" m du point sélectionné"));
            target.append(entry);
        }
    }
    const others=marker.items.filter(p=>p!==active&&!linked.includes(p));
    if(others.length){
        target.append(node("h2","Autres entrées du groupe"));
        for(const p of others)target.append(card(p));
    }
    if(clicked){
        if(mobile.matches)target.scrollIntoView({block:"nearest"});
        else target.parentElement.scrollTop=target.offsetTop-target.parentElement.offsetTop-8;
    }
}

function draw(){
    const ctx=overlay();
    const z=map.getZoom();
    const distance=z<12?38:z<15?30:24;
    const buckets=new Map();
    markers=[];
    // Spatial hash in screen pixels, with neighbouring cells checked for overlapping icons.
    for(const key of ["doc","spot","service","osm"]){
        if(!enabled(key))continue;
        for(const p of current[key]||[]){
            const {x,y}=map.latLngToContainerPoint([p.lat,p.lon]);
            const i=Math.floor(x/distance),j=Math.floor(y/distance);
            let group;
            for(let a=i-1;a<=i+1&&!group;a++)for(let b=j-1;b<=j+1&&!group;b++){
                group=buckets.get(a+","+b)?.find(m=>Math.hypot(m.x-x,m.y-y)<distance);
            }
            if(!group){
                group={x,y,center:[p.lat,p.lon],counts:{},items:[],n:0};
                const k=i+","+j;
                if(!buckets.has(k))buckets.set(k,[]);
                buckets.get(k).push(group);markers.push(group);
            }
            const n=p.count||1;
            group.counts[key]=(group.counts[key]||0)+n;group.n+=n;
            if(!p.count)group.items.push(p);
            else group.aggregate=true;
        }
    }
    const highlighted=focus&&markers.find(m=>m.items.some(p=>identify(p)===focus));
    if(highlighted){
        const active=highlighted.items.find(p=>identify(p)===focus);
        const refs=references(active);
        highlighted.related=[];
        ctx.save();
        ctx.setLineDash([5,4]);ctx.lineWidth=2;ctx.strokeStyle="#4a3068";
        for(const m of markers){
            for(const p of m.items){
                if(p===active||!references(p).some(key=>refs.includes(key)))continue;
                highlighted.related.push(p);
                if(m===highlighted)continue;
                m.relatedPoint=true;
                ctx.beginPath();ctx.moveTo(highlighted.x,highlighted.y);ctx.lineTo(m.x,m.y);ctx.stroke();
            }
        }
        ctx.restore();
    }
    for(const m of markers){
        const {x,y,n}=m;
        const r=m.radius=n>1?Math.min(z>=15?11:16,9+Math.log10(n)*2.5):7;
        function circle(radius,color){
            ctx.beginPath();ctx.arc(x,y,radius,0,Math.PI*2);ctx.fillStyle=color;ctx.fill();
        }
        if(m===highlighted||m.relatedPoint){
            circle(r+6,"#123636");circle(r+4,"white");
        }
        ctx.shadowColor="#12353640";ctx.shadowBlur=4;ctx.shadowOffsetY=1;
        circle(r+1.5,"white");
        ctx.shadowColor="transparent";
        const counts=Object.entries(m.counts);
        if(n===1){
            circle(r,layers[counts[0][0]][1]);
            circle(2.2,"white");
            continue;
        }
        let start=-Math.PI/2;
        for(const [key,value] of counts){
            const end=start+(value/n*.68+.32/counts.length)*2*Math.PI;
            ctx.beginPath();ctx.moveTo(x,y);ctx.arc(x,y,r,start,end);ctx.fillStyle=layers[key][1];ctx.fill();
            start=end;
        }
        circle(r-3.5,"white");
        ctx.font="bold "+(n>=1000?9:11)+"px Segoe UI";
        ctx.textAlign="center";ctx.textBaseline="middle";ctx.fillStyle="#153934";
        ctx.fillText(n>=1000?(n/1000).toFixed(1).replace(".",",")+"k":n,x,y,2*r-6);
    }
    return highlighted;
}
function hit(point){
    let best,d=Infinity;
    for(const m of markers){
        const delta=Math.hypot(m.x-point.x,m.y-point.y);
        if(delta<=m.radius+5&&delta<d){best=m;d=delta;}
    }
    return best;
}
map.on("mousemove",e=>{
    const m=hit(e.containerPoint);
    $("map").style.cursor=m?"pointer":"";
    $("map").title=m?(m.n===1&&m.items.length?title(m.items[0]):Object.entries(m.counts).map(([k,n])=>layers[k][0]+" · "+fmt(n)).join(" / ")):"";
});
map.on("click",e=>{
    const m=hit(e.containerPoint);
    if(m&&(m.aggregate||m.n>1&&map.getZoom()<15)){
        focus=null;
        map.setView(m.center,Math.min(19,map.getZoom()+2));
        return;
    }
    focus=m?identify(m.items[0]):null;
    inspect(draw(),true);save();
});

async function request(path,signal){
    const r=await fetch("/api/vsf/carte/"+path,{signal});
    if(!r.ok)throw Error(r.status);
    return r.json();
}
async function base(query){
    if(query===baseKey)return;
    baseKey=query;
    baseController?.abort();
    baseController=new AbortController();
    const {signal}=baseController;
    background();
    baseMessage="Fond local…";feedback();
    try{
        const {shapes,info}=await request("fond?"+query,signal);
        if(signal.aborted)return;
        const coverage=paintBase(map,background(),shapes,info.bounds);
        baseDate="Fond Bretagne du "+day(info.date);
        baseMessage=coverage;
    }catch{
        if(signal.aborted)return;
        background();baseKey="";baseDate="";
        baseMessage="Fond indisponible · les positions restent consultables";
    }
    feedback();
}
async function load(){
    save();
    controller?.abort();
    controller=new AbortController();
    const {signal}=controller;
    const b=map.getBounds();
    const query=new URLSearchParams({west:Math.max(-180,b.getWest()),east:Math.min(180,b.getEast()),
        north:Math.min(85.1,b.getNorth()),south:Math.max(-85.1,b.getSouth()),z:map.getZoom()});
    base(query.toString());
    query.set("tag",$("tag").value);query.set("status",$("status").value);
    dataMessage="Lecture de la zone…";feedback();
    markers=[];overlay();current={};$("selection").replaceChildren();
    try{
        const data=await request("points?"+query,signal);
        if(signal.aborted)return;
        current=data.layers;
        for(const key of Object.keys(layers)){
            const rows=current[key];
            if(rows)rows.forEach(p=>p.layer=key);
            $("total-"+key).textContent=rows?fmt(rows.reduce((n,p)=>n+(p.count||1),0)):"—";
        }
        dates=[data.osm_date?"OSM du "+day(data.osm_date):"",data.review_date?"Revue du "+day(data.review_date):""].filter(Boolean).join(" · ");
        dataMessage=data.errors.join(" · ");
        inspect(draw());
    }catch{
        if(signal.aborted)return;
        for(const key of Object.keys(layers))$("total-"+key).textContent="—";
        dataMessage="Points indisponibles · déplacez la carte pour réessayer";inspect(null);
    }
    feedback();
}
$("layers").onchange=()=>{
    if(focus&&!enabled(focus.split(":")[0]))focus=null;
    inspect(draw());save();
};
for(const id of ["tag","status"])$(id).onchange=()=>{
    $(id==="tag"?"layer-doc":"layer-osm").checked=true;
    focus=null;load();
};
function region(bounds){
    focus=null;
    map.fitBounds(bounds,{padding:[10,10]});
}
$("region").onclick=()=>region([[47.17,-5.24],[48.99,-1.01]]);
$("area").onclick=()=>region([[48.02,-3.8],[48.95,-1.9]]);
$("example").onclick=()=>{
    focus="spot:149784";
    for(const k of Object.keys(layers))$("layer-"+k).checked=true;
    $("tag").value=$("status").value="";
    map.setView(initial,18);
};
let searchController;
$("locate").onsubmit=async e=>{
    e.preventDefault();
    searchController?.abort();searchController=new AbortController();
    const {signal}=searchController;
    const term=$("term").value.trim();
    const box=$("found");box.hidden=false;box.textContent="Recherche…";
    try{
        const rows=await request("recherche?"+new URLSearchParams({q:term}),signal);
        if(signal.aborted)return;
        box.replaceChildren();
        if(!rows.length)box.append(node("p","Aucun lieu trouvé. Essayez un nom ou un identifiant."));
        for(const p of rows){
            const button=node("button",title(p));
            button.append(node("small",caption(p)));
            button.onclick=()=>{
                box.hidden=true;
                if(p.layer==="city"){
                    focus=null;map.setView([p.lat,p.lon],p.zoom);
                    return;
                }
                $("layer-"+p.layer).checked=true;
                if(p.layer==="osm")$("status").value="";
                if(p.layer==="doc")$("tag").value="";
                focus=identify(p);
                map.setView([p.lat,p.lon],18);
            };
            box.append(button);
        }
    }catch{if(!signal.aborted)box.textContent="Recherche indisponible.";}
};
$("term").oninput=()=>{searchController?.abort();$("found").hidden=true;};
const lat=parseFloat(params.get("lat")),lon=parseFloat(params.get("lon"));
map.on("moveend",load);
map.setView(Math.abs(lat)<=85&&Math.abs(lon)<=180?[lat,lon]:initial,
    Math.min(19,Math.max(6,parseInt(params.get("z"),10)||15)));
new ResizeObserver(()=>map.invalidateSize()).observe($("map"));
