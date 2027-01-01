// Adaptation des résultats publics au tableau de comparaison des fiches VSF.
// Les identifiants de groupe historiques sont numériques. Les autres restent opaques.
import {serviceTypes} from "./propositions.js";
import {titles} from "./tarifs.js";

const fields={...titles,source:"Source",address:"Adresse",phone:"Téléphone",potable:"Potabilité",
    overnight:"Stationnement de nuit",restriction:"Restriction",rate:"Forfait",project:"Projet"};
const actions={ajouter:"enrich",modifier:"correct",conserver:"confirm",maintenir:"maintained",arbitrer:"review",attendre:"pending"};
const pretty=v=>({free:"Gratuit",paid:"Payant",included:"Inclus",unknown:"Inconnu",yes:"Oui",no:"Non"})[v]??
    (Array.isArray(v)?v.join(" · "):v&&typeof v==="object"?JSON.stringify(v):String(v??""));

function evidence(item,row){
    const docs=new Map();
    const capacities=new Set(row.proofs.filter(p=>p.field==="capacity").map(p=>String(p.value)));
    for(const f of row.proofs){
        const key=JSON.stringify([f.url,f.sha256?f.date?.slice(0,10):f.date,f.sha256]);
        if(!docs.has(key))docs.set(key,{id:"W"+(docs.size+1),url:f.url,date:f.date,short:true,extrait:f.excerpt});
        const document=docs.get(key).id;
        const decision=row.decisions[f.field];
        const conflict=f.field==="capacity"&&capacities.size>1;
        const agrees=decision?.valeurs?.some(c=>pretty(c.valeur)===pretty(f.value));
        const declared=!row.vsf&&!decision&&!f.issue&&row.state==="review";
        const kept=decision?.action==="maintenir"&&f.field==="pricing"&&decision.actuel==="paid"&&f.value==="paid"&&agrees;
        const tag=decision?.action==="attendre"?"pending":conflict?"conflict":declared?"declared":
            kept?"maintained":f.issue||!agrees?"review":actions[decision.action]||"review";
        const value=pretty(f.value);
        if(item.facts.some(x=>x.document===document&&x.field===f.field&&x.documentaire===value&&x.extrait===f.excerpt&&x.page===f.page))continue;
        item.facts.push({short:true,field:f.field,champ:fields[f.field]||f.field,document,documentaire:value,
            date:f.date,extrait:f.excerpt,url:f.url,sha256:f.sha256,page:f.page,tag,
            confidence:f.confidence,indicative:f.indicative,reconduction:f.reconduction,
            reason:f.issue||decision?.motif||row.reason,current:decision?.actuel,indirect:[],services:[]});
        item.tags[tag]=(item.tags[tag]||0)+1;
    }
    for(const decision of Object.values(row.decisions)){
        const key=actions[decision.action];
        if(key)item.tags[key]||=1;
    }
    item.sources=[...docs.values()];
    item.record=row;
    item.contextOnly=false;
}

function fromRecord(row){
    const service=row.kind==="service",known=row.state==="known";
    const point=known?{kind:row.kind,id:row.vsf,name:row.name,type:row.type,lat:row.lat,lon:row.lon,
        linked:!!row.parent,owner:row.parent?.startsWith("spot-")?Number(row.parent.slice(5)):null}:null;
    const info={groupe:row.id,nom:row.host||row.name,commune:row.city,latitude:row.lat,longitude:row.lon,
        spot:service?point?.owner:point?.id,decision:row.reason,categorie:"À vérifier"};
    const g={compact:true,info,spot:service?null:point,services:[],docs:[],neighbors:[],facts:[],events:[],tags:{}};
    return {g,point,action:known?"edit":"new",kind:row.kind,serviceType:service?row.type:null,tags:{},facts:[]};
}

function tourism(data){
    const rows=[];
    for(const {dt,proposals,commune,host,pending_host} of data?.records||[]){
        for(const [code,proposal] of Object.entries(proposals)){
            const service=code!=="spot",name=dt.fields.name;
            const differentType=pending_host||host&&host.type!=="Camping"&&dt.fields.category==="Camping";
            const source={url:"/api/vsf/datatourisme/"+dt.uuid,date:dt.maj};
            const proofs=[{...source,field:service?"category":"name",value:service?serviceTypes[code]||code:name,
                excerpt:proposal.evidence}];
            if(!service)for(const field of ["address","gps","website","hours","seasonal","maxstay"]){
                if(dt.fields[field])proofs.push({...source,field,value:dt.fields[field]});
            }
            rows.push({id:"dt-"+dt.uuid+"-"+code,city:commune,name,host:service?name:null,type:code,
                parent:service?(proposals.spot?"dt-"+dt.uuid+"-spot":host&&!differentType?"spot-"+host.id:null):null,
                kind:service?"service":"spot",state:"review",statuses:["review"],decisions:{},proofs,
                reason:differentType?"Rattachement à vérifier entre le camping et le spot voisin #"+(pending_host||host).id+".":proposal.evidence,
                groups:[],lat:dt.position?.lat,lon:dt.position?.lon});
        }
    }
    return rows;
}

export function integrate(entries,records,tourist){
    const byId=new Map(),origins=new Map();
    const known=new Map();
    for(const x of entries){
        if(!x.point||x.action!=="edit")continue;
        const id=x.kind+"-"+x.point.id;
        if(!known.has(id))known.set(id,[]);
        known.get(id).push(x);
        if(!byId.has(id)||byId.get(id).contextOnly)byId.set(id,x);
    }
    for(const row of records){
        for(const source of row.proofs){
            if(source.url?.startsWith("/api/vsf/datatourisme/"))
                origins.set("dt-"+source.url.split("/").pop()+"-"+(row.kind==="spot"?"spot":row.type),row.id);
        }
    }
    const proposals=tourism(tourist);
    for(const row of [...records,...proposals]){
        if(origins.has(row.id)&&origins.get(row.id)!==row.id)continue;
        if(byId.get(row.id)?.record)continue;
        // Ne pas rattacher une preuve au simple voisin d’un autre lieu.
        const candidates=known.get(row.id)||[];
        const item=candidates.find(x=>row.groups.includes(x.g.info.groupe)&&!x.contextOnly)
            ||candidates.find(x=>row.groups.includes(x.g.info.groupe))||fromRecord(row);
        if(!entries.includes(item))entries.push(item);
        evidence(item,row);
        byId.set(row.id,item);
        for(const alias of row.aliases||[])byId.set(alias,item);
    }
    for(const [id,target] of origins)if(byId.has(target))byId.set(id,byId.get(target));
    for(const row of proposals){
        const legacy=Number.parseInt(row.proofs[0].url.split("/").pop().replaceAll("-","").slice(0,11),16)+100000;
        if(Number.isSafeInteger(legacy)&&byId.has(row.id))byId.set(legacy+"/"+row.type,byId.get(row.id));
    }
    const spots=records.filter(r=>r.kind==="spot"&&r.vsf&&r.lat!=null&&r.lon!=null);
    for(const x of entries){
        const r=x.record;
        if(x.g.compact&&r.lat!=null&&r.lon!=null){
            x.g.neighbors=spots.filter(p=>p.id!==r.id&&111195*Math.hypot(p.lat-r.lat,
                (p.lon-r.lon)*Math.cos(r.lat*Math.PI/180))<=2000)
                .map(p=>({kind:"spot",id:p.vsf,name:p.name,type:p.type,lat:p.lat,lon:p.lon}));
        }
        if(!x.record?.parent)continue;
        const owner=byId.get(x.record.parent);
        if(!owner?.record||owner.kind!=="spot")continue;
        x.owner=owner;
        if(!owner.related?.includes(x))(owner.children??=[]).push(x);
    }
    return byId;
}
