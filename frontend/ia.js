import {serviceTypes} from "./propositions.js";

const el=id=>document.getElementById(id);
const esc=s=>String(s??"").replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const json=value=>JSON.stringify(value,null,2);
const block=text=>`<pre>${esc(text)}</pre>`;
export const labels={name:"Nom",id:"Identifiant",type:"Type",pricing:"Tarification",charge:"Tarif",hours:"Horaires et restrictions",
    proposal:"Identité ou candidature",phone:"Téléphone",overnight:"Stationnement de nuit",restriction:"Restriction",
    champs:"Champs à arbitrer",potable:"Potabilité",dumpType:"Type de vidange",address:"Adresse",sockets:"Nombre de prises",
    barrier:"Accès au lieu",height:"Hauteur maximale",length:"Longueur maximale",indices:"Indices documentaires",
    maxstay:"Durée maximale",seasonal:"Saison",description:"Description",access:"Accès",owner:"Spot hôte",
    origin:"Origine",originId:"Objet source",distance:"Distance (m)",capacity:"Capacité",extra:"Attributs",kind:"Nature",website:"Site web",
    groupe:"Dossier",lieu:"Lieu",commune:"Commune",cible:"Cible",nature:"Nature",statut:"Statut",fonction:"Fonction",
    copie_VSF:"Fiche VSF",spot_contexte:"Spot de contexte",lien_au_lieu:"Lien au lieu",voisins:"Voisins",
    retraits_sur_site:"Retraits sur le site",OSM:"OpenStreetMap",documents:"Documents",D191:"Document D191",
    collecte:"Collecte",langue:"Langue",extrait:"Extrait",texte:"Texte",complements:"Compléments",tags:"Tags"};

// Une lecture en texte des mêmes données que dans input, y compris les anciens essais.
function plain(value,indent=""){
    if(value===null)return "vide (null)";
    if(typeof value!=="object")return value===""?"(chaîne vide)":String(value);
    const list=Array.isArray(value);
    const rows=Object.entries(value).map(([k,v])=>{
        const name=list?"• "+(Number(k)+1):labels[k]||k;
        const nested=v!==null&&typeof v==="object"&&Object.keys(v).length;
        return indent+name+(nested?"\n":" — ")+plain(v,indent+"  ");
    });
    return rows.join(indent?"\n":"\n\n")||"(vide)";
}
function promptText(system,task,data,schema){
    if(data.champs){
        const rules=schema.required.map(k=>(labels[k]||k)+" ("+k+") — "+schema.properties[k].properties.action.enum.join(", "));
        return ["CONSIGNE SYSTÈME",system,"DEMANDE",task,"DONNÉES DE LA REQUÊTE",plain(data),
            "UNE DÉCISION PAR CHAMP",rules.join("\n"),"Par décision — action, valeur, preuve, motif"].join("\n\n");
    }
    const props=schema.properties.propositions?.items?.properties;
    const fields=props?.champ.enum??schema.required;
    const row=props??schema.properties[fields[0]].properties;
    return ["CONSIGNE SYSTÈME",system,"DEMANDE",task,"DONNÉES DE LA REQUÊTE",plain(data),
        "RÉPONSE ATTENDUE",[
            props?"Liste de propositions, éventuellement vide.":"Une réponse par rubrique.",
            "Rubriques — "+fields.join(", "),"Actions — "+row.action.enum.join(", "),
            "Par réponse — "+Object.keys(row).join(", ")
        ].join("\n")].join("\n\n");
}
function table(obj){
    return '<dl>'+Object.entries(obj).map(([k,v])=>`<dt>${esc(labels[k]||k)}</dt><dd>${
        v==null?'<i>Vide (null)</i>':typeof v==="object"?block(json(v)):esc(v)}</dd>`).join("")+'</dl>';
}
function targetName(t){
    const type=t.nature==="spot"?"Spot":serviceTypes[t.fonction]||t.fonction||"Service";
    return type+(t.id?" #"+t.id:"")+(t.statut==="retiré"?" · retiré":!t.id?" · "+t.statut:"");
}
function version(v){
    const r=v.requete;
    const model=r?.messages?"Qwen 3.5 4B "+(r.think?"avec réflexion":"sans réflexion"):"GPT-6 Luna";
    const date=v.archive?new Date(typeof v.date==="number"?v.date*1000:v.date).toLocaleString("fr-FR",{dateStyle:"short",timeStyle:"short"}):"";
    return (v.archive?(v.version?v.version+" · ":"")+"Essai du "+date:"Aperçu V4")+ " · "+model+" · "+targetName(v.cible);
}
function details(label,content,open=false){
    return `<details ${open?"open":""}><summary>${esc(label)}</summary>${content}</details>`;
}
function sources(data){
    const {copie_VSF,documents,D191,OSM,spot_contexte,champs,...context}=data;
    const docs=documents||(D191?[{id:"D191",...D191}]:[]);
    const objects=Array.isArray(OSM)?OSM:OSM?[OSM]:[];
    let html=details("Fiche VSF",copie_VSF?table(copie_VSF):"<p>Aucune fiche attribuée.</p>",true);
    if(champs)html+=details("Champs à arbitrer · "+Object.keys(champs).length,table(Object.fromEntries(
        Object.entries(champs).map(([k,v])=>[k,[v.VSF??"Non renseigné",v.prudence].filter(Boolean).join(" · ")]))),true);
    for(const doc of docs){
        const {id,extrait,texte,complements,...meta}=doc;
        html+=details("Document "+id+" · "+(doc.langue||"fr").toUpperCase(),
            table(meta)+block(extrait||texte)+(complements?block(complements.join("\n")):""),true);
    }
    if(spot_contexte)html+=details("Spot hôte ou voisin",table(spot_contexte));
    return html+details("OpenStreetMap · "+objects.length,objects.length?objects.map(table).join(""):"<p>Aucun objet lié.</p>")+
        details("Contexte du dossier",table(context));
}
function render(result){
    const body=el("ai-body"),modal=el("ai-preview");
    const current=result.apercu.cible;
    const same=v=>v.cible.nature===current.nature&&(v.cible.id??null)===(current.id??null)&&
        (current.id||v.cible.fonction===current.fonction);
    const versions=[result.apercu,...result.historique.filter(same),...result.historique.filter(v=>!same(v))];
    body.innerHTML=`<label class="ai-version">Version consultée<select>${versions.map((v,i)=>
        `<option value="${i}">${esc(version(v))}</option>`).join("")}</select></label>
        <div class="ai-status"></div>
        <div class="ai-switch"><button data-view="data">Données</button><button data-view="prompt">Prompt</button>
        <button data-view="json">JSON complet</button><button type="button" class="ai-copy">Copier</button></div>
        <div class="ai-content"></div>`;
    const select=body.querySelector("select"),copy=body.querySelector(".ai-copy");
    let view="prompt",text="";
    function draw(){
        const v=versions[+select.value],req=v.requete;
        copy.disabled=!req;
        if(!req){
            body.querySelector(".ai-status").textContent="Aucun écart retenu pour cette cible. Aucune requête à envoyer.";
            body.querySelector(".ai-content").innerHTML="";
            body.querySelector(".ai-switch").hidden=true;
            return;
        }
        body.querySelector(".ai-switch").hidden=false;
        const system=req.instructions??req.messages[0].content;
        const input=req.input??req.messages[1].content;
        const schema=req.text?.format.schema??req.format;
        const split=input.indexOf("\n"),task=input.slice(0,split),data=JSON.parse(input.slice(split+1));
        const count=data.documents?.length??(data.D191?1:0);
        const status=!v.archive?"Simulation locale · non envoyée":
            ["V2","V3","V4"].includes(v.version)?"Requête enregistrée lors de l’essai":"Reconstitution de l’essai enregistré";
        const detail=v.archive?(same(v)?"":"Autre cible de ce dossier. "):(result.alerte||"");
        const contact=data.D191?"L’extrait d’origine contient un numéro de téléphone.":"";
        body.querySelector(".ai-status").innerHTML=`<strong>${esc(status)}</strong>
            <span>${esc(targetName(v.cible))} · ${count} document${count>1?"s":""} · 1 requête · ${(system.length+input.length).toLocaleString("fr-FR")} caractères hors schéma</span>
            ${data.champs?`<span>${Object.keys(data.champs).length} champ(s) soumis · ${v.decisions?"Décisions dans Données":"Aperçu"}</span>`:""}
            ${detail||contact?`<p>${esc(detail)} ${esc(contact)}</p>`:""}`;
        for(const b of body.querySelectorAll("[data-view]"))b.setAttribute("aria-pressed",b.dataset.view===view);
        text=view==="json"?json(req):view==="prompt"?promptText(system,task,data,schema):json(data);
        const prompt='<p>Version texte du prompt et de toutes les données. Le message contient les données en JSON.</p>'+
            '<pre class="ai-prompt">'+esc(text)+'</pre>';
        body.querySelector(".ai-content").innerHTML=view==="data"?sources(data):view==="prompt"?prompt:
            '<p>Corps de la requête, sans en-têtes HTTP ni clé API.</p>'+block(text);
        if(v.decisions&&view==="data")body.querySelector(".ai-content").insertAdjacentHTML("afterbegin",
            details("Décisions IA · V4",table(v.decisions),true));
        copy.textContent="Copier";
        copy.title="Copier le contenu de cette vue";
        modal.scrollTop=0;
    }
    select.onchange=draw;
    for(const b of body.querySelectorAll("[data-view]"))b.onclick=()=>{view=b.dataset.view;draw();};
    copy.onclick=async()=>{
        try{await navigator.clipboard.writeText(text);copy.textContent="Copié";}
        catch{copy.textContent="Copie indisponible";}
    };
    draw();
}
let sequence=0;
export async function loadAI(item){
    const params=new URLSearchParams({kind:item.kind,target:item.point?.id||0,category:item.serviceType||""});
    const r=await fetch("/api/vsf/revue/"+item.g.info.groupe+"/ia?"+params,{cache:"no-store"});
    if(!r.ok)throw Error();
    return r.json();
}
export async function showAI(item,loading){
    const token=++sequence,modal=el("ai-preview"),body=el("ai-body"),gid=item.g.info.groupe;
    el("ai-title").textContent="Envoi IA · G"+gid;
    body.textContent="Lecture des données locales…";
    modal.showModal();
    try{
        const data=await loading;
        if(token===sequence&&modal.open)render(data);
    }catch{
        if(token===sequence)body.textContent="L’aperçu local est indisponible. Aucune donnée envoyée.";
    }
}
