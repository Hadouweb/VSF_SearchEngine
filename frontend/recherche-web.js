// Seuls les thèmes et toponymes publics sont envoyés. Aucune valeur brute de VSF.
const sites={
    plehedel:"plehedel.fr", lanloup:"www.lanloup.bzh", paimpol:"www.guingamp-paimpol-agglo.bzh"
};
const tourism="www.cotesdarmor.com";
const places={plehedel:"Pléhédel",lanloup:"Lanloup",paimpol:"Paimpol"};
const wait=ms=>new Promise(resolve=>setTimeout(resolve,ms));
const id=url=>url.hostname.replace(/^www\./,"")+url.pathname.replace(/\/+$/,"");
const words=text=>String(text||"").normalize("NFD").replace(/[\u0300-\u036f]/g,"")
    .toLowerCase().match(/[a-z]{4,}/g)||[];
const generic=new Set(words("camping parking campingcars stationnement municipal commune bourg centre place " +
    "ville plehedel lanloup paimpol mairie cars aire aires service services accueil gratuit pratique " +
    "cotes armor agglomeration guingamp plage region bretagne france nuits public vacances"));

export function searches(spots,slug){
    const local=spots.filter(p=>p.kind==="spot"&&p.slug===slug);
    if(!local.length||!Object.hasOwn(sites,slug))return [];
    const prefix=slug==="paimpol"?"Paimpol ":"";
    const terms=new Set();
    for(const p of local){
        if(/camping|parking cc|aire/i.test(p.type))terms.add("camping");
        if(!/camping/i.test(p.type))terms.add("parking");
    }
    terms.add("stationnement");
    const tasks=[...terms].map(word=>({host:sites[slug],query:prefix+word,slug}));
    // Un nom distinctif déjà publié par un office peut préciser la recherche.
    const labels=local.flatMap(p=>p.public_titles||[]);
    const publicWords=labels.map(title=>words(title).filter(w=>!generic.has(w)).slice(-2).join(" ")).filter(w=>w.length>=5);
    for(const word of [...new Set(publicWords)].slice(0,2))
        tasks.push({host:sites[slug],query:prefix+word,slug});
    tasks.push({host:tourism,query:places[slug]+(terms.has("camping")?" camping":" parking"),slug});
    return tasks;
}

export function clean(row,task,known){
    if(typeof row?.title!=="string"||typeof row.url!=="string"||row.url.length>500)return;
    try{
        const u=new URL(row.url);
        if(u.origin!=="https://"+task.host||u.username||u.password||u.search||known.has(id(u)))return;
        if(!u.pathname.slice(1)||/wp-admin|wp-json|wp-login|logout|\.php$/i.test(u.pathname))return;
        u.hash="";
        const title=row.title.replace(/&(?:rsquo|#8217);/g,"’").replace(/&amp;/g,"&").slice(0,140);
        if(!title.trim())return;
        return {url:u.href,title,query:task.query,slug:task.slug};
    }catch{return;}
}

export function forSpot(p,link){
    if(p.kind!=="spot"||p.slug!==link.slug)return false;
    const tokens=new Set(words(p.name).filter(w=>!generic.has(w)));
    return words(link.title).some(w=>tokens.has(w));
}

async function lookup(task){
    const url=new URL("https://"+task.host+"/wp-json/wp/v2/search");
    url.search=new URLSearchParams({search:task.query,per_page:8,_fields:"title,url"});
    const key="vsf-discovery-v1:"+url.href;
    try{
        const saved=JSON.parse(localStorage.getItem(key));
        if(saved&&Date.now()-saved.time<86400000&&Array.isArray(saved.rows))return saved;
    }catch{}
    const controller=new AbortController(),timeout=setTimeout(()=>controller.abort(),9000);
    try{
        const r=await fetch(url,{credentials:"omit",referrerPolicy:"no-referrer",redirect:"error",signal:controller.signal});
        if(!r.ok||!r.headers.get("content-type")?.includes("application/json"))throw Error();
        const data=await r.json();
        if(!Array.isArray(data))throw Error();
        const saved={time:Date.now(),rows:data.slice(0,8).map(({title,url})=>({title,url}))};
        try{localStorage.setItem(key,JSON.stringify(saved));}catch{}
        return saved;
    }finally{clearTimeout(timeout);}
}

export async function research(data,onChange){
    const byHost=new Map(),known=new Set(data.internet.known);
    const all={};
    for(const slug of Object.keys(places)){
        const jobs=searches(data.records,slug);
        const pages=data.internet.pages.filter(p=>p.slug===slug);
        all[slug]={pages:[...pages],jobs:jobs.length,done:0,errors:0};
        for(const task of jobs){
            if(!byHost.has(task.host))byHost.set(task.host,[]);
            byHost.get(task.host).push(task);
        }
    }
    onChange(all);
    await Promise.all([...byHost.values()].map(async jobs=>{
        let blocked=false;
        for(const [index,task] of jobs.entries()){
            const state=all[task.slug];
            try{
                if(blocked)throw Error();
                if(index)await wait(2100);
                const result=await lookup(task);
                for(const row of result.rows){
                    const item=clean(row,task,known);
                    if(!item||state.pages.some(p=>id(new URL(p.url))===id(new URL(item.url))))continue;
                    item.date=new Date(result.time).toISOString();
                    const targets=data.records.filter(p=>forSpot(p,item));
                    if(!targets.length&&!/parking|stationnement|arrêtés|mobilité|vie pratique|commerçants|comment venir|se déplacer/i.test(item.title))continue;
                    state.pages.push(item);
                    for(const p of targets)p.urls.push({...item,reason:"Terme du nom trouvé dans le titre"});
                }
            }catch{blocked=true;state.errors++;}
            state.done++;
            onChange(all);
        }
    }));
}
