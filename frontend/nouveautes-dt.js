import {showArea} from "./voisinage.js?v=dt1";
import {serviceTypes as types} from "./propositions.js";

export function discoveries(data,fold){
    const entries=[];
    if(!data)return entries;
    for(const row of data.records){
        const {dt,proposals,commune,neighbors,host}=row;
        const id=Number.parseInt(dt.uuid.replaceAll("-","").slice(0,11),16)+100000;
        const info={groupe:id,nom:dt.fields.name,commune,latitude:dt.position.lat,longitude:dt.position.lon,spot:host?.id};
        const g={info,neighbors,events:[],services:[],terms:fold([info.nom,commune,dt.identifiant,dt.fields.address].join(" ")),
            discovery:row,datatourisme:dt,vsfDate:data.meta.vsf};
        for(const [key,proof] of Object.entries(proposals)){
            const service=key!=="spot";
            entries.push({g,action:"new",kind:service?"service":"spot",tags:{},facts:[],proof,
                serviceType:service?key:null,host:host?"identified":proposals.spot?"candidate":"uncertain"});
        }
    }
    return entries;
}

export function mountDiscovery({item,esc,pointTitle,link,date}){
    const {g,proof,serviceType}=item;
    const {dt,host,proposals,spot,camp}=g.discovery;
    const near=proof.nearest,service=!!serviceType,f=dt.fields;
    const title=service?types[serviceType]+" · "+f.name:f.name;
    const nature=service?"Service proposé":spot;
    const neighbors=Object.keys(proposals).filter(k=>k!==(serviceType||"spot"));
    const panel=document.getElementById("detail");
    const line=(k,v)=>v?`<div><dt>${k}</dt><dd>${v}</dd></div>`:"";
    const condition=service?(camp?"Équipement du camping. Accès à confirmer auprès du gestionnaire.":"Accès et tarif à vérifier sur place."):"Conditions de stationnement et accès à vérifier.";
    const addr=[f.address,f.gps].filter(Boolean).map(esc).join(" · ");
    const distance=near?`${pointTitle(near)} · #${near.id} à ${near.distance.toLocaleString("fr-FR")} m`:"Aucune dans un rayon de 3 km";
    panel.innerHTML=`<section class="profile">
      <div class="profile-top">
        <div class="identity"><div class="eyebrow">${esc(nature)} · ${esc(g.info.commune)} · DATAtourisme</div>
          <h2>${esc(title)}</h2><div class="facts-line"><span class="tag enrich">Création à vérifier</span>
          ${host?`<span>Rattachement possible · ${pointTitle(host)} #${host.id} · ${host.distance} m</span>`:""}
          <span>Position indicative du lieu</span></div></div>
        <div class="profile-actions"><button data-dt-proof>Preuve DATAtourisme</button><button data-dt-copy>Copier le lien</button></div>
      </div>
      ${neighbors.length?`<div class="new-services"><strong>Sur ce lieu</strong>${neighbors.map(k=>
          `<button data-dt-target="${esc(k)}">${k==="spot"?"Spot proposé":esc(types[k])} →</button>`).join("")}</div>`:""}
    </section>
    <div id="area"></div>
    <div class="dt-review">
      <section><h3>Preuve DATAtourisme</h3>
        <strong>${esc(proof.evidence)}</strong>
        <p>${esc(condition)}${serviceType==="water"?" La potabilité et le libre accès ne sont pas déduits d’un branchement.":""}</p>
        <dl>${line("Lieu",addr)}
        ${!service?line("Saison",[].concat(f.seasonal||[]).map(esc).join("<br>"))+line("Horaires et restrictions",esc(f.hours))+line("Durée maximale",esc(f.maxstay)):""}
        ${line("Site du lieu",f.website?link(f.website):"")}</dl>
        <small>${esc(dt.producteur)} · Mise à jour du ${date(dt.maj)}</small>
      </section>
      <section><h3>Vérification des doublons</h3>
        <strong>${service?"Service du même type":"Spot VSF"} le plus proche</strong><p>${distance}</p>
        <p>${service?"Aucun équipement VSF du même type à 500 m ou moins.":"Aucun spot VSF à 300 m ou moins, ni camping ou aire spécialisée à 500 m."}</p>
        ${proof.osm?`<p>Objet OSM proche à vérifier · ${link("https://www.openstreetmap.org/"+proof.osm.key.replace(":","/"),proof.osm.key)} · ${proof.osm.distance} m</p>`:""}
        <small>Comparaison locale du ${date(g.vsfDate)} · VSF, propositions Web et autres fiches DATAtourisme. L’absence de correspondance ne garantit pas une création inédite.</small>
      </section>
    </div>`;
    // Le point simulé est déjà le point DATAtourisme. Ne pas le dessiner deux fois.
    showArea(document.getElementById("area"),{...item,g:{...g,datatourisme:null}},pointTitle);
    panel.querySelector("[data-dt-copy]").onclick=async e=>{
        const b=e.currentTarget;
        try{await navigator.clipboard.writeText(location.href);b.textContent="Lien copié";}
        catch{b.textContent="Copier l’adresse";}
    };
    panel.querySelector("[data-dt-proof]").onclick=()=>{
        document.getElementById("inspect-title").textContent="DATAtourisme · "+f.name;
        const body=document.getElementById("inspect-body");
        body.onclick=null;
        body.innerHTML=`<div class="trust-detail"><p>${esc(dt.producteur)} · ${date(dt.maj)} · ${esc(dt.identifiant)}</p>
          <p>${addr}</p><p><b>${esc(proof.evidence)}</b></p>
          ${f.description?`<blockquote>${esc(f.description)}</blockquote>`:""}
          ${dt.equipements.length?`<h3>Équipements du lieu</h3><p>${esc(dt.equipements.join(" · "))}</p>`:""}
          <p>${link(dt.url,"Fiche JSON archivée")} · ${link(dt.uri,"Identifiant DATAtourisme")}</p>
          <small>Collecte locale du ${date(dt.collecte)}</small></div>`;
        document.getElementById("inspect").showModal();
    };
}
