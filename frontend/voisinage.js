import {pictos} from "./pictos.js";

// Une seule carte pour la revue, même quand la fiche est remplacée.
let sdk,map,loading,active,popup,markers=[],satellite=false;
const canvas=document.createElement("div");
canvas.className="area-canvas";
const coords=p=>[+p.lon,+p.lat];
const valid=p=>p&&p.lon!=null&&p.lat!=null&&p.lon!==""&&p.lat!==""&&Math.abs(+p.lon)<=180&&Math.abs(+p.lat)<=90;
const meters=(a,b)=>Math.round(111195*Math.hypot(a.lat-b.lat,(a.lon-b.lon)*Math.cos((Number(a.lat)+Number(b.lat))*Math.PI/360)));
const distance=m=>m<1000?m+" m":(m/1000).toLocaleString("fr-FR",{maximumFractionDigits:2})+" km";
const style=()=>satellite?"hybrid-v4":"streets-v4";
function element(tag,cls,label){
    const el=document.createElement(tag);el.className=cls;
    if(label!=null)el.textContent=label;
    return el;
}
function icon(p,focus=false){
    const [color,path]=pictos[p.type]||["#245942",""];
    const el=element("span","geo-icon"+(focus?" focus":"")+(p.simulated?" simulated":"")+(p.kind==="service"?" square":""));
    el.style.background=p.simulated?"#9b480a":color;
    if(p.simulated)el.textContent=p.source?"S":p.unknown?"?":"+";
    else if(p.dt){el.style.background="#803c79";el.textContent="D";}
    else if(path)el.innerHTML='<svg viewBox="0 0 128 128" fill="white" aria-hidden="true"><path fill-rule="evenodd" d="'+path+'"/></svg>';
    else el.textContent="•";
    return el;
}
function mark(view,p){
    const button=element("button","geo-pin");
    button.dataset.id=String(p.id);
    button.append(icon(p,p===view.focus));
    button.title=p===view.focus?view.label:p.name||p.type;
    button.setAttribute("aria-label",button.title);
    button.onclick=e=>{e.stopPropagation();select(view,p);};
    return button;
}
function select(view,p){
    if(active!==view)return;
    view.list.querySelectorAll("button").forEach((el,i)=>el.setAttribute("aria-pressed",String(view.others[i]===p)));
    canvas.querySelectorAll(".geo-pin").forEach(pin=>pin.classList.toggle("chosen",pin.dataset.id===String(p.id)));
    if(!map)return;
    const body=element("div","geo-popup");
    body.append(element("small","",p===view.focus?view.label:p.type+" · "+distance(meters(view.focus,p))));
    if(p.id&&!p.dt){
        const title=element("div","");
        title.innerHTML=view.pointTitle(p);
        body.append(title);
    }else body.append(element("strong","",p.name),element("div","","Position indicative du document"));
    popup?.remove();
    map.jumpTo({center:coords(p),zoom:Math.max(map.getZoom(),15)});
    popup=new sdk.Popup({offset:22,maxWidth:"240px",focusAfterOpen:false})
        .setLngLat(coords(p)).setDOMContent(body).addTo(map);
}
function frame(view){
    if(!map||view!==active)return;
    popup?.remove();
    map.resize();
    const [lon,lat]=coords(view.focus);
    const points=view.others.map(coords);
    // Garder le lieu étudié au centre, même si les voisins sont tous du même côté.
    const dx=Math.max(.001,...points.map(c=>Math.abs(c[0]-lon)));
    const dy=Math.max(.001,...points.map(c=>Math.abs(c[1]-lat)));
    map.fitBounds([[lon-dx,lat-dy],[lon+dx,lat+dy]],{padding:Math.min(54,canvas.clientHeight/4,canvas.clientWidth/4),maxZoom:15,duration:0});
}
function render(view){
    if(view!==active||!view.root.isConnected)return;
    markers.forEach(m=>m.remove());
    markers=[...view.others,view.focus].map(p=>new sdk.Marker({element:mark(view,p),anchor:"center"})
        .setLngLat(coords(p)).addTo(map));
    view.controls.hidden=false;
    frame(view);
}
function offline(view){
    if(active!==view||!view.root.isConnected)return;
    const plot=element("div","area-offline");
    const width=canvas.clientWidth||480,height=canvas.clientHeight||260;
    const bounds=Math.max(100,...view.others.map(p=>meters(view.focus,p)));
    const scale=(Math.min(width,height)-66)/2/bounds;
    for(const p of [...view.others,view.focus]){
        const pin=mark(view,p);
        pin.style.left=(50+100*(p.lon-view.focus.lon)*111195*Math.cos(view.focus.lat*Math.PI/180)*scale/width)+"%";
        pin.style.top=(50-100*(p.lat-view.focus.lat)*111195*scale/height)+"%";
        plot.append(pin);
    }
    plot.append(element("small","","Plan relatif · fond MapTiler indisponible"));
    view.controls.hidden=true;
    canvas.replaceChildren(plot);
}
async function initialize(){
    const response=await fetch("/api/vsf/fond",{headers:{"X-VSF-Review":"map"},cache:"no-store"});
    const key=response.ok&&(await response.text()).trim();
    if(!key)throw Error("Fond non configuré");
    sdk=await import("./maptiler.js");
    sdk.config.apiKey=key;
    sdk.config.session=true;
    sdk.config.caching=true;
    sdk.config.telemetry=false;
    map=new sdk.Map({container:canvas,style:style(),center:coords(active.focus),zoom:13,
        projection:"mercator",language:sdk.Language.FRENCH,attributionControl:{compact:true},
        navigationControl:false,geolocateControl:false,scaleControl:false,fullscreenControl:false,
        projectionControl:false,scrollZoom:false,dragRotate:false,maxZoom:20});
    const instance=map;
    map.on("error",event=>{
        if(!active||map!==instance)return;
        const status=Number(event.error?.status);
        const webgl=event.error?.message?.includes("WebGL");
        if(!map.getStyle()?.layers?.length||webgl){
            popup?.remove();markers.forEach(m=>m.remove());markers=[];
            map=null;
            instance.remove();offline(active);
        }else if([401,403,429].includes(status))active.notice.textContent="Accès au fond MapTiler limité";
    });
}
new ResizeObserver(()=>{
    if(!active?.root.isConnected)return;
    if(map)frame(active);
    else if(canvas.querySelector(".area-offline"))offline(active);
}).observe(canvas);
export function showArea(root,item,pointTitle){
    const {g,point,kind,action}=item;
    const unknown=action==="unassigned";
    const source={lon:g.info.longitude,lat:g.info.latitude,name:g.info.nom,kind,simulated:true,unknown};
    const fromSource=kind==="spot"&&g.info.gps_alert&&valid(source);
    source.source=!!fromSource;
    const focus=fromSource?source:point||source;
    if(!valid(focus)){root.textContent="Position indisponible";return;}
    const label=fromSource?"Source web · distances depuis la source":unknown?"Lieu à qualifier":!point?(kind==="spot"?"Spot simulé":"Service simulé")+
        " · position indicative":(kind==="spot"?"Spot":"Service")+" VSF #"+point.id;
    const others=[g.spot,...g.neighbors].filter(p=>valid(p)&&(fromSource||kind!=="spot"||point?.id!==p.id))
        .sort((a,b)=>meters(focus,a)-meters(focus,b));
    const dt=g.datatourisme;
    if(dt?.fields&&(!fromSource||meters(focus,dt.position)>0))others.unshift({...dt.position,id:dt.uuid,dt:true,type:"DATAtourisme",
        name:dt.fields.name+(dt.etat==="piste"?" · À vérifier":"")});
    root.innerHTML=`<section class="area-view" aria-label="Carte du lieu et des spots voisins">
        <div class="geo-label"></div><small class="geo-notice"></small>
        <div class="geo-controls" hidden><button data-map="style"></button>
        <button data-map="center" title="Recentrer sur l’ensemble" aria-label="Recentrer sur l’ensemble">◎</button>
        <button data-map="in" aria-label="Zoom avant">+</button><button data-map="out" aria-label="Zoom arrière">−</button>
        <button data-map="expand" title="Agrandir ou réduire la carte" aria-label="Agrandir ou réduire la carte">⛶</button></div></section>
        <div class="area-around"><h3>${fromSource?"Autour de la source":dt?.fields?"Source et spots autour":"Spots autour"} <span>${others.length}</span></h3><div class="area-list"></div></div>`;
    const pane=root.querySelector(".area-view"),list=root.querySelector(".area-list");
    const controls=root.querySelector(".geo-controls"),notice=root.querySelector(".geo-notice");
    const view=active={root,focus,label,others,pointTitle,list,controls,notice};
    pane.prepend(canvas);
    const caption=pane.querySelector(".geo-label");
    caption.textContent=label;
    if(focus.simulated)caption.classList.add("simulation");
    const toggle=controls.querySelector("[data-map=style]");
    toggle.textContent=satellite?"Plan":"Satellite";
    controls.onclick=e=>{
        if(!map)return;
        switch(e.target.dataset.map){
            case "in":map.zoomIn();break;
            case "out":map.zoomOut();break;
            case "center":frame(view);break;
            case "style":satellite=!satellite;toggle.textContent=satellite?"Plan":"Satellite";notice.textContent="";map.setStyle(style());break;
            case "expand":root.classList.toggle("expanded");frame(view);break;
        }
    };
    for(const p of others){
        const b=element("button","area-neighbor");
        const title=element("span","");
        title.append(element("b","",p.name||p.type),element("small","",distance(meters(focus,p))+" · "+p.type+(p.dt?"":" #"+p.id)));
        b.append(icon(p),title);
        b.onclick=()=>select(view,p);
        list.append(b);
    }
    if(!others.length)list.append(element("p","","Aucun autre spot dans la copie autour de cette source."));
    loading??=initialize().catch(()=>{map=null;});
    loading.then(()=>map?render(view):offline(view));
}
